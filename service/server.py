"""Local-only runner. Publish a complete result set after the workflow succeeds."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1:8765"
lock = threading.Lock()
status = dict(running=False, message="점검을 시작하세요", version=0, log=[], completed="")
files = {}
outputs = {
    "/result": ("preview.html", "text/html; charset=utf-8"),
    "/data/product.pdf": ("data/product.pdf", "application/pdf"),
    "/comparison.csv": ("comparison.csv", "text/csv"),
    "/report.csv": ("report.csv", "text/csv"),
    "/review.md": ("review.md", "text/plain; charset=utf-8"),
}


def inspect():
    env = os.environ.copy()
    env.pop("DISCLOSURE_FIXTURE", None)
    env["PATH"] = str(Path.home() / ".dotnet") + ":" + env["PATH"]
    try:
        with tempfile.TemporaryDirectory(prefix="disclosure-") as folder:
            work = Path(folder)
            shutil.copytree(ROOT / "workflows", work / "workflows")
            for name in ("Main.xaml", "OCR.swift", "RAG.swift",
                         "data/criteria.md", "data/checklist.csv", "data/workflow.json", "data/sources.txt",
                         "preview/build.swift", "preview/template.html"):
                (work / name).parent.mkdir(exist_ok=True)
                shutil.copy(ROOT / name, work / name)
            commands = [
                ("실행 환경 준비", ["dotnet", "build", str(ROOT / "tests/Verify.csproj"), "--verbosity", "quiet"]),
                ("공식 자료 수집 · UiPath 실행", ["dotnet", str(ROOT / "tests/bin/Debug/net8.0/Verify.dll"), "--run"]),
                ("보고서 구성", ["/usr/bin/swift", "preview/build.swift"]),
            ]
            for label, command in commands:
                with lock:
                    status["message"] = label
                with subprocess.Popen(command, cwd=work, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True, errors="replace") as process:
                    for line in process.stdout:
                        if line.strip():
                            with lock:
                                status["log"].append(line.strip())
                                if line.strip().endswith("pdf: OK"):
                                    status["message"] = "원본 검증 완료 · OCR 및 조건 비교 중"
                    if process.wait():
                        raise RuntimeError(label + " 실패")
            result = {key: (work / path).read_bytes() for key, (path, _) in outputs.items()}
            with lock:
                files.update(result)
                status.update(version=status["version"] + 1, running=False, message="점검 완료",
                              completed=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    except Exception as error:
        with lock:
            status["log"].append(str(error))
            status.update(running=False, message="점검 실패 · 실행 로그 확인")


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.reply(403)
        if self.path == "/":
            return self.reply(200, (ROOT / "service/index.html").read_bytes(), "text/html; charset=utf-8")
        with lock:
            if self.path == "/api/status":
                body, mime = json.dumps(status).encode(), "application/json"
            elif self.path in files:
                body, mime = files[self.path], outputs[self.path][1]
            else:
                body = None
        return self.reply(404) if body is None else self.reply(200, body, mime)

    def do_POST(self):
        if (self.path != "/api/run" or self.headers.get("Host") != HOST or
                self.headers.get("Origin") != "http://" + HOST or self.headers.get("X-Run") != "1"):
            return self.reply(403)
        with lock:
            if status["running"]:
                return self.reply(409)
            status.update(running=True, log=[], message="점검 시작")
            threading.Thread(target=inspect, daemon=True).start()
        self.reply(202, b'{}')


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
