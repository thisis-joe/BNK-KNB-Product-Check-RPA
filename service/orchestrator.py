"""Read-only UiPath monitoring. Orchestrator alone starts the scheduled job."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from uuid import UUID

KST = timezone(timedelta(hours=9))
_lock = threading.Lock()
_cached = {}
_expiry = 0


def cli():
    for root in (Path.home()/'Applications', Path('/Applications')):
        app = root/'UiPath Assistant.app/Contents/Resources/bin/uip'
        if app.is_file():
            return str(app)
    return shutil.which('uip') or 'uip'


def query(folder,*args):
    result = subprocess.run([cli(),'or',*args,'--folder-key',folder,'--output','json'],
                            capture_output=True,timeout=9,check=True,
                            env=dict(os.environ,UIPATH_CLI_DISABLE_VERSION_SYNC='1'))
    return json.loads(result.stdout)['Data']


def describe(trigger,process):
    if (trigger['ReleaseKey'].lower()!=process or trigger['PackageName']!='BNK.Deposit.Daily' or
        trigger['RuntimeType']!='Unattended' or trigger['TimeZoneId']!='Korea Standard Time' or
        trigger['StartProcessCron']!='0 0 4 * * ?'):
        return dict(schedule='UiPath 예약 설정 확인 필요')
    if not trigger['Enabled']:
        return dict(schedule='UiPath 예약 중지')
    when = trigger.get('StartProcessNextOccurrence')
    next_run = datetime.fromisoformat(when.replace('Z','+00:00')).astimezone(KST) if when else None
    return dict(schedule='UiPath 예약 활성',nextRun=next_run.strftime('%m-%d %H:%M:%S') if next_run else '')


def refresh(file):
    settings = json.loads(file.read_bytes())
    folder,trigger,process = (str(UUID(settings[key])) for key in ('folder','trigger','process'))
    status = describe(query(folder,'triggers','get',trigger),process)
    try:
        jobs = query(folder,'jobs','list','--process-name','BNK.Deposit.Daily','--limit','10','--sort-by','Id desc')
        last = next((row for row in jobs if row['ReleaseKey'].lower()==process),None)
        if last:
            state = {'Pending':'로봇 배정 대기','Running':'실행 중','Successful':'완료',
                     'Stopped':'중단','Faulted':'실패'}.get(last['State'],last['State'])
            kind = '수동' if last['Source']=='Manual' else '트리거'
            status['robotJob'] = f'최근 UiPath 작업({kind}) · {state}'
    except (KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError):
        status['robotJob'] = 'UiPath 작업 조회 불가'
    return status


def status(store):
    global _cached, _expiry
    file = store/'orchestrator.json'
    if not file.is_file():
        return dict(schedule='UiPath 예약 미연결')
    with _lock:
        if time.monotonic() >= _expiry:
            try:
                _cached = refresh(file)
            except (KeyError,TypeError,ValueError,OSError,subprocess.SubprocessError):
                _cached = dict(schedule='UiPath 예약 조회 불가')
            _expiry = time.monotonic()+45
        return _cached
