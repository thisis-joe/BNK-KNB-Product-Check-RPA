"""Local-only runner. Publish a complete result set after the workflow succeeds."""
import csv
import hmac
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from contextlib import closing
from datetime import datetime
from email import policy
from time import monotonic
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from service import handoff, batch, sources, flow, orchestrator
from uuid import uuid4

PORT = int(os.getenv("DISCLOSURE_PORT", "8765"))
HISTORY = ROOT / ".local/history" / ("runs.sqlite3" if PORT == 8765 else f"{PORT}/runs.sqlite3")
HOST = f"127.0.0.1:{PORT}"
# A deployed runner stays on loopback and requires the web container's secret.
SECRET_FILE = os.getenv("DISCLOSURE_PROXY_SECRET")
PROXY_KEY = Path(SECRET_FILE).read_text().strip() if SECRET_FILE else None
if SECRET_FILE and not re.fullmatch(r"[0-9a-f]{64}", PROXY_KEY):
    raise ValueError("Invalid proxy secret")
ORIGIN = "https://knb-rpa.thisis-joe.com" if PROXY_KEY else "http://" + HOST
lock = threading.Lock()
status = dict(running=False, message="점검을 시작하세요", version=0, log=[], completed="", historyWarning="",
              inspection="", failed=False, delivery="idle")
desk = {}
attachments = {}
files = {}
outputs = {
    "/result": ("preview.html", "text/html; charset=utf-8"),
    "/data/product.pdf": ("data/product.pdf", "application/pdf"),
    "/comparison.csv": ("comparison.csv", "text/csv"),
    "/report.csv": ("report.csv", "text/csv"),
    "/recheck.csv": ("recheck.csv", "text/csv"),
    "/review.md": ("review.md", "text/plain; charset=utf-8"),
}


