"""Read-only public disclosures for the non-deposit catalog. Never execute page scripts."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import unescape
from functools import lru_cache
import json
import re
import subprocess
import threading
import time
import unicodedata
from urllib.parse import urlencode, quote

from . import reader

KST = timezone(timedelta(hours=9))
BANK = 'https://m.knbank.co.kr/ib20/'
FUNDS = 'https://knbank.funddoctor.co.kr/app/gongsi/file_list.jsp'
FILES = 'https://file.funddoctor.co.kr:444/app/files_download.asp'
MENUS = {'대출':(4,'04'), '카드':(5,'05'), '외환':(7,'07'), '신탁':(8,'02'),
         '보험':(9,'06'), '퇴직연금 수익증권':(10,'08')}
RULES = {
    '대출':['대출대상','대출한도','금리','상환방법','중도상환'],
    '카드':['발급대상','브랜드','연회비','전월실적','서비스'],
    '외환':['가입대상','통화','금리','환율','예금자보호'],
    '신탁':['가입대상','수수료','운용','중도해지','예금자보호'],
    '보험':['보험사','가입나이','보험기간','납입기간','청약철회권'],
    '공제':['소기업','소상공인','중소기업중앙회','예금자보호법','유효기간'],
    '퇴직연금 수익증권':['투자등급','운용사','기준가','최근6개월수익률','설정일'],
    '펀드':['투자위험','투자목적','수수료','환매','예금자보호']
}


def compact(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', s)).casefold()


def name_key(s):
    s = re.sub(r'제?(\d+)호',r'\1',s)
    return re.sub(r'[\[\]()「」『』]', '', compact(s))


def plain(s):
    return ' '.join(unescape(re.sub('<[^>]*>', ' ', s)).split())


def pending(check):
    return check["status"] == "차이" or "확인 필요" in check["status"]


def check(label, web='', doc='', status='확인 필요'):
    return dict(label=label, web=web, doc=doc, status=status)


@lru_cache(maxsize=4096)
def fund_key(name):
    return name_key(re.sub(r'\((?:운용|종류)\)$','',name))


def parent(p, funds):
    # A unique base title plus an explicit class suffix is only a candidate.
    candidates = []
    name = name_key(p['name'].removesuffix('(퇴직연금)'))
    for fund in funds:
        base = fund_key(fund['name'])
        if name.startswith(base):
            suffix = name[len(base):]
            if re.fullmatch(r'[a-z](?:[a-z0-9-]|퇴직){0,15}',suffix):
                candidates.append((fund,suffix.upper()))
    return candidates[0] if len(candidates)==1 else None


def has_class(body, suffix):
    if len(suffix)<=2:
        return bool(re.search(r'(?:종류|클래스|\()\s*'+re.escape(suffix)+r'(?![a-z0-9-])',body,re.I))
    return bool(re.search(r'(?<![a-z0-9-])'+re.escape(suffix)+r'(?![a-z0-9-])',body,re.I))


def rates(p,body,today):
    dates = re.search(r'금리 적용기간\s*:\s*([\d.]+)\s*~\s*([\d.]+)',body)
    try:
        start, end = [datetime.strptime(v,'%Y.%m.%d') for v in dates.groups()] if dates else (None,None)
        valid = dates and start <= datetime.strptime(today,'%Y.%m.%d') <= end
    except ValueError:
        valid = False
    results = [check('금리 적용기간',dates[0] if dates else '',status='기간 내' if valid else '확인 필요')]
    for row in re.findall(r'<tr[^>]*>(.*?)</tr>',body,re.S):
        code = re.search(r'class="cd_(\w+)_\d+"',row)
        cells = [plain(v) for v in re.findall(r'<td[^>]*>(.*?)</td>',row,re.S)]
        if not code or len(cells)!=6 or f'pension-{code[1]}-{cells[1]}' != p['id']:
            continue
        if compact(' '.join(cells[:2]))!=compact(p['name']):
            raise ValueError('제공기관·상품명 불일치')
        complete = bool(cells[2]) and all(re.fullmatch(r'\d+(?:\.\d+)?',v) for v in cells[3:])
        values = ' · '.join(f'{k} {v or "미공시"}' for k,v in zip(('DB','DC','IRP'),cells[3:]))
        results.append(check(cells[2]+' 예정 적용금리(%)',values,status='3개 금리 확인' if complete and valid else '확인 필요'))
    if len(results)==1:
        raise ValueError('해당 기관·상품의 만기별 행 미확인')
    return results


def detail_url(p):
    if p['group']=='공제':
        return BANK+'mnu/MBWSFM160000000'
    guaranteed = p['group']=='퇴직연금 원리금보장'
    g,code = (10,'08') if guaranteed else MENUS[p['group']]
    menu = f'MBWSFM{g:02d}0000000'
    widget = 'MBWSFM090GUDV01M' if g==10 else f'MBWSFM0{g-1}0LSTV01M'
    detail = 'MBWSFM090DETV01M' if guaranteed else f'MBWSFM0{g-1}{2 if g==10 else 1}DETV01M'
    args = dict(ib20_cur_mnu=menu,ib20_cur_wgt=widget,ib20_wc=widget+':'+detail,FNC_PRD_DIS_CD=code)
    if not guaranteed:
        args.update(FNC_PRD_NO=p['id'],MBL_BNKG_NTC_YN='Y',PRD_SVC_STS_CD='02')
    return BANK+'mnu/'+menu+'?'+urlencode(args)


def detail(p, html):
    block = re.search(r'<main\b[^>]*>(.*?)</main>',html,re.S)
    if not block:
        raise ValueError('상품 상세 영역 미확인')
    body = re.sub(r'<!--.*?-->|<script\b.*?</script>|<style\b.*?</style>', '', block[1],flags=re.S|re.I)
    title = re.search(r'<h2 class="(?:lead|tit)">(.*?)</h2>',body,re.S)
    if not title or compact(plain(title[1]))!=compact(p['name']):
        raise ValueError('상세 공시 상품명 불일치 또는 미공시')
    if p['group']!='공제' and not re.search(r'id="FNC_PRD_NO"[^>]*value="'+re.escape(p['id'])+'"',html):
        raise ValueError('상세 공시 상품번호 불일치')
    return body


def bank_document(p, body):
    if p['group'] not in MENUS:
        return None
    g,_ = MENUS[p['group']]
    menu = f'MBWSFM{g:02d}0000000'
    options = []
    for call, args, title in re.findall(r'<a\b[^>]*?onclick="(?:javascript:)?(fileDown2?)\(([^)]*)\)[^"]*"[^>]*>(.*?)</a>',body,re.S):
        title = plain(title)
        if not re.search('설명서|안내장|상품요약서|약관|계약서',title):
            continue
        ids = re.findall(r"'(\d+)'",args)
        params = dict(action_type='act',ib20_cur_mnu=menu,ib20_cur_mnu_file=menu,updownloadType='download')
        if call=='fileDown' and len(ids)==1:
            path = f'MBWSFM0{g-1}1DETA01M'
            params.update(FPM_ACTION_TYPE='D',PRD_ANEX_FIL_NO=ids[0],FNC_PRD_NO=p['id'],FNC_PRD_DIS_CD=MENUS[p['group']][1])
        elif call=='fileDown2' and len(ids) in (2,3):
            path = 'ADMCSC143MNGA3TM' if len(ids)==2 else 'MBWCOM110INQA03M'
            params.update(ANEX_FIL_SRNO=ids[0],BRD_ANEX_FIL_DIS_CD=ids[1])
            if len(ids)==2:
                params.update(BHP_ACTION_TYPE='F')
            else:
                params.update(FPM_ACTION_TYPE='AD',ANEX_FIL_ARTL_NO=ids[2])
        else:
            continue
        rank = (int(not re.search('약관|계약서',title)),int(compact(p['name']) in compact(title)))
        options.append((rank,title,BANK+'fil/'+path+'?'+urlencode(params)))
    options.sort(reverse=True)
    if options and (len(options)==1 or options[0][0]!=options[1][0]):
        return options[0][1:]


def fund_page(page):
    return FUNDS+f'?page={page}&memb_cd=8020&fundSearch=&fund_gb=K'


def fund_rows(raw):
    rows = {}
    for row in re.findall('<tr>(.*?)</tr>',raw.decode('cp949'),re.S):
        title = re.search(r'<td class="tal">(.*?)</td>',row)
        if not title:
            continue
        codes = set(re.findall(r'value=([A-Z0-9]{12})_',row))
        if len(codes)!=1:
            codes = set(re.findall(r'value=([A-Z0-9]{12})_투자설명서',row))
        if len(codes)!=1:
            continue
        code = codes.pop()
        links = re.findall(r"filedown\('("+code+r"_[^']+\.pdf)','(R[23])'\)",row)
        documents = []
        for kind in ('R3','R2'):
            names = {name for name,k in links if k==kind}
            if len(names)==1:
                name = names.pop()
                # The disclosure site encodes filenames using JavaScript escape().
                escaped = ''.join(quote(c,safe='@*_-./') if ord(c)<128 else f'%u{ord(c):04X}' for c in name)
                documents.append((name,FILES+'?file_nm='+escaped+'&file_gb='+kind))
        rows[code] = (plain(title[1]),documents)
    if not rows:
        raise ValueError('펀드 공시 목록 판독 실패')
    return rows


class Sources:
    """One run owns a snapshot. Shared listing pages and PDF URLs are fetched once."""
    def __init__(self, folder, products):
        self.raw = folder/'public'
        self.raw.mkdir(exist_ok=True)
        self.funds = [p for p in products if p['group']=='펀드']
        self.pages = {p['id']:i//10+1 for i,p in enumerate(self.funds)}
        self.pages_read = {}
        self.lock = threading.Lock()
        self.locks = {}
        self.next_request = 0
        self.failed_pages = set()

    def fetch(self,url):
        digest = sha256(url.encode()).hexdigest()
        file = self.raw/digest
        with self.lock:
            gate = self.locks.setdefault(url,threading.Lock())
        with gate:
            if not file.exists():
                with self.lock:
                    delay = max(0,self.next_request-time.monotonic())
                    self.next_request = time.monotonic()+delay+0.28
                time.sleep(delay)
                data = subprocess.run(['curl','-q','-fsS','--proto','=https','--max-time','22',
                    '--max-filesize','20000000','--retry','1','--retry-max-time','28','--',url],
                    capture_output=True,check=True,timeout=52).stdout
                if not data:
                    raise ValueError('빈 공시 응답')
                tmp = file.with_suffix('.tmp')
                tmp.write_bytes(data)
                tmp.replace(file)
            return file

    def find_fund(self, fund):
        first = self.pages[fund['id']]
        # The saved position is a hint only. Check the code and title on the live page.
        pages = sorted(set(self.pages.values()), key=lambda i:abs(i-first))
        for page in pages:
            url = fund_page(page)
            if page not in self.pages_read:
                if page in self.failed_pages:
                    continue
                try:
                    self.pages_read[page] = fund_rows(self.fetch(url).read_bytes())
                except (ValueError, OSError, subprocess.SubprocessError):
                    self.failed_pages.add(page)
                    if page==first:
                        raise
                    continue
            row = self.pages_read[page].get(fund['id'])
            if row:
                if compact(row[0])!=compact(fund['name']):
                    raise ValueError('공시 펀드명 불일치')
                return url,row[1]
        raise ValueError('공시 목록에서 펀드코드 미확인')

    def capture(self,p):
        group = p['group']
        data = dict(product=p, errors=[], source='', web='', document=None, candidate=None)
        try:
            documents = []
            if group=='펀드':
                data['source'], documents = self.find_fund(p)
            else:
                url = data['source'] = detail_url(p)
                html = self.fetch(url).read_text()
                if group=='퇴직연금 원리금보장':
                    data['rates'] = rates(p,html,datetime.now(KST).strftime('%Y.%m.%d'))
                else:
                    body = detail(p,html)
                    data['web'] = plain(body)
                    attachment = bank_document(p,body)
                    if attachment:
                        documents.append(attachment)
                    if group=='퇴직연금 수익증권':
                        candidate = parent(p,self.funds)
                        if candidate:
                            _, documents = self.find_fund(candidate[0])
                            data['candidate'] = candidate
            for i,document in enumerate(documents):
                data['document'] = document
                try:
                    pdf = self.fetch(document[1])
                    with pdf.open('rb') as f:
                        if f.read(5)!=b'%PDF-':
                            raise ValueError('첨부 PDF 형식 오류')
                    data['pdf'] = pdf.name
                    break
                except (ValueError, OSError, subprocess.SubprocessError):
                    if i+1==len(documents):
                        raise
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            reason = str(exc) if type(exc)==ValueError else type(exc).__name__
            data['errors'].append(('첨부 수집 실패' if data['document'] else '공시 수집 실패')+' · '+reason)
        return data

    def collect(self, targets, progress):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = []
            for row in pool.map(self.capture, targets):
                rows.append(row)
                progress(len(rows),len(targets),row['product'])
            return rows


def excerpt(text,label,limit=105):
    pattern = r'\s*'.join(map(re.escape,label))
    match = re.search(pattern,text,re.I)
    if match:
        return ' '.join(text[match.start():match.end()+limit].split())
    return ''


def evidence(pages,label):
    for n,page in enumerate(pages,1):
        part = excerpt(page,label)
        if part:
            return f'{n}쪽 · {part}'
    return ''


def card_cover(title, attachment, doc):
    # A file label alone cannot establish identity. Require a complete cover
    # line or two adjacent lines as well. Keep class and card type qualifiers.
    if 1 not in doc['ocr']:
        return None

    def key(text):
        return re.sub(r'(?<=[a-z])-(?=[가-힣])', '', compact(text))

    expected = key(title)
    label = re.sub(r'(?:상품)?안내장$', '', key(attachment))
    if label != expected and re.sub('신용카드$', '카드', label) != expected:
        return None
    lines = doc.get('cover', [])
    for index, line in enumerate(lines):
        for candidate in (line, ' '.join(lines[index:index+2])):
            if key(candidate) == expected:
                return '1쪽 표지 · '+candidate
    return None


def audit(row,doc):
    p = row['product']
    group = p['group']
    web = row['web']
    checks = []
    result = dict(**p, url=row['source'], checks=checks, errors=list(row['errors']))
    if 'rates' in row:
        checks.extend(row['rates'])
        return result
    if not web and group!='펀드':
        return result
    pages = doc['pages'] if doc else []
    candidate = row['candidate']
    identified = False
    if row.get('pdf') and not any(page.strip() for page in pages):
        result['errors'].append('PDF 본문 판독 실패')
        pages = []
    if row['document'] and pages:
        title = candidate[0]['name'] if candidate else p['name']
        identified = fund_key(title) in name_key(' '.join(pages[:2]))
        cover = None
        if group=='카드' and not identified:
            cover = card_cover(title, row['document'][0], doc)
            identified = bool(cover)
        if candidate:
            manager = re.search(r'운용사\s+(.+?)\s+상품정보',web)
            identified = (identified and manager and compact(manager[1]) in compact(' '.join(pages))
                          and has_class('\n'.join(pages),candidate[1]))
        if candidate and not identified:
            checks.append(check('판매 클래스 대조','설명서에서 펀드명·운용사·판매 클래스 조합 미확인'))
            pages = []
        else:
            result.update(pdf=row['pdf'],documentUrl=row['document'][1],filename=row['document'][0], pageCount=doc['total'],ocr=doc['ocr'])
            if len(pages)<doc['total']:
                checks.append(check('판독 범위',f"총 {doc['total']}쪽 중 앞 {len(pages)}쪽 판독"))
            document_name = cover or title+(' · '+candidate[1] if candidate else '')
            checks.append(check('판매 클래스 대조' if candidate else '설명서 상품명',
                                p['name'] if web else '공시 코드 '+p['id'],
                                document_name if identified else '상품명 직접 대조 불가',
                                '명칭 확인' if identified else '확인 필요'))
    elif not result['errors']:
        reason = '공시와 연결할 고유 펀드·설명서 미확인' if group=='퇴직연금 수익증권' else '대표 설명서 미게시 또는 후보 복수'
        checks.append(check('설명서 연결',reason))
    for label in RULES[group]:
        part = excerpt(web,label)
        text = evidence(pages,label)
        if group=='퇴직연금 수익증권':
            part = re.split(r' (?:투자등급|운용사|기준가|최근 6개월|설정일|상품정보) ',part,maxsplit=1)[0]
            text = ''
        status = '확인 필요'
        if group=='펀드':
            if text and identified:
                status = '문구 확인'
        elif group=='퇴직연금 수익증권':
            value = re.search(r'투자등급\s*[^()]*\((\d)등급\)',web)
            grade = re.search(r'투자위험등급[:：]?(\d)등급',compact(' '.join(pages[:1])))
            if label=='투자등급' and value and grade:
                text = '1쪽 · 투자위험등급 '+grade[1]+'등급'
                status = '일치' if grade[1]==value[1] else '차이'
            elif label!='투자등급' and part:
                status = '공시 확인'
        elif part and not pages:
            status = '공시 확인'
        elif part and text and identified:
            # Presence alone is not condition equality. Compare common numeric units conservatively.
            status = '양쪽 기재'
            units = r'(?<![\d.,])\d[\d,]*(?:\.\d+)?\s*(?:%|만원|억원|원|개월|세)'
            a,b = [re.findall(units,s) for s in (part,text)]
            if a or b:
                status = '수치 확인 필요' if compact(' '.join(a))!=compact(' '.join(b)) else '발췌 수치 동일'
        checks.append(check(label,part,text,status))
    return result


def inspect(folder,products,targets,progress):
    source = Sources(folder,products)
    rows = source.collect(targets,progress)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = []
        keys = dict.fromkeys(r['pdf'] for r in rows if r.get('pdf'))
        jobs = {key:pool.submit(reader.read,source.raw/key) for key in keys}
        for row in rows:
            doc = jobs[row['pdf']].result() if row.get('pdf') else None
            result = audit(row,doc)
            results.append(result)
            progress(len(results),len(rows),row['product'],True)
    return results
