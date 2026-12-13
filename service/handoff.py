"""Assemble teller guidance and a fixed-recipient handoff from one successful run."""
import csv
import io
import json
import os
import re
import smtplib
import ssl
import subprocess
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from uuid import uuid4

PRODUCT = "경남은행 다시 ON 정기예금"
PDF = "상품점검보고서.pdf"
CSV = "재검토목록.csv"


def condition(state, name, web, pdf):
    title = name.split(" · ")[0]
    if state == "표시값 차이":
        check = {"최고금리": "우대 조건을 모두 충족했을 때의 금리인지",
                 "우대금리": "거래감사 우대 대상과 중도해지 제외 조건이 같은지"}.get(title, "가입일에 고시된 기본금리가 얼마인지")
        return ("표시값 차이", f"두 자료의 금리 적용일이 다를 수 있습니다. 적용일과 함께 {check} 확인하세요.",
                f"{title} 항목은 홈페이지에 {web}, 상품설명서에 {pdf}로 표시되어 있습니다. "
                "가입일과 우대 조건에 따라 적용 금리가 달라질 수 있어 확인 후 안내드리겠습니다.")
    if state == "표시값 동일":
        return ("적용일 확인", "수치는 같아도 홈페이지의 만기지급식 약정금리와 설명서의 기본이율은 명칭이 다릅니다. 적용일과 지급 방식을 확인하세요."
                if title == "약정금리" else "수치는 같아도 적용일과 우대 조건이 같은지 확인해야 합니다.",
                f"두 자료에 표시된 {title} 수치는 같습니다. 가입일에 적용되는 조건을 확인해 안내드리겠습니다.")
    if state == "일치":
        if re.fullmatch(r"[0-9]+원", web):
            web = f"{int(web[:-1]):,}원"
        return ("일치", "두 자료에서 같은 가입 조건을 확인했습니다.",
                f"홈페이지와 상품설명서에 표시된 {title} 조건은 모두 {web}입니다.")
    if state == "불일치":
        return ("조건 차이", "두 자료의 가입 조건이 다릅니다. 현재 적용되는 조건을 상품 담당자에게 확인하세요.",
                f"{title} 조건이 홈페이지와 상품설명서에 다르게 표시되어 있어 확인 후 안내드리겠습니다.")
    return ("비교 보류", "값이나 적용 기준을 확인하기 어려워 비교를 보류했습니다. 아래 원문과 비교 조건을 확인하세요.",
            f"{title} 항목은 두 자료만으로 비교하기 어려워 담당자 확인 후 안내드리겠습니다.")


def notice(state, pending, name):
    if state == "OCR 재검토":
        return ("이미지 미확인", "설명서 본문에서 찾은 문구를 이미지 문자 인식(OCR)으로는 찾지 못했습니다. "
                "표 배치나 인식 차이일 수 있으므로 원문을 확인하세요.",
                f"설명서 본문에 ‘{name}’ 관련 내용이 있습니다. 이미지 자동 판독으로는 같은 내용을 확인하기 어려워 원문을 확인해 안내드리겠습니다.")
    if state == "양쪽 확인" and not pending:
        return ("양쪽 확인", "본문과 이미지에서 같은 쪽에 관련 문구가 있습니다. 세부 조건은 원문에서 확인하세요.",
                f"‘{name}’ 관련 내용은 상품설명서에서 함께 확인하실 수 있습니다.")
    label, reason = {
        "본문 재검토": ("본문 미확인", "이미지에서만 관련 문구를 찾았습니다. 본문 검색 결과와 대조할 수 없어 원문 확인이 필요합니다."),
        "페이지 불일치": ("쪽수 차이", "본문과 이미지에서 문구가 서로 다른 쪽에 있습니다. 같은 조건을 설명하는지 확인하세요."),
        "양쪽 확인": ("근거 확인", "두 검색 결과가 있지만 점검 기준 또는 발췌 근거가 부족합니다. 원문과 기준을 확인하세요."),
    }.get(state, ("근거 미확인", "본문과 이미지에서 검색 조건을 만족하는 구간을 찾지 못했습니다. 실제 누락 여부는 원문에서 확인하세요."))
    return label, reason, f"‘{name}’ 항목은 자동 검색 결과만으로 판단하기 어려워 원문과 세부 조건을 확인해 안내드리겠습니다."


def rows(data):
    return list(csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True))


