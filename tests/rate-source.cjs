// Read a completed local inspection without submitting a new check or sending mail.
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    const base = process.env.BASE || 'http://127.0.0.1:8766/';
    const desk = await (await page.request.get(new URL('/api/desk', base).href)).json();
    await page.route('**/*', route => route.request().method() === 'GET' ? route.continue() : route.abort());
    await page.goto(base);
    await page.waitForSelector('#list button');
    const reason = () => page.textContent('#why');
    const link = page.locator('#officialSource');
    const select = name => page.locator('#list button').filter({hasText:name}).first().click();
    for (const name of ['기본금리', '약정금리']) {
      await select(name);
      const explanation = await reason();
      for (const value of [desk.date,'2.00%','2.30%','2.3%','0.30%p','가입일']) {
        assert(explanation.includes(value), value);
      }
      assert.equal(await link.getAttribute('href'), desk.source);
      assert.equal(await link.getAttribute('target'), '_blank');
      assert.match(await page.innerText('#webRows'), /금리안내.*적용이율/);
    }
    await page.setViewportSize({width:320,height:750});
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await select('중도해지 산식');
    assert(!await link.isVisible());
    await page.click('#matched');
    await select('가입기간');
    assert.match(await page.innerText('#webRows'), /상품안내/);
    await page.fill('#find','포춘적금');
    await page.press('#find','Enter');
    assert(!await link.isVisible());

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
    desk.source = 'https://example.org/';
    table.excerpts[0] = table.excerpts[0].replace('12개월','24개월');
    await page.reload();
    await page.waitForSelector('#list button');
    assert.equal(await reason(), summary.why);
    assert(!await link.isVisible());
    table.excerpts[0] = originalExcerpt;
    table.state = '비교 보류';
    table.values[0] = '미확인';
    await page.reload();
    await page.waitForSelector('#list button');
    assert.equal(await reason(), summary.why);
    console.log('PASS rate reconciliation, period mismatch, official link, mobile and source isolation');
  } finally { await browser.close(); }
})();
