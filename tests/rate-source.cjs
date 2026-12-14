// Read a completed local inspection without submitting a new check or sending mail.
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {readFile} = require('node:fs/promises');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({reducedMotion:'reduce'});
    const base = process.env.BASE || 'http://127.0.0.1:8767/';
    await page.route('**/*', route => route.request().method() === 'GET' ? route.continue() : route.abort());
    const desk = await require('./precise-status.cjs')(page,base);
    await page.goto(base);
    await page.waitForSelector('#list button');
    assert.equal((await page.innerText('#source')).trim(), '홈페이지 ↗ 캡처');
    assert.equal(await page.textContent('#deskNumber'),'0000211861');
    const title = await page.locator('#desk h1').boundingBox();
    const code = await page.locator('#deskNumber').boundingBox();
    assert(code.x >= title.x + title.width && code.y < title.y + title.height);
    const checkSourceColor = async selector => {
      await page.mouse.move(0,0);
      const link = page.locator(selector).first();
      assert.equal(await link.evaluate(el=>getComputedStyle(el).color),'rgb(215, 25, 31)');
      assert.equal(await link.evaluate(el=>getComputedStyle(el).textDecorationLine),'underline');
    };
    await checkSourceColor('#homeLink');
    const phrase = () => page.textContent('#phrase');
    const capture = page.locator('#snapshot');
    const audit = desk.audit;
    assert(audit && audit.products.length >= 2);
    assert.deepEqual(audit.products.slice(0,2).map(row=>row.id),['0000211861','0000211992']);
    const [original, alternate] = audit.products;
    assert.equal(original.fields.existing,'미적용');
    assert.equal(original.fields.effective,'2026-08-06');
    assert.equal(original.fields.revision,'2026-08-06');
    assert.match(alternate.warnings.join(' '),/2026.08.00/);
    const errors = [];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('popup',()=>errors.push('unexpected new window'));
    const checkImage = async (id, src) => {
      const img = page.locator(id);
      await img.evaluate(el=>el.decode());
      assert(await img.isVisible());
      assert.equal(await img.getAttribute('src')===src,true,id);
    };
    const select = name => page.locator('#list button').filter({hasText:name}).first().click();
    const checkCaptureMark = async (row, key, section = {
      amount:'info',period:'info',base:'top',max:'top',bonus:'rates',contract:'rates'
    }[key]) => {
      const shot = row.fullExpanded ? 'full' : section;
      const selector = '#snapshotLink [data-shot="'+shot+'"] img';
      await checkImage(selector,audit.images[row.shots[shot]]);
      const sub = row.webMarks[section][key];
      const frame = row.fullRegions?.[section];
      const box = !row.fullExpanded ? sub : frame && sub ? {
        x:frame.x+sub.x*frame.w,y:frame.y+sub.y*frame.h,h:sub.h*frame.h
      } : row.webMarks.full?.[key];
      if (!box && row.fullExpanded && ['early','maturity'].includes(section)) {
        assert(await page.isDisabled('#webLocate'));
        assert(!await page.isVisible('#webMark'));
        return;
      }
      assert(box && await page.isVisible('#webMark'), key);
      assert.equal(await page.textContent('#webMark'),'OCR');
      const rect = await page.locator(selector).boundingBox();
      const mark = await page.locator('#webMark').boundingBox();
      assert(Math.abs(mark.x - rect.x - box.x * rect.width) < 1);
      assert(Math.abs(mark.y + mark.height/2 - rect.y - (box.y+box.h/2)*rect.height) < 1);
      assert(await page.evaluate(() => {
        const style = id => getComputedStyle(document.getElementById(id));
        return style('webMark').outlineColor === style('mark').outlineColor &&
          style('webMark').outlineWidth === '2px' && style('mark').outlineWidth === '2px';
      }));
    };
    for (const name of ['기본금리', '약정금리']) {
      await select(name);
      assert.equal(await page.textContent('#item'),name);
      assert(!(await page.innerText('#list')).match(/금리 · (상단|표)/));
      const explanation = await phrase();
      for (const value of [desk.date,'2.00%','2.30%','2.3%','0.30%p','가입일']) {
        assert(explanation.includes(value), value);
      }
      const section = name === '기본금리' ? 'top' : 'rates';
      await checkCaptureMark(original, section==='top'?'base':'contract');
    }
    assert.equal(await page.locator('#section, #toggleTerms, #webPrev, #webNext, #webPage, #webFull').count(),0);
    for (const [minus, scale, plus] of [['#smaller','#magnification','#larger'],['#minus','#scale','#plus'],['#termsMinus','#termsScale','#termsPlus']]) {
      await page.click(minus);
      assert.equal(await page.textContent(scale),'80%');
      assert(await page.isDisabled(minus));
      await page.click(plus);
      assert.equal(await page.textContent(scale),'100%');
    }
    async function checkDownload(selector, meta, title) {
      await checkSourceColor(selector);
      const link = page.locator(selector);
      assert.equal(await link.textContent(), title+' 다운로드');
      const [download] = await Promise.all([page.waitForEvent('download'), link.click()]);
      const hash = createHash('sha256').update(await readFile(await download.path())).digest('hex');
      assert.equal(hash,meta.sha256);
      assert(download.suggestedFilename().includes(title));
      await download.delete();
    }
    await checkDownload('#download',audit.documents[original.files.description],'상품설명서');
    assert(!await page.isVisible('#audit'));
    await page.click('#showAudit');
    assert(await page.isVisible('#audit'));
    assert.equal(await page.locator('#evidence select').count(),0);
    assert.equal(await page.textContent('#homeNumber'),'상품번호 '+original.id);
    for (const field of ['description','terms']) {
      assert.equal(original.files[field],alternate.files[field]);
      assert.equal(await page.textContent('#'+field+'Number'),'공통 상품번호 '+original.id+' · '+alternate.id);
    }
    const disclosures = page.locator('#disclosures section');
    assert.equal(await disclosures.count(),2);
    assert.match(await disclosures.first().innerText(),/0000211861/);
    assert.equal(await disclosures.first().locator('.flag').count(),3);
    assert.match(await disclosures.last().innerText(),/0000211992[\s\S]*개정일 오류/);
    assert.equal(await disclosures.last().locator('.flag').count(),0);
    await page.keyboard.press('Escape');
    assert(!await page.isVisible('#audit'));
    assert(await capture.isVisible());
    assert.doesNotMatch(await page.textContent('#difference'),/비교용|2026.08.00/);
    const row = original;
    const kst = new Date(Date.parse(row.captured)+9*3600000).toISOString().slice(0,19).replace('T',' ');
    assert.equal(await page.textContent('#captureTime'),kst);
    assert.equal(await page.getAttribute('#captureTime','datetime'),row.captured);
    assert.equal(await page.getAttribute('#homeLink','href'),row.url);
    assert.equal(await page.getAttribute('#snapshotLink','href'),row.url);
    for (const section of ['full','history','info','links','rates','top']) assert(row.shots[section]);
    // Some earlier disclosures have an empty tab with no available capture.
    assert(row.shots.maturity && row.shots.early);
    const order = row.fullExpanded ? ['full'] :
      ['top','info','rates','maturity','early','links','history'].filter(k=>row.shots[k]);
    assert.equal(await page.locator('#snapshotLink img').count(),order.length);
    for (const key of order)
      await checkImage('#snapshotLink [data-shot="'+key+'"] img',audit.images[row.shots[key]]);
    assert.equal(await page.isVisible('#legacyShots'),!row.fullExpanded);
    await page.focus('#webPaper');
    await page.keyboard.press('End');
    await page.waitForFunction(()=>{
      const el=document.querySelector('#webPaper');
      return el.scrollHeight>el.clientHeight && el.scrollTop+el.clientHeight>=el.scrollHeight-1;
    });
    await page.click('#webLocate');
    assert(await page.locator('#webPaper').evaluate(el=>{
      const mark = document.querySelector('#webMark').getBoundingClientRect();
      const paper = el.getBoundingClientRect();
      return mark.top >= paper.top && mark.bottom <= paper.bottom;
    }));
    await checkCaptureMark(original,'contract');
    await page.click('#larger');
    await checkCaptureMark(original,'contract');
    assert.equal(await page.textContent('#magnification'),'125%');
    await page.click('#smaller');
    assert.equal(await page.locator('#documentType, #documentCards').count(),0);
    assert(await page.isVisible('#paper'));
    assert(await page.isVisible('#termsPaper'));
    assert(await page.isVisible('#termsTools'));
    const terms = audit.documents[original.files.terms];
    assert.equal(terms.pages.length,3);
    await checkImage('#termsImage2',audit.images[terms.pages[1]]);
    const highlightedInView = async () => {
      await page.locator('#termsMark').evaluate(m=>m.parentElement.querySelector('img').decode());
      const mark = await page.locator('#termsMark').boundingBox();
      const view = await page.locator('#termsPaper').boundingBox();
      assert(mark && mark.y >= view.y && mark.y + mark.height <= view.y + view.height);
    };
    await highlightedInView();
    await checkDownload('#termsDownload',terms,'특약');
    assert.equal(await page.locator('#paper .sheet').count(),desk.pages.length);
    for (const [index,file] of desk.pages.entries()) {
      await checkImage('#sheet'+(index+1)+' img','data:image/jpeg;base64,'+file);
    }
    await page.focus('#paper');
    await page.keyboard.press('End');
    await page.waitForFunction(()=>document.querySelector('#page').textContent==='4 / 4');
    assert.equal(await page.textContent('#termsPage'),'2 / 3');
    await page.click('#locate');
    await page.waitForFunction(()=>document.querySelector('#page').textContent==='1 / 4');
    await page.click('#plus');
    const descriptionState = () => page.locator('#paper').evaluate(el=>[el.scrollTop,el.scrollLeft,
      document.querySelector('#page').textContent, document.querySelector('#scale').textContent]);
    const before = await descriptionState();
    assert.equal(await page.textContent('#termsPage'),'2 / 3');
    assert.equal(await page.textContent('#termsMark'),'특약');
    assert(await page.isEnabled('#termsLocate'));
    assert.equal(await page.locator('#prev,#next,#termsPrev,#termsNext').count(),0);
    for (const [index,file] of terms.pages.entries()) {
      await checkImage('#termsImage'+(index+1),audit.images[file]);
      await page.locator('#termsSheet'+(index+1)).evaluate(el=>el.parentElement.scrollTop=el.offsetTop);
      await page.waitForFunction(n=>document.querySelector('#termsPage').textContent===n+' / 3',index+1);
    }
    await page.click('#termsLocate');
    assert.equal(await page.textContent('#termsPage'),'2 / 3');
    assert(await page.isVisible('#termsMark'));
    assert.match(await page.getAttribute('#termsMark','title'),/기본이율/);
    await page.click('#termsPlus');
    assert.equal(await page.textContent('#termsScale'),'125%');
    const checkLabel = async () => {
      const label = await page.locator('#termsMark span').boundingBox();
      const paper = await page.locator('#termsPaper').boundingBox();
      assert(label.height > label.width && label.x >= paper.x - 1, 'vertical PDF label in view');
    };
    await checkLabel();
    assert.deepEqual(await descriptionState(),before);
    await page.click('#termsMinus');
    assert(await page.locator('#termsMark').evaluate(m=>m.offsetHeight>m.parentElement.offsetHeight*.1));
    await page.locator('#termsPaper').evaluate(e=>e.scrollTop=e.scrollHeight);
    await page.waitForFunction(()=>document.querySelector('#termsPage').textContent==='3 / 3');
    await page.click('#termsLocate');
    assert.equal(await page.textContent('#termsScale'),'100%');
    await page.click('#minus');
    await checkImage('#image','data:image/jpeg;base64,'+desk.pages[0]);
    assert(await page.isVisible('#mark'));
    await page.setViewportSize({width:320,height:750});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await checkLabel();
    async function checkClause(item, word, number) {
      await select(item);
      await capture.evaluate(img => img.decode());
      const key = item.includes('가입금액') ? 'amount' : {'가입기간':'period','기본금리':'base','최고금리':'max','우대금리':'bonus'}[item];
      await checkCaptureMark(original,key);
      assert(await page.isVisible('#termsPaper'));
      await highlightedInView();
      assert(await page.isVisible('#paper'));
      assert(await page.isEnabled('#termsLocate'),item);
      await page.click('#termsLocate');
      assert.equal(await page.textContent('#termsPage'),number+' / 3');
      assert((await page.getAttribute('#termsMark','title')).startsWith('PDF 본문에서 찾은 위치 · '+word));
      assert(await page.isVisible('#termsMark'));
    }
    await checkClause('기본금리','기본이율',2);
    await checkClause('최고금리','이율에더하여',2);
    assert.match(await page.textContent('#termsAnchorNote'),/최고금리 수치 미확인/);
    await checkClause('우대금리','거래감사특별금리',2);
    assert.equal(await page.locator('details#evidence, #evidence > summary').count(),0);
    const expectedNotices = {
      '가입대상':['info','eligible'], '가입금액':['info','amount'], '가입기간':['info','period'],
      '기본이율':['top','base'], '우대이율 조건':['info','bonusTerms'], '이자 지급방식':['top','payment'],
      '중도해지 산식':['early','early'], '만기 후 이율':['maturity','maturity'],
      '예금자보호':['history','protection'], '민원 연락처':['history','contact']
    };
    for (const [index,entry] of desk.items.entries()) {
      if(entry.group==='거래 조건') continue;
      const [section,key] = expectedNotices[entry.name];
      await page.click(entry.pending?'#pending':entry.state==='일치'?'#matched':'#context');
      await page.click('#list button[value="'+index+'"]');
      await checkCaptureMark(original,key,section);
      assert(await page.isVisible('#paper'));
      assert(await page.isVisible('#termsTools'));
      assert.equal(await page.textContent('#page'), entry.page+' / 4');
      assert(await page.isVisible('#mark'));
      assert(await page.isVisible('#noticeScope'));
      assert(!await page.isVisible('#showAudit'));
      assert(!await page.isVisible('#audit'));
      assert.equal(await page.textContent('#homeNumber'),'상품번호 '+original.id);
      await page.click('#extracts summary');
      assert(await page.isVisible('#recognized'));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await page.setViewportSize({width:1220,height:850});
    await page.click('#context');
    await select('가입대상');
    await checkImage('#image','data:image/jpeg;base64,'+desk.pages[0]);
    const mid = async selector => {
      const box = await page.locator(selector).boundingBox();
      return box.y + box.height/2;
    };
    assert(Math.abs(await mid('#webMark') - await mid('#mark')) < 18);
    await page.click('#matched');
    await select('가입기간');
    await checkClause('가입기간','가입기간',1);
    await checkClause('최소 가입금액','최저가입금액',2);
    await checkClause('최대 가입금액','최고한도',2);
    await page.fill('#find','포춘적금');
    await page.press('#find','Enter');
    await page.waitForSelector('#snapshot[src*="0000212114-"]');
    const batch = (await (await page.request.get(new URL('/api/deposits/0000212114/desk',base).href)).json()).audit;
    const files = batch.products[0].files;
    await select('최대 우대금리');
    assert.match(await phrase(), /최대 우대금리.*어렵습니다/);
    assert.doesNotMatch(await phrase(), /%|미확인/);
    await checkDownload('#download',batch.documents[files.description],'상품설명서');
    assert.match(await page.getAttribute('#mark','title'),/우대이율/);
    await checkDownload('#termsDownload',batch.documents[files.terms],'특약');
    assert.match(await page.getAttribute('#termsMark','title'),/우대이율/);
    await page.click('#matched');
    await select('최대 가입금액');
    assert.match(await page.textContent('#termsStatus'), /위치를 찾지 못했습니다/);
    assert(await page.isVisible('#termsPaper'));
    assert(await page.isDisabled('#termsLocate'));
    assert.equal(await page.textContent('#termsAnchorNote'),'위치 미확인');
    assert(!await page.isVisible('#termsMark'));
    assert(!await page.isVisible('#notify'));

    // Re-index the exact archived PDF. Exercise article boundaries across page breaks
    // even if the running service has an older in-memory location cache.
    const originalTerms = audit.documents[original.files.terms];
    const pdf = await (await page.request.get(new URL(originalTerms.download,base).href)).body();
    assert.equal(createHash('sha256').update(pdf).digest('hex'),originalTerms.sha256);
    const points = JSON.parse(require('node:child_process').execFileSync('/usr/bin/swift',
      ['service/locations.swift'],{input:pdf,encoding:'utf8'}));
    const basic = points['기본이율'].clause;
    assert.equal(basic.length,1);
    assert(basic[0].top < points['기본이율'].y && basic[0].bottom > points['이율에더하여'].y);
    assert(basic[0].bottom < points['거래감사특별금리'].clause[0].top);
    assert.deepEqual(points['중도해지이율'].clause.map(p=>p.page),[2,3]);
    originalTerms.locations = points;
    const table = desk.items.find(item => item.name === '약정금리 · 표');
    await page.route('**/api/desk', route => route.fulfill({json:desk}));
    await page.reload();
    await page.waitForSelector('#list button');
    await select('중도해지 산식');
    assert.equal(await page.locator('#termsPaper .clause:visible').count(),2);
    assert(await page.locator('#termsMark3').evaluate(el=>el.offsetTop+el.offsetHeight<el.parentElement.offsetHeight*.2));
    const originalExcerpt = table.excerpts[0];
    table.values[0] = '2.40%';
    table.excerpts[0] = originalExcerpt.replace('2.30%', '2.40%');
    table.state = '표시값 차이';
    await page.reload();
    await page.waitForSelector('#list button');
    assert.match(await phrase(), /0\.40%p.*다릅니다/);
    delete original.captured;
    await page.reload();
    await page.waitForSelector('#list button');
    assert(await page.isHidden('#captureTime'));
    assert.equal(await page.textContent('#captureTime'),'');
    delete desk.audit;
    table.excerpts[0] = table.excerpts[0].replace('12개월','24개월');
    await page.reload();
    await page.waitForSelector('#list button');
    assert.match(await phrase(), /2\.00%.*2\.3%/);
    assert.doesNotMatch(await phrase(), /%p|약정금리|미확인/);
    assert(!await capture.isVisible());
    assert(await page.isVisible('#webRows'));
    assert.equal(await page.locator('.sourceNumbers:not(:empty)').count(),0);
    table.excerpts[0] = originalExcerpt;
    table.state = '비교 보류';
    table.values[0] = '미확인';
    await page.reload();
    await page.waitForSelector('#list button');
    assert.match(await phrase(), /2\.00%.*2\.3%/);
    assert.doesNotMatch(await phrase(), /%p|약정금리|미확인/);
    await page.goto(new URL('/result#item-8',base).href);
    await checkImage('#rates img',audit.images[original.shots.info]);
    assert(await page.isVisible('#rates .ocr'));
    assert(await page.isVisible('#img'));
    await page.goto(new URL('/result',base).href);
    await page.reload();
    assert.equal(await page.textContent('#title'),'기본금리');
    assert(!(await page.innerText('#list')).match(/금리 · (상단|표)/));
    await page.selectOption('#rates select:first-child',alternate.id);
    assert(await page.isVisible('#rates .ocr'));
    await checkSourceColor('#rates a');
    assert.equal(await page.locator('#rates a').first().getAttribute('href'),alternate.url);
    assert(!(await page.locator('#rates').innerText()).includes('첨부 목록'));
    await checkDownload('#rates a[download^=특약]',terms,'특약');
    await page.locator('#rates select').last().selectOption(terms.pages[1]);
    await checkImage('#rates img',audit.images[terms.pages[1]]);
    assert(!await page.isVisible('#rates .ocr'));
    assert.deepEqual(errors,[]);
    console.log('PASS dates, per-number rates, real captures, inline terms and PDF, offline preview, legacy fallback and isolation');
  } finally { await browser.close(); }
})();