def safe_csv(records):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    for record in records:
        writer.writerow(["'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s for s in record])
    return out.getvalue().encode("utf-8-sig")


def prepare(work, files, completed, env):
    rechecks = rows(files["/recheck.csv"])
    pending = {(group, name): action for group, name, _, _, action in rechecks[1:]}
    evidence = json.loads((work / "evidence.json").read_bytes())
    checks = rows(files["/comparison.csv"])[1:]
    date, edition = checks[0][-2:]
    items = []
    for name, web, pdf, state, note, left, right, _, _ in checks:
        key = ("거래 조건", name)
        label, why, script = condition(state, name, web, pdf)
        items.append(dict(group=key[0], name=name, state=state, pending=key in pending, label=label,
                          why=why, script=script, page=1, values=[web, pdf], excerpts=[left, right], note=note))
    for name, pdf, ocr, state in rows(files["/report.csv"])[1:]:
        key = ("필수 안내", name)
        label, why, script = notice(state, key in pending, name)
        values = [p + "쪽" if p != "0" else "찾지 못함" for p in (pdf, ocr)]
        items.append(dict(group=key[0], name=name, state=state, pending=key in pending, label=label,
                          why=why, script=script, page=int(pdf) or int(ocr), values=values,
                          excerpts=evidence[name], note=pending.get(key, "").split(" · 생성")[0]))
    flagged = [item for item in items if item["pending"]]
    if len(flagged) != len(rechecks) - 1:
        raise ValueError("재검토 목록과 점검 항목이 일치하지 않습니다.")
    source = (work / "data/sources.txt").read_text().splitlines()[0]
    desk = dict(id=uuid4().hex, product=PRODUCT, completed=completed, date=date or "미확인",
                edition=edition or "미확인", source=source, items=items)
    lines = [f"• {name} ({state}) — {basis}" for _, name, state, basis, _ in rechecks[1:]]
    body = "\n".join(["안녕하세요. 상품 담당자님,", "",
                      f"{PRODUCT} 상담을 위해 아래 {len(lines)}건의 확인을 요청드립니다.",
                      f"점검 시각 {completed}  |  금리표 조회일 {desk['date']}  |  설명서 작성일 {desk['edition']}",
                      "", *lines, "", "금리는 적용일과 우대 조건을, 안내 문구는 설명서 원문을 기준으로 검토해 주세요.",
                      "고객에게 안내할 내용과 자료 수정이 필요한지 회신 부탁드립니다.", "", "감사합니다."])
    mail = dict(subject=f"[확인 요청] {PRODUCT} · {len(lines)}건", body=body,
                attachments=[CSV, PDF], **settings())
    attachments = {}
    if flagged:
        try:
            subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("report.swift"))],
                           input=json.dumps(desk, ensure_ascii=False).encode(), cwd=work, env=env,
                           timeout=45, check=True)
            attachments = {CSV: safe_csv(rechecks), PDF: (work / PDF).read_bytes()}
        except (OSError, subprocess.SubprocessError):
            mail.update(ready=False, error="첨부 보고서를 만들지 못했습니다. RPA 담당자에게 문의하세요.")
    desk["mail"] = mail
    return desk, attachments


def settings():
    def address(key):
        value = os.getenv(key, "")
        return value if re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+", value) else ""
    to, sender = address("DISCLOSURE_MAIL_TO"), address("DISCLOSURE_MAIL_FROM")
    auth = bool(os.getenv("DISCLOSURE_SMTP_USER")) == bool(os.getenv("DISCLOSURE_SMTP_PASSWORD"))
    return dict(to=to, sender=sender, ready=bool(to and sender and auth and os.getenv("DISCLOSURE_SMTP_HOST")))


def message(mail, attachments, draft=True):
    msg = EmailMessage()
    if draft:
        msg["X-Unsent"] = "1"
    else:
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid()
    for field, key in (("To", "to"), ("From", "sender")):
        if mail.get(key):
            msg[field] = mail[key]
    msg["Subject"] = mail["subject"]
    msg.set_content(mail["body"], cte="base64")
    for name, data in attachments.items():
        kind = ("text", "csv") if name.endswith(".csv") else ("application", "pdf")
        msg.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=name)
    return msg


class Unconfirmed(Exception):
    """A connection drop during submission might follow acceptance."""


def send(mail, attachments):
    msg = message(mail, attachments, draft=False)
    smtp = smtplib.SMTP_SSL(os.environ["DISCLOSURE_SMTP_HOST"], int(os.getenv("DISCLOSURE_SMTP_PORT", "465")),
                            timeout=20, context=ssl.create_default_context())
    try:
        if os.getenv("DISCLOSURE_SMTP_USER"):
            smtp.login(os.environ["DISCLOSURE_SMTP_USER"], os.environ["DISCLOSURE_SMTP_PASSWORD"])
        try:
            smtp.send_message(msg)
        except (smtplib.SMTPResponseException, smtplib.SMTPRecipientsRefused, smtplib.SMTPNotSupportedError):
            raise
        except OSError as error:
            raise Unconfirmed from error
    finally:
        smtp.close()
