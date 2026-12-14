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
    const desk = await require('./precise-status.cjs')(page,base);
    await page.goto(base);
    await page.waitForSelector('#list button');
    assert.equal(await page.locator('.comparison, #delta, #exchange, #why, #reason, .why').count(), 0);
    const rows = page.locator('#list button');
    const phrase = page.locator('#phrase');
    async function check(name, numbers) {
      const row = rows.filter({hasText:name}).first();
      await row.click();
      assert.match(await phrase.textContent(), /^고객님, [^?]+\?/);
      assert.doesNotMatch(await phrase.textContent(), /OCR|이미지|미확인|원문|비교 보류/);
      const marks = phrase.locator('strong');
      assert.deepEqual(await marks.allTextContents(), numbers);
      assert(await marks.evaluateAll(nodes => nodes.every(node => {
        const css = getComputedStyle(node);
        const [r,g,b] = css.color.match(/\d+/g).map(Number);
        return Number(css.fontWeight) >= 700 && r > g*2 && r > b*2;
      })));
      assert(await page.locator('#evidence').isVisible());
    }
    const rates = ['12개월','2.00%',desk.date,'2.30%','0.30%p','2.3%'];
    await check('기본금리',rates);
    await check('약정금리',rates);
    await check('최고금리',['12개월','3.45%','3.60%']);
    await check('우대금리',['12개월','1.45%','1.30%']);
    await check('중도해지 산식',[]);
    assert.match(await phrase.textContent(), /해지 예정일.*예상 이자/);
    await page.click('#matched');
    await check('가입기간',['12개월']);
    assert.match(await phrase.textContent(), /가입기간은 12개월.*\n.*만기일/);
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
