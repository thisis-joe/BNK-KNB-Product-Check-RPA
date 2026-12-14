"""Reconcile each official product number with its own attachments, never a customer's rate."""
import hashlib
import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

TITLE = "경남은행다시ON정기예금"
RATE = r"(\d+(?:\.\d+)?)%"
STAMP = r"(\d{4}\.\d{1,2}\.\d{1,2})"


def compact(value):
    return re.sub(r"[\s「」『』]", "", value)


def extract(pattern, text):
    hits = re.findall(pattern, text)
    return hits[0] if len(hits) == 1 else None


def day(value):
    if value:
        try:
            return date(*map(int, re.split("[.-]", value))).isoformat()
        except (TypeError, ValueError):
            pass
    return None


def percent(value):
    return value + "%" if value else None


def evaluate(row, description, terms):
    top, table, history = (compact(row[k]) for k in ("top", "rates", "history"))
    pdf, contract = compact(description), compact(terms)
    if TITLE+"상품설명서" not in pdf[:220] or TITLE+"특약" not in contract[:100]:
        raise ValueError("상품명 또는 첨부 종류 불일치")
    revised = re.findall(STAMP+"개정", contract.split("제1조")[0])
    amendments = contract.split("(부칙)")[1:]
    last = amendments[-1] if amendments else ""
    start = extract(r"시행일\)이약관은(\d{4})년(\d{1,2})월(\d{1,2})일부터개정시행", last)
    dates = re.findall(STAMP+"개정", history)
    raw = dates[-1] if dates else None
    effective = day("-".join(start)) if start else None
    revision = day(revised[-1]) if revised else None
    edition = day(extract(r"상품설명서\("+STAMP+r"\)", pdf))
    lookup = day(extract(r"금리조회일자:(\d{4}-\d{2}-\d{2})", table))
    existing = extract(r"기가입고객적용여부:(미적용|적용)", last)
    fields = dict(webRevision=raw,revision=revision,effective=effective,existing=existing,
                  edition=edition,lookup=lookup)
    warnings = []
    if not day(raw):
        warnings.append("홈페이지 개정일 오류 · "+(raw or "미확인"))
    elif day(raw) != revision:
        warnings.append("홈페이지와 특약의 최종 개정일이 다릅니다.")
    if not all([revision, effective, existing, edition, lookup]):
        warnings.append("특약·설명서 날짜, 조회일 또는 기존 가입자 적용 여부 미확인")
    if revision and effective and revision != effective:
        warnings.append("특약 개정일과 시행일이 다릅니다.")
    if edition and effective and edition != effective:
        warnings.append("설명서 작성일과 특약 시행일이 다릅니다.")
    if lookup and effective and lookup < effective:
        warnings.append("금리표 조회일이 특약 시행일보다 이릅니다.")
    fields['basis'] = ("가입일 고시" if "신규가입일현재영업점및인터넷홈페이지에게시된정기예금의이율" in contract
                       and "신규일당시영업점및인터넷홈페이지에고시" in pdf else None)
    if not fields['basis']:
        warnings.append("기본이율 적용 기준 미확인")

    periods = [extract(p, text) for p, text in [
        (r"세전,(\d+)개월",top), (r"약정금리\[만기지급식\](\d+)개월",table),
        (r"기본이율\(연%,세전\)(\d+)개월",pdf), (r"최고연[\d.]+%\((\d+)개월기준",pdf),
        (r"가입기간은(\d+)개월",contract)]]
    comparable = all(periods) and len(set(periods)) == 1 and "세전" in table and "정기예금(만기지급식)" in pdf
    fields['months'] = periods[0] if comparable else None
    if not comparable:
        warnings.append("가입기간·세전·지급 방식 미확인 또는 불일치로 수치 비교 보류")
    base = extract("기본"+RATE,top)
    agreed = extract(r"약정금리\[만기지급식\]\d+개월"+RATE,table)
    bonus = extract("거래감사특별금리"+RATE,table)
    maximum = extract("연최고"+RATE,top)
    pdf_base = extract(r"기본이율\(연%,세전\)\d+개월연"+RATE,pdf)
    pdf_bonus = extract("거래감사특별금리로가입고객전원에게"+RATE,pdf)
    pdf_max = extract(r"최고이율(?:\(연%,세전\))?최고연"+RATE,pdf)
    special = extract("거래감사특별금리로가입고객전원에게"+RATE,contract)
    checks = []
    for label, web, other, rider in [
        ("상단 기본",base,pdf_base,None), ("표 약정",agreed,pdf_base,None),
        ("거래감사 우대",bonus,pdf_bonus,special), ("최고",maximum,pdf_max,None)]:
        values = [web, other] + ([rider] if label == "거래감사 우대" else [])
        status = "보류"
        if comparable and all(values):
            status = "수치 동일" if len(set(map(Decimal,values))) == 1 else "차이"
        checks.append(dict(label=label,web=percent(web),pdf=percent(other),terms=percent(rider),status=status))
    if comparable and base and agreed and Decimal(base) != Decimal(agreed):
        warnings.append(f"상단 기본과 표 약정의 차이 {abs(Decimal(base)-Decimal(agreed)):.2f}%p")
    if comparable and all([base,bonus,maximum]) and Decimal(base)+Decimal(bonus) != Decimal(maximum):
        warnings.append("상단 기본과 우대의 합계가 최고금리와 다릅니다.")
    if comparable and all([pdf_base,pdf_bonus,pdf_max]) and Decimal(pdf_base)+Decimal(pdf_bonus) != Decimal(pdf_max):
        warnings.append("설명서 기본과 우대의 합계가 최고이율과 다릅니다.")
    return dict(fields=fields,checks=checks,warnings=warnings)


