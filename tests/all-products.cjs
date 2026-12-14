'use strict';
// Exercise the HTTP service with stored runs. No writes leave the browser.
const {chromium} = require('../automation/node_modules/playwright-core');
const assert = require('node:assert/strict');
const products = require('../data/products.json');
const base = process.env.BASE || 'http://127.0.0.1:8793/';
(async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(6000);
    const errors=[], posts=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',r=>{
      if (r.request().method()==='GET') return r.continue();
      posts.push(decodeURIComponent(r.request().headers()['x-product']));
      return r.fulfill({status:202,json:{}});
    });
    await page.goto(base);
    async function choose(number) {
      await page.locator('#productGroup').selectOption(products.find(p=>p.id===number).group);
      await page.locator('#product [data-id="'+number+'"]').click();
    }
    await choose('0000208870');
    assert(await page.isVisible('#publicRun'));
    await page.waitForSelector('#publicChecks article');
    assert.match(await page.innerText('#publicChecks'),/투자등급/);
    assert.match(await page.innerText('#publicChecks'),/운용사/);
    assert.match(await page.innerText('#phrase'),/2등급/);
    await page.locator('#list button').filter({hasText:'최근 6개월 수익률'}).click();
    assert.match(await page.innerText('#phrase'),/과거 실적/);
    await page.click('#copy');
    await page.waitForSelector('#feedback:not(:empty)');
    await page.click('#notify');
    assert.match(await page.innerText('#subject'),/점검 결과 공유.*0000208870/);
    assert.equal(await page.innerText('#csv'),'점검목록.csv');
    await page.keyboard.press('Escape');
    for (const width of [320,390,1000]) {
      await page.setViewportSize({width,height:850});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    await choose('pension-B002-정기예금');
    await page.waitForSelector('#publicRun:enabled');
    assert(!await page.isVisible('#desk'));
    assert(!await page.isVisible('#publicPdf'));
    assert(!(await page.innerText('#other')).includes('CE-P2'));
    await page.click('#notify');
    assert.match(decodeURIComponent(await page.getAttribute('#draft','href')),/-pension-B002-정기예금$/);
    await page.keyboard.press('Escape');
    await page.click('#publicRun');
    assert.deepEqual(posts,['pension-B002-정기예금']);
    await page.click('#opsButton');
    await page.waitForSelector('#inspectionTarget:enabled');
    assert.equal(await page.locator('#inspectionTarget option').count(),products.length+1);
    const {rows}=await (await page.request.get(base+'api/operations')).json();
    await page.click('#overview');
    await page.waitForSelector('.caseRow');
    assert.equal(await page.locator('.caseRow').count(),Object.keys(rows).length);
    for (const state of ['review','ok']) {
      const button = page.locator('[data-scope="'+state+'"]');
      assert(await button.isVisible());
      await button.click();
      assert.equal(await page.locator('.caseRow').count(),Object.values(rows).filter(r=>r.state===state).length);
    }
    await page.selectOption('#inspectionTarget','0000208870');
    await page.click('#rules');
    await page.getByText('퇴직연금 수익증권 점검 기준').waitFor();
    await page.keyboard.press('Escape');
    for (const group of new Set(products.map(p=>p.group))) {
      if (group==='예금') continue;
      const {id}=products.find(p=>p.group===group);
      await choose(id);
      await page.waitForSelector('#notify:enabled');
      assert.match(await page.innerText('#phrase'),/고객님/);
      if (rows[id].held) {
        await page.click('#pending');
        assert.equal(await page.locator('#list button').count(),rows[id].held);
      }
      await page.click('#notify');
      assert((await page.innerText('#subject')).includes(id));
      assert(decodeURIComponent(await page.getAttribute('#report','href')).endsWith('-'+id));
      await page.keyboard.press('Escape');
    }
    await choose('0000211861');
    assert(!await page.isVisible('#other'));
    assert.deepEqual(errors,[]);
    console.log('PASS all targets, pension evidence, Korean ID, mobile, switching, rules');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
