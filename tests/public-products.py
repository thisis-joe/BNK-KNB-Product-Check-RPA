import tempfile
from unittest.mock import patch
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation import disclosures as d


class Public(unittest.TestCase):
    def test_scanned_card_titles(self):
        def inspect(name, attachment, cover, ocr=(1,2)):
            row = dict(product=dict(id='123',name=name,group='카드'), source='url',
                       web=name+' 연회비 5000원', errors=[], pdf='123', candidate=None,
                       document=(attachment+' 상품안내장','url'))
            doc = dict(pages=['연회비 10000원','서비스'],total=2,ocr=list(ocr),cover=cover)
            return d.audit(row,doc)['checks']

        k = '경남은행 K패스 카드'
        lg = 'LG전자 Privilege 경남은행'
        row = inspect(k,'경남은행 K패스 신용카드',['교통부터 생활까지 한번에!', '경남은행 K-패스 카드'])
        self.assertEqual(row[0]['status'],'명칭 확인')
        self.assertIn('K-패스',row[0]['doc'])
        self.assertEqual(next(c for c in row if c['label']=='연회비')['status'],'수치 확인 필요')
        self.assertEqual(inspect(lg,lg,['LG전자 Privilege','경남은행'])[0]['status'],'명칭 확인')
        for checks in (inspect(k,k,['경남은행 《-패스 카드']),
                       inspect(k,k,['경남은행 K-패스 체크카드']),
                       inspect(k,k,['경남은행 K-패스 카드 실버']),
                       inspect(k,'경남은행 K패스 체크카드',[k]),
                       inspect(k,k,[k],(2,)),
                       inspect(lg,lg,['ㄴㅇ전자 Privilege 경남은행']),
                       inspect(lg,lg,['LG전자 Privilege','다른 은행','경남은행']),
                       inspect(lg,lg,[])):
            self.assertEqual(checks[0]['status'],'확인 필요')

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

    def test_missing_summary_uses_same_fund_prospectus(self):
        code = 'KR5370199261'
        product = dict(id=code,name='펀드A',group='펀드')
        row = """<tr><td class="tal">펀드A</td>
        <td value=KR5370199261_투자설명서><a href="filedown('KR5370199261_투자설명서.pdf','R2')"></a></td>
        <td value=KR5370199261_간이투자설명서><a href="filedown('KR5370199261_간이투자설명서.pdf','R3')"></a></td>
        </tr>"""
        with tempfile.TemporaryDirectory() as tmp:
            source = d.Sources(Path(tmp),[product])
            def fetch(url):
                path = Path(tmp)/url[-2:]
                path.write_bytes(row.encode('cp949') if url.startswith(d.FUNDS)
                                 else b'%PDF-file' if url.endswith('R2') else b'not found')
                return path
            with patch.object(source,'fetch',side_effect=fetch):
                result = source.capture(product)
            self.assertFalse(result['errors'])
            self.assertEqual(result['document'][0],code+'_투자설명서.pdf')
            self.assertEqual(result['pdf'],'R2')

    def test_unverified_document_is_not_a_numeric_match(self):
        p = dict(id='0000017050',name='가나다신탁',group='신탁')
        row = dict(product=p,source='url',web='수수료 1%',errors=[],pdf='a',
                   document=('공통계약서','url'),candidate=None)
        doc = dict(pages=['다른 상품 수수료 1%'],total=1,ocr=[])
        result = d.audit(row,doc)
        self.assertFalse(any(c['status']=='발췌 수치 동일' for c in result['checks']))
        link = d.bank_document(p,"""<a onclick="fileDown('12')">가나다신탁계약서</a>""")
        self.assertEqual(link[0],'가나다신탁계약서')

    def test_fund_filename_literal_plus(self):
        html = """<tr><td class="tal">합성+H</td>
        <td value=KR5301AR6038_간이투자설명서><a href="filedown('KR5301AR6038_간이투자설명서_(합성+H).pdf','R3')"></a></td></tr>"""
        _,links = d.fund_rows(html.encode('cp949'))['KR5301AR6038']
        self.assertIn('%2BH',links[0][1])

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
