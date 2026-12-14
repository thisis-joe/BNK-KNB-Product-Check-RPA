"""Run deposit XAML and product disclosures under one lock and publish per-product evidence."""
import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
import threading
from datetime import datetime, timezone, timedelta
from pathlib import Path
from hashlib import sha256
from uuid import uuid4

if __package__:
    from . import flow
else:
    import flow
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from automation import disclosures

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / '.local/deposits'
KST = timezone(timedelta(hours=9))
PRIMARY = '0000211861'


def stamp(when=None):
    return datetime.fromtimestamp(time.time() if when is None else when,KST).strftime('%Y-%m-%d %H:%M:%S')


def read(path, fallback=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return fallback


def save(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False))
    temp.replace(path)


def products():
    rows = read(ROOT/'data/products.json')
    registered = {p['id'] for p in rows}
    for number,entry in read(STORE/'index.json',{}).get('rows',{}).items():
        if number not in registered and not entry.get('public'):
            rows.append(dict(id=number,name=entry['name'],group='예금',source='FPMREP020101000'))
    return rows


def summary(row,folder,completed,prior):
    errors = list(row['errors'])
    issues = list(row.get('warnings',[]))
    checks = row.get('checks',[])
    differences = [c['label'] for c in checks if c['status']=='차이']
    if differences:
        issues.insert(0,'금리 차이 · '+', '.join(differences))
    if any(c['status']=='보류' for c in checks):
        issues.append('동일 조건의 금리 일부 미확인')
    held = sum(x['pending'] for x in row.get('items',[]))
    if held and not issues:
        issues.append(f'거래 조건 및 필수 안내 {held}건 검토')
    good = not errors and bool(row.get('shots'))
    return dict(id=row['id'],name=row['title'],attempt=folder.name,
                run=folder.name if good or not prior.get('run') else prior['run'],
                completed=completed,lastSuccess=completed if good else prior.get('lastSuccess',''),
                state='failed' if errors else 'review' if issues else 'ok',errors=errors,
                issues=issues,held=held,shots=len(row['shots']),files=list(row['files']),
                elapsed=row.get('elapsed',0))


def public_summary(row,folder,completed,prior):
    issues = [c['label']+' · '+c['status'] for c in row['checks']
              if disclosures.pending(c)]
    good = not row['errors']
    files = ['description'] if row.get('pdf') else []
    if not good and prior.get('lastSuccess'):
        files = prior['files']
    return dict(id=row['id'],name=row['name'],group=row['group'],public=True,attempt=folder.name,
                run=folder.name if good or not prior.get('lastSuccess') else prior['run'],
                completed=completed,lastSuccess=completed if good else prior.get('lastSuccess',''),
                state='failed' if not good else 'review' if issues else 'ok',
                issues=issues,errors=row['errors'],held=len(issues),shots=0,
                files=files)


def public_result(folder,number):
    return read(folder/'results'/(sha256(number.encode()).hexdigest()+'.json'))


def missing_results(targets, updates, previous, folder, completed, errors):
    # A whole collector can fail before writing any rows. Keep earlier evidence
    # readable, but persist the failed attempt until this same product succeeds.
    for p in targets:
        number = p['id']
        if number in updates:
            continue
        row = dict(previous.get(number, {}))
        if not row.get('lastSuccess'):
            row.update(run='',lastSuccess='',shots=0,files=[],held=0,issues=[])
        row.update(id=number,name=p['name'],attempt=folder.name,completed=completed,
                   state='failed',errors=list(errors) or ['이번 점검 결과 누락'])
        if p['group']!='예금':
            row.update(group=p['group'],public=True)
        updates[number] = row


