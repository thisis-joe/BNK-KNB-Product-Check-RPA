// Read a completed local inspection without submitting a new check or sending mail.
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    const base = process.env.BASE || 'http://127.0.0.1:8767/';
    const desk = await (await page.request.get(new URL('/api/desk', base).href)).json();
    await page.route('**/*', route => route.request().method() === 'GET' ? route.continue() : route.abort());
    await page.goto(base);
    await page.waitForSelector('#list button');
    const reason = () => page.textContent('#why');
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
    for (const name of ['기본금리', '약정금리']) {
      await select(name);
      const explanation = await reason();
      for (const value of [desk.date,'2.00%','2.30%','2.3%','0.30%p','가입일']) {
        assert(explanation.includes(value), value);
      }
      const section = name === '기본금리' ? 'top' : 'rates';
      await checkImage('#snapshot',audit.images[original.shots[section]]);
    }
    assert.equal(await page.locator('#evidence a[target="_blank"]').count(),0);
    assert.equal(await page.locator('#auditRows .flag').count(),3);
    for (const row of [original, alternate]) {
      await page.selectOption('#version',row.id);
      assert.deepEqual(Object.keys(row.shots).sort(),['full','history','info','links','rates','top']);
      for (const [key,file] of Object.entries(row.shots)) {
        await page.selectOption('#section',key);
        await checkImage('#snapshot',audit.images[file]);
      }
    }
    assert.equal(await page.locator('#auditRows .flag').count(),0);
    assert.match(await page.textContent('#auditWarnings'),/개정일 오류/);
    await page.click('#larger');
    assert.equal(await page.textContent('#magnification'),'125%');
    await page.click('#smaller');
    await page.selectOption('#documentType','terms');
    const terms = audit.documents[alternate.files.terms];
    assert.equal(terms.pages.length,3);
    for (const [index,file] of terms.pages.entries()) {
      if(index) await page.click('#next');
      await checkImage('#image',audit.images[file]);
      assert(!await page.isVisible('#mark'));
    }
    await page.click('#plus');
    assert.equal(await page.textContent('#scale'),'125%');
    await page.selectOption('#documentType','description');
    await checkImage('#image','data:image/jpeg;base64,'+desk.pages[0]);
    assert(await page.isVisible('#mark'));
    await page.setViewportSize({width:320,height:750});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await select('중도해지 산식');
    assert(!await capture.isVisible());
    await page.click('#matched');
    await select('가입기간');
    await checkImage('#snapshot',audit.images[original.shots.info]);
    await page.fill('#find','포춘적금');
    await page.press('#find','Enter');
    await page.waitForSelector('#snapshot[src*="0000212114-"]');
    assert(!await page.isVisible('#notify'));

    const table = desk.items.find(item => item.name === '약정금리 · 표');
    const summary = desk.items.find(item => item.name === '기본금리 · 상단');
    await page.route('**/api/desk', route => route.fulfill({json:desk}));
    const originalExcerpt = table.excerpts[0];
    table.values[0] = '2.40%';
    table.excerpts[0] = originalExcerpt.replace('2.30%', '2.40%');
    table.state = '표시값 차이';
    await page.reload();
    await page.waitForSelector('#list button');
    assert.match(await reason(), /0\.40%p.*다릅니다/);
    delete desk.audit;
    table.excerpts[0] = table.excerpts[0].replace('12개월','24개월');
    await page.reload();
    await page.waitForSelector('#list button');
    assert.equal(await reason(), summary.why);
    assert(!await capture.isVisible());
    assert(await page.isVisible('#webRows'));
    table.excerpts[0] = originalExcerpt;
    table.state = '비교 보류';
    table.values[0] = '미확인';
    await page.reload();
    await page.waitForSelector('#list button');
    assert.equal(await reason(), summary.why);
    await page.goto(new URL('/result',base).href);
    await page.selectOption('#rates select:first-child',alternate.id);
    await page.locator('#rates select').last().selectOption(terms.pages[1]);
    await checkImage('#rates img',audit.images[terms.pages[1]]);
    assert.deepEqual(errors,[]);
    console.log('PASS dates, per-number rates, real captures, inline terms and PDF, offline preview, legacy fallback and isolation');
  } finally { await browser.close(); }
})();
