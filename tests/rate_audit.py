import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automation.audit import evaluate

PDF = """경남은행「다시 ON」정기예금 상품설명서 (2026.08.06)
대상예금 정기예금(만기지급식) 기본이율 (연%,세전) 12개월 연 2.3%
신규일 당시 영업점 및 인터넷 홈페이지에 고시한 계약기간별 기본이율 적용
거래감사 특별금리로 가입고객 전원에게 1.30%를 제공
최고이율 최고 연 3.60% (12개월 기준, 우대이율 모두 포함)"""
TERMS = """경남은행 다시 ON 정기예금 특약 2026.06.30 개정 2026.08.06 개정
제1조 가입기간은 12개월 신규 가입일 현재 영업점 및 인터넷 홈페이지에 게시된 정기예금의 이율
거래감사 특별금리로 가입고객 전원에게 1.30%를 제공
(부칙) 제1조(시행일) 이 약관은 2026년 06월 30일부터 개정 시행합니다. 기 가입고객 적용여부 : 적용
(부칙) 제1조(시행일) 이 약관은 2026년 08월 06일부터 개정 시행합니다. 기 가입고객 적용여부 : 미 적용"""
ROW = dict(top="기본2.30%(세전,12개월) 연 최고 3.60%",
           rates="금리조회일자:2026-12-13(세전,%) 약정금리 [만기지급식]12개월2.30% 거래 감사 특별금리 1.30%",
           history="2026.08.06 개정")


class Audit(unittest.TestCase):
    def test_maximum_rate_heading(self):
        change = PDF.replace('최고이율 최고','최고이율 (연%,세전) 최고')
        self.assertEqual(evaluate(ROW,change,TERMS)['checks'][-1]['status'], '수치 동일')
        invalid = change.replace('최고이율 (연%,세전)', '최고이율 (연%,세후)')
        self.assertEqual(evaluate(ROW,invalid,TERMS)['checks'][-1]['status'], '보류')

    def test_dates(self):
        result = evaluate(ROW, PDF, TERMS)
        self.assertEqual(result['warnings'], [])
        self.assertEqual(result['fields']['existing'], '미적용')
        self.assertEqual(result['fields']['effective'], '2026-08-06')
        self.assertEqual(result['fields']['basis'], '가입일 고시')
        self.assertTrue(all(c['status'] == '수치 동일' for c in result['checks']))
        result = evaluate(dict(ROW,history="2026.06.30 개정 2026.08.00 개정"),PDF,
                          TERMS.replace("08월 06일","12월 20일"))
        self.assertEqual(len(result['warnings']), 4)
        self.assertIn("2026.08.00",result['warnings'][0])

    def test_rates(self):
        result = evaluate(ROW,PDF,TERMS.replace("1.30%","1.45%"))
        self.assertEqual(result['checks'][2]['status'], '차이')
        self.assertEqual(result['checks'][2]['terms'], '1.45%')
        self.assertEqual(evaluate(ROW,PDF,TERMS.replace("1.30%",""))['checks'][2]['status'], '보류')
        self.assertTrue(all(c['status']=='보류' for c in evaluate(ROW,PDF.replace('12개월','6개월'),TERMS)['checks']))
        with self.assertRaises(ValueError):
            evaluate(ROW,PDF,TERMS.replace("다시 ON","다른"))


if __name__ == '__main__':
    unittest.main()
