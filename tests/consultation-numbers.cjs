// Run against a local service with a completed 다시 ON inspection.
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:1220,height:850}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', route => route.request().method() === 'GET' ? route.continue() : route.abort());
    const base = process.env.BASE || 'http://127.0.0.1:8766/';
    const response = await page.request.get(new URL('/api/desk', base).href);
    const {items} = await response.json();
    await page.goto(base);
    await page.waitForSelector('#list button');
    assert.equal(await page.locator('.comparison, #delta, #exchange').count(), 0);
    const rows = page.locator('#list button');
    const phrase = page.locator('#phrase');
    async function check(name, numbers) {
      const row = rows.filter({hasText:name}).first();
      await row.click();
      const item = items[Number(await row.getAttribute('value'))];
      assert.equal(await phrase.textContent(), item.script);
      const marks = phrase.locator('strong');
      assert.deepEqual(await marks.allTextContents(), numbers);
      assert(await marks.evaluateAll(nodes => nodes.every(node => {
        const css = getComputedStyle(node);
        const [r,g,b] = css.color.match(/\d+/g).map(Number);
        return Number(css.fontWeight) >= 700 && r > g*2 && r > b*2;
      })));
      assert(await page.locator('#evidence').isVisible());
    }
    await check('기본금리',['2.00%','2.3%']);
    await check('약정금리',['2.30%','2.3%']);
    await check('최고금리',['3.45%','3.60%']);
    await check('우대금리',['1.45%','1.30%']);
    await check('중도해지 산식',[]);
    await page.click('#matched');
    await check('가입기간',['12개월']);
    assert.equal(await phrase.textContent(),'홈페이지와 상품설명서에 표시된 가입기간 조건은 모두 12개월입니다.');
    // Capture the plain-text write without altering the user's clipboard.
    await page.evaluate(() => {
      navigator.clipboard.writeText = async value => { window.copied = value; };
    });
    await page.click('#copy');
    assert.equal(await page.evaluate(() => window.copied), await phrase.textContent());
    await check('최소 가입금액',['1,000,000원']);
    await check('최대 가입금액',['5,000,000,000원']);
    await page.click('#context');
    await check('가입대상',[]);
    assert.deepEqual(errors,[]);
    console.log('PASS comparison removal and numeric emphasis, including plain guidance');
  } finally { await browser.close(); }
})();
