"""Exercise the actual handoff endpoints with isolated records and a mock SMTP transport."""
import json
import os
import smtplib
import sys
import tempfile
import unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service import batch, handoff, server


class DepositMail(unittest.TestCase):
    run_id = "a" * 32
    first, second = "0000210872", "0000212114"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for override in (patch.object(batch, "STORE", Path(tmp.name)),
                         patch.dict(os.environ, DISCLOSURE_MAIL_FROM="desk@example.org",
                                    DISCLOSURE_MAIL_TO="owner@example.org", DISCLOSURE_SMTP_HOST="smtp.invalid",
                                    DISCLOSURE_SMTP_USER="", DISCLOSURE_SMTP_PASSWORD="")):
            override.start()
            self.addCleanup(override.stop)
        self.addCleanup(server.deposit_bundle.cache_clear)
        mock = patch("smtplib.SMTP_SSL")
        self.smtp = mock.start().return_value
        self.addCleanup(mock.stop)
        folder = batch.STORE / self.run_id
        folder.mkdir()
        products, rows = [], {}
        for number, title in ((self.first, "테스트예금"), (self.second, "다른예금")):
            field = dict(group="거래 조건", name="가입금액", state="확인", why="확인 요청",
                         values=["100원", "200원"], excerpts=["100원", "200원"], note="", label="확인")
            products.append(dict(id=number, title=title, warnings=[], files={}, shots={},
                                 fields=dict(lookup="2026-12-14", edition="2026-10-14"),
                                 url="https://m.knbank.co.kr/?fnc_prd_no="+number,
                                 items=[dict(field, pending=True),dict(field, name="가입기간", pending=False)]))
            rows[number] = dict(run=self.run_id, completed="2026-12-14 12:39:43", shots=1, state="review")
        batch.save(folder / "audit.json", dict(products=products, documents={}, errors=[]))
        self.index = dict(rows=rows, history=[])
        batch.save(batch.STORE / "index.json", self.index)
        self.key = self.run_id + "-" + self.first
        self.handler = object.__new__(server.Handler)
        self.handler.headers = {"Host": server.HOST, "Origin": server.ORIGIN, "X-Run": "1"}
        self.handler.reply = lambda code, data=None, mime=None: (code, data)

    def get(self, path):
        self.handler.path = path
        return self.handler.do_GET()

    def send(self, key):
        self.handler.path = "/api/send"
        self.handler.headers["X-Inspection"] = key
        return self.handler.do_POST()[0]

    def test_attachments_and_duplicate(self):
        data = json.loads(self.get("/api/deposits/"+self.first+"/desk")[1])
        self.assertTrue(data["mail"]["ready"])
        self.assertIn(self.first, data["mail"]["subject"])
        msg = BytesParser(policy=policy.default).parsebytes(self.get("/draft/"+self.key)[1])
        files = {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}
        self.assertEqual(msg["X-Unsent"], "1")
        self.assertEqual(msg["To"], "owner@example.org")
        self.assertEqual(set(files), {handoff.CSV, handoff.PDF})
        self.assertEqual(len(handoff.rows(files[handoff.CSV])), 2)
        self.assertIn(self.first, files[handoff.CSV].decode("utf8"))
        self.assertNotIn("다른예금", files[handoff.CSV].decode("utf8"))
        self.assertTrue(files[handoff.PDF].startswith(b"%PDF"))
        self.assertEqual(files[handoff.PDF], self.get("/report/"+self.key)[1])

        def during_send(message):
            self.assertEqual(server.deposit_status(self.first)["delivery"], "sending")
            self.assertEqual(self.send(self.key), 409)
            self.assertNotIn("X-Unsent", message)
            self.assertEqual(message["Subject"], msg["Subject"])
            self.assertEqual(files, {p.get_filename(): p.get_payload(decode=True) for p in message.iter_attachments()})
        self.smtp.send_message.side_effect = during_send
        self.assertEqual(self.send(self.key), 200)
        self.assertEqual(self.send(self.key), 409)
        self.assertEqual(self.get("/draft/"+self.key)[0], 404)
        self.assertEqual(self.get("/report/"+self.key)[0], 200)
        self.assertEqual(server.deposit_status(self.first)["delivery"], "sent")
        self.assertEqual(server.deposit_status(self.second)["delivery"], "idle")
        self.smtp.send_message.assert_called_once()

    def test_guidance_limits(self):
        check = dict(label="투자위험", status="문구 확인", web="", doc="1쪽 · 투자 위험 등급 2 등급 [높은 위험]")
        self.assertIn("2등급", handoff.guidance(check))
        self.assertNotIn("2등급", handoff.guidance(dict(check, doc=check["doc"]+" 비교 3등급")))
        self.assertNotIn("2등급", handoff.guidance(dict(check, status="차이")))
        self.assertNotIn("2등급", handoff.guidance(dict(check, status="확인 필요")))
        self.assertNotIn("2.86", handoff.guidance(dict(check, label="3개월 예정 적용금리(%)",
                                                     status="확인 필요", web="DB 2.86 · DC 미공시 · IRP 2.76")))

    def test_public_handoff(self):
        from hashlib import sha256
        from urllib.parse import quote
        folder = batch.STORE / self.run_id / "results"
        folder.mkdir()
        for number, status in (("0000208870", "일치"), ("KR5370199261", "확인 필요"),
                               ("pension-B031-디폴트옵션 정기예금", "3개 금리 확인")):
            product = next(p for p in batch.products() if p["id"] == number)
            check = dict(label="투자등급", web="투자등급 높은위험(2등급)", doc="1쪽 · 투자위험등급 2등급", status=status)
            if number.startswith("pension"):
                check.update(label="3개월 예정 적용금리(%)", web="DB 2.86 · DC 2.76 · IRP 2.76", doc="")
            row = dict(product, checks=[check], errors=[], url="https://m.knbank.co.kr/")
            batch.save(folder / (sha256(number.encode()).hexdigest()+".json"), row)
            entry = batch.public_summary(row, folder.parent, "2026-12-14", {})
            self.index["rows"][number] = entry
            batch.save(batch.STORE / "index.json", self.index)
            data = json.loads(self.get("/api/deposits/"+quote(number)+"/desk")[1])
            script = data["items"][0]["script"]
            self.assertIn("고객님", script)
            if status == "일치":
                self.assertIn("2등급", script)
            elif status == "확인 필요":
                self.assertNotIn("2등급", script)
            else:
                self.assertIn("DB 2.86%", script)
            key = quote(data["id"])
            msg = BytesParser(policy=policy.default).parsebytes(self.get("/draft/"+key)[1])
            files = {p.get_filename(): p.get_payload(decode=True) for p in msg.iter_attachments()}
            self.assertIn(number, msg["Subject"])
            self.assertIn("확인 요청" if entry["held"] else "결과 공유", msg["Subject"])
            self.assertIn(number, files[handoff.CSV if entry["held"] else "점검목록.csv"].decode())
            self.assertEqual(files[handoff.PDF], self.get("/report/"+key)[1])
            self.assertEqual(self.send(key), 200)
            self.assertEqual(self.send(key), 409)
            self.assertEqual(server.deposit_status(number)["delivery"], "sent")
        self.assertEqual(self.smtp.send_message.call_count, 3)
        self.assertEqual(self.send(self.run_id+"-..%2Fbad"), 409)
        self.assertEqual(self.get("/draft/"+self.run_id+"-unknown")[0], 404)

    def test_retry_and_uncertain(self):
        self.smtp.send_message.side_effect = smtplib.SMTPRecipientsRefused({})
        self.assertEqual(self.send(self.key), 502)
        self.assertEqual(server.deposit_status(self.first)["delivery"], "failed")
        self.smtp.send_message.side_effect = smtplib.SMTPServerDisconnected()
        self.assertEqual(self.send(self.key), 502)
        self.assertEqual(server.deposit_status(self.first)["delivery"], "unknown")
        self.assertEqual(self.send(self.key), 409)
        self.assertEqual(self.smtp.send_message.call_count, 2)

    def test_stale_and_incomplete(self):
        with patch.dict(os.environ, DISCLOSURE_MAIL_TO=""):
            self.assertEqual(self.send(self.key), 409)
        with patch.object(handoff, "reports", return_value={}):
            self.assertEqual(self.send(self.key), 503)
        self.assertEqual(self.send("b"*32 + "-" + self.first), 409)
        self.index["rows"][self.first]["state"] = "failed"
        batch.save(batch.STORE / "index.json", self.index)
        self.assertEqual(self.get("/draft/"+self.key)[0], 404)
        self.assertEqual(self.send(self.key), 409)
        self.smtp.send_message.assert_not_called()


if __name__ == "__main__":
    unittest.main()
