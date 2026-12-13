"""Find relevant regions of the actual capture. Never feed OCR text back into rates."""
from functools import lru_cache
import json
from pathlib import Path
import re
import subprocess


def region(*lines, row=False):
    left = min(line['x'] for line in lines)
    right = max(line['x'] + line['w'] for line in lines)
    top = min(line['y'] for line in lines)
    bottom = max(line['y'] + line['h'] for line in lines)
    # Include the whole row when the label and the condition span several columns.
    if row:
        left, right = .025, .975
    return dict(x=left, y=top, w=right-left, h=bottom-top)


def locate(lines, section, months):
    lines = sorted((dict(line, text=re.sub(r'\s+', '', line['text'])) for line in lines),
                   key=lambda line: line['y'])
    marks = {}

    def label(pattern):
        return next((line for line in lines if re.fullmatch(pattern, line['text'])), None)

    def below(title):
        bottom = title['y'] + title['h']
        return [line for line in lines if bottom - .25*title['h'] < line['y'] < bottom + 2*title['h']]

    def paragraph(key, pattern, end=None, limit=3):
        # Include wrapped lines, stopping at a paragraph gap or the next heading.
        for index, line in enumerate(lines):
            if not re.search(pattern, line['text']):
                continue
            block = [line]
            for other in lines[index+1:index+limit]:
                prev = block[-1]
                if (end and re.search(end, prev['text'])) or other['y'] - prev['y'] > prev['h'] * 2:
                    break
                block.append(other)
            marks[key] = region(*block, row=True)
            return

    if section in ('top', 'full'):
        payment = label('만기일시지급(?:식)?|만기지급식|매월이자지급(?:식)?|월이자지급식')
        if payment:
            marks['payment'] = region(payment)
        for key, pattern in [('base', '기본(?:금리)?'), ('max', '(?:연)?최고(?:금리)?')]:
            title = label(pattern)
            if not title:
                continue
            center = title['x'] + title['w']/2
            for line in below(title):
                if line['x'] < center < line['x']+line['w'] and re.search(r'\d%', line['text']):
                    marks[key] = region(title, line)
                    break
    if section == 'info':
        paragraph('eligible', '^(가입|계약)대상$', r'제외\)|제한없음$|[.]$', 3)
        paragraph('bonusTerms', '^(우대이율|우대금리)$', r'제공되지않습니다', 4)
        paragraph('payment', '^이자지급(방식|방법|시기)$', limit=2)
        for key, pattern, unit in [('period', '(가입|계약)기간', '개월|년|일'),
                                   ('amount', '(가입|계약|납입)금액', '원|제한없')]:
            title = label(pattern)
            if title:
                value = next((line for line in below(title) if re.search(unit, line['text'])), None)
                marks[key] = region(value or title, row=True)
    if section == 'history':
        paragraph('protection', '예금자보호법', '보호됩니다', 5)
        paragraph('contact', '고객불편신고센터|민원신고|민원접수', '바랍니다', 3)
    if section == 'maturity':
        paragraph('maturity', '만기후이[율자]|만기후금리', limit=6)
    if section == 'early':
        paragraph('early', '중도해지이율|중도해지금리|중도해지산식', limit=4)
    if section == 'rates':
        contract = label('약정금리|약정이율')
        if contract:
            term = label(str(months)+'개월') if months and str(months).isdigit() else None
            if term and term['y'] >= contract['y']-contract['h']:
                marks['contract'] = region(term, row=True)
            else:
                marks['contract'] = region(contract, row=True)
    if section in ('rates', 'info', 'full'):
        bonus = next((line for line in lines if '거래감사특별금리' in line['text']), None)
        if not bonus and section == 'rates':
            bonus = label('우대금리|우대이율')
        if bonus:
            marks['bonus'] = region(bonus, row=True)
    return marks


@lru_cache(maxsize=256)
def scan(files):
    if not files:
        return {}
    try:
        result = subprocess.run(['/usr/bin/swift', str(Path(__file__).with_name('web_text.swift')), *files],
                                check=True, timeout=15, capture_output=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


# Prefer actual terms over a related icon or the header of an unopened tab.
NOTICE_SOURCES = {
    '가입대상': ('eligible', 'info'),
    '가입금액': ('amount', 'info'),
    '가입기간': ('period', 'info'),
    '기본이율': ('base', 'top', 'full'),
    '우대이율 조건': ('bonusTerms', 'info'),
    '이자 지급방식': ('payment', 'top', 'info', 'full'),
    '중도해지 산식': ('early', 'early'),
    '만기 후 이율': ('maturity', 'maturity'),
    '예금자보호': ('protection', 'history'),
    '민원 연락처': ('contact', 'history')
}


def notice_sources(marks):
    result = {}
    for name, (key, *choices) in NOTICE_SOURCES.items():
        section = next((s for s in choices if key in marks.get(s, {})), choices[0])
        result[name] = {'key': key, 'section': section}
    return result


def bind_marks(folder, products):
    for product in products:
        if 'noticeSources' in product or not re.fullmatch('[0-9]{10}', product['id']):
            continue
        shots = {}
        for section in ('top', 'rates', 'info', 'full', 'history', 'maturity', 'early'):
            name = product.get('shots', {}).get(section)
            if name != f"{product['id']}-{section}.png":
                continue
            file = folder / name
            if file.is_file() and not file.is_symlink():
                shots[section] = file
        pages = scan(tuple(shots.values()))
        months = product.get('fields', {}).get('months')
        product['webMarks'] = {section: locate(pages.get(file.name, []), section, months)
                               for section, file in shots.items()}
        product['noticeSources'] = notice_sources(product['webMarks'])
