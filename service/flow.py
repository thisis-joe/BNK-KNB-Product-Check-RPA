"""Read real UiPath activity boundaries and host phases. Never estimate legacy steps."""
import json
import time
from contextlib import contextmanager
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]


def read(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return default


def save(path,data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False))
    tmp.replace(path)


def now():
    return time.time_ns()//1_000_000


def plan(precise):
    # Persist the actual deployed XAML order with each run, including nested activities.
    def walk(path):
        for element in ElementTree.parse(ROOT/path).iter():
            tag = element.tag.split('}')[-1]
            if tag not in ('RateStage','InvokeModule'):
                continue
            key = element.get('Stage') or element.get('Module')
            if key == 'RateEvidence':
                yield from walk('workflows/RateEvidence.xaml')
            else:
                yield dict(key=key,name=element.get('DisplayName'),file=path)
    source = 'Main.xaml' if precise else 'workflows/Deposits.xaml'
    host = 'service/server.py' if precise else 'service/batch.py'
    steps = [dict(key='Build',name='실행 환경 준비',file=host),
             dict(key='Load',name='워크플로 로드',file=source), *walk(source)]
    if precise:
        steps.append(dict(key='Preview',name='보고서 화면 구성',file='preview/build.swift'))
    steps.append(dict(key='Publish',name='점검 결과 보관',file=host))
    return steps


class Trace:
    def __init__(self,folder,precise=False):
        self.folder = folder
        self.current = None
        save(folder/'plan.json',plan(precise))

    def write(self,state,note=''):
        key,started,tick = self.current
        data = dict(key=key,state=state,start=started,note=note,end=None if state=='running' else now(),
                    ms=(time.monotonic_ns()-tick)//1_000_000)
        with (self.folder/'trace.jsonl').open('a') as out:
            out.write(json.dumps(data)+'\n')

    def begin(self,key):
        self.current = (key,now(),time.monotonic_ns())
        self.write('running')

    def finish(self,error=''):
        if self.current:
            self.write('failed' if error else 'done',error)
            self.current = None

    @contextmanager
    def phase(self,key):
        if key:
            self.begin(key)
        try:
            yield
        except Exception as error:
            self.finish(type(error).__name__)
            raise
        self.finish()


def events(folder):
    try:
        lines = (folder/'trace.jsonl').read_bytes().splitlines(keepends=True)
    except FileNotFoundError:
        return []
    # An activity can append a line while a status request is in flight.
    return [json.loads(line) for line in lines if line.endswith(b'\n')]


def details(folder,meta,precise,running):
    records = events(folder)
    latest = {r['key']:r for r in records}
    progress = read(folder/'progress.json',{})
    steps = read(folder/'plan.json',[])
    for step in steps:
        key = step['key']
        step.update(latest.get(key,{'state':'waiting' if running else 'skipped'}))
        if step['state']=='running':
            if not running:
                step.update(state='interrupted',ms=None)
            elif key==progress.get('key'):
                step['progress'] = progress
        stats = {'DepositCatalog':'catalog','DepositCapture':'captured','DepositDocuments':'read'}.get(key)
        if stats and step['state']=='done':
            step['result'] = read(folder/(stats+'.json'),{})
        if key=='Publish' and not running:
            step['result'] = {k:meta[k] for k in ('total','failed','shots','review','conditions','notices','rechecks') if k in meta}
    if not running and meta.get('state')=='실패' and not any(s['state'] in ('failed','interrupted') for s in steps):
        first = next((s for s in steps if s['state']=='skipped'),None)
        if first:
            first.update(state='blocked',note='실행 전 중단')
    return dict(meta,precise=precise,steps=steps,running=running)


def snapshot(store,history,data,requested='',primary_running=False):
    runs = [(store/r['id'],r,False,False) for r in data['history']]
    job = data['active']
    if job:
        runs = [r for r in runs if r[1]['id']!=job['id']]
        runs.append((store/job['id'],job,False,not job.get('interrupted')))
    precise_dir = history.parent/'flows'
    for file in sorted(precise_dir.glob('*/run.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:20]:
        meta = read(file)
        if meta:
            if meta.get('running') and (not primary_running or any(x[2] for x in runs)):
                meta.update(running=False,interrupted=True,state='중단')
            runs.append((file.parent,meta,True,meta.get('running',False)))
    runs.sort(key=lambda entry:(entry[3],entry[1]['start']),reverse=True)
    chosen = next((r for r in runs if not requested or r[1]['id']==requested),None)
    options = [dict(id=m['id'],precise=p,trigger=m['trigger'],started=m['started'],selected=m['selected'],scope=m.get('scope'),
                    state='진행 중' if active else '중단' if m.get('interrupted') else m.get('state'))
               for _,m,p,active in runs]
    current = details(*chosen) if chosen else None
    return dict(now=now(),runs=options,current=current,busy=any(r[3] for r in runs))
