'use strict';
const $ = id => document.getElementById(id);
const text = (id, value) => { if ($(id).textContent !== value) $(id).textContent = value; };
const label = (id, value) => { $(id).querySelector('span').textContent = value; };
const active = (id, value) => $(id).setAttribute('aria-pressed', String(value));
const ops = $('ops'), mail = $('mail');
let desk, state, selected, timer, generation = 0;
let posting = false, requestError = false, online = false, opsRequest = 0;
const enabledProduct = '0000211861';
let productId = enabledProduct, deposit = true, legacy = false, chooseProduct;
const endpoint = () => '/api/deposits/' + encodeURIComponent(productId);
const reviews = () => desk.items.filter(item => item.pending);
const currentResult = () => desk && state?.inspection === desk.id &&
  (desk.public ? desk.public.id === productId : desk.batch ? desk.audit?.products?.[0]?.id === productId : productId === enabledProduct);
const canNotify = () => currentResult() && desk.mail && (desk.public || reviews().length);
const blocked = () => !currentResult() || !online || posting || state.running || state.failed;

async function read(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error();
  return response.json();
}
function showProduct() {
  const available = deposit;
  $('alert').hidden = !$('alert').textContent;
  $('intro').hidden = !available || !!desk;
  $('desk').hidden = !available || !desk;
  $('other').hidden = available;
}
const searchKey = value => value.replace(/\s/g, '').toLowerCase();

function productOption(product, query, index) {
  const option = document.createElement('div');
  option.id = 'product-' + index;
  option.dataset.id = product.id;
  option.setAttribute('role', 'option');
  option.setAttribute('aria-selected', String(product.id === productId));
  const name = document.createElement('span');
  if (query) {
    const key = product.key;
    // Map compact search positions back to the original spelling and spaces.
    const offsets = Array.from(product.name.matchAll(/\S/g), match => match.index);
    let start = 0;
    for (let at = key.indexOf(query); at !== -1; at = key.indexOf(query, at + query.length)) {
      const end = offsets[at + query.length - 1] + 1;
      const match = document.createElement('strong');
      match.textContent = product.name.slice(offsets[at], end);
      name.append(product.name.slice(start, offsets[at]), match);
      start = end;
    }
    name.append(product.name.slice(start));
  } else {
    name.textContent = product.name;
  }
  const group = document.createElement('small');
  group.textContent = product.group;
  option.append(name, group);
  return option;
}

async function loadProducts() {
  const search = $('find'), group = $('productGroup'), list = $('product');
  const popup = $('productPopup'), toggle = $('toggleSearch'), clear = $('clearSearch');
  try {
    const products = await read('/api/products');
    const byId = new Map(products.map(p => [p.id, {...p, key:searchKey(p.name)}]));
    if (!byId.has(enabledProduct) || byId.size !== products.length) throw Error();
    for (const value of new Set(products.map(p => p.group))) group.add(new Option(value, value));
    let cursor = null;
    function highlight(option) {
      cursor?.classList.remove('focused');
      cursor = option;
      if (cursor) {
        cursor.classList.add('focused');
        search.setAttribute('aria-activedescendant', cursor.id);
        cursor.scrollIntoView({block:'nearest'});
      } else {
        search.removeAttribute('aria-activedescendant');
      }
    }
    function expand(open) {
      popup.hidden = !open;
      search.setAttribute('aria-expanded', String(open));
      toggle.setAttribute('aria-label', open ? '상품 목록 닫기' : '상품 목록 열기');
      if (!open) highlight(null);
    }
    function render() {
      highlight(null);
      const query = searchKey(search.value);
      const options = [];
      const category = group.value;
      for (const product of byId.values()) {
        if (category && product.group !== category) continue;
        if (product.key.includes(query)) options.push(productOption(product, query, options.length));
      }
      list.replaceChildren(...options);
      list.scrollTop = 0;
      $('emptySearch').hidden = options.length > 0;
      clear.hidden = !search.value;
      text('count', (query || group.value ? '검색 ' : '전체 ') + options.length.toLocaleString('ko-KR') + '개');
    }
    function choose(id) {
      const product = byId.get(id);
      if (!product) return;
      clearMail();
      if ($('audit').open) $('audit').close();
      const changed = productId !== id;
      productId = id;
      deposit = product.group === '예금';
      if (changed) {
        ++generation;
        clearTimeout(timer);
        state = desk = selected = version = null;
        $('publicRun').disabled = $('run').disabled = $('rerun').disabled = $('notify').disabled = true;
        text('progress','점검 내역 조회 중…');
        label('publicRun','점검 실행');
        text('publicProgress','점검 내역 조회 중…');
        $('notify').hidden = true;
        text('requestInfo','');
        text('phrase','');
        $('list').replaceChildren();
        placeDesk();
        $('publicReport').hidden = true;
        for (const id of ['publicSource','publicPdf']) {
          $(id).hidden = true;
          $(id).removeAttribute('href');
        }
        alertUser('');
        for (const el of document.querySelectorAll('#intro h1, #desk h1')) el.textContent = product.name;
        text('deskNumber', product.id);
        clearCapture();
        descriptionView.clear();
        termsView.clear();
      }
      list.querySelector('[aria-selected=true]')?.setAttribute('aria-selected', 'false');
      list.querySelector(`[data-id="${CSS.escape(id)}"]`)?.setAttribute('aria-selected', 'true');
      expand(false);
      if (id !== enabledProduct) {
        text('category', product.group);
        text('productName', product.name);
        text('reference',product.id);
      }
      showProduct();
      if (changed) return poll();
    }
    chooseProduct = choose;
    search.onclick = () => expand(true);
    function updateResults() {
      expand(true);
      render();
    }
    search.oninput = group.onchange = updateResults;
    group.onpointerdown = () => expand(false);
    clear.onclick = () => {
      search.value = '';
      search.focus();
      updateResults();
    };
    toggle.onclick = () => {
      search.focus();
      expand(popup.hidden);
    };
    search.onkeydown = event => {
      if (event.isComposing || event.keyCode === 229) return;
      const down = event.key === 'ArrowDown';
      if (down || event.key === 'ArrowUp') {
        event.preventDefault();
        expand(true);
        const next = down ? cursor?.nextElementSibling : cursor?.previousElementSibling;
        highlight(next || cursor || (down ? list.firstElementChild : list.lastElementChild));
      } else if (event.key === 'Enter' && !popup.hidden) {
        event.preventDefault();
        const option = cursor || list.firstElementChild;
        if (option) choose(option.dataset.id);
      }
    };
    const picker = search.closest('.picker');
    picker.onkeydown = event => {
      if (!event.isComposing && (event.key === 'Escape' || event.key === 'Tab')) expand(false);
    };
    picker.onfocusout = event => {
      if (!picker.contains(event.relatedTarget)) expand(false);
    };
    document.addEventListener('pointerdown', event => {
      if (!picker.contains(event.target)) expand(false);
    });
    // Keep focus on the input until the option click is handled.
    popup.onmousedown = toggle.onmousedown = clear.onmousedown = event => event.preventDefault();
    list.onclick = event => {
      const option = event.target.closest('[role=option]');
      if (option) choose(option.dataset.id);
    };
    render();
    search.disabled = group.disabled = toggle.disabled = false;
  } catch {
    text('count', '상품 목록을 불러오지 못했습니다.');
  }
}
function alertUser(value) {
  text('alert', value);
  $('alert').hidden = !value;
}
let webZoom = 100, version = null;

