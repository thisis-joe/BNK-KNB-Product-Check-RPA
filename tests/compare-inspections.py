"""Compare two completed full inspections of the same sources without sending mail."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from service import batch, handoff


def report(folder, product):
    number = product['id']
    # Use the same timestamp so we can also compare the generated mail and CSV.
    if product['group'] == '예금':
        desk = batch.desk(folder, number)
        if not desk or desk['audit']['products'][0]['errors']:
            raise ValueError('예금 점검 결과 누락 또는 실패')
        result = handoff.deposit_report(desk, '검증')
    else:
        row = batch.public_result(folder, number)
        if not row or row['id'] != number or row['errors']:
            raise ValueError('공시 점검 결과 누락 또는 실패')
        result = handoff.public_report(row, '검증')
    items = result[0]['items']
    if not items or any(not item['script'].strip() for item in items):
        raise ValueError('상담 문구 누락')
    return result


def compare(left, right):
    products = batch.products()
    failed = count = 0
    for product in products:
        try:
            a, b = (report(folder, product) for folder in (left, right))
            count += len(a[0]['items'])
            if a == b:
                continue
            fields = [key for key in ('name', 'state', 'pending', 'values', 'script')
                      if [i[key] for i in a[0]['items']] != [i[key] for i in b[0]['items']]]
            print(product['id'], product['name'], ', '.join(fields) or '보고서 또는 메일 차이')
        except ValueError as exc:
            print(product['id'], product['name'], exc)
        failed += 1
    print(f'상품 {len(products)}개 · 항목 {count}개 · 차이 또는 실패 {failed}개')
    return int(bool(failed))


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('left', type=Path)
    args.add_argument('right', type=Path)
    options = args.parse_args()
    if options.left.samefile(options.right):
        args.error('서로 다른 실행 폴더를 지정하세요.')
    sys.exit(compare(options.left, options.right))
