"""Run the service entry point offline after building Verify.csproj."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DLL = ROOT / "tests/bin/Debug/net8.0/Verify.dll"
DOTNET = shutil.which("dotnet") or Path.home() / ".dotnet/dotnet"

# Substitute only the network boundary. Run the real XAML, including SHA-256.
CURL = r"""#!/bin/sh
set -eu
[ "$1" = "-q" ] && [ "$3" = "--proto" ] && [ "$4" = "=https" ] &&
    [ "$5" = "--proto-redir" ] && [ "$6" = "=https" ] || exit 2
while [ "$1" != "-o" ]; do shift; done
case "$2" in
  */home)
    echo attempt >> attempts
    case "$SCENARIO" in
      timeout) exit 28 ;;
      permanent) echo 404; exit 22 ;;
      recover) if [ "$(wc -l < attempts)" -eq 1 ]; then echo 503; exit 22; fi ;;
      title) sed 's/<h2 class="lead">경남은행/<h2 class="lead">변경/' home.html > "$2"; exit 0 ;;
      link) sed 's/210855/210856/g' home.html > "$2"; exit 0 ;;
      split) sed 's/경남은행 다시 ON 정기예금 상품설명서/다른 문서<\/a><a>경남은행 다시 ON 정기예금 상품설명서/g' home.html > "$2"; exit 0 ;;
    esac
    cp home.html "$2" ;;
  */pdf)
    echo request >> pdf_requests
    if [ "$SCENARIO" = pdf_timeout ]; then echo partial > "$2"; exit 18; fi
    if [ "$SCENARIO" = hash ]; then echo damaged > "$2"; else cp product.pdf "$2"; fi ;;
  *) exit 2 ;;
esac
echo 200
"""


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
            if scenario == "http":
                urls = work / "data/sources.txt"
                urls.write_text(urls.read_text().replace("https:", "http:"))
            if scenario == "rollback":
                pdf = work / "data/product.pdf"
                pdf.unlink()
                pdf.mkdir()
            if scenario == "recover":
                html = work / "home.html"
                html.write_bytes(html.read_bytes().replace(">12개월</p>".encode(),
                                                          ">6개월</p>".encode()))
            if scenario == "ocr":
                (work / "OCR.swift").write_text("import Darwin\nexit(28)\n")
            curl = work / "curl"
            curl.write_text(CURL)
            curl.chmod(0o755)
            env = dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"],
                       SCENARIO=scenario, DISCLOSURE_FIXTURE="0")
            result = subprocess.run([DOTNET, DLL, "--run"], cwd=work, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, timeout=120)
            log = result.stdout
            self.assertIn(message, log, log)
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
                if scenario == "ocr":
                    self.assertIn("pdf: OK", log)
                    return
                self.assertNotIn("pdf: OK", log)
                if scenario == "rollback":
                    self.assertTrue((work / "data/product.pdf").is_dir())
                    self.assertEqual((work / "data/home.html").read_bytes(), b"previous")
                    return
                for name in ("home.html", "product.pdf"):
                    self.assertEqual((work / "data" / name).read_bytes(), b"previous")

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
