import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from automation.deposits import compare, condition_values, month_rate, notices, process

ROW = dict(name="테스트적금", top="기본 2.00% (세전, 6개월) 연 최고 4.00%",
           rates="금리조회일자: 2026-12-13 (세전)\n약정금리\n[만기지급식] 6개월 2.00 %\n12개월 3.00 %",
           history="2026.10.22.특약제정")
PDF = "테스트적금상품설명서(2026.10.22)계약기간기본이율우대이율최대이율(연,세전)6개월2.00%2.00%4.00%만기일시지급"
TERMS = "테스트적금특약2026.10.22.제정제1조(부칙)제1조시행일이특약은2026년10월22일부터시행합니다."


class Deposits(unittest.TestCase):
    def test_basis(self):
        check = compare(ROW,PDF,TERMS)
        self.assertEqual(check['fields']['effective'],'2026-10-22')
        self.assertEqual([c['status'] for c in check['checks']],['수치 동일','수치 동일','보류','수치 동일'])
        self.assertEqual(compare(ROW,PDF.replace('2.00','3.00'),TERMS)['checks'][0]['status'],'차이')
        for invalid in [PDF.replace('6개월','12개월'),PDF.replace('만기일시','매월'),PDF.replace('세전','세후')]:
            self.assertTrue(all(c['status']=='보류' for c in compare(ROW,invalid,TERMS)['checks']))
        self.assertIsNone(month_rate("12개월 1.00 %","2"))
        self.assertIsNone(month_rate("3개월 이상~6개월 1.00 %","6"))

    def test_balances_and_periods(self):
        from automation.deposits import balance_rates
        self.assertEqual(month_rate("6개월 이상~12개월 미만 1.00 %","6"),'1.00')
        self.assertIsNone(month_rate("6개월 이상~12개월 미만 1.00 %","12"))
        table = "약정금리 500,000원 미만 0.01 % 500,000원 이상 0.01 %"
        self.assertEqual(balance_rates(table,'적용이율연0.01%'),('0.01','0.01'))
        self.assertIsNone(balance_rates(table.replace('미만 0.01','미만 1.00'),'')[0])

    def test_wrong_attachment(self):
        row = dict(ROW,id='0000000001',errors=[],notes=[],shots={'top':'a'},elapsed=12,url='',htmlHash='',
                   files={'description':'1'},captured='')
        result = process(row,{'1':{'text':[PDF.replace('테스트','다른')],'ocr':['']}})
        self.assertEqual(result['unverified'],['description'])
        self.assertEqual(len(result['items']),17)
        self.assertTrue(all(x['pending'] for x in result['items']))

    def test_notices(self):
        text = '가입대상 국내 거주자로 실명의 개인'
        self.assertFalse(next(notices(dict(text=[text],ocr=[text])))['pending'])
        self.assertTrue(next(notices(dict(text=[text],ocr=['',text])))['pending'])
        self.assertEqual(condition_values('가입금액월1만원이상~50만원이내계약기간6개월'),['6개월','월1만원','월50만원'])


if __name__=='__main__':
    unittest.main()