def publish(folder,meta,public=(),errors=(),targets=()):
    audit = read(folder/'audit.json',dict(products=[],errors=[]))
    index = read(STORE/'index.json',{'rows':{},'history':[]})
    completed = stamp()
    updates = {}
    for p in audit['products']:
        if p.get('alternate'):
            continue
        updates[p['id']] = summary(p,folder,completed,index['rows'].get(p['id'],{}))
    if public:
        (folder/'results').mkdir()
        for row in public:
            number = row['id']
            save(folder/'results'/(sha256(number.encode()).hexdigest()+'.json'),row)
            updates[number] = public_summary(row,folder,completed,index['rows'].get(number,{}))
    missing_results(targets, updates, index['rows'], folder, completed, errors)
    if not updates:
        raise ValueError('점검 결과 없음')
    # Reuse only byte-identical assets. No prior run or source is removed.
    old = index.get('full',{}).get('id')
    if old:
        for directory in (folder,folder/'public'):
            if not directory.is_dir():
                continue
            for file in directory.iterdir():
                if directory==folder and file.suffix not in ('.pdf','.jpg','.png'):
                    continue
                previous = STORE/old/file.relative_to(folder)
                if not previous.is_file() or previous.samefile(file) or file.stat().st_size!=previous.stat().st_size:
                    continue
                if file.read_bytes()==previous.read_bytes():
                    alias = file.with_suffix('.link')
                    try:
                        os.link(previous,alias)
                        alias.replace(file)
                    except OSError:
                        alias.unlink(missing_ok=True)
    audit['errors'].extend(errors)
    failures = sum(p['state']=='failed' for p in updates.values())
    meta.update(completed=completed,total=len(updates),failed=failures,errors=audit['errors'],
                review=sum(p['state']=='review' for p in updates.values()),
                shots=sum(p['shots'] for p in updates.values()),
                state='부분 실패' if failures or audit['errors'] else '완료')
    index['rows'].update(updates)
    record(folder,meta,index)


def record(folder,meta,index=None):
    if index is None:
        index = read(STORE/'index.json',{'rows':{},'history':[]})
    meta['duration'] = max(0,round(time.time()-meta['start']))
    if not meta.get('selected'):
        index['full'] = meta
    if meta['trigger']=='정기':
        index['scheduled'] = meta
    index['history'] = [meta]+index['history'][:29]
    save(folder/'run.json',meta)
    save(STORE/'index.json',index)


def status():
    data = read(STORE/'index.json',{'rows':{},'history':[]})
    active = read(STORE/'active.json')
    if active:
        active['progress'] = read(STORE/active['id']/'progress.json',{})
        with (STORE/'lock').open('r') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                active['interrupted'] = True
            except BlockingIOError:
                pass
    data['active'] = active
    data['now'] = stamp()
    return data


def desk(folder,number):
    audit = read(folder/'audit.json',{'products':[]})
    by_id = {p['id']:p for p in audit['products'] if 'items' in p}
    main = by_id.get(number)
    if not main:
        return None
    rows = [main]
    for row in by_id.values():
        if row is main or re.sub(r'\s','',row['title']).lower()!=re.sub(r'\s','',main['title']).lower():
            continue
        if all(main['fields'][k] and main['fields'][k]==row['fields'][k] for k in ('lookup','months')):
            row['differences'] = [b['label'] for a,b in zip(main['checks'],row['checks'])
                                  if a['web'] and b['web'] and float(a['web'][:-1])!=float(b['web'][:-1])]
        else:
            row['warnings'].append('조회일·기간 미확인 또는 차이 · 번호 간 비교 보류')
        rows.append(row)
    docs = {key:audit['documents'][key] for row in rows for key in row['files'].values()}
    names = [v for r in rows for v in r['shots'].values()]+[v for d in docs.values() for v in d['pages']]
    images = {name:f'/evidence/{folder.name}/{name}' for name in names}
    items = main['items']
    for row in rows:
        row.pop('items')
    f = main['fields']
    return dict(id=folder.name+'-'+number,product=main['title'],batch=True,items=items,
                date=f['lookup'] or '미확인',edition=f['edition'] or '미확인',
                audit=dict(products=rows,images=images,documents=docs,errors=audit['errors']))


