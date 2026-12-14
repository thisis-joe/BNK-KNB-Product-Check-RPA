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
        with tempfile.TemporaryDirectory() as directory, patch.object(batch,'STORE',Path(directory)), patch.object(batch.subprocess,'run') as call, \
                patch('automation.disclosures.inspect') as inspect:
            def invoke(command,**kw):
                if '--deposits' not in command:
                    return
                folder = Path(kw['env']['DEPOSIT_RUN'])
                row = dict(id=batch.PRIMARY,title='예금',errors=[],shots={'top':'top.png'},files={})
                batch.save(folder/'audit.json',dict(products=[row],errors=[]))
            def public(folder, products, targets, progress):
                return [dict(**p, checks=[dict(label='근거',status='확인 필요')],errors=[]) for p in targets]
            inspect.side_effect = public
            call.side_effect = invoke
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(call.call_count,2)
            before = batch.status()
            self.assertEqual(len(before['rows']),1422)  # one fixture deposit plus all other products
            self.assertEqual(inspect.call_count,1)
            self.assertEqual(batch.execute('수동','unregistered'),64)
            for number in ('0000211965','pension-B002-정기예금','KR5370199261'):
                self.assertEqual(batch.execute('수동',number),0)
                self.assertEqual([p['id'] for p in inspect.call_args.args[2]],[number])
                self.assertEqual(batch.status()['rows'][number]['state'],'review')
            self.assertEqual(call.call_count,2)
            before = batch.status()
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
