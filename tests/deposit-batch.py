import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from service import batch


class Batch(unittest.TestCase):
    def test_daily(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(batch,'STORE',Path(directory)), patch.object(batch.subprocess,'run') as call:
            def invoke(command,**kw):
                if '--deposits' not in command:
                    return
                folder = Path(kw['env']['DEPOSIT_RUN'])
                row = dict(id=batch.PRIMARY,title='예금',errors=[],shots={'top':'top.png'},files={})
                batch.save(folder/'audit.json',dict(products=[row],errors=[]))
            call.side_effect = invoke
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(call.call_count,2)
            before = batch.status()
            self.assertEqual(batch.execute('수동','0000211965'),64)
            call.side_effect = OSError()
            self.assertEqual(batch.execute('수동',batch.PRIMARY),1)
            after = batch.status()
            self.assertEqual(before['scheduled'],after['scheduled'])
            self.assertEqual(before['rows'],after['rows'])
            self.assertIsNone(after['active'])
            self.assertEqual(after['history'][0]['state'],'실패')

    def test_failure(self):
        p = dict(id='123',title='예금',errors=['수집 실패'],files={},shots={})
        result = batch.summary(p,Path('abc'),'now',{'run':'previous','lastSuccess':'before'})
        self.assertEqual(result['run'],'previous')
        self.assertEqual(result['state'],'failed')
        self.assertEqual(result['lastSuccess'],'before')


if __name__=='__main__':
    unittest.main()
