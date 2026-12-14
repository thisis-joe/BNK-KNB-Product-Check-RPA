import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation import disclosures as d


class Public(unittest.TestCase):
    def test_class(self):
        p = dict(id='0000208870', name='AB미국그로스(주식)CE-P2', group='퇴직연금 수익증권')
        rows = [dict(id='KR5370199261', name='AB미국그로스(주식)', group='펀드')]
        self.assertEqual(d.parent(p,rows), (rows[0], 'CE-P2'))
        self.assertIsNone(d.parent(p,rows*2))
        self.assertFalse(d.has_class('AB미국그로스(주식) C-P2','CE-P2'))
        self.assertFalse(d.has_class('CE-P2e','CE-P2'))
        self.assertTrue(d.has_class('온라인 (CE-P2)','CE-P2'))

    def test_pension_evidence(self):
        p = dict(id='0000208870', name='AB미국그로스(주식)CE-P2', group='퇴직연금 수익증권')
        fund = dict(id='KR5370199261', name='AB미국그로스(주식)', group='펀드')
        row = dict(product=p,source='https://m.knbank.co.kr',document=('설명서','url'),candidate=(fund,'CE-P2'),
                   web='투자등급 높은위험(2등급) 설정일 2020-01-01 운용사 AB운용 상품정보', errors=[],pdf='a')
        doc = dict(pages=['AB미국그로스[주식] 투자 위험 등급 3 등급 AB운용 (CE-P2)'],total=1,ocr=[])
        result = d.audit(row,doc)
        self.assertTrue(any(c['status']=='차이' for c in result['checks']))
        doc['pages'][0] = doc['pages'][0].replace('CE-P2','C-P2')
        result = d.audit(row,doc)
        self.assertFalse(result.get('pdf'))
        self.assertFalse(any(c['doc'] for c in result['checks']))

    def test_rates(self):
        p = dict(id='pension-B002-정기예금', name='산업은행 정기예금', group='퇴직연금 원리금보장')
        body = """금리 적용기간 : 2026.12.01 ~ 2026.12.31
        <tr><td class="cd_B002_0">산업은행</td><td>정기예금</td>
        <td>3개월</td><td>2.86</td><td>2.76</td><td>-</td></tr>"""
        checks = d.rates(p,body,'2026.12.14')
        self.assertEqual(checks[-1]['status'],'확인 필요')
        self.assertIn('DB 2.86',checks[-1]['web'])
        self.assertEqual(d.rates(p,body,'2027.01.01')[0]['status'],'확인 필요')
        with self.assertRaises(ValueError):
            d.rates(p,body.replace('B002','B003'),'2026.12.14')


if __name__ == '__main__':
    unittest.main()
