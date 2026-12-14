"""One evidence set per deposit. Unresolved periods and ambiguous sources stay pending."""
import hashlib
import json
import re
import sys
import unicodedata
from decimal import Decimal
from pathlib import Path

if __package__:
    from .audit import day, evaluate, extract, percent, RATE, TITLE
else:
    from audit import day, evaluate, extract, percent, RATE, TITLE


def clean(value):
    return re.sub(r'[\s「」『』“”‘’]', '', unicodedata.normalize('NFKC',value)).lower()


def key(value):
    return re.sub('[^가-힣a-z0-9]', '', clean(value))


def last(pattern, text):
    hits = re.findall(pattern, text)
    return hits[-1] if hits else None


def dates(row, pdf, terms):
    stamp = r'(\d{4}[.-]\d{1,2}[.-]\d{1,2})'
    raw = last(stamp+r'\.?(?:특약|약관)?(?:개정|제정)', clean(row.get('history','')))
    revision = day(last(stamp+r'\.?(?:개정|제정)', terms.split('제1조')[0]))
    edition = day(extract(r'상품설명서\(?'+stamp, pdf[:250]))
    lookup = day(extract('금리조회일자:'+stamp, clean(row.get('rates',''))))
    clause = terms.rsplit('부칙',1)[-1] if '부칙' in terms else ''
    start = extract(r'(\d{4})년(\d{1,2})월(\d{1,2})일부터(?:개정)?시행',clause)
    effective = day('-'.join(start)) if start else None
    existing = extract(r'기가입(?:고객|자)적용(?:여부)?:?(미적용|적용)',clause)
    basis = '가입일 고시' if re.search(r'신규(?:가입)?일.{0,30}(?:고시|게시)',pdf) else None
    warnings = []
    if raw and not day(raw):
        warnings.append('홈페이지 개정일 오류 · '+raw)
    if day(raw) and revision and day(raw)!=revision:
        warnings.append('홈페이지와 특약의 제·개정일이 다릅니다.')
    if revision and effective and revision!=effective:
        warnings.append('특약 제·개정일과 시행일이 다릅니다.')
    if edition and effective and edition!=effective:
        warnings.append('설명서 작성일과 특약 시행일이 다릅니다.')
    if lookup and effective and lookup<effective:
        warnings.append('금리표 조회일이 특약 시행일보다 이릅니다.')
    if not all((day(raw),revision,edition,effective,lookup)):
        warnings.append('날짜 자료 일부 미확인 · 적용 여부 판단 보류')
    return dict(webRevision=raw,revision=revision,edition=edition,effective=effective,
                lookup=lookup,existing=existing,basis=basis),warnings


def month_rate(text, month):
    # Respect open and closed boundaries. A missing bound is not inferred.
    values = []
    for line in text.splitlines():
        value = re.fullmatch(r'(?:\[만기지급식\])?'+month+r'개월'+RATE,clean(line))
        if value:
            values.append(value[1])
        interval = re.fullmatch(r'(?:\[만기지급식\])?(\d+)개월(이상|초과)~(\d+)개월(미만|이하)'+RATE,clean(line))
        if interval:
            low,lo,high,hi,rate = interval.groups()
            if int(low)+(lo=='초과')<=int(month)<=int(high)-(hi=='미만'):
                values.append(rate)
    return values[0] if len(values)==1 else None


