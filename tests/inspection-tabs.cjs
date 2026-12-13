// Run against the completed 다시 ON inspection. Do not submit any actions.
'use strict';
const {chromium} = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    const base = process.env.BASE || 'http://127.0.0.1:8766/';
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.route('**/*', r => r.request().method()==='GET' ? r.continue() : r.abort());
    const desk = await (await page.request.get(new URL('api/desk', base).href)).json();
    const expected = ['확인 필요', '정확히 일치', '의미 일치'];
    const groups = expected.map((_, i) => desk.items.flatMap((item, j) =>
      (item.pending ? 0 : item.state === '일치' ? 1 : 2) === i ? [j] : []));
    assert.deepEqual(groups.map(g => g.length), [7,5,5]);
    for (const preview of [false, true]) {
      await page.goto(new URL(preview ? 'result' : '',base).href);
      await page.waitForSelector('#list button');
      const tabs = page.locator(preview ? 'nav button' : '.switch button');
      assert.deepEqual((await tabs.allTextContents()).map(t => t.replace(/\d+$/, '').trim()), expected);
      for (const [index, indices] of groups.entries()) {
        await tabs.nth(index).click();
        const rows = page.locator('#list button');
        const ids = await rows.evaluateAll((list, standalone) => list.map(row =>
          standalone ? Number(row.querySelector('small').textContent)-1 : Number(row.value)),preview);
        assert.deepEqual(ids, indices);
        if (index > 0) {
          assert.deepEqual(await rows.locator('.tag').allTextContents(), indices.map(() => expected[index]));
          assert.equal(await page.textContent(preview ? '#state' : '#tag'), expected[index]);
        }
        if (!preview) {
          for (const width of [320, 1051, 1220]) {
            await page.setViewportSize({width,height:850});
            assert(await rows.evaluateAll(list => list.every(b => b.clientWidth >= 120)));
          }
        }
        assert.equal(await tabs.nth(index).getAttribute('aria-pressed'), 'true');
        assert.equal(Number(await page.textContent(preview ? ['#pending','#matched','#context'][index]
          : '.switch button[aria-pressed=true] b')), indices.length);
      }
    }
    await page.goto(new URL('result#item-8',base).href);
    assert.equal(await page.textContent('nav .active'), '의미 일치');
    assert.equal(await page.textContent('#title'), '가입대상');
    for (const [index, indices] of groups.entries()) {
      const items = indices.map(i => desk.items[i]);
      await page.route('**/api/desk', r => r.fulfill({json:{...desk, items}}));
      await page.goto(base);
      await page.waitForSelector('#list button');
      const tabs = page.locator('.switch button');
      assert.equal(await page.locator('.switch button:disabled').count(),2);
      assert.equal(await tabs.nth(index).getAttribute('aria-pressed'), 'true');
      assert.equal(await page.locator('#notify').isVisible(), index === 0);
      await page.unroute('**/api/desk');
    }
    assert.deepEqual(errors,[]);
    console.log('PASS exclusive tabs in both views, deep links and empty categories');
  } finally { await browser.close(); }
})();