// Match the currently displayed PDF only. Related clauses do not prove a numerical rate.
function findAnchor(doc, type, original) {
  if (version?.unverified?.includes(type)) return null;
  const name = selected.name;
  if (original && selected.page && Number.isFinite(selected.y) && selected.y >= 0 && selected.y <= 1)
    return {page:selected.page, y:selected.y, start:selected.start};
  if (!doc?.locations) return null;
  const rules = [
    [/최[소저]\s*가입금액/, ['최저가입금액','가입금액','계약금액']],
    [/최대\s*가입금액/, ['최고한도','가입금액','계약금액']],
    [/가입기간/, ['가입기간','계약기간']],
    [/가입금액/, ['가입금액','계약금액']],
    [/가입대상/, ['가입대상']],
    [/우대/, ['거래감사특별금리','우대이율','우대금리']],
    [/최고/, ['최고이율','최고금리']],
    [/약정|기본/, ['기본이율','기본금리','이율적용','적용이율','적용금리']],
    [/이자 지급/, ['이자지급방법','이자지급방식']],
    [/중도해지/, ['중도해지이율']],
    [/만기 후/, ['만기후이율']],
    [/예금자보호/, ['예금자보호법']],
    [/민원/, ['고객센터']]
  ];
  const words = rules.find(([pattern]) => pattern.test(name))?.[1] || [];
  const hit = words.map(w => doc.locations[w]).find(Boolean);
  if (hit) return hit;
  if (type === 'terms' && /최고/.test(name) && doc.locations['이율에더하여'])
    return {...doc.locations['이율에더하여'], related:true};
  return null;
}

// Old in-memory reports contain one text baseline per match. Only use visible
// paragraph spacing in those reports; new reports have exact PDF article bounds.
function legacyParagraph(img, y) {
  const canvas = document.createElement('canvas');
  const w = canvas.width = 720, h = canvas.height = Math.round(w*img.naturalHeight/img.naturalWidth);
  if (!h || h>2400) return;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(img,0,0,w,h);
  const pixels = ctx.getImageData(0,0,w,h).data;
  const lines = [];
  let line;
  for (let row=Math.floor(h*.08); row<h*.955; row++) {
    let count = 0;
    for (let x=50; x<w-50; x++) {
      const i = 4*(row*w+x);
      if (Math.min(pixels[i],pixels[i+1],pixels[i+2])<150) {
        count++;
      }
    }
    if (count>3) {
      if (!line || row-line.end>3) {
        line = {start:row};
        lines.push(line);
      }
      line.end = row;
    }
  }
  const index = lines.findIndex(l=>l.start<=h*y+3 && l.end>=h*y-3);
  if (index<0) return;
  const height = lines[index].end-lines[index].start+1;
  if (height<6) return;
  const boundary = i => lines[i].start-lines[i-1].end > height*1.7;
  let first = index, last = index;
  while (first && !boundary(first)) first--;
  while (last+1<lines.length && !boundary(last+1)) last++;
  if (first===last) return;
  return {top:(lines[first].start-3)/h,bottom:(lines[last].end+3)/h};
}

const zoomLevels = [80,100,125,150,175,200,225,250];
function zoomStep(value, direction) {
  return zoomLevels[Math.max(0, Math.min(zoomLevels.length-1, zoomLevels.indexOf(value)+direction))];
}

// Each PDF scrolls independently. The highlighted page remains the locate target.
function createViewer(type, title) {
  const terms = type === 'terms';
  const fragment = $('pdfViewer').content.cloneNode(true);
  const ui = {};
  for (const el of fragment.querySelectorAll('[id]')) {
    ui[el.id] = el;
    if (terms) el.id = 'terms' + el.id[0].toUpperCase() + el.id.slice(1);
    if (el.tagName === 'BUTTON') el.setAttribute('aria-label', title+' '+(el.getAttribute('aria-label') || el.textContent));
  }
  const {paper, sheet, tools, unavailable} = ui;
  paper.setAttribute('aria-label', title + ' 원문');
  $(type+'View').append(fragment);
  const download = $(terms ? 'termsDownload' : 'download');
  let page, zoom, anchor, serial, pages = [], sheets = [];

  function controls(n) {
    page = n;
    ui.page.textContent = n + ' / ' + pages.length;
    ui.minus.disabled = zoom === zoomLevels[0];
    ui.plus.disabled = zoom === zoomLevels.at(-1);
    ui.scale.textContent = zoom + '%';
  }

  function position() {
    if (paper.hidden || !paper.clientWidth || !pages.length) return;
    const targetSheet = sheets[page-1];
    const highlight = targetSheet.querySelector('.sourceMark');
    const center = (paper.scrollWidth - paper.clientWidth) / 2;
    let target = paper.clientHeight * .42;
    const web = $('webMark');
    if (!terms && web.offsetWidth && paper.getBoundingClientRect().left > $('webPaper').getBoundingClientRect().right) {
      const rect = web.getBoundingClientRect();
      const offset = rect.top + rect.height / 2 - paper.getBoundingClientRect().top;
      if (offset >= 0 && offset <= paper.clientHeight)
        target = Math.max(55, Math.min(offset, paper.clientHeight - 75));
    }
    if (terms) target = Math.max(22, Math.min(target, (paper.clientHeight-highlight.offsetHeight)/2));
    const top = targetSheet.offsetTop;
    paper.scrollTop = highlight.hidden ? top : Math.max(top, top + highlight.offsetTop - target);
    const labelLeft = highlight.offsetLeft - highlight.firstElementChild.offsetWidth;
    paper.scrollLeft = highlight.hidden || anchor?.start > .07 ? center : Math.min(center, labelLeft);
  }

  function highlightPage(el, n) {
    const span = terms && anchor?.clause?.find(part => part.page === n);
    el.hidden = !span && n !== anchor?.page;
    el.classList.toggle('clause', !!span);
    el.style.top = (span ? span.top : anchor?.y || 0)*100+'%';
    el.style.height = span ? (span.bottom-span.top)*100+'%' : '';
    el.style.left = (anchor?.start || .07)*100+'%';
    el.classList.toggle('endLabel', anchor?.start > .07);
    el.title = 'PDF 본문에서 찾은 위치' + (anchor?.word ? ' · '+anchor.word : '');
  }

  function showPage(n) {
    if (!pages[n-1]) return;
    controls(n);
    position();
  }

  function stackPages() {
    const start = (terms && anchor?.clause?.[0]?.page) || anchor?.page || (!serial && selected.page) || 1;
    sheets = pages.map((file,i) => {
      const n = i+1;
      const block = sheet.cloneNode(true);
      const img = block.querySelector('img');
      const line = block.querySelector('.sourceMark');
      block.id = sheet.id+n;
      if (terms || i) img.id += n;
      if (n !== start) line.id += n;
      if (terms) line.firstElementChild.textContent = '특약';
      highlightPage(line,n);
      img.alt = desk.product+' '+title+' '+n+'쪽';
      img.onerror = () => { if (block.isConnected) unavailable.hidden = false; };
      if (terms && n === anchor?.page && !anchor.clause) {
        img.onload = () => {
          if (!block.isConnected) return;
          const span = legacyParagraph(img,anchor.y);
          if (!span) return;
          line.classList.add('clause');
          line.style.top = span.top*100+'%';
          line.style.height = (span.bottom-span.top)*100+'%';
          line.title += ' · 저장된 이미지에서 추정한 문단 범위';
          if (page === n) position();
        };
      }
      img.src = serial ? desk.audit.images[file] : 'data:image/jpeg;base64,'+file;
      return block;
    });
    paper.replaceChildren(...sheets);
    return start;
  }

  function resize(value) {
    zoom = value;
    paper.style.setProperty('--zoom',zoom+'%');
    controls(page);
    position();
  }

  function load(product) {
    const id = product?.files[type];
    const doc = desk.audit?.documents?.[id];
    const original = !terms && !desk.batch && (!product || id === desk.audit.products[0].files.description);
    serial = original ? null : id;
    pages = original ? desk.pages || [] : doc?.pages || [];
    anchor = findAnchor(doc, type, original);
    ui.locate.disabled = !anchor;
    ui.anchorNote.textContent = !anchor ? '위치 미확인' : anchor.related ? '관련 조항 · 최고금리 수치 미확인' : '';
    download.hidden = !doc?.download;
    download.removeAttribute('href');
    if (doc?.download) {
      download.href = doc.download;
      download.download = desk.product + ' ' + title + '.pdf';
    }
    const unverified = product?.unverified?.includes(type);
    const stamp = product ? (terms ? product.fields.revision : product.fields.edition) : desk.edition;
    const meta = $(terms ? 'termsEdition' : 'edition');
    meta.textContent = unverified ? '표제 미확인 · 비교 제외' : (terms ? '제·개정 ' : '작성 ') + (stamp || '미확인');
    meta.title = id || '';
    if (terms) {
      $('terms').hidden = !product;
      meta.hidden = !id;
      text('termsStatus', !id ? '이 공시에 첨부된 특약이 없습니다.' :
        unverified ? '상품명이 확인되지 않아 관련 조항을 표시하지 않습니다.' :
        !anchor ? '이 항목에 해당하는 특약의 위치를 찾지 못했습니다.' : '');
    }
    tools.hidden = paper.hidden = !pages.length;
    unavailable.hidden = !!pages.length || (terms && !id);
    unavailable.textContent = pages.length ? '첨부 원문을 불러오지 못했습니다.' : '저장된 문서가 없습니다.';
    if (!pages.length) return clear();
    zoom = 100;
    paper.style.setProperty('--zoom','100%');
    showPage(stackPages());
  }

  function clear() {
    pages = [];
    sheets = [];
    anchor = null;
    paper.replaceChildren();
    download.removeAttribute('href');
  }

  paper.onscroll = () => {
    const y = paper.scrollTop + paper.clientHeight * .4;
    const index = sheets.findIndex(el => el.offsetTop + el.offsetHeight > y);
    if (index >= 0 && index+1 !== page) controls(index+1);
  };
  new ResizeObserver(position).observe(paper);
  ui.minus.onclick = () => resize(zoomStep(zoom,-1));
  ui.plus.onclick = () => resize(zoomStep(zoom,1));
  ui.locate.onclick = () => showPage((terms && anchor.clause?.[0]?.page) || anchor.page);
  return {load, position, clear};
}