def history(record=None):
    if record is None and not HISTORY.exists():
        return []
    HISTORY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(HISTORY)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY, started TEXT, duration_ms INTEGER, success INTEGER,
                conditions INTEGER, notices INTEGER, rechecks INTEGER, error TEXT)""")
            if record is not None:
                db.execute("""INSERT INTO runs
                    (started, duration_ms, success, conditions, notices, rechecks, error)
                    VALUES (:started, :duration_ms, :success, :conditions, :notices, :rechecks, :error)""", record)
                return
            return [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 20")]


def count_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = csv.reader(source, strict=True)
        next(rows)
        return sum(1 for row in rows if row)


def inspect():
    start = monotonic()
    trace = None
    try:
        HISTORY.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        folder = HISTORY.parent/'flows'/uuid4().hex
        folder.mkdir(mode=0o700,parents=True)
        trace = flow.Trace(folder,precise=True)
        meta = dict(id=folder.name,trigger='수동',selected=batch.PRIMARY,start=flow.now()/1000,
                    started=batch.stamp(),running=True)
        flow.save(folder/'run.json',meta)
    except OSError:
        trace = None
    record = dict(started=datetime.now().astimezone().isoformat(timespec="seconds"),
                  success=False, conditions=None, notices=None, rechecks=None, error="")
    label = "작업 폴더 준비"
    warning = ""
    failure = ""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DISCLOSURE_MAIL_", "DISCLOSURE_SMTP_"))}
    env.pop("DISCLOSURE_FIXTURE", None)
    env.pop('DISCLOSURE_TRACE',None)
    if trace:
        env['DISCLOSURE_TRACE'] = str(trace.folder)
    env["PATH"] = str(Path.home() / ".dotnet") + ":" + env["PATH"] + ":/opt/homebrew/bin:/usr/local/bin"
    env["NODE_PATH"] = str(ROOT / "automation/node_modules")
    try:
        with tempfile.TemporaryDirectory(prefix="bnk-knb-product-check-rpa-") as folder:
            work = Path(folder)
            shutil.copytree(ROOT / "workflows", work / "workflows")
            shutil.copytree(ROOT / "automation", work / "automation",
                            ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
            for name in ("data/products.json", "Main.xaml", "OCR.swift", "RAG.swift",
                         "data/criteria.md", "data/checklist.csv", "data/workflow.json", "data/sources.txt",
                         "preview/build.swift", "preview/template.html"):
                (work / name).parent.mkdir(exist_ok=True)
                shutil.copy(ROOT / name, work / name)
            commands = [
                ("실행 환경 준비", ["dotnet", "build", str(ROOT / "tests/Verify.csproj"), "--verbosity", "quiet"]),
                ("공식 자료 수집 · UiPath 실행", ["dotnet", str(ROOT / "tests/bin/Debug/net8.0/Verify.dll"), "--run"]),
                ("보고서 구성", ["/usr/bin/swift", "preview/build.swift", "--desk"]),
            ]
            for label, command in commands:
                with lock:
                    status["message"] = label
                if trace and command[-1]!='--run':
                    trace.begin('Build' if command[1]=='build' else 'Preview')
                with subprocess.Popen(command, cwd=work, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, text=True, errors="replace") as process:
                    for line in process.stdout:
                        if line.strip():
                            if line.startswith(("업무 예외 ·", "시스템 예외 ·")):
                                failure = line.split(" · ")[0]
                                for reason in ("PDF SHA-256 불일치", "상품 또는 설명서 링크 변경",
                                               "수집 실패", "OCR 실행 실패", "OCR 실행 시간 초과", "설정 오류"):
                                    if reason in line:
                                        failure += " · " + reason
                                        break
                            with lock:
                                status["log"].append(line.strip())
                                if line.strip().endswith("pdf: OK"):
                                    status["message"] = "원본 검증 완료 · OCR 및 조건 비교 중"
                    if process.wait():
                        failure = f"{failure or label} (종료 코드 {process.returncode})"
                        raise RuntimeError(failure)
                if trace:
                    trace.finish()
                if command[-1] == "--run":
                    record.update(conditions=count_rows(work / "comparison.csv"),
                                  notices=count_rows(work / "report.csv"),
                                  rechecks=count_rows(work / "recheck.csv"))
            if trace:
                trace.begin('Publish')
            label = "결과 파일 확인"
            result = {key: (work / path).read_bytes() for key, (path, _) in outputs.items()}
            label = "상담 안내 구성"
            completed = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            summary, documents = handoff.prepare(work, result, completed, env)
            viewer = json.loads((work / "viewer.json").read_bytes())
            if [x["name"] for x in viewer["positions"]] != [x["name"] for x in summary["items"]]:
                raise ValueError("점검 항목과 설명서 근거가 일치하지 않습니다.")
            summary["pages"] = viewer["pages"]
            summary["audit"] = viewer["audit"]
            if not summary["audit"]:
                raise ValueError("교차 검증 원문 누락")
            for item, position in zip(summary["items"], viewer["positions"]):
                item["y"] = position["y"]
                item["start"] = position.get("start", 0.07)
            if summary["mail"].get("error"):
                with lock:
                    status["log"].append(summary["mail"]["error"])
            label = "교차 검증 원문 보관"
            manifest = json.loads((work / "rate-audit.json").read_bytes())
            HISTORY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            archive = HISTORY.parent / "rate-runs"
            archive.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=archive) as staging:
                bundle = Path(staging) / "evidence"
                shutil.copytree(work / manifest["folder"], bundle)
                bundle.rename(archive / summary["id"])
            sources.bind(archive / summary["id"], summary["audit"], "inspection")
        record["success"] = True
    except Exception as error:
        # Keep raw process output and local paths out of persistent history.
        record["error"] = failure or f"{label} 실패 ({type(error).__name__})"
        with lock:
            status["log"].append(str(error))
    record["duration_ms"] = round((monotonic() - start) * 1000)
    if trace:
        try:
            trace.finish(record['error'])
            meta.update(running=False,completed=batch.stamp(),duration=record['duration_ms']/1000,
                        state='완료' if record['success'] else '실패',
                        errors=[record['error']] if record['error'] else [],
                        **{k:record[k] for k in ('conditions','notices','rechecks')})
            flow.save(trace.folder/'run.json',meta)
        except OSError:
            warning = "단계 기록 저장 실패"
    try:
        history(record)
    except (OSError, sqlite3.Error):
        warning = "실행 이력 저장 실패"
    with lock:
        status.update(running=False, historyWarning=warning, failed=not record["success"])
        if record["success"]:
            files.update(result)
            desk.clear()
            desk.update(summary)
            attachments.clear()
            attachments.update(documents)
            status.update(inspection=desk["id"], delivery="idle", version=status["version"] + 1, message="점검 완료",
                          completed=completed)
        else:
            status.update(message="점검 실패 · 실행 로그 확인")


def deliver(inspection):
    with lock:
        if (not inspection or inspection != status["inspection"] or status["running"] or status["failed"]
                or status["delivery"] not in ("idle", "failed") or not attachments or not desk["mail"]["ready"]):
            return 409
        status["delivery"] = "sending"
    # /api/run and other submissions stay blocked until the SMTP result is known.
    result = "unknown"
    try:
        handoff.send(desk["mail"], attachments)
        result, code = "sent", 200
    except handoff.Unconfirmed:
        result, code = "unknown", 502
    except (OSError, ValueError):
        result, code = "failed", 502
    finally:
        with lock:
            status["delivery"] = result
    return code


def deposit_status(number):
    index = batch.status()
    entry = index['rows'].get(number, {})
    active = index.get('active') or {}
    busy = bool(active and not active.get('interrupted'))
    selected = not active.get('selected') or active.get('selected') == number
    running = busy and selected
    row_failed = entry.get('state') == 'failed'
    latest = index['history'][0] if index['history'] else {}
    failed = row_failed or (latest.get('state')=='실패' and latest.get('selected') in ('',number))
    if number == batch.PRIMARY and (status['running'] or status['failed'] or status['delivery']=='sending'
                                    or status['completed'] >= entry.get('completed','')):
        return dict({k:v for k,v in status.items() if k!='log'}, busy=busy)
    progress = active.get('progress',{})
    stage = progress.get('step','작업 준비')+' '+progress.get('detail','')
    if 'done' in progress:
        stage += f"{progress['done']} / {progress['total']}"
    run = entry.get('run')
    ready = run and (entry.get('lastSuccess') or entry.get('shots'))
    return dict(batch=True,running=running,busy=busy,message=stage if running else '점검 완료',
                inspection=run+'-'+number if ready else '',delivery='idle',failed=failed,
                historyWarning='',completed=entry.get('lastSuccess') or entry.get('completed',''),
                error=' · '.join(entry.get('errors',[]) or latest.get('errors',[])) if failed else '')


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", mime="application/json", filename=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        if filename:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
        if mime == "message/rfc822":
            self.send_header("Content-Disposition", 'attachment; filename="BNK-KNB-Product-Check-RPA.eml"')
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def trusted(self):
        if self.headers.get("Host") != HOST:
            return False
        if PROXY_KEY is None:
            return True
        supplied = self.headers.get("X-KNB-Key", "")
        return supplied.isascii() and hmac.compare_digest(supplied, PROXY_KEY)

    def do_GET(self):
        if not self.trusted():
            return self.reply(403)
        if self.path == "/":
            return self.reply(200, (ROOT / "service/index.html").read_bytes(), "text/html; charset=utf-8")
        if self.path == "/api/products":
            return self.reply(200, json.dumps(batch.products()).encode())
        match = re.fullmatch(r'/api/flow(?:/([a-f0-9]{32}))?',self.path)
        if match:
            view = flow.snapshot(batch.STORE,HISTORY,batch.status(),match[1],status['running'])
            view['busy'] |= status['running'] or status['delivery']=='sending'
            return self.reply(200,json.dumps(view).encode())
        if self.path == '/api/operations':
            return self.reply(200,json.dumps(dict(batch.status(),**orchestrator.status(batch.STORE))).encode())
        match = re.fullmatch(r'/api/deposits/(\d{10})(/desk)?',self.path)
        if match:
            number = match[1]
            if not match[2]:
                with lock:
                    state = deposit_status(number)
                return self.reply(200,json.dumps(state).encode())
            entry = batch.read(batch.STORE/'index.json',{}).get('rows',{}).get(number)
            if entry and entry.get('run'):
                body = batch.desk(batch.STORE/entry['run'],number)
                if body:
                    sources.bind(batch.STORE/entry['run'], body['audit'], 'batch')
                    return self.reply(200,json.dumps(body).encode())
            return self.reply(404)
        match = re.fullmatch(r'/documents/(inspection|batch)/([a-f0-9]{32})/([0-9]{1,30})\.pdf', self.path)
        if match:
            root = batch.STORE if match[1] == 'batch' else HISTORY.parent / 'rate-runs'
            original = sources.original(root / match[2], match[3])
            if not original:
                return self.reply(404)
            return self.reply(200, original[0], 'application/pdf', filename=original[1])
        match = re.fullmatch(r'/evidence/([a-f0-9]{32})/(\d{10}-(?:top|info|rates|maturity|early|links|history|full)\.png|\d{1,30}-\d{1,2}\.jpg)',self.path)
        if match:
            file = batch.STORE/match[1]/match[2]
            if file.is_file():
                return self.reply(200,file.read_bytes(),'image/png' if file.suffix=='.png' else 'image/jpeg')
            return self.reply(404)
        if self.path=='/api/deposit-log':
            data = batch.status()
            current = data['active'] or next(iter(data['history']),None)
            lines = []
            if current:
                file = batch.STORE/current['id']/'run.log'
                if file.is_file():
                    lines = file.read_text(errors='replace').splitlines()[-300:]
            return self.reply(200,json.dumps(lines).encode())
        if self.path in ("/desk.css", "/desk.js", "/flow.js", "/flow.css"):
            mime = "text/css" if self.path.endswith(".css") else "text/javascript"
            return self.reply(200, (ROOT / "service" / self.path[1:]).read_bytes(), mime + "; charset=utf-8")
        if self.path == "/api/history":
            try:
                return self.reply(200, json.dumps(history()).encode())
            except (OSError, sqlite3.Error):
                return self.reply(503, b'[]')
        with lock:
            if self.path == "/api/status":
                body, mime = json.dumps(dict(deposit_status(batch.PRIMARY), deposits=True)).encode(), "application/json"
            elif self.path == "/api/log":
                body, mime = json.dumps(status["log"]).encode(), "application/json"
            elif self.path == "/api/desk" and desk:
                body, mime = json.dumps(desk).encode(), "application/json"
            elif attachments and self.path == "/report/" + desk["id"]:
                body, mime = attachments[handoff.PDF], "application/pdf"
            elif (attachments and self.path == "/draft/" + desk["id"] and not status["running"]
                  and not status["failed"] and status["delivery"] in ("idle", "failed")):
                body = handoff.message(desk["mail"], attachments).as_bytes(policy=policy.SMTP)
                mime = "message/rfc822"
            elif self.path in files:
                body, mime = files[self.path], outputs[self.path][1]
            else:
                body = None
        return self.reply(404) if body is None else self.reply(200, body, mime)

    def do_POST(self):
        if (self.path not in ("/api/run", "/api/send", "/api/deposits", "/api/deposits/all") or not self.trusted() or
                self.headers.get("Origin") != ORIGIN or self.headers.get("X-Run") != "1"):
            return self.reply(403)
        if self.path == "/api/send":
            return self.reply(deliver(self.headers.get("X-Inspection")), b'{}')
        if self.path in ('/api/deposits','/api/deposits/all'):
            all_products = self.path.endswith('/all')
            number = self.headers.get('X-Product','')
            if all_products and number:
                return self.reply(400)
            if not all_products and number not in {p['id'] for p in batch.products() if p['group']=='예금'}:
                return self.reply(400)
            with lock:
                current = batch.status().get('active')
                if status['running'] or status['delivery']=='sending' or (current and not current.get('interrupted')):
                    return self.reply(409)
                run = batch.submit(number)
                if not run:
                    return self.reply(409)
            return self.reply(202,json.dumps({'id':run}).encode())
        with lock:
            current = batch.status().get('active')
            if status["running"] or status["delivery"] == "sending" or (current and not current.get('interrupted')):
                return self.reply(409)
            status.update(running=True, log=[], message="점검 시작")
            threading.Thread(target=inspect, daemon=True).start()
        self.reply(202, b'{}')


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
