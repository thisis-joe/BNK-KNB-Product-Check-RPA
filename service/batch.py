"""Run the deposit XAML without a web session. Publish isolated, immutable evidence."""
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
from uuid import uuid4

if __package__:
    from . import flow
else:
    import flow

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
    for entry in read(STORE/'index.json',{}).get('rows',{}).values():
        if entry['id'] not in registered:
            rows.append(dict(id=entry['id'],name=entry['name'],group='예금',source='FPMREP020101000'))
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


def publish(folder,meta):
    audit = read(folder/'audit.json')
    index = read(STORE/'index.json',{'rows':{},'history':[]})
    completed = stamp()
    updates = {}
    for p in audit['products']:
        if p.get('alternate'):
            continue
        updates[p['id']] = summary(p,folder,completed,index['rows'].get(p['id'],{}))
    if not updates:
        raise ValueError('점검 결과 없음')
    # Reuse only byte-identical assets. No prior run or source is removed.
    old = index.get('full',{}).get('id')
    if old:
        for file in folder.iterdir():
            previous = STORE/old/file.name
            if file.suffix in ('.pdf','.jpg','.png') and previous.is_file() and file.stat().st_size==previous.stat().st_size:
                if file.read_bytes()==previous.read_bytes():
                    alias = file.with_suffix('.link')
                    try:
                        os.link(previous,alias)
                        alias.replace(file)
                    except OSError:
                        alias.unlink(missing_ok=True)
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


def schedule_status():
    # Read only the registered local task and never expose its prompt or path.
    task = read(STORE/'schedule.json',{}).get('id','')
    if not re.fullmatch('[0-9a-f-]{36}',task):
        return '등록 확인 불가'
    try:
        source = (Path.home()/'.codex/automations'/task/'automation.toml').read_text()
    except OSError:
        return '등록 확인 불가'
    if 'status = "ACTIVE"' not in source:
        return '예약 중지'
    if 'BYHOUR=4;BYMINUTE=0;' not in source or 'FREQ=DAILY;' not in source or 'service/batch.py --daily' not in source:
        return '예약 변경 확인 필요'
    return '예약 활성'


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
    data['schedule'] = schedule_status()
    return data


def desk(folder,number):
    audit = read(folder/'audit.json')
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
        if selected and selected not in {p['id'] for p in products() if p['group']=='예금'}:
            return 64
        scheduled = read(STORE/'index.json',{}).get('scheduled',{})
        if trigger=='정기' and scheduled.get('started','')[:10]==stamp()[:10] and scheduled.get('state')=='완료':
            print('오늘 정기 점검 완료 · 중복 실행 생략')
            return 0
        folder = STORE/(run or uuid4().hex)
        folder.mkdir(mode=0o700)
        meta = dict(id=folder.name,trigger=trigger,selected=selected,start=time.time(),started=stamp())
        save(STORE/'active.json',meta)
        env = {k:v for k,v in os.environ.items() if not k.startswith(('DISCLOSURE_', 'DEPOSIT_'))}
        env.update(DISCLOSURE_TRACE=str(folder),DEPOSIT_RUN=str(folder),DEPOSIT_ID=selected,PATH=str(Path.home()/'.dotnet')+':'+env['PATH']+':/opt/homebrew/bin:/usr/local/bin')
        stage = '저장 공간 확인'
        try:
            trace = flow.Trace(folder)
            if shutil.disk_usage(STORE).free < 1024**3:
                raise OSError('저장 공간 부족')
            with (folder/'run.log').open('w') as log:
                for stage,cmd in [('UiPath 빌드',['dotnet','build','tests/Verify.csproj','--verbosity','quiet']),
                                  ('공시 점검',['dotnet','tests/bin/Debug/net8.0/Verify.dll','--deposits'])]:
                    save(folder/'progress.json',dict(step=stage))
                    with trace.phase('Build' if cmd[1]=='build' else None):
                        subprocess.run(cmd,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=6400)
            stage = '결과 보관'
            with trace.phase('Publish'):
                publish(folder,meta)
        except Exception as exc:
            failed = next((r for r in reversed(flow.events(folder)) if r['state']=='failed'),None)
            step = failed['key'] if failed else stage
            meta.update(state='실패',errors=[f'{step} 실패 · {type(exc).__name__}'],completed=stamp())
            record(folder,meta)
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
