"""Run the service entry point offline after building Verify.csproj."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DLL = ROOT / "tests/bin/Debug/net8.0/Verify.dll"
DOTNET = shutil.which("dotnet") or Path.home() / ".dotnet/dotnet"

# Substitute only the network boundary. Run the real XAML, including SHA-256.
CURL = r"""#!/bin/sh
set -eu
[ "$1" = "-q" ] && [ "$3" = "--proto" ] && [ "$4" = "=https" ] &&
    [ "$5" = "--proto-redir" ] && [ "$6" = "=https" ] || exit 2
[ "$7" = "--max-time" ] || exit 2
if [ "$SCENARIO" = custom ]; then [ "$8" = 17 ] || exit 2; else [ "$8" = 60 ] || exit 2; fi
while [ "$1" != "-o" ]; do shift; done
case "$2" in
  */home)
    echo attempt >> attempts
    case "$SCENARIO" in
      timeout|custom) exit 28 ;;
      permanent) echo 404; exit 22 ;;
      recover) if [ "$(wc -l < attempts)" -eq 1 ]; then echo 503; exit 22; fi ;;
      title) sed 's/<h2 class="lead">경남은행/<h2 class="lead">변경/' home.html > "$2"; exit 0 ;;
      link) sed 's/210855/210856/g' home.html > "$2"; exit 0 ;;
      split) sed 's/경남은행 다시 ON 정기예금 상품설명서/다른 문서<\/a><a>경남은행 다시 ON 정기예금 상품설명서/g' home.html > "$2"; exit 0 ;;
    esac
    cp "${FIXTURES:-.}/home.html" "$2" ;;
  */pdf)
    echo request >> pdf_requests
    if [ "$SCENARIO" = pdf_timeout ]; then echo partial > "$2"; exit 18; fi
    if [ "$SCENARIO" = hash ]; then echo damaged > "$2"; else cp "${FIXTURES:-.}/product.pdf" "$2"; fi ;;
  *) exit 2 ;;
