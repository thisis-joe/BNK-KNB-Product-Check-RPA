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

    if section in ('top', 'full'):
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
        for key, pattern, unit in [('period', '(가입|계약)기간', '개월|년|일'),
                                   ('amount', '(가입|계약|납입)금액', '원|제한없')]:
            title = label(pattern)
            if title:
                value = next((line for line in below(title) if re.search(unit, line['text'])), None)
                marks[key] = region(value or title, row=True)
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


def bind_marks(folder, products):
    for product in products:
        if 'webMarks' in product or not re.fullmatch('[0-9]{10}', product['id']):
            continue
        shots = {}
        for section in ('top', 'rates', 'info', 'full'):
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