const descriptionView = createViewer('description', '상품설명서');
const termsView = createViewer('terms', '특약');

const format = value => /^[0-9]+원$/.test(value) ? Number(value.slice(0,-1)).toLocaleString('ko-KR') + '원' : value;
// Keep the original identifiers for evidence lookup and normalize only visible labels.
const rateNames = new Map([
  ['상단 기본','기본금리'], ['표 약정','약정금리'], ['최고','최고금리'],
  ['거래감사 우대','거래감사 우대금리'], ['최대 우대','최대 우대금리']
]);
function itemTitle(name) {
  const label = name.replace(/ · (상단|표)$/, '');
  return rateNames.get(label.replace(/ 금리$/, '')) || label;
}

const noticeGuidance = {
  '가입대상': '개인 명의로 가입하실 예정인가요, 아니면 사업자나 법인 명의로 가입하실 예정인가요? 가입하실 명의에 따라 신청이 가능한지, 준비하실 서류가 있는지 함께 확인해 드리겠습니다.',
  '가입금액': '얼마를 넣으실 계획이신가요? 처음 가입할 때 필요한 금액과 추가로 납입할 수 있는지, 금액 한도는 어떻게 정해지는지 확인해 드리겠습니다.',
  '가입기간': '자금이 필요하신 시점이 언제인가요? 선택하실 수 있는 가입기간과 각 기간의 만기일을 확인해 일정에 맞게 안내해 드리겠습니다.',
  '기본이율': '가입일이나 가입 예정일과 원하시는 기간을 알려주시겠어요? 그 날짜와 기간을 기준으로 우대금리를 더하기 전의 기본이율이 얼마인지, 세금은 어떻게 반영되는지 설명해 드리겠습니다.',
  '우대이율 조건': '어떤 우대 혜택이 궁금하신가요? 혜택별로 필요한 거래 실적과 충족 기한을 살펴보고, 고객님께 해당하는 항목과 추가로 받으실 수 있는 금리를 안내해 드리겠습니다.',
  '이자 지급방식': '이자를 언제 받으실 수 있는지 궁금하신가요? 가입하신 조건에서 이자가 지급되는 시점과 받으실 계좌, 이자를 계산하는 방법을 차례로 설명해 드리겠습니다.',
  '중도해지 산식': '만기 전에 해지를 고려하고 계신가요? 가입일과 해지 예정일, 맡기신 금액을 알려주시면 그동안의 예치기간을 기준으로 중도해지 이율과 예상 이자를 계산해 드리겠습니다.',
  '만기 후 이율': '만기일과 자금을 찾으실 예정일을 알려주시겠어요? 만기 이후 경과한 기간에 어떤 이율이 적용되는지 확인하고, 만기까지의 이자와 그 이후의 이자를 나누어 설명해 드리겠습니다.',
  '예금자보호': '이 상품이 예금자보호 대상인지 먼저 확인해 드리겠습니다. 저희 은행에 다른 예금이나 적금도 있으시다면 어떤 상품을 함께 계산하는지와 보호받으실 수 있는 한도까지 설명해 드리겠습니다.',
  '민원 연락처': '어떤 점이 불편하셨는지 말씀해 주시겠어요? 문의하신 내용에 맞는 담당 부서의 연락처를 찾아드리고, 정식으로 민원 접수를 원하시면 접수 방법과 처리 절차도 안내해 드리겠습니다.'
};

const isRate = value => /^\d+(?:\.\d+)?%$/.test(value);
function comparableRate(row) {
  return row && ['표시값 동일','표시값 차이','수치 동일','차이'].includes(row.state) &&
    row.values.length === 2 && row.values.every(isRate);
}

