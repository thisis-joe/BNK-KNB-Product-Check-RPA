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

    @patch.object(server, "PROXY_KEY", "a" * 64)
    @patch.object(server, "ORIGIN", "https://knb_rpa.thisis-joe.com")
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
