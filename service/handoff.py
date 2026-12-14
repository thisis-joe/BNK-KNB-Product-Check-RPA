"""Assemble teller guidance and a fixed-recipient handoff from one successful run."""
import csv
import io
import json
import os
import re
import smtplib
import ssl
import subprocess
import tempfile
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from automation import disclosures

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
                f"홈페이지의 {title}는 {web}, 상품설명서의 기본이율은 {pdf}입니다. 가입일에 적용되는 조건을 확인해 안내드리겠습니다."
                if title == "약정금리" else f"두 자료의 {title} 수치는 {web}로 같습니다. 가입일에 적용되는 조건을 확인해 안내드리겠습니다.")
    if state == "일치":
        if re.fullmatch(r"[0-9]+원", web):
            web = f"{int(web[:-1]):,}원"
        return ("정확히 일치", "두 자료에서 같은 가입 조건을 확인했습니다.",
                f"홈페이지와 상품설명서에 표시된 {title} 조건은 모두 {web}입니다.")
    if state == "불일치":
        return ("조건 차이", "두 자료의 가입 조건이 다릅니다. 현재 적용되는 조건을 상품 담당자에게 확인하세요.",
                f"{title} 조건이 홈페이지에는 {web}, 상품설명서에는 {pdf}로 표시되어 있어 확인 후 안내드리겠습니다.")
    return ("비교 보류", "값이나 적용 기준을 확인하기 어려워 비교를 보류했습니다. 아래 원문과 비교 조건을 확인하세요.",
            f"{title} 항목은 두 자료만으로 비교하기 어려워 담당자 확인 후 안내드리겠습니다.")


