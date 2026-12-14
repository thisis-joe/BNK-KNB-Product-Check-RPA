"""Check both direct local and authenticated container requests."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service import server


class ProxyTest(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(server.Handler)
        self.handler.headers = {"Host": server.HOST, "X-Run": "1"}
        self.handler.reply = lambda code, *args: code

    @patch.object(server.batch,'submit',return_value='test')
    @patch.object(server.batch,'status',return_value={'rows':{},'history':[]})
    def test_catalog_ids(self,status,submit):
        h = self.handler
        h.headers['Origin'] = server.ORIGIN
        for number in ('pension-B002-정기예금','KR5370199261','0000208870','MBWSFM160000000'):
            h.path = '/api/deposits/'+server.quote(number)
            self.assertEqual(h.do_GET(),200)
            h.path = '/api/deposits'
            h.headers['X-Product'] = server.quote(number)
            self.assertEqual(h.do_POST(),202)
            submit.assert_called_with(number)
        h.headers['X-Product'] = '..%2Fsecret'
        self.assertEqual(h.do_POST(),400)
        h.path = '/api/deposits/all'
        self.assertEqual(h.do_POST(),400)

    @patch.object(server, "PROXY_KEY", "a" * 64)
    @patch.object(server, "ORIGIN", "https://knb-rpa.thisis-joe.com")
    def test_proxy(self):
        h = self.handler
        h.path = "/api/products"
        for key in ("", "bad", "ÿ"):
            h.headers["X-KNB-Key"] = key
            self.assertEqual(h.do_GET(), 403)
        h.headers["X-KNB-Key"] = server.PROXY_KEY
        self.assertEqual(h.do_GET(), 200)
        h.path = "/api/deposits"
        for origin in ("http://" + server.HOST, "https://other.thisis-joe.com", ""):
            h.headers["Origin"] = origin
            self.assertEqual(h.do_POST(), 403)
        h.headers["Origin"] = server.ORIGIN
        # Missing product reaches application validation without starting a job.
        self.assertEqual(h.do_POST(), 400)
        h.headers.pop("X-KNB-Key")
        self.assertEqual(h.do_POST(), 403)


if __name__ == "__main__":
    unittest.main()