function baseRates(fields) {
  const summary = desk.items.find(row => itemTitle(row.name) === '기본금리');
  const table = desk.items.find(row => itemTitle(row.name) === '약정금리');
  if (!comparableRate(summary) || !comparableRate(table)) return;
  // Batch checks validate a shared term. Older inspections carry it in each excerpt.
  const date = desk.batch ? fields.lookup : desk.date;
  const term = desk.batch ? (/^\d+$/.test(fields.months) && fields.months+'개월') :
    summary.excerpts[0].match(/\d+개월/)?.[0];
  if (!term || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return;
  if (!desk.batch && ![summary,table].every(row =>
    row.excerpts.every(part => part.match(/\d+개월/)?.[0] === term))) return;
  const [base, pdf] = summary.values;
  const [contract, reference] = table.values;
  if (pdf !== reference) return;
  const gap = Math.abs(parseFloat(base) - parseFloat(contract));
  const difference = gap ? '두 금리의 차이는 '+gap.toLocaleString('ko-KR',
    {minimumFractionDigits:2,maximumFractionDigits:6})+'%p입니다.' : '두 금리가 같습니다.';
  const match = parseFloat(contract) === parseFloat(pdf) ? '같습니다' : '다릅니다';
  return `${term} 기준으로 홈페이지의 기본금리는 ${base}이고, ${date}에 조회한 금리표의 약정금리는 ${contract}입니다. ${difference} 상품설명서의 기본이율은 ${pdf}로, 금리표의 약정금리와 ${match}.`;
}

function rateGuidance(item, title, product) {
  const fields = product?.fields || {};
  const bonus = title.includes('우대') || title === '최고금리';
  const question = bonus ?
    '가입일이나 가입 예정일을 알려주시겠어요? 우대 조건을 하나씩 살펴보고, 고객님께 해당하는 혜택과 적용 가능한 금리를 안내해 드리겠습니다.' :
    '가입일이나 가입 예정일을 알려주시겠어요? 해당 날짜와 가입기간을 기준으로 어떤 금리가 적용되는지 확인해 드리겠습니다.';
  if (!bonus) {
    const comparison = baseRates(fields);
    if (comparison) return comparison+'\n'+question;
  }
  if (!comparableRate(item)) {
    return `현재 자료만으로는 고객님께 적용될 ${title}를 정확히 말씀드리기 어렵습니다.\n`+question;
  }
  const [web, pdf] = item.values;
  const check = product?.checks?.find(row => itemTitle(row.label) === title &&
    row.web === web && row.pdf === pdf);
  const terms = isRate(check?.terms) && !product.unverified?.includes('terms') ? `, 특약에는 ${check.terms}` : '';
  const basis = /^\d+$/.test(fields.months) ? fields.months+'개월 기준으로 ' : '';
  const label = title === '약정금리' ? '상품설명서의 기본이율은' : '상품설명서에는';
  return `${basis}${title}는 홈페이지에 ${web}, ${label} ${pdf}${terms}로 표시되어 있습니다.\n`+question;
}

function consultation(item, title) {
  // Guidance always belongs to the inspected product, even while viewing another disclosure.
  const product = desk.audit?.products?.[0];
  let message;
  if (item.group !== '거래 조건') {
    message = noticeGuidance[title];
  } else if (title.endsWith('금리')) {
    message = rateGuidance(item, title, product);
  } else {
    const period = title === '가입기간';
    const question = period ? noticeGuidance[title] :
      '생각하고 계신 금액을 알려주시겠어요? 해당 금액으로 가입하실 수 있는지, 납입 횟수나 한도에 별도 조건이 있는지도 확인해 드리겠습니다.';
    const [web, pdf] = item.values.map(format);
    if (item.state === '일치' && web === pdf) {
      message = `홈페이지와 상품설명서에 안내된 ${title}은 ${web}입니다.`;
    } else if (['불일치','표기 차이'].includes(item.state)) {
      message = `${title}은 홈페이지와 상품설명서에 각각 ${web}, ${pdf}${pdf.endsWith('개월') || pdf.endsWith('제') ? '로' : '으로'} 안내되어 있습니다.`;
    } else {
      message = `${title}은 현재 자료만으로 정확히 확인하기 어렵습니다.`;
    }
    message += '\n'+question;
  }
  return '고객님, '+(message || `${title}에 대해 궁금하신 점을 말씀해 주시겠어요? 고객님의 가입 조건을 확인하고 자세히 설명해 드리겠습니다.`);
}

function webKey(name) {
  if (name.includes('가입금액')) return 'amount';
  if (name.includes('가입기간')) return 'period';
  if (name.includes('우대')) return 'bonus';
  if (name.includes('약정')) return 'contract';
  if (name.includes('최고')) return 'max';
  if (name.includes('기본')) return 'base';
}

function noticeSource(item) {
  if (item.group !== '거래 조건') return version?.noticeSources?.[item.name];
}
function captureSection(item) {
  const notice = noticeSource(item);
  if (notice) return notice.section;
  return item.section || (item.name.includes('가입') ? 'info' : /약정|우대/.test(item.name) ? 'rates' : 'top');
}

function locateCapture() {
  const mark = $('webMark'), paper = $('webPaper');
  if (mark.hidden || !paper.clientWidth) return;
  const region = mark.parentElement;
  paper.scrollTop = region.offsetTop + mark.offsetTop - paper.clientHeight * .42;
  const centered = mark.offsetLeft + (mark.offsetWidth - paper.clientWidth) / 2;
  paper.scrollLeft = mark.offsetWidth > paper.clientWidth ? 0 : centered + $('snapshotLink').offsetLeft;
}

function fullMark(section, key) {
  const box = version.webMarks?.[section]?.[key];
  const frame = version.fullRegions?.[section];
  if (!box || !frame) return version.webMarks?.full?.[key];
  return {x:frame.x+box.x*frame.w, y:frame.y+box.y*frame.h, w:box.w*frame.w, h:box.h*frame.h};
}

function markCapture() {
  const mark = $('webMark');
  const key = noticeSource(selected)?.key || webKey(selected.name);
  const section = captureSection(selected);
  const regions = Array.from($('snapshotLink').children);
  const region = regions.find(el => el.dataset.shot === 'full' || el.dataset.shot === section);
  const area = region?.dataset.shot === 'full' ? fullMark(section,key) : version.webMarks?.[section]?.[key];
  mark.hidden = $('webLocate').disabled = !area || !region;
  if (selected.group !== '거래 조건' || mark.hidden)
    text('note', mark.hidden ? '전체 캡처에서 해당 문구의 위치를 찾지 못했습니다.' : '');
  if (mark.hidden) return;
  region.append(mark);
  mark.classList.toggle('endLabel', key === 'max');
  mark.style.left = area.x * 100 + '%';
  mark.style.top = (area.y + area.h / 2) * 100 + '%';
  mark.style.width = area.w * 100 + '%';
  mark.style.height = area.h * 100 + '%';
  mark.setAttribute('aria-label', itemTitle(selected.name) + ' 이미지 인식 위치');
}
$('webLocate').onclick = locateCapture;
new ResizeObserver(locateCapture).observe($('snapshotLink'));

function zoomCapture(amount) {
  webZoom = amount;
  $('smaller').disabled = amount <= zoomLevels[0];
  $('larger').disabled = amount >= zoomLevels.at(-1);
  $('snapshotLink').style.width = amount+'%';
  locateCapture();
  text('magnification', amount+'%');
}

const captureClock = new Intl.DateTimeFormat('sv-SE', {
  timeZone:'Asia/Seoul', year:'numeric', month:'2-digit', day:'2-digit',
  hour:'2-digit', minute:'2-digit', second:'2-digit', hourCycle:'h23'
});

function showCaptureTime(value) {
  const stamp = $('captureTime');
  const ms = Date.parse(value);
  stamp.hidden = !Number.isFinite(ms);
  if (stamp.hidden) {
    stamp.removeAttribute('datetime');
    stamp.textContent = '';
    return;
  }
  stamp.dateTime = new Date(ms).toISOString();
  stamp.textContent = captureClock.format(ms);
}

let displayedCapture;
function clearCapture() {
  displayedCapture = null;
  showCaptureTime(null);
  $('webMark').hidden = true;
  $('snapshotLink').replaceChildren($('webMark'));
}

function showCapture() {
  const paper = $('webPaper'), link = $('snapshotLink');
  if (displayedCapture !== version) {
    clearCapture();
    displayedCapture = version;
    showCaptureTime(version.captured);
    const src = key => desk.audit.images[version.shots[key]];
    // Historical full screenshots had closed panels. Show their saved open
    // sections in a single continuous view without altering the originals.
    const sections = ['top','info','rates','maturity','early','links','history'].filter(src);
    const legacy = (!version.fullExpanded || !src('full')) && sections.length > 0;
    const keys = legacy ? sections : ['full'].filter(src);
    $('legacyShots').hidden = !legacy;
    $('noCapture').hidden = !!keys.length;
    paper.hidden = !keys.length;
    keys.forEach((key,index) => {
      const region = document.createElement('span');
      region.dataset.shot = key;
      const img = new Image();
      if (!index) img.id = 'snapshot';
      img.alt = index ? '' : version.id+' 홈페이지 전체 캡처';
      img.onload = () => {
        if (!region.isConnected || $('webMark').hidden) return;
        locateCapture();
        descriptionView.position();
      };
      img.onerror = () => {
        if (!region.isConnected) return;
        $('noCapture').hidden = false;
        if (region.contains($('webMark'))) $('webMark').hidden = $('webLocate').disabled = true;
      };
      region.append(img);
      link.append(region);
      img.src = src(key);
    });
    zoomCapture(100);
  }
  paper.scrollTo(0,0);
  markCapture();
  locateCapture();
}
$('smaller').onclick = () => zoomCapture(zoomStep(webZoom,-1));
$('larger').onclick = () => zoomCapture(zoomStep(webZoom,1));

function productURL(row) {
  try {
    const url = new URL(row.url);
    if (url.origin === 'https://m.knbank.co.kr' && url.pathname === '/ib20/mnu/MBWSFM020101000' &&
        url.searchParams.get('fnc_prd_no') === row.id) return url.href;
  } catch { /* No public URL in older captures. */ }
  return null;
}

function showSourceNumbers(products, captured) {
  const primary = products[0];
  text('homeNumber', captured ? '상품번호 '+primary.id : '');
  for (const type of ['description','terms']) {
    const file = primary?.files?.[type];
    const ids = file && !primary.unverified?.includes(type) ? products
      .filter(p => p.files?.[type] === file && !p.unverified?.includes(type))
      .map(p => p.id) : [];
    text(type+'Number', ids.length ? (ids.length > 1 ? '공통 상품번호 ' : '상품번호 ')+ids.join(' · ') : '');
  }
}

function disclosureSection(product, index) {
  const section = $('disclosure').content.firstElementChild.cloneNode(true);
  const write = (name, value) => { section.querySelector('.'+name).textContent = value; };
  section.querySelector('h3').textContent = (index ? '같은 이름의 상품 · ' : '선택한 상품 · ')+product.id;
  const f = product.fields;
  write('dates', '홈페이지 제·개정 '+(f.webRevision || '미확인')+' · 설명서 작성 '+(f.edition || '미확인'));
  write('effective', '특약 제·개정 '+(f.revision || '미확인')+' · 시행 '+(f.effective || '미확인')+' · 기존 가입자 '+(f.existing || '미확인'));
  const change = product.differences?.length ? ['점검 대상과 다른 항목 · '+product.differences.map(itemTitle).join(', ')] : [];
  write('auditWarnings', [...(index ? [] : desk.audit.errors),...product.warnings,...change].join('\n').replaceAll('상단 기본과 표 약정의 차이','기본금리와 약정금리의 차이'));
  write('rateTerm', f.months ? f.months+'개월' : f.balance ? '잔액 기준' : '기간 미확인');
  const rows = section.querySelector('.auditRows');
  for (const check of product.checks) {
    const row = rows.insertRow();
    if (check.status !== '수치 동일') row.className = 'flag';
    const rider = /우대/.test(check.label) ? check.terms : '—';
    for (const value of [itemTitle(check.label), check.web, check.pdf, rider, check.status])
      row.insertCell().textContent = value || '미확인';
  }
  return section;
}

function showDisclosure() {
  const audit = desk.audit;
  version = audit.products[0];
  const f = version.fields;
  const alerts = [...audit.errors, ...version.warnings.filter(message=>/오류|실패|누락|불일치/.test(message))];
  text('difference', alerts.join(' '));
  const url = productURL(version);
  for (const link of [$('homeLink'), $('snapshotLink')]) {
    if (url) {
      link.href = url;
      link.title = '경남은행 상품 페이지 열기 · '+version.id+' (새 창)';
    } else {
      link.removeAttribute('href');
      link.removeAttribute('title');
    }
  }
  $('homeLink').hidden = !url;
  text('sourceTitle', (url ? ' ' : '홈페이지 ')+'캡처');
  text('note', '기본이율 기준 '+(f.basis || '미확인')+' · 개인별 적용금리는 확정할 수 없습니다.');
  showCapture();
  descriptionView.load(version);
  termsView.load(version);
}

function showSources(item, condition) {
  const captured = !!desk.audit?.products?.[0]?.shots && Object.keys(desk.audit.products[0].shots).length > 0;
  if ($('audit').open) $('audit').close();
  showSourceNumbers(desk.audit?.products || [], captured);
  $('sourceOptions').hidden = !captured || !condition;
  text('difference', '');
  $('captures').hidden = !captured;
  $('noticeScope').hidden = condition || !captured;
  version = null;
  $('webRows').hidden = !condition || captured;
  $('extracts').hidden = condition;
  $('extracts').open = !condition && !captured;
  if (!condition) {
    for (const [index, id] of ['excerpt', 'recognized'].entries()) {
      text(id, item.excerpts[index].replace(/[\uE000-\uF8FF]/g, '').trim() || '검색 조건을 충족하는 문구를 찾지 못했습니다.');
    }
  }
  if (captured) {
    showDisclosure();
    return;
  }
  clearCapture();
  $('homeLink').hidden = true;
  $('homeLink').removeAttribute('href');
  $('snapshotLink').removeAttribute('href');
  const original = desk.audit?.products?.[0];
  descriptionView.load(original);
  termsView.load(original);
  text('sourceTitle', condition ? '홈페이지 발췌 · ' + desk.date + ' 조회' : '본문과 이미지 인식 결과');
  text('note', item.note);
  if (condition) {
    const rows = $('webRows');
    rows.replaceChildren();
    const hint = document.createElement('p');
    hint.textContent = '이 점검에는 원문 캡처가 없어 저장된 발췌를 표시합니다.';
    rows.append(hint);
    const groups = [
      ['상품 상단', ['기본금리 · 상단', '최고금리']],
      ['금리표 · 적용이율', ['약정금리 · 표','우대금리']],
      ['가입 조건', ['가입기간','최소 가입금액','최대 가입금액']]
    ];
    if (groups[2][1].includes(item.name)) groups.unshift(groups.pop());
    for (const [group, names] of groups) {
      const heading = document.createElement('h4');
      heading.textContent = group;
      rows.append(heading);
      for (const name of names) {
        const entry = desk.items.find(x => x.group === item.group && x.name === name);
        if (!entry) continue;
        const row = document.createElement('div'), value = document.createElement('b');
        row.className = 'sourceRow';
        row.setAttribute('aria-current', String(entry === item));
        const [extract] = entry.excerpts;
        const term = extract.match(/(\d+개월)/)?.[1];
        let title = name.split(' · ')[0];
        if (term && extract.includes('세전')) title += ' · 세전, ' + term;
        if (extract.includes('만기지급식')) title += ' · 만기지급식' + (term ? ', ' + term : '');
        if (extract.includes('거래감사')) title += ' · 거래 감사 특별금리';
        value.textContent = format(entry.values[0]);
        row.append(title, value);
        rows.append(row);
        if (extract.includes('중도해지시우대이율은제공되지않습니다')) {
          const hint = document.createElement('p');
          hint.textContent = '중도해지 시 우대이율은 제공되지 않습니다.';
          rows.append(hint);
        }
      }
    }
  } else {
    text('sourceTitle', '홈페이지 캡처');
    text('note', '이 점검에는 저장된 홈페이지 캡처가 없습니다.');
  }
}

function renderPhrase(script) {
  const phrase = $('phrase');
  phrase.replaceChildren();
  let start = 0;
  for (const match of script.matchAll(/\d{4}-\d{2}-\d{2}|\d+(?:,\d{3})*(?:\.\d+)?(?:%p?|개월|년제|(?:백만|억|만|천)?원)?/g)) {
    const number = document.createElement('strong');
    number.textContent = match[0];
    phrase.append(script.slice(start, match.index), number);
    start = match.index + match[0].length;
  }
  phrase.append(script.slice(start));
}

// Both product views share one set of filters, copy and mail controls.
const layout = document.querySelector('#desk .layout');
const toolbar = document.querySelector('#desk .toolbar');
function placeDesk() {
  (deposit ? toolbar : $('publicProgress')).after($('requestInfo'));
  (deposit ? $('rerun') : $('publicRun')).after($('notify'));
  if (deposit) $('requestInfo').after(layout);
  else $('publicChecks').append(layout);
  $('evidence').hidden = !deposit;
  $('publicEvidence').hidden = deposit;
  label('matched', deposit ? '정확히 일치' : '점검 완료');
  label('context', deposit ? '의미 일치' : '전체');
}

function displayName(item) {
  if (!desk.public) return itemTitle(item.name);
  return item.name === '최근6개월수익률' ? '최근 6개월 수익률' : item.name;
}

function select(item, move = false) {
  selected = item;
  const condition = item.group === '거래 조건';
  for (const row of $('list').querySelectorAll('button')) {
    row.setAttribute('aria-current', String(row.value === String(desk.items.indexOf(item))));
  }
  const title = displayName(item);
  text('item', title);
  setBadge($('tag'), item);
  renderPhrase(desk.public ? item.script : consultation(item, title));
  text('feedback', '');
  if (desk.public) {
    text('publicBasis',item.why);
    text('publicWeb',item.values[0] || '공시 발췌 없음');
    text('publicDoc',item.values[1] || '첨부 발췌 없음');
  } else showSources(item, condition);
  if (move) {
    if (matchMedia('(max-width:820px)').matches) {
      $('item').focus({preventScroll:true});
      $('item').scrollIntoView({block:'start'});
    }
  }
}
const filters = ['pending', 'matched', 'context'];
function category(item) {
  if (item.pending) return 'pending';
  return desk.public || item.state === '일치' ? 'matched' : 'context';
}

function setBadge(badge, item) {
  const mode = category(item);
  badge.className = item.pending ? 'tag review' : 'tag ' + mode;
  // Older inspections can still carry the previous display labels.
  badge.textContent = desk.public || item.pending ? item.label : $(mode).querySelector('span').textContent;
}

function itemsFor(mode) {
  if (desk.public && mode === 'context') return desk.items;
  return desk.items.filter(item => category(item) === mode);
}

function showItems() {
  for (const id of filters) {
    const count = itemsFor(id).length;
    $(id).querySelector('b').textContent = count;
    $(id).disabled = !count;
  }
  selected = desk.public && (reviews()[0] || desk.items.find(item=>item.name==='투자등급'));
  if (desk.items.length) filter(desk.public ? 'context' : filters.find(id => !$(id).disabled));
}

function filter(mode) {
  const items = itemsFor(mode);
  for (const id of filters) active(id, mode === id);
  $('list').replaceChildren();
  let group;
  for (const item of items) {
    if (group !== item.group) {
      group = item.group;
      const title = document.createElement('h3');
      title.textContent = group;
      $('list').append(title);
    }
    const row = document.createElement('button'), tag = document.createElement('span');
    setBadge(tag, item);
    row.value = desk.items.indexOf(item);
    row.append(displayName(item), tag);
    row.onclick = () => select(item, true);
    $('list').append(row);
  }
  select(items.includes(selected) ? selected : items[0]);
  const list = $('list'), current = list.querySelector('[aria-current=true]');
  list.scrollTop = current.offsetTop - list.offsetTop - list.clientHeight / 2;
}
for (const id of filters) $(id).onclick = () => filter(id);
$('copy').onclick = async () => {
  const item = selected;
  try {
    await navigator.clipboard.writeText($('phrase').textContent);
    if (item === selected) text('feedback', '안내 문구를 복사했습니다.');
  } catch {
    if (item !== selected) return;
    getSelection().selectAllChildren($('phrase'));
    text('feedback', '선택한 문구를 복사해 주세요. (⌘C 또는 Ctrl+C)');
  }
};

$('showAudit').onclick = () => {
  $('disclosures').replaceChildren(...desk.audit.products.map(disclosureSection));
  $('disclosures').scrollTop = 0;
  $('audit').showModal();
};
for (const dialog of [mail, ops, $('audit')]) {
  dialog.querySelectorAll('.close').forEach(button => button.onclick = () => dialog.close());
  const outside = event => {
    const r = dialog.getBoundingClientRect();
    return event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom;
  };
  let backdrop = false;
  dialog.onpointerdown = event => { backdrop = outside(event); };
  dialog.onclick = event => { if (backdrop && outside(event)) dialog.close(); };
}
function clearMail() {
  if (mail.open) mail.close();
  for (const id of ['draft','report']) $(id).removeAttribute('href');
  for (const id of ['subject','body','recipient','sender','csv','report','notice']) text(id,'');
}
mail.addEventListener('close', () => { if (!mail.open) clearMail(); });

function renderMail() {
  const m = desk.mail;
  const locked = blocked() || !['idle', 'failed'].includes(state.delivery) || !!m.error;
  $('send').hidden = ['sent', 'unknown'].includes(state.delivery);
  $('send').disabled = locked || !m.ready;
  $('draft').hidden = locked;
  $('draft').classList.toggle('primary', !m.ready);
  const notices = {
    sending:'메일을 보내고 있습니다.',
    sent:'메일 서버가 발송 요청을 접수했습니다.',
    unknown:'접수 여부를 확인할 수 없습니다. 중복 발송을 막기 위해 재전송을 중지했습니다. 담당자에게 수신 여부를 확인하세요.',
    failed:'발송에 실패했습니다. 메일 설정을 확인한 뒤 다시 시도하거나 초안을 저장하세요.'
  };
  const normal = m.ready ? (reviews().length ? '확인 필요 항목 전체를 한 통의 메일로 보냅니다.' : '선택한 상품의 전체 점검 결과를 공유합니다.') :
    '메일 서버 또는 발신·수신 주소 설정이 필요합니다. 첨부가 포함된 초안(.eml)을 저장해 메일 앱에서 보낼 수 있습니다.';
  text('notice', !online ? '연결이 끊겼습니다. 복구 후 발송 상태를 확인하세요.' :
    posting ? '메일을 보내고 있습니다.' : blocked() ? '현재 이 결과로는 발송할 수 없습니다. 최신 점검을 확인하세요.' :
    m.error || notices[state.delivery] || (requestError ? '발송 결과를 확인하지 못했습니다. 점검 상태와 첨부 보고서를 확인하세요.' : normal));
}
$('notify').onclick = () => {
  if (!canNotify() || $('notify').disabled) return;
  const m = desk.mail;
  $('sender').hidden = $('from').hidden = !m.sender;
  text('sender', m.sender);
  text('recipient', m.to || '상품 담당자 · 메일 앱에서 주소 입력');
  text('subject', m.subject);
  text('body', m.body);
  $('fileLabel').hidden = $('files').hidden = !!m.error;
  if (!m.error) {
    text('csv', m.attachments[0]);
    text('report', m.attachments[1] + ' ↗');
    $('report').href = '/report/' + encodeURIComponent(desk.id);
    $('draft').href = '/draft/' + encodeURIComponent(desk.id);
  }
  renderMail();
  mail.showModal();
  mail.querySelector('.letter').scrollTop = 0;
};
$('send').onclick = async () => {
  if (blocked() || !desk.mail?.ready || $('send').disabled) return;
  const inspection = desk.id;
  posting = true;
  requestError = false;
  renderMail();
  $('publicRun').disabled = $('rerun').disabled = true;
  try {
    const response = await fetch('/api/send', {method:'POST', headers:{'X-Run':'1','X-Inspection':encodeURIComponent(inspection)}});
    if (!response.ok && response.status !== 502) throw Error();
  } catch {
    requestError = desk?.id === inspection;
  } finally {
    posting = false;
    await poll();
  }
};

const opsTabs = ['flow','overview','rules','runs','logs'];
let opsTab = 'flow', scope = 'all', lastOps, refreshOps;
const duration = value => value >= 60 ? Math.floor(value/60)+'분 '+Math.round(value%60)+'초' : Math.round(value)+'초';
const matchesScope = {
  all: () => true,
  ok: row => row.state==='ok',
  review: row => row.state==='review',
  failed: row => row.state==='failed',
  diff: row => row.issues.some(v => /금리 차이|상단 기본과 표 약정의 차이| · 차이$|수치 확인 필요/.test(v)),
  docs: row => row.public ? row.group!=='퇴직연금 원리금보장' && (!row.files.length || row.issues.some(v=>v.startsWith('설명서'))) : row.files.length<2 || row.issues.some(v=>v.includes('표제'))
};
function priority(row) {
  return matchesScope.failed(row) ? 0 : matchesScope.diff(row) ? 1 : matchesScope.docs(row) ? 2 : 3;
}
function node(tag, value, className) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.textContent = value;
  return el;
}
function renderQueue() {
  if (!lastOps) return;
  const rows = Object.values(lastOps.rows);
  const query = searchKey($('opsQuery').value);
  for (const button of $('totals').children) {
    const name = button.dataset.scope;
    button.setAttribute('aria-pressed',String(scope===name));
    button.querySelector('b').textContent = rows.filter(matchesScope[name]).length;
  }
  const list = rows.filter(row=>matchesScope[scope](row) && searchKey(row.name+row.id+(row.group||'예금')).includes(query));
  list.sort((a,b)=>priority(a)-priority(b));
  text('queueLabel','최신 결과 · '+list.length+'건');
  text('noJobs',list.length ? '' : rows.length ? '해당 조건의 상품이 없습니다.' : '첫 점검 결과를 기다리고 있습니다.');
  const entries = list.map(row => {
    const line = node('div','','caseRow');
    line.setAttribute('role','listitem');
    const title = node('div','');
    title.append(node('strong',row.name),node('small',row.public ? row.group+' · '+row.id : row.id+' · 캡처 '+row.shots+'장'));
    const detail = node('div','');
    const issue = priority(row);
    const badge = ['기술 실패',row.public?'수치 검토':'금리 차이','첨부 확인','조건 검토'][issue];
    const reason = row.errors[0] || (issue===2 && !row.public ? row.issues.find(v=>/링크|표제|후보/.test(v)) : row.issues[0]);
    detail.append(node('span',row.state==='ok'?'완료':badge,'tag '+(issue===0?'fault':row.state==='ok'?'':'review')),
      node('span',reason?.replace(/^금리 차이 · /,'') || '검토 항목 없음'));
    detail.append(node('small',(issue===0 ? '최근 성공 '+(row.lastSuccess||'없음') : row.completed)+
      ' · '+(row.held||0)+'건 확인 필요'));
    const action = node('button',issue===0?'재시도':'원문 대조');
    action.disabled = !chooseProduct || (issue===0 && !!lastOps.active && !lastOps.active.interrupted);
    action.onclick = async () => {
      if (issue===0) {
        action.disabled = true;
        try {
          const response = await fetch('/api/deposits',{method:'POST',headers:{'X-Run':'1','X-Product':encodeURIComponent(row.id)}});
          if (!response.ok) throw Error();
          text('hint',row.name+' 재시도를 요청했습니다.');
          await loadOps('overview',true);
        } catch {
          action.disabled = false;
          text('hint','재시도 요청 실패 · 다른 점검이 실행 중인지 확인하세요.');
        }
        return;
      }
      ops.close();
      await chooseProduct(row.id);
      if (productId!==row.id || !desk) return;
      if (row.public) {
        $('publicRun').focus();
        $('other').scrollIntoView({block:'start'});
        return;
      }
      selected = desk.items.find(item=>item.group==='거래 조건' && item.pending) || desk.items[0];
      filter(category(selected));
      $('evidenceTitle').focus({preventScroll:true});
      $('evidence').scrollIntoView({block:'start'});
    };
    line.append(title,detail,action);
    return line;
  });
  $('queue').replaceChildren(...entries);
}
function overview(data,refresh) {
  const {scheduled,full,now,active:job} = data;
  const today = now.slice(0,10);
  const scheduledToday = scheduled?.started.startsWith(today);
  const due = now.slice(11,16)>='04:00';
  const daily = job?.trigger==='정기' && !job.interrupted ? '정기 실행 중' :
    scheduledToday ? '오늘 '+scheduled.started.slice(11,16)+' '+scheduled.state : due ? '오늘 정기 기록 없음' : '오늘 정기 실행 전';
  text('planned',[data.schedule,data.nextRun?'다음 '+data.nextRun:'',daily,data.robotJob].filter(Boolean).join(' · '));
  if (job) {
    const p = job.progress;
    text('recent',job.trigger+' 점검 '+(job.interrupted?'중단':'중')+' · '+(p.step||'준비'));
    const elapsed = Math.max(0,Math.floor(Date.now()/1000-job.start));
    text('runtime',[p.name,p.detail,p.total ? p.done+' / '+p.total+'건 수집 · 남은 '+(p.total-p.done)+'건' : '',duration(elapsed)+' 경과'].filter(Boolean).join(' · '));
  } else {
    text('recent',full?'최근 전수 점검 '+full.state+' · '+full.trigger:'전수 점검 기록 없음');
    text('runtime',full ? full.started+' ~ '+full.completed.slice(11)+' · '+duration(full.duration) : '전체 상품 점검을 실행하면 이곳에 표시됩니다.');
  }
  const last = data.history[0];
  const issues = [...new Set([...(last?.errors||[]),...(full?.errors||[]),...(scheduledToday?scheduled.errors:[])])];
  if (job?.interrupted) issues.unshift('점검 프로세스가 중단되었습니다. 실행 로그를 확인하세요.');
  text('jobIssue',issues.join(' · '));
  const rows = Object.values(data.rows);
  const count = type=>rows.filter(r=>r.files.includes(type)).length;
  text('coverage','상품별 최신 원문 · 예금 캡처 '+rows.reduce((n,r)=>n+r.shots,0)+'장 · 설명서 등 PDF '+count('description')+'건 · 특약 '+count('terms')+'건 · 비교용 번호 제외');
  const changed = !refresh || lastOps?.history[0]?.id!==last?.id || lastOps?.active?.id!==job?.id;
  lastOps = data;
  if (changed) renderQueue();
}
async function loadOps(tab,refresh=false) {
  const request = ++opsRequest;
  opsTab = tab;
  for (const id of opsTabs) active(id,tab===id);
  $('monitoring').hidden = tab!=='overview';
  $('flowPane').hidden = tab!=='flow';
  $('rulesPane').hidden = tab!=='rules';
  $('logTools').hidden = $('log').hidden = tab!=='logs';
  $('history').hidden = tab!=='runs';
  if (!refresh) text('hint','불러오는 중…');
  try {
    if (tab==='flow' || tab==='rules') {
      text('hint','');
      if (tab==='rules') renderRules();
      else await updateFlow();
      return;
    }
    if (tab==='logs') {
      $('logTools').hidden = legacy;
      const primary = legacy || $('logSource').value==='desk';
      const data = await read(primary?'/api/log':'/api/deposit-log');
      if (request!==opsRequest || !ops.open) return;
      const panel = $('log');
      const follow = !refresh || panel.scrollHeight-panel.scrollTop-panel.clientHeight<30;
      text('hint',primary?'다시 ON 정밀 점검':'상품 점검의 최근 실행 로그 · 최대 300줄');
      text('log',data.join('\n')||'아직 기록된 로그가 없습니다.');
      if (follow) panel.scrollTop = panel.scrollHeight;
      return;
    }
    const data = legacy ? {history:[]} : await read('/api/operations');
    if (request!==opsRequest || !ops.open) return;
    if (tab==='overview') {
      text('hint','');
      overview(data,refresh);
    } else {
      const single = await read('/api/history');
      if (request!==opsRequest || !ops.open) return;
      const history = [...data.history,...single.map(r=>({
        started:r.started.slice(0,19).replace('T',' '),duration:r.duration_ms/1000,
        trigger:'정밀',selected:enabledProduct,total:1,failed:r.success?0:1,state:r.success?'완료':'실패',
        id:'웹 '+r.id,errors:r.error?[r.error]:[],counts:'거래 '+(r.conditions??'—')+' · 필수 '+(r.notices??'—')+' · 재검토 '+(r.rechecks??'—')
      }))].sort((a,b)=>b.started.localeCompare(a.started));
      $('records').replaceChildren(...history.map(r=>{
        const row = document.createElement('tr');
        if (r.state.includes('실패')) row.className='failed';
        for (const value of [r.started,r.trigger+' · '+(r.selected||'전체'),r.state,duration(r.duration),
          r.total??'—',r.failed??'—',[r.id.slice(0,10),r.counts,...r.errors].filter(Boolean).join(' · ')])
          row.insertCell().textContent = value;
        return row;
      }));
      text('hint',history.length?'최근 상품 점검 30회와 다시 ON 정밀 점검 20회까지 표시합니다.':'아직 실행 이력이 없습니다.');
    }
  } catch {
    if (request!==opsRequest) return;
    $('monitoring').hidden = true;
    $(tab==='logs'?'log':'records').replaceChildren();
    text('hint','운영 정보를 불러오지 못했습니다. 새로고침으로 다시 시도하세요.');
  }
}
$('opsButton').onclick = () => {
  ops.showModal();
  monitorFlow();
  $('flow').hidden = $('overview').hidden = $('rules').hidden = legacy;
  const tab = legacy?'runs':'flow';
  loadOps(tab);
  $(tab).focus();
  refreshOps = setInterval(()=>{if (opsTab!=='flow' && opsTab!=='rules') loadOps(opsTab,true);},5000);
};
ops.onclose = () => { stopFlow(); clearInterval(refreshOps); ++opsRequest; };
for (const tab of opsTabs) $(tab).onclick = () => loadOps(tab);
$('logSource').onchange = () => loadOps('logs');
$('reload').onclick = () => {
  if (targetList.disabled && !legacy) loadTargets();
  loadOps(opsTab);
};
$('opsQuery').oninput = renderQueue;
for (const button of $('totals').children) button.onclick = () => {
  scope = button.dataset.scope;
  renderQueue();
};

