import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from service import batch, flow, orchestrator


class Live(unittest.TestCase):
    def test_plans(self):
        self.assertEqual([s['key'] for s in flow.plan(False)],[
            'Build','Load','DepositCatalog','DepositCapture','DepositDocuments','DepositAudit','Publish'])
        self.assertEqual([s['key'] for s in flow.plan(True)],[
            'Build','Load','Collect','Ocr','Search','Compare','Review','Generate','Report',
            'Capture','Documents','Audit','Preview','Publish'])

    def test_incomplete_trace_and_lock(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(batch,'STORE',Path(tmp)):
            folder = Path(tmp)/'current'
            folder.mkdir()
            with (Path(tmp)/'lock').open('a') as lock:
                batch.fcntl.flock(lock,batch.fcntl.LOCK_EX)
                self.assertIsNone(batch.submit())
            tr = flow.Trace(folder)
            with tr.phase('Build'):
                pass
            tr.begin('Load')
            with (folder/'trace.jsonl').open('a') as log:
                log.write('{"key":')
            interrupted = flow.details(folder,{},False,False)
            self.assertEqual(interrupted['steps'][0]['state'],'done')
            self.assertIsNotNone(interrupted['steps'][0]['ms'])
            self.assertEqual(interrupted['steps'][1]['state'],'interrupted')
            self.assertIsNone(interrupted['steps'][1]['ms'])
            self.assertEqual(interrupted['steps'][2]['state'],'skipped')
            self.assertEqual(flow.details(folder,{},False,True)['steps'][1]['state'],'running')

    def test_previous_run_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp)
            folder = store/'active'
            folder.mkdir()
            t = flow.Trace(folder)
            with self.assertRaises(ValueError):
                with t.phase('Build'):
                    raise ValueError('private')
            self.assertNotIn('private',(folder/'trace.jsonl').read_text())
            active = dict(start=3,started='now',trigger='수동',selected='a',id='active')
            old = dict(active,id='old',start=1,state='완료',duration=120)
            data = dict(active=active,history=[old])
            view = flow.snapshot(store,store/'history.db',data,'old')
            self.assertTrue(view['busy'])
            self.assertEqual(view['current']['steps'],[])
            self.assertEqual(view['current']['duration'],120)
            self.assertEqual(flow.snapshot(store,store/'history.db',data)['current']['steps'][0]['state'],'failed')
            self.assertIsNone(flow.snapshot(store,store/'history.db',data,'unknown')['current'])

    def test_native_schedule(self):
        t = dict(ReleaseKey='AB',PackageName='BNK.Deposit.Daily',Enabled=True,RuntimeType='Unattended',
                 StartProcessCron='0 0 4 * * ?',TimeZoneId='Korea Standard Time',
                 StartProcessNextOccurrence='2026-12-13T19:00:58.000Z')
        self.assertEqual(orchestrator.describe(t,'ab')['nextRun'],'12-14 04:00:58')
        self.assertIn('중지',orchestrator.describe(dict(t,Enabled=False),'ab')['schedule'])
        for bad in (dict(t,TimeZoneId='UTC'),dict(t,ReleaseKey='xx'),dict(t,StartProcessCron='0 0 5 * * ?')):
            self.assertIn('확인 필요',orchestrator.describe(bad,'ab')['schedule'])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'schedule.json').write_text(json.dumps({'id':'old'}))
            self.assertIn('미연결',orchestrator.status(Path(tmp))['schedule'])


if __name__=='__main__':
    unittest.main()
