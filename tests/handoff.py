"""Offline handoff checks. Never connect to an external mailbox."""
import os
import smtplib
import sys
import unittest
from email import policy
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from service import handoff, server


class HandoffTests(unittest.TestCase):
    def test_explanations(self):
        for state in ("OCR 재검토", "본문 재검토", "페이지 불일치", "근거 미확인", "양쪽 확인"):
            label, reason, script = handoff.notice(state, True, "중도해지 산식")
            self.assertIn("중도해지", script)
            self.assertNotIn("오류", script)
            if state == "OCR 재검토":
                self.assertIn("OCR", reason)
                self.assertIn("이미지", script)
        self.assertEqual(handoff.condition("일치", "가입기간", "12개월", "12개월")[0], "정확히 일치")
        self.assertEqual(handoff.notice("일치", False, "가입금액")[0], "정확히 일치")
        self.assertEqual(handoff.notice("양쪽 확인", False, "가입대상")[0], "의미 일치")
        self.assertIn("문구가 같습니다", handoff.notice("일치", False, "가입금액")[1])
        self.assertIn("제외 대상", handoff.notice("양쪽 확인", False, "가입대상")[1])
        self.assertIn("세전", handoff.notice("내용 재검토", True, "기본이율", ["세전", ""])[1])
        self.assertIn("적용", handoff.condition("표시값 동일", "약정금리 · 표", "2.30%", "2.3%")[1])
        self.assertNotIn("다릅니다", handoff.condition("미확인", "최고금리", "-", "3%")[1])

    def test_delivery(self):
        handler = object.__new__(server.Handler)
        handler.path = "/api/send"
        handler.reply = lambda code, *args: code
        handler.headers = {"Host": server.HOST, "X-Run": "1", "X-Inspection": "one"}
        self.assertEqual(handler.do_POST(), 403)
        handler.headers["Origin"] = "http://" + server.HOST
        with patch.dict(server.status, inspection="one"), patch.dict(server.desk, mail={"ready": True}), \
                patch.dict(server.attachments, data=b"test"), patch.object(handoff, "send") as send:
            self.assertEqual(server.deliver("old"), 409)
            for name in ("running", "failed"):
                with patch.dict(server.status, **{name: True}):
                    self.assertEqual(handler.do_POST(), 409)
            send.assert_not_called()
            send.side_effect = OSError
            self.assertEqual(handler.do_POST(), 502)
            self.assertEqual(server.status["delivery"], "failed")
            def during_send(*args):
                self.assertEqual(handler.do_POST(), 409)
                handler.path = "/api/run"
                self.assertEqual(handler.do_POST(), 409)
                handler.path = "/api/send"
            send.side_effect = during_send
            self.assertEqual(handler.do_POST(), 200)
            self.assertEqual(handler.do_POST(), 409)
            self.assertEqual(send.call_count, 2)
            server.status["delivery"] = "idle"
            send.side_effect = handoff.Unconfirmed
            self.assertEqual(handler.do_POST(), 502)
            self.assertEqual(server.status["delivery"], "unknown")
            self.assertEqual(handler.do_POST(), 409)

    def test_message(self):
        brief = dict(subject="확인 요청", body="본문")
        files = {"재검토.csv": b"csv", "근거.pdf": b"%PDF"}
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(handoff.settings()["ready"])
            raw = handoff.message(brief, files).as_bytes()
            msg = BytesParser(policy=policy.default).parsebytes(raw)
            self.assertIsNone(msg["To"])
            self.assertEqual(msg["X-Unsent"], "1")
            self.assertEqual({p.get_filename(): p.get_payload(decode=True)
                              for p in msg.iter_attachments()}, files)
        with patch.dict(os.environ, DISCLOSURE_MAIL_TO="owner@example.org",
                        DISCLOSURE_MAIL_FROM="desk@example.org", DISCLOSURE_SMTP_HOST="smtp.example.org",
                        DISCLOSURE_SMTP_USER="sender", DISCLOSURE_SMTP_PASSWORD="secret"):
            self.assertTrue(handoff.settings()["ready"])
            with patch("smtplib.SMTP_SSL") as smtp:
                handoff.send(dict(brief, **handoff.settings()), files)
                client = smtp.return_value
                client.login.assert_called_once_with("sender", "secret")
                msg = client.send_message.call_args.args[0]
                self.assertEqual(msg["To"], "owner@example.org")
                self.assertNotIn("X-Unsent", msg)
                self.assertNotIn(b"secret", msg.as_bytes())
                client.send_message.side_effect = smtplib.SMTPServerDisconnected()
                with self.assertRaises(handoff.Unconfirmed):
                    handoff.send(dict(brief, **handoff.settings()), files)
                client.send_message.side_effect = smtplib.SMTPRecipientsRefused({})
                with self.assertRaises(smtplib.SMTPRecipientsRefused):
                    handoff.send(dict(brief, **handoff.settings()), files)
            with patch.dict(os.environ, DISCLOSURE_MAIL_TO="x@example.org,y@example.org"):
                self.assertFalse(handoff.settings()["ready"])


if __name__ == "__main__":
    unittest.main()