function displayPublic(s,prev,disabled) {
  const report = desk?.public;
  $('publicRun').disabled = disabled;
  label('publicRun',s.running ? '점검 중…' : s.failed || report ? '다시 점검' : '점검 실행');
  const previous = s.failed && report && !report.errors.length;
  text('reference',productId+(report ? ' · '+(previous?'직전 성공 ':'')+s.completed : ''));
  text('publicProgress',s.running ? s.message : s.busy ? '다른 상품 점검 중' :
    report || s.failed ? '' : '점검 실행을 누르면 최신 공시를 수집하고 상품별 항목을 확인합니다.');
  $('publicReport').hidden = !report;
  if (!report || prev?.inspection===s.inspection) return;
  for (const [id,url] of [['publicSource',report.url],['publicPdf',report.pdfUrl]]) {
    $(id).hidden = !url;
    if (url) $(id).href = url;
    else $(id).removeAttribute('href');
  }
  const count = reviews().length;
  const prefix = report.errors.length ? '일부 자료 미확인' : '자동 점검 결과';
  text('publicHeading',prefix+' · '+report.checks.length+'항목'+(count?' 중 '+count+'건 확인 필요':''));
  const pdf = report.pdfUrl ? report.filename+' · '+report.pageCount+'쪽'+
    (report.ocr.length?' · 이미지 인식 '+report.ocr.join(', ')+'쪽':'') : '';
  const notes = [pdf];
  if (report.checks.some(c=>c.status==='공시 확인')) notes.push('공시 확인 항목은 은행 홈페이지에서만 확인했습니다.');
  if (report.checks.some(c=>c.status==='양쪽 기재' || c.status.includes('수치'))) {
    notes.push('두 자료에서 찾은 문구와 수치는 적용 조건까지 같은지 확인해 주세요.');
  }
  if (report.group==='펀드') notes.push('문구 확인은 설명서에 해당 표현이 있다는 뜻입니다.');
  if (report.group==='퇴직연금 원리금보장') notes.push('공시 적용기간과 만기별 금리 기재 여부를 점검했습니다.');
  text('publicNote',notes.filter(Boolean).join('\n'));
  $('publicChecks').hidden = !desk.items.length;
  showItems();
}