def pdf_rates(pdf, month):
    if not month:
        return None,None,None
    dual = re.search(r'기본이율계약기간만기지급식월이자지급식([^※]{1,180})',pdf)
    if dual:
        values = re.findall(r'(\d+)(년|개월)(?:이상|제)(\d\.\d{2})(\d\.\d{2})(?![.])',dual[1])
        hits = [base for n,unit,base,_ in values if int(n)*(12 if unit=='년' else 1)==int(month)]
        if len(hits)==1:
            return hits[0],None,None
    # PDFium reads the left-hand rate label and its footnote before the columns.
    # Match that entire heading, including the tax basis, for the alternate layout.
    heading = r'기본이율\(연,세전\)(?:※[^%※]{1,90}?)?'
    triple = extract(r'계약기간기본이율우대이율최대이율\(연,세전\)'+month+'개월'+RATE*3,pdf)
    if not triple:
        triple = extract(heading+r'계약기간기본이율우대이율최대이율'+month+'개월'+RATE*3,pdf)
    if triple:
        return triple
    horizontal = extract(r'기본이율(?:가입|계약)기간((?:\d+개월)+)\(연,세전\)기본이율((?:[\d.]+%)+)',pdf)
    if not horizontal:
        horizontal = extract(heading+r'(?:가입|계약)기간((?:\d+개월)+)기본이율((?:[\d.]+%)+)',pdf)
    if horizontal:
        periods = re.findall(r'(\d+)개월',horizontal[0])
        values = re.findall(RATE,horizontal[1])
        if len(periods)==len(values) and periods.count(month)==1:
            return values[periods.index(month)],None,None
    span = extract(r'계약기간기본이율(?:기본이율)?(?:\(연,세전\))?(\d+)개월~(\d+)개월'+RATE,pdf)
    if span and int(span[0])<=int(month)<=int(span[1]):
        return span[2],None,None
    matrix = extract(r'계약기간((?:\d+개월~\d+개월미만)+\d+개월)기본이율연이율((?:[\d.]+%)+)\(연,세전\)',pdf)
    if not matrix:
        matrix = extract(heading+r'계약기간((?:\d+개월~\d+개월미만)+\d+개월)연이율((?:[\d.]+%)+)',pdf)
    if matrix:
        ranges = re.findall(r'(\d+)개월(?:~(\d+)개월미만)?',matrix[0])
        values = re.findall(RATE,matrix[1])
        if len(ranges)==len(values):
            hits = [rate for (lo,hi),rate in zip(ranges,values)
                    if (int(lo)<=int(month)<int(hi) if hi else lo==month)]
            if len(hits)==1:
                return hits[0],None,None
    if int(month)%12==0:
        years = str(int(month)//12)
        annual = extract(r'기본이율(?:\('+years+r'년제기준\):|:'+years+'년제)연'+RATE,pdf)
        if annual:
            return annual,None,None
    basic = re.search(r'기본이율\(연%?,세전\)([^※]{1,90})',pdf)
    if basic:
        explicit = extract(r'(?<!\d)'+month+r'개월연'+RATE,basic[1])
        if explicit:
            return explicit,None,None
        single = extract(r'^(?:■기본이율:)?연'+RATE,basic[1])
        if single and (re.search(r'(?:가입|계약)기간'+month+r'개월(?:가입채널|계약의해지|적립방법)',pdf)
                       or (int(month)%12==0 and '가입기간'+str(int(month)//12)+'년제가입채널' in pdf)):
            return single,None,None
    return None,None,None


def balance_rates(table,pdf):
    # A single quoted rate may be compared only if it covers the entire balance.
    body = clean(re.split('이자계산|이자지급|우대금리',table)[0]).split('약정금리')[-1]
    flat = re.fullmatch('-'+RATE,body)
    split = re.fullmatch(r'([\d,]+)원미만'+RATE+r'\1원이상'+RATE,body)
    web = flat[1] if flat else split[2] if split and Decimal(split[2])==Decimal(split[3]) else None
    other = extract(r'(?:기본이율:?|적용이율(?:\(연(?:이율|%),세전\))?(?:이율)?)(?:연)?'+RATE,pdf)
    if not other:
        # One shared rate row, with no additional balance tiers or category rates.
        other = extract(r'적용이율\((?:단위:연이율|연%),세전\)구분'
                        r'(?:보통예금|저축예금|기업자유예금)(?:,?(?:보통예금|저축예금|기업자유예금))*이율'
                        +RATE+r'(?=※)',pdf)
    return web,other


def compare(row,pdf,contract):
    if clean(row['name']) == TITLE.lower() and pdf and contract:
        return evaluate(row,pdf.upper(),contract.upper())
    f,warnings = dates(row,pdf,contract)
    top, table = clean(row.get('top','')).split('공유하기')[0], row.get('rates','')
    month = extract(r'세전,(\d+)개월',top)
    base,maximum = extract('기본'+RATE,top),extract('연최고'+RATE,top)
    table_body = table.split('우대금리')[0].split('이자계산')[0]
    maturity = table_body.split('[만기지급식]')[-1].split('약정금리')[0]
    agreed = month_rate(maturity,month) if month and table_body.count('[만기지급식]')==1 else None
    if agreed and len(agreed.partition('.')[2])>6:
        warnings.append('금리표 소수 자릿수 이상 · 원문 확인')
        agreed = None
    bonus = extract(r'우대(?:금리|이율)(?:\(연,세전,|:)(?:최고|최대)'+RATE,clean(table))
    other,extra,cap = pdf_rates(pdf,month)
    special = extract(r'우대(?:이율|금리)(?:은|는|:)?(?:최대|최고)(?:연)?'+RATE,contract)
    f['months'] = month
    comparable = bool(month and agreed and '세전' in table and re.search('만기(?:일시)?지급',pdf)
                      and '세전' in pdf and f['lookup'])
    if not month and '제한없음' in top:
        agreed,other = balance_rates(table,pdf)
        comparable = bool(agreed and other and '세전' in table and '세전' in pdf and f['lookup'])
        f['balance'] = True
    if not comparable or not other:
        warnings.append('동일 기간·세전·지급 방식의 금리 근거 부족 · 수치 비교 보류')
    if base and agreed and Decimal(base)!=Decimal(agreed):
        warnings.append(f'상단 기본과 표 약정의 차이 {abs(Decimal(base)-Decimal(agreed)):.2f}%p')
    checks = []
    for label,web,description,terms in [('상단 기본',base,other,None),('표 약정',agreed,other,None),
            ('최대 우대',bonus,extra,special),('최고',maximum,cap,None)]:
        status = '보류'
        if comparable and web and description:
            values = [web,description]
            if terms:
                values.append(terms)
            status = '수치 동일' if len(set(map(Decimal,values)))==1 else '차이'
        checks.append(dict(label=label,web=percent(web),pdf=percent(description),terms=percent(terms),status=status))
    return dict(fields=f,checks=checks,warnings=warnings)


def condition_values(text):
    period = extract(r'(?:가입|계약)기간((?:\d+개월,)*\d+개월|\d+년제)(?=가입|판매|해지|계약의|$)',text)
    limits = extract(r'가입금액(?:\(월적립한도\))?(?:고객당|인당)?(월|일)?(?:최저|최소)?([\d,]+(?:백만|억|만|천)?원)(?:이상)?(?:,?최대|~)([\d,]+(?:백만|억|만|천)?원)(?:이하|이내|이상|\(|가입|$)',text)
    return [period,*[limits[0]+value if limits else None for value in (limits[1:] if limits else (None,None))]]


def item(name, web, pdf, status, reason, page=1, section='info', group='거래 조건'):
    pending = status not in ('일치','양쪽 확인')
    values = [web or '미확인',pdf or '미확인']
    if group=='거래 조건':
        reason = f'홈페이지 {values[0]} · 설명서 {values[1]}. '+reason
    script = (f'{name} 항목은 적용 조건과 원문을 확인한 뒤 안내해 드리겠습니다.' if pending else
              f'두 자료에 표시된 {name}은 {web}입니다.' if group=='거래 조건' else
              f'상품설명서 {page}쪽에서 {name} 관련 내용을 함께 확인하실 수 있습니다.')
    return dict(group=group,name=name,values=values,excerpts=values,state=status,label=status,why=reason,
                pending=pending,script=script,page=page,y=-1,section=section,note='본문과 이미지에서 탐색한 위치입니다.')


def notices(document):
    rules = (('가입대상','가입대상'),('가입금액','가입금액'),('가입기간','가입기간|계약기간'),
             ('기본이율','기본이율|기본금리'),('우대이율 조건','우대이율|우대금리'),
             ('이자 지급방식','이자지급방법|이자지급방식|이자지급시기'),
             ('중도해지 산식','중도해지이율|중도해지금리'),('만기 후 이율','만기후이율|만기후금리'),
             ('예금자보호','예금자보호법'),('민원 연락처','민원|고객센터'))
    for name,pattern in rules:
        def locate(pages):
            for index,raw in enumerate(pages,1):
                body = clean(raw)
                hit = re.search(pattern,body)
                if hit:
                    return index,body[hit.start():hit.end()+46]
            return None,None
        page,left = locate(document.get('text',[]))
        scan,right = locate(document.get('ocr',[]))
        state,reason = '근거 확인','관련 문구를 양쪽의 같은 위치에서 확인하지 못했습니다.'
        if page and page==scan:
            if left==right and len(left)>12:
                state,reason = '일치','설명서 본문과 이미지 판독 발췌가 같습니다.'
            elif len(left)>12 and re.sub('[·,ㆍ■▶]','',left)==re.sub('[·,ㆍ■▶]','',right):
                state,reason = '양쪽 확인','구분 기호를 제외한 본문과 이미지 판독 발췌가 같습니다.'
            else:
                reason = '같은 쪽에서 찾은 발췌에 차이가 있어 원문 확인이 필요합니다.'
        yield item(name,left,right,state,reason,page or scan or 1,group='필수 안내')


def process(row,docs):
    output = dict(id=row['id'],title=row['name'],errors=row['errors'],notes=row['notes'],files={},
                  shots=row.get('shots',{}),fullExpanded=row.get('fullExpanded',False),
                  fullRegions=row.get('fullRegions',{}),elapsed=row['elapsed'],alternate=row.get('alternate',False))
    if not output['shots']:
        return output
    output.update(url=row['url'],captured=row['captured'],htmlHash=row['htmlHash'])
    texts = {}
    output['unverified'] = []
    for kind,serial in row.get('files',{}).items():
        doc = docs.get(serial)
        if not doc:
            output['errors'].append('PDF 판독 실패 · '+kind)
            continue
        body = clean(''.join(a or b for a,b in zip(doc['text'],doc['ocr'])))
        label = '설명서' if kind=='description' else '특약'
        title = key(row['name'])
        if title=='양도성예금증서cd':
            title = '양도성예금증서'
        output['files'][kind] = serial
        if title not in key(body[:500]) or label not in body[:500]:
            output['unverified'].append(kind)
            output['notes'].append(label+' 표제 불일치 · 대조 보류')
            continue
        texts[kind] = body
    pdf = texts.get('description','')
    result = compare(row,pdf,texts.get('terms',''))
    output.update(result)
    output['warnings'] = output['errors']+output['notes']+output['warnings']
    items = []
    for c in result['checks']:
        status = c['status']
        reason = {'차이':'비교 조건이 같은 자료에서 표시 금리가 다릅니다.',
                  '수치 동일':'표시 수치가 같습니다. 가입일 고시금리와 우대 요건은 별도 확인이 필요합니다.',
                  '보류':'동일 조건의 자료가 부족해 자동 비교를 보류했습니다.'}[status]
        if c['terms']:
            reason += ' 특약에는 '+c['terms']+'로 표시됩니다.'
        items.append(item(c['label']+' 금리',c['web'],c['pdf'],status,reason,
                          section='top' if c['label'] in ('상단 기본','최고') else 'rates'))
    for name,web,value in zip(('가입기간','최소 가입금액','최대 가입금액'),
            condition_values(clean(row.get('info',''))),condition_values(pdf)):
        status = '보류' if not web or not value else '일치' if web==value else '표기 차이'
        items.append(item(name,web,value,status,'같은 조건의 표기가 일치합니다.' if status=='일치' else '기간과 납입 단위를 원문에서 확인하세요.'))
    items.extend(notices(docs[output['files']['description']] if pdf else {}))
    output['items'] = items
    if result['warnings']:
        items[0]['why'] += ' ' + ' '.join(result['warnings'])
    return output


def run(folder):
    source = json.loads((folder/'capture.json').read_bytes())
    docs = json.loads((folder/'documents.json').read_bytes())
    for serial,d in source['documents'].items():
        if serial in docs and hashlib.sha256((folder/(serial+'.pdf')).read_bytes()).hexdigest()==d['sha256']:
            d['pages'] = docs[serial]['pages']
        else:
            docs.pop(serial,None)
    products = []
    for n,row in enumerate(source['products']):
        progress = dict(key='DepositAudit',step='조건 대조',name=row['name'],done=n,total=len(source['products']))
        (folder/'progress.tmp').write_text(json.dumps(progress))
        (folder/'progress.tmp').replace(folder/'progress.json')
        try:
            output = process(row,docs)
        except (ValueError,TypeError,KeyError,IndexError) as exc:
            print(row['id'],'대조 오류',exc)
            output = dict(id=row['id'],title=row['name'],errors=['조건 판독 실패'],shots={},files={},
                          alternate=row.get('alternate',False),notes=[])
        products.append(output)
    source['products'] = products
    (folder/'audit.tmp').write_text(json.dumps(source,ensure_ascii=False))
    (folder/'audit.tmp').replace(folder/'audit.json')
    print('대조 완료',len(products),'건 · 기술 오류',sum(bool(p['errors']) for p in products),'건')


if __name__=='__main__':
    run(Path(sys.argv[1]))