def notice(state, pending, name, excerpts=()):
    if state == "OCR 재검토":
        return ("이미지 미확인", "설명서 본문에서 찾은 문구를 이미지 문자 인식(OCR)으로는 찾지 못했습니다. "
                "표 배치나 인식 차이일 수 있으므로 원문을 확인하세요.",
                f"설명서 본문에 ‘{name}’ 관련 내용이 있습니다. 이미지 자동 판독으로는 같은 내용을 확인하기 어려워 원문을 확인해 안내드리겠습니다.")
    if not pending and state in ("일치", "양쪽 확인"):
        if state == "일치":
            reason = "설명서 본문과 이미지에서 읽은 문구가 같습니다."
        else:
            subject = {
                "가입대상": "가입 가능 범위와 제외 대상이",
                "가입기간": "기간과 단위가",
                "이자 지급방식": "이자 지급 시점과 방식이",
                "만기 후 이율": "기간별 적용 기준과 비율이",
                "예금자보호": "보호 한도와 합산 범위가",
            }.get(name, "핵심 조건이")
            reason = f"설명서 본문과 이미지의 표현이나 배치는 달라도 {subject} 같습니다."
        label = "정확히 일치" if state == "일치" else "의미 일치"
        return label, reason, f"상품설명서의 ‘{name}’ 항목을 안내해 드리겠습니다."
    if state == "내용 재검토":
        reason = "같은 쪽에서 찾은 두 문구의 조건이 다르거나 일부가 빠져 있습니다. 아래 원문을 대조하세요."
        if name == "기본이율" and len(excerpts) == 2 and "세전" in excerpts[0] and "세전" not in excerpts[1]:
            reason = "설명서 본문의 ‘세전’ 표기가 이미지 인식 결과에 없습니다. 원본에서 세금 기준과 이율을 확인하세요."
        return "조건 재검토", reason, f"‘{name}’의 세부 조건을 원문에서 확인한 뒤 안내드리겠습니다."
    if state in ("일치", "양쪽 확인"):
        return "근거 확인", "점검 기준 또는 발췌 근거가 부족합니다.", f"‘{name}’의 세부 조건을 확인한 뒤 안내드리겠습니다."
    label, reason = {
        "본문 재검토": ("본문 미확인", "이미지에서만 관련 문구를 찾았습니다. 본문 검색 결과와 대조할 수 없어 원문 확인이 필요합니다."),
        "페이지 불일치": ("쪽수 차이", "본문과 이미지에서 문구가 서로 다른 쪽에 있습니다. 같은 조건을 설명하는지 확인하세요."),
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


def prepare(work, files, completed):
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
        label, why, script = notice(state, key in pending, name, evidence[name])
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
    desk["mail"] = compose(desk, rechecks)
    return desk, reports(desk, rechecks)


def compose(desk, rechecks):
    product = desk["product"]
    lines = [f"• {name} ({state}) — {basis}" for _, name, state, basis, _ in rechecks[1:]]
    if desk.get("batch"):
        lines = [f"• {item['group']} · {item['name']} ({item['state']}) — {item['why'] or item['state']}"
                 for item in desk["items"] if item["pending"]]
    body = "\n".join(["안녕하세요. 상품 담당자님,", "",
                      f"{product} 상담을 위해 아래 {len(lines)}건의 확인을 요청드립니다.",
                      f"점검 시각 {desk['completed']}  |  금리표 조회일 {desk['date']}  |  설명서 작성일 {desk['edition']}",
                      "", *lines, "", "금리는 적용일과 우대 조건을, 안내 문구는 설명서 원문을 기준으로 검토해 주세요.",
                      "고객에게 안내할 내용과 자료 수정이 필요한지 회신 부탁드립니다.", "", "감사합니다."])
    return dict(subject=f"[확인 요청] {product} · {len(lines)}건", body=body,
                attachments=[CSV, PDF], **settings())


def deposit_report(desk, completed):
    """Build the report from the selected product only, including archived batch results."""
    row = desk["audit"]["products"][0]
    number = row["id"]
    if not desk["id"].endswith("-" + number):
        raise ValueError("점검 상품번호 불일치")
    product = f"{desk['product']} (상품번호 {number})"
    source = row.get("url", "")
    url = urlsplit(source)
    if (url.scheme != "https" or url.netloc != "m.knbank.co.kr" or
            parse_qs(url.query).get("fnc_prd_no") != [number]):
        source = ""
    report = dict(product=product, completed=completed, date=desk["date"], edition=desk["edition"],
                  source=source, items=desk["items"], batch=True)
    rechecks = [["구분", "항목", "판정", "근거", "확인 사항"]]
    for item in desk["items"]:
        if not item["pending"]:
            continue
        labels = ("홈페이지", "상품설명서") if item["group"] == "거래 조건" else ("PDF 본문", "이미지 OCR")
        basis = " · ".join(f"{label} {value or '미확인'}" for label, value in zip(labels, item["values"]))
        rechecks.append([item["group"], item["name"], item["state"], basis,
                         product + " · " + (item["why"] or item["state"])])
    if len(rechecks) > 1:
        report["mail"] = compose(report, rechecks)
    return report, rechecks


# Explain only what this particular check establishes. A text hit is not a
# verified condition, and a missing figure must never become a quoted rate.
TOPICS = {
    "대출대상": "신청 자격과 제외 조건", "대출한도": "한도 산정 기준과 심사 조건",
    "금리": "적용 기준일과 금리 산정 방식", "상환방법": "상환 주기와 원리금 납부 방식",
    "중도상환": "만기 전 상환 시 수수료와 면제 조건", "발급대상": "카드 발급 자격과 제한 조건",
    "브랜드": "선택 가능한 카드 브랜드와 해외 이용 범위", "연회비": "브랜드별 연회비와 면제 조건",
    "전월실적": "실적 산정 기간과 제외되는 결제 내역", "서비스": "혜택별 이용 조건과 한도",
    "가입대상": "가입 자격과 필요한 서류", "통화": "거래 가능한 통화와 통화별 조건",
    "환율": "거래 시점의 환율과 우대 기준", "예금자보호": "예금자보호 대상 여부와 적용 범위",
    "수수료": "수수료 부과 시점과 계산 방식", "운용": "운용 대상과 손실 가능성",
    "중도해지": "만기 전 해지 절차와 비용", "보험사": "보험을 인수하는 회사와 문의처",
    "가입나이": "보험 가입 가능 연령과 계산 기준", "보험기간": "보장 시작일과 종료일",
    "납입기간": "보험료를 내는 기간과 납입 주기", "청약철회권": "청약 철회 가능 기간과 예외",
    "소기업": "소기업 해당 기준과 증빙 서류", "소상공인": "소상공인 가입 요건과 제한 업종",
    "중소기업중앙회": "공제 운영 기관과 신청 절차", "예금자보호법": "예금자보호법 적용 여부",
    "유효기간": "공제 안내 자료의 유효기간", "투자등급": "최신 투자위험등급과 손실 가능성",
    "투자위험": "투자위험등급과 주요 손실 요인", "투자목적": "투자 목적과 주요 투자 대상",
    "환매": "환매 신청 시점별 기준가격 적용일과 지급일", "운용사": "현재 운용사",
    "기준가": "기준가격과 적용일", "최근6개월수익률": "최근 6개월 수익률과 산정 기준일",
    "설정일": "펀드 최초 설정일", "판매 클래스 대조": "가입하실 판매 클래스와 해당 설명서",
    "설명서 상품명": "상품명과 설명서의 적용 대상", "설명서 연결": "이 상품에 해당하는 최신 설명서",
    "판독 범위": "설명서의 나머지 페이지와 예외 조건", "금리 적용기간": "공시 금리의 적용 시작일과 종료일",
}
BASIS = {
    "차이": "공시와 설명서의 등급이 다릅니다. 기준일과 판매 클래스를 확인하세요.",
    "일치": "공시와 설명서의 투자위험등급이 같습니다.",
    "확인 필요": "자료가 없거나 자동 대조 근거가 부족합니다. 해당 원문을 확인하세요.",
    "수치 확인 필요": "발췌 수치가 다릅니다. 단위, 적용 대상과 기준일을 확인하세요.",
    "양쪽 기재": "양쪽에서 문구를 찾았습니다. 세부 조건의 일치 여부는 직접 확인하세요.",
    "발췌 수치 동일": "발췌된 수치만 같습니다. 적용 조건과 예외를 확인하세요.",
    "명칭 확인": "공시와 설명서의 상품 식별 정보를 대조했습니다.",
    "문구 확인": "설명서에서 해당 문구를 찾았습니다. 적용 조건은 원문에서 확인하세요.",
    "공시 확인": "홈페이지 공시에서만 확인한 항목입니다.",
    "기간 내": "점검일이 공시된 금리 적용기간에 포함됩니다.",
    "3개 금리 확인": "점검 시점에 DB·DC·IRP 세 가지 예정 금리가 기재돼 있습니다.",
}


def guidance(check):
    name, state, web = check["label"], check["status"], check["web"]
    if state == "일치" and name == "투자등급":
        grades = re.findall(r"([1-6]등급)", web)
        if len(grades) == 1 and grades == re.findall(r"([1-6]등급)", check["doc"]):
            return f"공시와 설명서에 표시된 투자위험등급은 {grades[0]}입니다. 가입 전에 최신 등급과 손실 위험을 함께 살펴보겠습니다."
    if state == "명칭 확인":
        if name == "판매 클래스 대조":
            suffix = check["doc"].rsplit(" · ", 1)[-1]
            if re.fullmatch(r"[a-zA-Z0-9-]{1,24}", suffix) and web.endswith(suffix):
                return f"선택하신 상품은 {suffix} 클래스입니다. 이 클래스에 해당하는 수수료와 가입 조건을 살펴보겠습니다."
        return "선택하신 상품과 설명서의 이름을 확인했습니다. 가입 조건과 유의사항을 함께 살펴보겠습니다."
    if state == "문구 확인" and name == "투자위험":
        doc = "".join(check["doc"].split())
        grade = re.match(r"1쪽·투자위험등급[:：]?([1-6])등급", doc)
        if grade and set(re.findall(r"(\d+)등급", doc)) == {grade[1]}:
            return f"설명서 첫 장의 투자위험등급은 {grade[1]}등급입니다. 최신 등급과 주요 손실 요인을 함께 확인하겠습니다."
    if state == "공시 확인" and name == "보험사":
        company = re.match(r"보험사 ([가-힣a-zA-Z0-9㈜() .&-]{1,40}) 상품문의", web)
        if company:
            return f"공시에 표시된 보험사는 {company[1]}입니다. 가입 전 보장 범위와 보험금 지급 조건을 같이 확인하겠습니다."
    if state == "공시 확인":
        for label, pattern, template in (
            ("최근6개월수익률", r"최근\s*6개월\s*수익률 ([-+]?\d+(?:\.\d+)?%)", "공시된 최근 6개월 수익률은 {}입니다. 과거 실적이 미래 수익을 보장하지는 않습니다."),
            ("기준가", r"기준가 ([\d,]+(?:\.\d+)?원)", "공시된 기준가는 {}입니다. 거래에 적용되는 가격과 기준일은 별도로 확인하겠습니다."),
            ("설정일", r"설정일 (\d{4}-\d\d-\d\d)", "공시에 기재된 펀드 설정일은 {}입니다."),
            ("운용사", r"운용사 ([가-힣a-zA-Z0-9()㈜ .&-]{1,45})", "공시에 기재된 운용사는 {}입니다.")):
            found = re.fullmatch(pattern, web)
            if name == label and found:
                return template.format(found[1])
    if state == "기간 내" and re.fullmatch(r"금리 적용기간\s*:\s*[\d.]+ ~ [\d.]+", web):
        return f"점검 당시 공시된 금리 적용기간은 {web.split(':')[1].strip()}입니다. 가입일 기준으로 다시 확인해 드리겠습니다."
    if state == "3개 금리 확인" and re.fullmatch(r"\d+(?:개월|년) 예정 적용금리\(%\)", name):
        values = re.fullmatch(r"DB (\d+(?:\.\d+)?) · DC (\d+(?:\.\d+)?) · IRP (\d+(?:\.\d+)?)", web)
        if values:
            return (f"점검 당시 {name.split()[0]} 예정 금리는 DB {values[1]}%, DC {values[2]}%, IRP {values[3]}%입니다. "
                    "가입하실 제도와 적용일을 다시 확인해 드리겠습니다.")
    topic = TOPICS.get(name, name.replace("(%)", "") + "의 적용 조건")
    particle = "을" if (ord(topic[-1]) - ord("가")) % 28 else "를"
    if state == "차이":
        return "공시와 설명서의 투자위험등급이 다르게 표시됩니다. 담당자에게 최신 등급과 적용 기준일을 확인한 뒤 말씀드리겠습니다."
    if state == "수치 확인 필요":
        return f"자료에 표시된 수치가 달라서 {topic}{particle} 담당자에게 확인한 뒤 안내해 드리겠습니다."
    if disclosures.pending(check):
        return f"정확한 안내를 위해 {topic}{particle} 담당자에게 확인한 뒤 말씀드리겠습니다."
    page = re.match(r"(\d+쪽) · ", check["doc"])
    where = "설명서 " + page[1] if page else "최신 공시"
    return f"{where}에서 {topic}{particle} 함께 살펴보겠습니다."


def public_report(result, completed):
    product = f"{result['name']} (상품번호 {result['id']})"
    source = result["url"]
    url = urlsplit(source)
    if url.scheme != "https" or url.netloc not in {"m.knbank.co.kr", "knbank.funddoctor.co.kr"}:
        source = ""
    items = []
    for check in result["checks"]:
        state = check["status"]
        items.append(dict(group=result["group"], name=check["label"], state=state, label=state,
                          pending=disclosures.pending(check), why=BASIS.get(state, "원문을 확인하세요."),
                          script="고객님, " + guidance(check), values=[check["web"], check["doc"]],
                          excerpts=[], note=""))
    report = dict(product=product, completed=completed, date="", edition="", source=source,
                  items=items, batch=True, family=result["group"])
    checks = [["상품", "구분", "항목", "판정", "공시", "첨부", "점검 근거", "상담 문구"]]
    if result["errors"] or not items:
        return report, checks
    pending = [item for item in items if item["pending"]]
    lines = []
    for item in pending or items:
        checks.append([product, item["group"], item["name"], item["state"], *item["values"], item["why"], item["script"]])
        lines.append(f"• {item['name']} ({item['state']}) — {item['why']}")
    purpose = "확인 요청" if pending else "점검 결과 공유"
    summary = (f"상담 전 아래 {len(pending)}건의 확인을 요청드립니다." if pending else
               f"자동 점검 {len(items)}건의 결과를 공유합니다. 확인 필요로 분류된 항목은 없습니다.")
    body = "\n".join(["안녕하세요. 상품 담당자님,", "", product, f"{result['group']} · 점검 시각 {completed}",
                      summary, "", *lines, "", "첨부 보고서에서 원문 발췌와 상담 문구를 확인해 주세요.",
                      "안내 내용이나 자료 수정이 필요하면 회신 부탁드립니다.", "", "감사합니다."])
    report["mail"] = dict(subject=f"[{purpose}] {product} · {len(lines)}건", body=body,
                          attachments=[CSV if pending else "점검목록.csv", PDF], **settings())
    return report, checks


def reports(report, rechecks):
    if len(rechecks) <= 1:
        return {}
    # Do not pass SMTP credentials, recipient details or unrelated evidence to Swift.
    data = {k: report[k] for k in ("product", "completed", "date", "edition", "source", "items")}
    data["batch"] = report.get("batch", False)
    data["family"] = report.get("family")
    env = {k: v for k, v in os.environ.items() if not k.startswith("DISCLOSURE_")}
    try:
        with tempfile.TemporaryDirectory(prefix="knb-report-") as folder:
            subprocess.run(["/usr/bin/swift", str(Path(__file__).with_name("report.swift"))],
                           input=json.dumps(data, ensure_ascii=False).encode(), cwd=folder, env=env,
                           timeout=45, check=True)
            return {report["mail"]["attachments"][0]: safe_csv(rechecks), PDF: (Path(folder) / PDF).read_bytes()}
    except (OSError, subprocess.SubprocessError):
        report["mail"].update(ready=False, error="첨부 보고서를 만들지 못했습니다. RPA 담당자에게 문의하세요.")
        return {}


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