function display(s) {
  const prev = state;
  state = s;
  online = true;
  const disabled = s.running || s.busy || posting || s.delivery === 'sending';
  $('run').disabled = $('rerun').disabled = disabled;
  showProduct();
  alertUser(s.failed && !s.running ? '점검 오류 · ' + (s.error || '') + ' ' +
    (desk && !desk.public?.errors.length ? '직전 성공 결과를 표시합니다. ' : '') + '다시 점검하거나 RPA 담당자에게 문의하세요.' : '');
  text('warning', s.historyWarning);
  const stage = s.message.includes('UiPath') ? '공식 자료를 수집하고 있습니다.' : s.message;
  if (ops.open && opsTab!=='flow' && opsTab!=='rules' && (s.running || prev?.running || prev?.inspection !== s.inspection)) loadOps(opsTab, true);
  $('notify').hidden = !canNotify();
  $('notify').disabled = s.running || s.failed;
  $('notify').title = s.running ? '점검이 끝나면 안내할 수 있습니다.' : s.failed ? '다시 점검한 후 안내할 수 있습니다.' : '';
  label('notify', ({sending:'메일 발송 중…',sent:'발송 내역 보기',unknown:'발송 상태 확인'})[s.delivery] || '담당자에게 안내');
  text('requestInfo', s.running || s.failed ? '' : ({sent:'담당자 메일을 서버가 접수했습니다.',
    unknown:'메일 접수 여부를 담당자에게 확인하세요.',failed:'담당자 메일 발송에 실패했습니다.'})[s.delivery] || '');
  if (mail.open) renderMail();
  if (!deposit) return displayPublic(s,prev,disabled);
  if (!desk) {
    label('run', s.running ? '점검 중…' : s.failed ? '다시 점검' : '점검 실행');
    text('progress', s.running ? stage : s.busy ? '다른 상품 점검 중' : '');
    return;
  }
  if (prev?.inspection !== s.inspection) showItems();
  text('stamp', (s.failed || s.running ? '직전 완료 ' : '') + s.completed);
  text('state', s.running ? stage : s.failed ? '이전 결과' : '점검 완료');
  $('state').className = s.running ? 'busy' : s.failed ? 'old' : '';
  label('rerun', s.running ? '점검 중…' : '다시 점검');

}
async function poll() {
  clearTimeout(timer);
  const seq = ++generation;
  try {
    const s = await read(productId===enabledProduct ? '/api/status' : endpoint());
    if (seq !== generation) return;
    if (productId===enabledProduct) legacy = !s.deposits;
    if (s.inspection !== (desk?.id || '')) {
      const next = s.inspection ? await read(s.batch ? endpoint()+'/desk' : '/api/desk') : null;
      if (seq !== generation) return;
      if (next && next.id !== s.inspection) return;
      clearMail();
      if ($('audit').open) $('audit').close();
      desk = next;
      requestError = false;
    }
    display(s);
  } catch {
    if (seq !== generation) return;
    online = false;
    alertUser('서비스 연결이 끊겼습니다. 자동으로 다시 연결합니다.');
    $('publicRun').disabled = $('run').disabled = $('rerun').disabled = $('notify').disabled = true;
    if (mail.open) renderMail();
  } finally {
    if (seq === generation) timer = setTimeout(poll, state?.running || state?.delivery === 'sending' ? 850 : 3000);
  }
}
$('publicRun').onclick = $('run').onclick = $('rerun').onclick = async () => {
  const target = productId;
  $('publicRun').disabled = $('run').disabled = $('rerun').disabled = $('notify').disabled = true;
  clearTimeout(timer);
  ++generation;
  try {
    const response = await fetch(target===enabledProduct ? '/api/run' : '/api/deposits',
      {method:'POST', headers:{'X-Run':'1','X-Product':encodeURIComponent(target)}});
    if (target!==productId) return;
    if (!response.ok && response.status !== 409) throw Error();
  } catch {
    if (target!==productId) return;
    alertUser('점검을 요청하지 못했습니다. 연결을 확인하세요.');
    timer = setTimeout(poll, 3000);
    return;
  }
  await poll();
};
loadProducts();
poll();