def submit(selected=''):
    # The request owns the cross-process lock until the worker has adopted it.
    STORE.mkdir(mode=0o700,parents=True,exist_ok=True)
    ticket = (STORE/'lock').open('a')
    try:
        fcntl.flock(ticket,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        ticket.close()
        return None
    run = uuid4().hex
    try:
        threading.Thread(target=execute,args=('수동',selected,ticket,run),daemon=True).start()
    except Exception:
        ticket.close()
        raise
    return run


def execute(trigger,selected='',ticket=None,run=None):
    STORE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with ticket or (STORE/'lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            if trigger!='정기':
                return 75
            fcntl.flock(lock,fcntl.LOCK_EX)
        catalog = products()
        targets = [p for p in catalog if not selected or p['id']==selected]
        if not targets:
            return 64
        public = [p for p in targets if p['group']!='예금']
        deposits = len(public)!=len(targets)
        scheduled = read(STORE/'index.json',{}).get('scheduled',{})
        if trigger=='정기' and scheduled.get('started','')[:10]==stamp()[:10] and scheduled.get('state')=='완료' and scheduled.get('scope')=='all':
            print('오늘 정기 점검 완료 · 중복 실행 생략')
            return 0
        folder = STORE/(run or uuid4().hex)
        folder.mkdir(mode=0o700)
        meta = dict(id=folder.name,trigger=trigger,selected=selected,scope='all' if not selected else targets[0]['group'],start=time.time(),started=stamp())
        save(STORE/'active.json',meta)
        env = {k:v for k,v in os.environ.items() if not k.startswith(('DISCLOSURE_', 'DEPOSIT_'))}
        env.update(DISCLOSURE_TRACE=str(folder),DEPOSIT_RUN=str(folder),DEPOSIT_ID=selected,PATH=str(Path.home()/'.dotnet')+':'+env['PATH']+':/opt/homebrew/bin:/usr/local/bin')
        stage = '저장 공간 확인'
        try:
            trace = flow.Trace(folder)
            if public:
                steps = read(folder/'plan.json')
                save(folder/'plan.json',(steps[:-1] if deposits else [])+[
                    dict(key='PublicAudit',name='상품별 공시 수집 및 대조',file='automation/disclosures.py'),
                    steps[-1]])
            if shutil.disk_usage(STORE).free < 1024**3:
                raise OSError('저장 공간 부족')
            errors = []
            if deposits:
                try:
                    with (folder/'run.log').open('w') as log:
                        for stage,cmd in [('UiPath 빌드',['dotnet','build','tests/Verify.csproj','--verbosity','quiet']),
                                          ('공시 점검',['dotnet','tests/bin/Debug/net8.0/Verify.dll','--deposits'])]:
                            save(folder/'progress.json',dict(step=stage))
                            with trace.phase('Build' if cmd[1]=='build' else None):
                                subprocess.run(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=6400)
                except (OSError,subprocess.SubprocessError) as exc:
                    if not public:
                        raise
                    errors.append('예금 점검 실패 · '+type(exc).__name__)
            results = []
            if public:
                stage = '상품별 공시 수집 및 대조'
                def progress(done,total,p,reading=False):
                    step = 'PDF 판독 및 대조' if reading else '상품 공시 수집'
                    save(folder/'progress.json',dict(key='PublicAudit',step=step,done=done,total=total,
                        detail=p['group'],id=p['id'],name=p['name']))
                try:
                    progress(0,len(public),public[0])
                    with trace.phase('PublicAudit'):
                        results = disclosures.inspect(folder,catalog,public,progress)
                    with (folder/'run.log').open('a') as log:
                        for r in results:
                            print(r['group'],r['id'],r['name'],' · '.join(r['errors']) or '대조 완료',file=log)
                except (OSError,subprocess.SubprocessError,ValueError) as exc:
                    if not deposits:
                        raise
                    errors.append('상품별 공시 점검 실패 · '+type(exc).__name__)
            stage = '결과 보관'
            with trace.phase('Publish'):
                publish(folder,meta,results,errors,targets)
        except Exception as exc:
            failed = next((r for r in reversed(flow.events(folder)) if r['state']=='failed'),None)
            step = failed['key'] if failed else stage
            meta.update(state='실패',errors=[f'{step} 실패 · {type(exc).__name__}'],completed=stamp())
            index = read(STORE/'index.json',{'rows':{},'history':[]})
            failures = {}
            missing_results(targets, failures, index['rows'], folder, meta['completed'], meta['errors'])
            index['rows'].update(failures)
            meta.update(total=len(failures),failed=len(failures),review=0,shots=0)
            record(folder,meta,index)
        finally:
            (STORE/'active.json').unlink(missing_ok=True)
        print(json.dumps(meta,ensure_ascii=False))
        return 0 if meta['state']=='완료' else 1


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--daily',action='store_true')
    group.add_argument('--all',action='store_true')
    group.add_argument('--product')
    args = parser.parse_args()
    sys.exit(execute('정기' if args.daily else '수동',args.product or ''))
