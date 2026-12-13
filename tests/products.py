"""Offline integrity checks for the public product selector."""
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service import handoff, server


class Products(unittest.TestCase):
    def test_public_catalog(self):
        handler = object.__new__(server.Handler)
        handler.path = '/api/products'
        handler.headers = {'Host': server.HOST}
        handler.reply = lambda status, body: (status, body)
        status, body = handler.do_GET()
        self.assertEqual(status, 200)
        products = json.loads(body)
        by_id = {p['id']: p for p in products}
        self.assertEqual(len(by_id), len(products))
        self.assertEqual(by_id['0000211861']['name'], handoff.PRODUCT)
        self.assertEqual(by_id['0000211965']['name'], 'My예적금담보대출')
        self.assertTrue(all(p['name'].strip() and p['source'] and p['id'] for p in products))
        # Reconcile new snapshots against the source pages before updating these counts.
        self.assertEqual(Counter(p['group'] for p in products), {
            '예금': 62, '대출': 33, '카드': 27, '외환': 5, '신탁': 2,
            '보험': 34, '공제': 1, '퇴직연금 수익증권': 508,
            '퇴직연금 원리금보장': 46, '펀드': 765
        })


if __name__ == '__main__':
    unittest.main()
