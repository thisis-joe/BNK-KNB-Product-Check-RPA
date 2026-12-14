'use strict';
const {chromium} = require('playwright-core');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const crypto = require('node:crypto');
const product = require('./products.json');
const settings = JSON.parse(fs.readFileSync('data/workflow.json'));
const [home, attachment] = fs.readFileSync('data/sources.txt','utf8').trim().split(/\r?\n/).map(s => new URL(s));
const catalog = 'https://www.knbank.co.kr/ib20/mnu/FPMREP020101000?PAGE_CNT=100';
const normalize = s => s.normalize('NFKC').replace(/[\s「」『』]/g,'').toLowerCase();
const digest = bytes => crypto.createHash('sha256').update(bytes).digest('hex');

function download(url) {
  return execFileSync('curl', ['-q','-fsS','--proto','=https','--max-time',String(settings.downloadSeconds),
    '--retry', String(settings.maxAttempts-1),'--retry-delay',String(settings.retryDelaySeconds),
    '--max-filesize','15000000','--',String(url)], {maxBuffer:15000000});
}

async function listingRows(page, html) {
  // Parse the public listing without running its scripts.
  const listing = await page.evaluate(source => {
    const doc = new DOMParser().parseFromString(source,'text/html');
    const entries = [];
    for (const a of doc.querySelectorAll('a[onclick*="goDetail"]')) {
      const id = a.getAttribute('onclick').match(/goDetail\(\s*['"](\d{10})['"]/);
      if (id) entries.push({id:id[1],name:a.textContent});
    }
    return {count:doc.querySelector('#TOT_CNT_SHOW')?.textContent,entries};
  },html);
  if (!listing.entries.length || Number(listing.count) !== listing.entries.length)
    throw Error('공식 예금 목록 건수 확인 실패');
  return listing.entries;
}

async function candidates(page, html, primary, saved) {
  const listing = {entries: await listingRows(page,html)};
  const numbers = new Set([primary, ...product.archivedNumbers]);
  for (const row of [...listing.entries, ...saved.filter(p => p.group === '예금')]) {
    if (normalize(row.name) === normalize(product.name)) numbers.add(row.id);
  }
  if ([...numbers].some(id => !/^\d{10}$/.test(id))) throw Error('상품번호 형식 오류');
  return [...numbers];
}

// The main accordion permits multiple open panels. Restore the default rate tab
// after taking the maturity and early withdrawal shots, then verify the whole page.
async function expandedCapture(page, filename) {
  const toggles = page.locator('main .accordion-title[aria-expanded]:visible');
  if (!await toggles.count()) throw Error('전체 캡처 대상 미확인');
  for (const toggle of await toggles.all()) {
    if (await toggle.getAttribute('aria-expanded') !== 'true') await toggle.click();
  }
  const rates = page.locator('main [data-irt-tab="D1"]');
  if (await rates.isVisible()) await rates.click();
  await page.evaluate(() => window.scrollTo(0,0));
  await page.waitForFunction(() => {
    const buttons = [...document.querySelectorAll('main .accordion-title[aria-expanded]')]
      .filter(el => el.getClientRects().length);
    const rate = document.querySelector('main [data-irt-tabpanel="D1"]');
    return buttons.length && (!rate || rate.getClientRects().length) && buttons.every(button => {
      const panel = button.nextElementSibling;
      return button.getAttribute('aria-expanded') === 'true' &&
        panel?.matches('.accordion-panel') && panel.getClientRects().length &&
        panel.clientHeight >= panel.scrollHeight - 1;
    });
  },null,{timeout:5000});
  // Keep the OCR rectangles from the high-resolution sections usable on the
  // expanded page. Hidden rate tabs have no corresponding region on this image.
  const regions = await page.evaluate(() => {
    const {scrollWidth:w,scrollHeight:h} = document.documentElement;
    const areas = {};
    for (const [key,selector] of Object.entries({
      top:'.prod-detail', info:'main #sect1', rates:'main #sect2', history:'main #sect7'
    })) {
      const element = document.querySelector(selector);
      if (!element) continue;
      const rect = element.getBoundingClientRect();
      if (rect.width && rect.height) areas[key] = {
        x:(rect.left+scrollX)/w, y:(rect.top+scrollY)/h, w:rect.width/w, h:rect.height/h
      };
    }
    return areas;
  });
  await page.screenshot({path:filename,fullPage:true,animations:'disabled'});
  return regions;
}

async function capture(browser, dir, id, primary, documents, deposit) {
  const url = new URL(home);
  url.searchParams.set('fnc_prd_no', id);
  const bytes = id === primary ? fs.readFileSync('data/home.html') : download(url);
  fs.writeFileSync(path.join(dir,id+'.html'),bytes);
  const page = await browser.newPage({viewport:{width:480,height:860},isMobile:true,
    hasTouch:true,deviceScaleFactor:1.5,reducedMotion:'reduce'});
  page.setDefaultTimeout(15000);
  try {
    // Render the exact response used for extraction, including the verified primary HTML.
    await page.route(url.href, route => route.fulfill({body:bytes,contentType:'text/html; charset=utf-8'}));
    await page.goto(url.href,{waitUntil:'domcontentloaded'});
    const title = await page.locator('.prod-detail h2.lead').innerText();
    if (normalize(title) !== normalize(deposit?.name || product.name) || await page.locator('input#FNC_PRD_NO').inputValue() !== id)
      throw Error('상품명 또는 상품번호 불일치');
    const result = {id,url:url.href,title,htmlHash:digest(bytes),shots:{},files:{}};
    async function shot(name, element) {
      const filename = id+'-'+name+'.png';
      await element.screenshot({path:path.join(dir,filename),animations:'disabled'});
      result.shots[name] = filename;
    }
    await page.evaluate(() => document.fonts.ready);
    const top = page.locator('.prod-detail');
    const amounts = bytes.toString().match(/class="num roll-num">([\d.]+)<[\s\S]*?id="calc2_maxIrt">([\d.]+)</);
    if (!amounts && !deposit) throw Error('상단 금리 미확인');
    if (deposit) {
      // Wait for the bank’s rolling counters to finish before taking the screenshot.
      await page.waitForTimeout(1200);
    } else await page.waitForFunction(([base,max]) => {
      const text = document.querySelector('.prod-detail').innerText.replace(/\s/g,'');
      return text.includes('기본'+base+'%') && text.includes('연최고'+max+'%');
    },amounts.slice(1));
    result.top = await top.innerText();
    await shot('top',top);
    for (const [section,name] of [[2,'rates'],[1,'info'],[7,'history'],[3,'links']]) {
      const trigger = page.locator('main div#acc'+section);
      const panel = page.locator('main #sect'+section);
      if (deposit && (!await trigger.isVisible() || !await panel.count())) continue;
      if (!await panel.isVisible()) await trigger.click();
      await panel.waitFor({state:'visible'});
      await page.waitForFunction(n => {
        const el = document.querySelector('main #sect'+n);
        return el.clientHeight > 0 && el.clientHeight >= el.scrollHeight - 1;
      },section);
      await shot(name,panel);
      if (deposit || name === 'rates' || name === 'history') result[name] = await panel.innerText();
      // Preserve the applied-rate table above. These optional tabs contain separate rules.
      if (name === 'rates') {
        for (const [tab, key] of [['D2','maturity'], ['D3','early']]) {
          const button = panel.locator('[data-irt-tab="'+tab+'"]');
          const details = panel.locator('[data-irt-tabPanel="'+tab+'"]');
          if (!await button.isVisible() || !await details.count() || !(await details.textContent()).trim()) continue;
          try {
            await button.click({timeout:2500});
            await details.waitFor({state:'visible', timeout:2500});
            if ((await details.innerText()).trim()) await shot(key,panel);
          } catch (error) {
            console.warn(id, key, '추가 금리 탭 캡처 미확인',error.name);
          }
        }
      }
    }
    const full = id+'-full.png';
    result.fullRegions = await expandedCapture(page,path.join(dir,full));
    result.captured = new Date().toISOString();
    result.shots.full = full;
    result.fullExpanded = true;
    const links = await page.locator('main #sect3 a').evaluateAll(nodes =>
      nodes.map(a => ({name:a.textContent,action:a.getAttribute('onclick')})));
    if (deposit) return {...result,links};
    for (const [type,suffix] of [['description','상품설명서'],['terms','특약']]) {
      const matches = links.filter(a => normalize(a.name) === normalize(product.name+suffix));
      const serial = matches.length === 1 && matches[0].action?.match(/fileDown2\(['"](\d+)['"],\s*['"]19['"]\)/)?.[1];
      if (!serial) throw Error(suffix+' 링크 미확인');
      if (id === primary && type === 'description' && serial !== attachment.searchParams.get('ANEX_FIL_SRNO'))
        throw Error('점검 설명서 변경');
      if (!documents[serial]) {
        const address = new URL(attachment);
        address.searchParams.set('ANEX_FIL_SRNO', serial);
        const pdf = address.href === attachment.href ? fs.readFileSync('data/product.pdf') : download(address);
        if (pdf.subarray(0,5).toString() !== '%PDF-') throw Error('PDF 형식 오류');
        fs.writeFileSync(path.join(dir,serial+'.pdf'),pdf);
        documents[serial] = {type,source:address.href,sha256:digest(pdf)};
      }
      if (documents[serial].type !== type) throw Error('첨부 구분 충돌');
      result.files[type] = serial;
    }
    return result;
  } finally { await page.close(); }
}

async function collect(dir) {
  if (home.origin !== 'https://m.knbank.co.kr' || home.pathname !== '/ib20/mnu/MBWSFM020101000' ||
      attachment.origin !== home.origin || attachment.pathname !== '/ib20/fil/ADMCSC143MNGA3TM')
    throw Error('원문 주소 확인 필요');
  const primary = home.searchParams.get('fnc_prd_no');
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({javaScriptEnabled:false});
    const listing = download(catalog);
    const ids = await candidates(page,listing.toString(),primary,JSON.parse(fs.readFileSync('data/products.json')));
    await page.close();
    const run = {primary,catalog,products:[],documents:{},errors:[]};
    for (const id of ids) {
      try {
        const row = await capture(browser,dir,id,primary,run.documents);
        run.products.push(row);
        console.log('홈페이지 캡처 · '+id+' · 설명서 '+row.files.description+' · 특약 '+row.files.terms);
      } catch (error) {
        if (id === primary) throw error;
        run.errors.push(id+' 수집 보류 · '+error.message.split('\n')[0].slice(0,120));
      }
    }
    fs.writeFileSync(path.join(dir,'capture.json'),JSON.stringify(run,null,2));
  } finally { await browser.close(); }
}
if (require.main === module) collect(process.argv[2]).catch(e => { console.error(e); process.exitCode=1; });
module.exports = {expandedCapture, candidates, listingRows, capture, catalog, normalize, download, digest, attachment, home};
