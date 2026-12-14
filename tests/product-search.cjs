// Run against a local service with the completed 2026-12-13 inspection.
'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const products = require('../data/products.json');
const base = process.env.BASE || 'http://127.0.0.1:8765/';
const compact = value => value.toLowerCase().replace(/\s/g, '');

async function verify(browser) {
  const page = await browser.newPage({viewport:{width:1220, height:850}, hasTouch:true});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/*', route => {
    if (route.request().method() === 'GET') return route.continue();
    errors.push(route.request().url());
    return route.abort();
  });
  await require('./precise-status.cjs')(page,base);
  await page.goto(base);
  await page.waitForSelector('#list button');
  const input = page.getByRole('combobox', {name:'상품 선택'});
  const group = page.getByRole('combobox', {name:'상품군'});
  const options = page.locator('#product [role=option]');
  const visible = selector => page.locator(selector).isVisible();
  async function checkResults(count) {
    const query = compact(await input.inputValue());
    const category = await group.inputValue();
    const expected = products.filter(p => (!category || category === p.group) && compact(p.name).includes(query));
    assert.equal(await input.getAttribute('aria-expanded'), 'true');
    assert.equal(await options.count(), count);
    assert.equal(await options.locator('.tag').count(), 0);
    assert.deepEqual(await options.evaluateAll(rows => rows.map(row => row.dataset.id)), expected.map(p => p.id));
    assert.equal(await visible('#emptySearch'), count === 0);
    if (query && count) {
      const marks = await options.evaluateAll(rows => rows.map(row => row.querySelector('strong')?.textContent));
      assert(marks.every(mark => mark && compact(mark) === query));
    }
  }

  const home = page.getByRole('link', {name:'BNK경남은행 금융상품 점검 자동화 RPA 홈'});
  assert.equal(await home.count(), 1);
  assert.equal(await page.title(), 'BNK경남은행 금융상품 점검 자동화 RPA · 창구 상담 지원');
  assert.equal(await page.locator('#draft').getAttribute('download'), 'BNK-KNB-Product-Check-RPA.eml');
  const logo = home.getByRole('img', {name:'BNK경남은행'});
  await logo.evaluate(img => img.decode());
  assert.equal(await home.getAttribute('href'), '/');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement.textContent), '본문 바로가기');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  assert(await group.evaluate(e => e === document.activeElement));
  await page.getByRole('link', {name:'맨 위로'}).click();
  assert(await home.evaluate(e => e === document.activeElement));
  await page.click('#matched');
  assert.equal(await page.locator('#list button').count(), 5);
  const phrase = await page.textContent('#phrase');
  await page.click('#notify');
  assert(await visible('#mail'));
  await page.keyboard.press('Escape');
  assert.equal(await group.inputValue(), '');
  await input.click();
  await checkResults(1483);
  await input.press('Escape');
  assert(!await visible('#productPopup'));
  for (const [query, count] of [['대출',30], ['정기 예금',35], ['카드',22], [' bNk 포춘 ',1],
    ['0000211861',0], ['자동 점검',0], ['없는상품000',0], ['예금',49]]) {
    await input.fill(query);
    await checkResults(count);
    if (!count) {
      await input.press('ArrowDown');
      await input.press('Enter');
      assert(await visible('#desk'));
    }
  }
  assert.equal(await options.filter({hasText:'BNK 포춘적금'}).count(), 0);
  await group.selectOption('예금');
  await checkResults(18);
  await input.press('ArrowDown');
  await input.press('ArrowDown');
  assert.equal(await input.getAttribute('aria-activedescendant'), await options.nth(1).getAttribute('id'));
  const statusPath = new URL('/api/deposits/0000210872',base).href;
  const saved = await (await page.request.get(statusPath)).json();
  await page.route(statusPath, route=>route.fulfill({json:{...saved,running:true,message:'공시 수집'}}));
  await input.press('Enter');
  assert.equal(await page.textContent('#productName'), 'The든든예금(시즌2)');
  assert(!await visible('#productPopup'));
  await page.waitForSelector('#desk:not([hidden])');
  assert.equal(await page.textContent('#desk h1'),'The든든예금(시즌2)');
  assert((await page.getAttribute('#snapshot','src')).includes('0000210872-'));
  assert.notEqual(await page.textContent('#phrase'),phrase);
  assert(await visible('#notify'));
  assert(await page.isDisabled('#notify'));
  await page.unroute(statusPath);
  await page.waitForSelector('#notify:enabled');
  assert.equal(await page.locator('#returnHome, #back').count(),0);
  assert.equal(await page.textContent('#body'),'');
  assert.equal(await page.getAttribute('#report','href'),null);
  for (const id of ['intro','mail','draft','send']) {
    assert(!await visible('#' + id), id);
  }
  assert.equal(await input.inputValue(), '예금');
  assert.equal(await group.inputValue(), '예금');
  await input.click();
  await checkResults(18);
  await options.nth(2).click();
  assert.equal(await page.textContent('#productName'), 'The파트너예금');
  await group.selectOption('대출');
  await checkResults(0);
  await page.click('#clearSearch');
  await checkResults(33);
  await input.press('ArrowUp');
  assert.equal(await input.getAttribute('aria-activedescendant'), await options.last().getAttribute('id'));
  await input.press('Tab');
  assert(!await visible('#productPopup'));
  await home.click();
  await page.waitForSelector('#notify:visible');
  await page.click('#matched');
  assert.equal(await page.getAttribute('#matched','aria-pressed'), 'true');
  assert.equal(await page.textContent('#phrase'), phrase);
  assert((await visible('#webRows') || await visible('#snapshot')) && await visible('#paper'));
  assert.equal(await page.locator('.switch button').count(), 3);
  assert.equal(await page.locator('#all').count(), 0);
  await page.click('#context');
  assert.equal(await page.locator('#list button').count(), 5);
  assert.equal(await page.textContent('#tag'), '의미 일치');
  assert.equal(await page.locator('.why, #why, #reason').count(), 0);
  assert.match(await page.textContent('#phrase'), /^고객님, /);
  await page.click('#pending');
  assert.equal(await page.locator('#list button').count(), 7);

  for (const category of new Set(products.map(p => p.group))) {
    await group.selectOption(category);
    await checkResults(products.filter(p => p.group === category).length);
    await options.last().click();
    if(category==='예금') await page.waitForSelector('#desk:visible');
    else assert(await visible('#other'));
    assert.equal(await page.textContent('#category'), category);
  }
  await group.selectOption('');
  for (const width of [320,390,768,1024,1440]) {
    await page.setViewportSize({width,height:800});
    assert(await logo.isVisible());
    assert(await logo.evaluate(img => img.offsetWidth * img.naturalHeight === img.offsetHeight * img.naturalWidth));
    await input.fill('예금');
    await checkResults(49);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
      document.querySelector('#product').scrollWidth <= document.querySelector('#product').clientWidth));
    await options.first().tap();
    await page.waitForSelector('#desk:visible');
    await input.tap();
    await options.nth(1).tap();
    await page.waitForSelector('#desk:visible');
    assert.equal(await page.textContent('#desk h1'),'The든든예금(시즌2)');
    await page.tap('#clearSearch');
    await checkResults(1483);
    await page.tap('header');
    assert(!await visible('#productPopup'));
  }
  await group.selectOption('대출');
  await input.fill('담보대출');
  await options.first().click();
  assert(await visible('#other'));
  await home.press('Enter');
  await page.waitForSelector('#desk');
  assert.equal(await group.inputValue(), '');
  assert.equal(await input.inputValue(), '');
  assert(!await visible('#productPopup'));
  assert.deepEqual(errors, []);
  console.log('PASS product search, highlights, 10 categories, keyboard, touch, 5 widths, isolation and comparison');
}

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try { await verify(browser); } finally { await browser.close(); }
})();