def audit(folder):
    run = json.loads((folder/"capture.json").read_bytes())
    docs = json.loads((folder/"documents.json").read_bytes())
    for serial, meta in run["documents"].items():
        if hashlib.sha256((folder/(serial+".pdf")).read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError("첨부 원본 변경")
        meta["pages"] = docs[serial]["pages"]
    for row in run["products"]:
        texts = ["".join(docs[row["files"][kind]]["text"]) for kind in ("description","terms")]
        row.update(evaluate(row,*texts))
        for name in ("top","rates","history"):
            del row[name]
    primary = run["products"][0]
    if primary["id"] != run["primary"]:
        raise ValueError("점검 대상 원본 누락")
    for row in run["products"][1:]:
        same_basis = all(row["fields"][key] and row["fields"][key] == primary["fields"][key]
                         for key in ("lookup", "months"))
        if not same_basis:
            row["warnings"].append("점검 대상과 금리표 조회일 또는 가입기간 대조 불가 · 상품번호 간 비교 보류")
            row["differences"] = []
            continue
        row["differences"] = [b["label"] for a,b in zip(primary["checks"],row["checks"])
                              if a["web"] and b["web"] and Decimal(a["web"][:-1]) != Decimal(b["web"][:-1])]
    return run


def summary(run):
    lines = ["동일 상품명 공시와 특약 대조 · 가입일별 적용금리는 별도 확인", "", "홈페이지 / 설명서 / 특약 순서로 표시합니다. 특약 수치는 거래감사 우대 항목에만 있습니다.", *run["errors"]]
    for row in run["products"]:
        f = {k:v or "미확인" for k,v in row["fields"].items()}
        lines.extend(["", f'상품번호 {row["id"]} · 금리표 조회 {f["lookup"]} · 홈페이지 개정 {f["webRevision"]}',
                      f'설명서 작성 {f["edition"]} · 특약 개정 {f["revision"]} · 시행 {f["effective"]} · 기존 가입자 {f["existing"]}'])
        for check in row["checks"]:
            values = [check["web"],check["pdf"]]
            if check["label"] == "거래감사 우대":
                values.append(check["terms"])
            lines.append(f'- {check["label"]} · {check["status"]} · '+" / ".join(v or "미확인" for v in values))
        if row.get("differences"):
            lines.append("- 점검 대상과 다른 표시값 · "+", ".join(row["differences"]))
        lines.extend("- "+w for w in row["warnings"])
    return "\n".join(lines)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    report = audit(directory)
    from web_marks import bind_marks
    bind_marks(directory, report["products"])
    result = summary(report)
    (directory/"audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    with open("review.md","a",encoding="utf-8") as out:
        out.write("\n\n## "+result+"\n")
    print(result)
    # Publish the pointer only after all stages have completed.
    manifest = directory/"manifest.json"
    manifest.write_text(json.dumps({"folder":str(directory)}))
    manifest.replace("rate-audit.json")
