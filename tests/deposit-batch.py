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
                rows = [dict(id=p['id'],title=p['name'],errors=[],shots={'top':'top.png'},files={})
                        for p in batch.products() if p['group']=='예금']
                batch.save(folder/'audit.json',dict(products=rows,errors=[]))
            def public(folder, products, targets, progress):
                return [dict(**p, checks=[dict(label='근거',status='확인 필요')],errors=[]) for p in targets]
            inspect.side_effect = public
            call.side_effect = invoke
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(batch.execute('정기'),0)
            self.assertEqual(call.call_count,2)
            before = batch.status()
            self.assertEqual(len(before['rows']),1483)
            self.assertEqual(set(before['rows']),{p['id'] for p in batch.products()})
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
            self.assertEqual(after['rows'][batch.PRIMARY]['state'],'failed')
            self.assertEqual(after['rows'][batch.PRIMARY]['run'],before['rows'][batch.PRIMARY]['run'])
            self.assertEqual(after['rows']['0000211965'],before['rows']['0000211965'])
            self.assertIsNone(after['active'])
            self.assertEqual(after['history'][0]['state'],'실패')

    def test_retry_preserves_verified_public_result(self):
        number = '0000208870'
        with tempfile.TemporaryDirectory() as temp, patch.object(batch,'STORE',Path(temp)), \
                patch('automation.disclosures.inspect') as inspect:
            result = dict(id=number,name='연금',group='퇴직연금 수익증권',
                          errors=[],checks=[dict(label='등급',status='일치')],pdf='a'*64)
            inspect.return_value = [result]
            self.assertEqual(batch.execute('수동',number),0)
            first = batch.status()['rows'][number]
            inspect.return_value = [dict(result,errors=['첨부 수집 실패'],checks=[],pdf=None)]
            self.assertEqual(batch.execute('수동',number),1)
            row = batch.status()['rows'][number]
            self.assertEqual(row['state'],'failed')
            self.assertNotEqual(row['attempt'],row['run'])
            self.assertEqual(row['run'],first['run'])
            self.assertEqual(batch.public_result(batch.STORE/row['run'],number),result)
            self.assertEqual(row['files'],['description'])

    def test_missing_stage_blocks_stale_mail(self):
        from service import server
        number = '0000208870'
        deposit = next(p for p in batch.products() if p['group']=='예금')
        product = next(p for p in batch.products() if p['id']==number)
        result = dict(product,errors=[],checks=[dict(label='투자등급',status='일치')])
        with tempfile.TemporaryDirectory() as temp, patch.object(batch,'STORE',Path(temp)), \
                patch.object(batch,'products',return_value=[deposit,product]), \
                patch('automation.disclosures.inspect',return_value=[result]) as inspect, \
                patch.object(batch.subprocess,'run') as invoke:
            def capture(command,**kw):
                if '--deposits' in command:
                    row = dict(id=deposit['id'],title=deposit['name'],errors=[],shots={'top':'top.png'},files={})
                    batch.save(Path(kw['env']['DEPOSIT_RUN'])/'audit.json',dict(products=[row],errors=[]))
            invoke.side_effect = capture
            self.assertEqual(batch.execute('수동'),0)
            first = batch.status()['rows'][number]
            inspect.side_effect = OSError()
            self.assertEqual(batch.execute('수동'),1)
            row = batch.status()['rows'][number]
            self.assertEqual(row['state'],'failed')
            self.assertEqual(row['run'],first['run'])
            self.assertEqual(batch.status()['full']['failed'],1)
            self.assertIsNone(server.available(first['run'],number))
            self.assertEqual(batch.execute('수동',number),1)
            self.assertEqual(batch.execute('수동',deposit['id']),0)
            self.assertIsNone(server.available(first['run'],number))
            inspect.side_effect = None
            self.assertEqual(batch.execute('수동',number),0)
            self.assertEqual(batch.status()['rows'][number]['state'],'ok')

    def test_failure(self):
        p = dict(id='123',title='예금',errors=['수집 실패'],files={},shots={})
        result = batch.summary(p,Path('abc'),'now',{'run':'previous','lastSuccess':'before'})
        self.assertEqual(result['run'],'previous')
        self.assertEqual(result['state'],'failed')
        self.assertEqual(result['lastSuccess'],'before')


if __name__=='__main__':
    unittest.main()