esac
echo 200
"""


def mock_browser(work):
    executable = work / "node"
    shutil.copy(ROOT / "tests/mock_capture.py", executable)
    executable.chmod(0o755)


class Exceptions(unittest.TestCase):
    def run_case(self, scenario, attempts, message):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            (work / "data").mkdir()
            shutil.copytree(ROOT / "workflows", work / "workflows")
            for name in ("Main.xaml", "OCR.swift", "RAG.swift",
                         "data/workflow.json", "data/sources.txt", "data/criteria.md", "data/checklist.csv"):
                shutil.copy(ROOT / name, work / name)
            for name in ("home.html", "product.pdf"):
                shutil.copy(ROOT / "data" / name, work)
                (work / "data" / name).write_text("previous")
            config = work / "data/workflow.json"
            settings = json.loads(config.read_text())
            if scenario == "custom":
                settings.update(maxAttempts=2, retryDelaySeconds=2, downloadSeconds=17)
            elif scenario == "bad_count":
                settings["maxAttempts"] = 0
            elif scenario == "bad_time":
                settings["modelResponseSeconds"] = 601
            elif scenario == "bad_hash":
                settings["pdfSha256"] = "x" * 64
            elif scenario == "other_hash":
                settings["pdfSha256"] = "0" * 64
            elif scenario == "ocr_timeout":
                settings["ocrSeconds"] = 1
                (work / "OCR.swift").write_text("import Darwin\nsleep(15)\n")
            config.write_text(json.dumps(settings))
            if scenario == "swapped":
                urls = work / "data/sources.txt"
                urls.write_text("\n".join(reversed(urls.read_text().splitlines())))
            if scenario == "http":
                urls = work / "data/sources.txt"
                urls.write_text(urls.read_text().replace("https:", "http:"))
            if scenario == "rollback":
                pdf = work / "data/product.pdf"
                pdf.unlink()
                pdf.mkdir()
            if scenario == "recover":
                shutil.copytree(ROOT / "automation", work / "automation", ignore=shutil.ignore_patterns("node_modules"))
                html = work / "home.html"
                html.write_bytes(html.read_bytes().replace(">12개월</p>".encode(),
                                                          ">6개월</p>".encode()))
            if scenario == "ocr":
                (work / "OCR.swift").write_text("import Darwin\nexit(28)\n")
            curl = work / "curl"
            curl.write_text(CURL)
            curl.chmod(0o755)
            mock_browser(Path(folder))
            env = dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"],
                       FIXTURES=folder, SCENARIO=scenario, DISCLOSURE_FIXTURE="0")
            result = subprocess.run([DOTNET, DLL, "--run"], cwd=work, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, timeout=120)
            log = result.stdout
            self.assertIn(message, log, log)
            if scenario == "custom":
                self.assertIn("수집 시도 2/2", log)
                self.assertIn("2초 후 재시도", log)
            if not attempts:
                self.assertFalse((work / "attempts").exists())
            else:
                self.assertEqual((work / "attempts").read_text().count("attempt"), attempts, log)
            if scenario in ("http", "title", "link", "split"):
                self.assertFalse((work / "pdf_requests").exists())
            if scenario == "pdf_timeout":
                self.assertEqual((work / "pdf_requests").read_text().count("request"), 3)
            self.assertEqual(log.count("초 후 재시도"), max(0, attempts - 1), log)
            self.assertFalse(list((work / "data").glob("download.*")))
            if scenario == "recover":
                self.assertEqual(result.returncode, 0, log)
                self.assertIn("업무 검토 · 가입기간 · 불일치", log)
                self.assertIn("업무 검토 · 우대이율 조건", log)
                self.assertTrue((work / "review.md").is_file())
            else:
                self.assertNotEqual(result.returncode, 0, log)
                self.assertFalse((work / "ocr.csv").exists())
                self.assertFalse((work / "report.csv").exists())
                if scenario in ("ocr", "ocr_timeout"):
                    self.assertIn("pdf: OK", log)
                    return
                self.assertNotIn("pdf: OK", log)
                if scenario == "rollback":
                    self.assertTrue((work / "data/product.pdf").is_dir())
                    self.assertEqual((work / "data/home.html").read_bytes(), b"previous")
                    return
                for name in ("home.html", "product.pdf"):
                    self.assertEqual((work / "data" / name).read_bytes(), b"previous")

    def test_service_workspace(self):
        # Exercise the real worker and GET handlers without binding the HTTP port.
        server = runpy.run_path(str(ROOT / "service/server.py"))
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "history/runs.sqlite3"
            server["inspect"].__globals__["HISTORY"] = database
            def get(path):
                handler = object.__new__(server["Handler"])
                handler.headers = {"Host": server["HOST"]}
                handler.path = path
                handler.reply = lambda code, body=b"", mime=None: (code, body)
                return handler.do_GET()
            self.assertEqual(get("/api/history"), (200, b"[]"))
            self.assertEqual(get("/recheck.csv")[0], 404)
            curl = Path(folder) / "curl"
            curl.write_text(CURL)
            curl.chmod(0o755)
            mock_browser(Path(folder))
            with patch.dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"],
                            SCENARIO="service", FIXTURES=str(ROOT / "data")):
                server["inspect"]()
            self.assertEqual(server["status"]["version"], 1, server["status"]["log"])
            self.assertEqual(server["files"].keys(), server["outputs"].keys())
            self.assertIn("다시 ON".encode(), server["files"]["/result"])

            desk = json.loads(get("/api/desk")[1])
            self.assertEqual(len(desk["items"]), 17)
            self.assertEqual(len(desk["pages"]), 4)
            self.assertIn("mock.png", desk["audit"]["images"])
            self.assertTrue((database.parent / "rate-runs" / desk["id"] / "audit.json").is_file())
            self.assertTrue(all(page.startswith("/9j/") for page in desk["pages"]))
            basic = next(row for row in desk["items"] if row["name"] == "기본금리 · 상단")
            self.assertTrue(.71 < basic["y"] < .78)
            previous_html = server["files"]["/result"]
            self.assertNotIn(b'id="source" target="_blank"', previous_html)
            self.assertIn("금리표 · 적용이율".encode(), previous_html)
            self.assertEqual(sum(item["pending"] for item in desk["items"]), 7)
            self.assertEqual(sum(i["state"] == "일치" for i in desk["items"]), 5)
            self.assertEqual(sum(i["state"] == "양쪽 확인" for i in desk["items"]), 5)
            self.assertIn("기본이율 (내용 재검토)", desk["mail"]["body"])
            self.assertIn("3.45%", desk["mail"]["body"])
            self.assertIn("중도해지 산식", desk["mail"]["body"])
            self.assertTrue(get("/report/" + desk["id"])[1].startswith(b"%PDF"))
            self.assertIn(b"X-Unsent: 1", get("/draft/" + desk["id"])[1])
            self.assertEqual(get("/draft/stale")[0], 404)
            self.assertTrue(json.loads(get("/api/log")[1]))
            previous = server["files"].copy()
            for path in ("/review.md", "/recheck.csv"):
                self.assertEqual(get(path), (200, previous[path]))
            self.assertIn("재검토 목록".encode(), previous["/review.md"])
            self.assertEqual(len(previous["/recheck.csv"].splitlines()), 8)
            with patch.dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"],
                            SCENARIO="hash", FIXTURES=str(ROOT / "data")):
                server["inspect"]()
            self.assertEqual(server["files"], previous)
            self.assertEqual(get("/draft/" + desk["id"])[0], 404)
            self.assertEqual(server["status"]["version"], 1)
            self.assertFalse(server["status"]["running"])
            failed, passed = json.loads(get("/api/history")[1])
            self.assertFalse(failed["success"])
            self.assertIn("PDF SHA-256 불일치", failed["error"])
            self.assertIsNone(failed["rechecks"])
            self.assertTrue(passed["success"])
            self.assertEqual([passed[k] for k in ("conditions", "notices", "rechecks")], [7, 10, 7])
            self.assertGreater(passed["duration_ms"], 0)
            self.assertTrue(passed["started"])
            self.assertNotIn(folder, str(failed))
            fresh = runpy.run_path(str(ROOT / "service/server.py"))
            fresh["history"].__globals__["HISTORY"] = database
            self.assertEqual(fresh["history"](), [failed, passed])
            self.assertFalse(fresh["files"])
            self.assertEqual(database.parent.stat().st_mode & 0o077, 0)
            server["inspect"].__globals__["HISTORY"] = curl / "invalid"
            with patch("shutil.copytree", side_effect=OSError("private path")):
                server["inspect"]()
            self.assertFalse(server["status"]["running"])
            self.assertIn("저장 실패", server["status"]["historyWarning"])
            self.assertEqual(server["files"], previous)

    def test_settings(self):
        for scenario, attempts, message in [
            ("custom", 2, "수집 실패 · 시도 2회 · 코드 28"),
            ("bad_count", 0, "설정 오류 · maxAttempts"),
            ("bad_time", 0, "설정 오류 · modelResponseSeconds"),
            ("bad_hash", 0, "설정 오류 · pdfSha256"),
            ("swapped", 0, "공식 HTTPS 주소 확인 필요"),
            ("other_hash", 1, "PDF SHA-256 불일치"),
            ("ocr_timeout", 1, "OCR 실행 시간 초과"),
        ]:
            with self.subTest(scenario=scenario):
                self.run_case(scenario, attempts, message)

    def test_collection(self):
        for scenario, attempts, message in [
            ("http", 0, "시스템 예외 · 공식 HTTPS 주소 확인 필요"),
            ("title", 1, "업무 예외 · 원본 무결성 확인 필요 · 상품 또는 설명서 링크 변경"),
            ("split", 1, "업무 예외 · 원본 무결성 확인 필요 · 상품 또는 설명서 링크 변경"),
            ("pdf_timeout", 3, "시스템 예외 · 수집 실패 · 시도 3회 · 코드 18"),
            ("rollback", 1, "시스템 예외 ·"),
            ("timeout", 3, "시스템 예외 · 수집 실패 · 시도 3회 · 코드 28"),
            ("permanent", 1, "시스템 예외 · 수집 실패 · 시도 1회 · 코드 22"),
            ("link", 1, "업무 예외 · 원본 무결성 확인 필요 · 상품 또는 설명서 링크 변경"),
            ("hash", 1, "업무 예외 · 원본 무결성 확인 필요 · PDF SHA-256 불일치"),
            ("ocr", 1, "시스템 예외 · OCR 실행 실패"),
            ("recover", 2, "일시적 수집 오류 코드 175"),
        ]:
            with self.subTest(scenario=scenario):
                self.run_case(scenario, attempts, message)


if __name__ == "__main__":
    unittest.main()
