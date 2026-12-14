// Read real saved results. Only intercept a simulated technical retry, never send a submission.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const base = process.env.BASE || 'http://127.0.0.1:8769/';
(async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:1220,height:850},hasTouch:true});
    page.setDefaultTimeout(6000);
    const errors = [],posts = [];
    page.on('pageerror',err=>errors.push(err.message));
    page.on('popup',()=>errors.push('popup'));
    await page.route('**/*',r=>{
      if (r.request().method()==='GET') return r.continue();
      posts.push([r.request().url(),r.request().headers()['x-product']]);
      return r.fulfill({status:202,json:{}});
    });
    // Open the saved batch even when a more recent individual check exists.
    const status = await (await page.request.get(base+'api/status')).json();
    const batch = await (await page.request.get(base+'api/deposits/0000211861/desk')).json();
    await page.route('**/api/status',r=>r.fulfill({json:{...status,batch:true,inspection:batch.id}}));
    await page.goto(base);
    await page.waitForSelector('#list button');
    const data = await (await page.request.get(base+'api/operations')).json();
    const allRows = Object.values(data.rows);
    const rows = allRows.filter(row=>!row.public);
    assert.equal(rows.length,62);
    assert(rows.every(row=>row.shots>=6 && row.state!=='failed'));
    assert(data.full.shots>=372);
    await page.click('#opsButton');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'flow');
    assert(await page.isVisible('#flowPane'));
    await page.click('#overview');
    await page.waitForSelector('.caseRow');
    assert.equal(await page.locator('.caseRow').count(),allRows.length);
    assert.equal(await page.textContent('#queueLabel'),'최신 결과 · '+allRows.length+'건');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'overview');
    await page.click('[data-scope=failed]');
    assert.equal(await page.locator('.caseRow').count(),allRows.filter(row=>row.state==='failed').length);
    await page.click('[data-scope=docs]');
    assert(await page.locator('.caseRow').count()>0);
    await page.click('#runs');
    await page.waitForSelector('#records tr');
    assert.match(await page.innerText('#records'),/전체/);
    await page.click('#logs');
    await page.waitForFunction(()=>document.querySelector('#log').textContent.includes('대조 완료'));
    await page.click('#overview');
    for (const width of [320,390,768,1050,1440]) {
      await page.setViewportSize({width,height:860});
      assert(await page.evaluate(()=>['ops','monitoring','queue'].every(id=>{
        const e=document.getElementById(id);return e.scrollWidth<=e.clientWidth;
      })));
    }
    await page.keyboard.press('Escape');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'opsButton');
    await page.click('#opsButton');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'flow');
    assert(await page.isVisible('#flowPane'));
    await page.click('#overview');
    await page.click('[data-scope=all]');
    await page.fill('#opsQuery','포춘');
    await page.click('.caseRow button');
    await page.waitForSelector('#snapshot[src*="0000212114-"]');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'evidenceTitle');
    await page.locator('#image').evaluate(im=>im.decode());
    assert(await page.isVisible('#paper'));
    assert(await page.isVisible('#termsPaper'));
    assert.equal(await page.locator('#toggleTerms').count(),0);
    await page.focus('#termsPaper');
    await page.keyboard.press('End');
    await page.waitForFunction(()=>document.querySelector('#termsPage').textContent==='2 / 2');
    await page.locator('#termsImage2').evaluate(im=>im.decode());
    assert.equal(await page.textContent('#termsPage'),'2 / 2');
    assert(await page.isVisible('#notify'));
    await page.setViewportSize({width:390,height:840});
    for (const row of rows) {
      await page.fill('#find',row.name);
      await page.locator('#product [data-id="'+row.id+'"]').click();
      await page.waitForSelector('#snapshot[alt^="'+row.id+' "]');
      await page.locator('#snapshotLink img').evaluateAll(images=>Promise.all(images.map(im=>im.decode())));
      assert.equal(await page.locator('#captures #webPage, #webFull, #webPrev, #webNext').count(),0);
      assert(await page.locator('#webPaper').evaluate(p=>p.scrollHeight>p.clientHeight),row.id);
      await page.locator('#paper img').evaluateAll(images=>Promise.all(images.map(im=>im.decode())));
      assert.equal(await page.textContent('#desk h1'),row.name);
      const guidance = await page.textContent('#phrase');
      assert.match(guidance,/^고객님, /);
      assert.doesNotMatch(guidance,/미확인|비교 보류|undefined|NaN/);
      if (row.id==='0000211861') {
        assert.match(guidance,/12개월.*2\.00%.*2\.30%.*0\.30%p.*2\.3%.*\n.*가입일/);
        await page.locator('#list button').filter({hasText:'거래감사 우대금리'}).click();
        assert.match(await page.textContent('#phrase'), /1\.45%.*1\.30%.*특약에는 1\.30%/);
      }
      assert.equal(await page.textContent('#homeNumber'),'상품번호 '+row.id);
      assert.equal(await page.locator('#evidence select').count(),0);
      for (const type of ['description','terms']) {
        const label=await page.textContent('#'+type+'Number');
        if (label) assert(row.files.includes(type) && label.includes(row.id),row.id);
        if (!row.files.includes(type)) assert.equal(label,'');
      }
      assert.equal(await page.isVisible('#termsTools'),row.files.includes('terms'));
      assert.equal(await page.isVisible('#termsPaper'),row.files.includes('terms'));
      if (!row.files.includes('terms')) {
        assert.match(await page.textContent('#termsStatus'),/첨부된 특약이 없습니다/);
        assert.equal(await page.locator('#termsPaper img').count(),0);
        assert.equal(await page.getAttribute('#termsDownload','href'),null);
      }
      assert.equal(await page.locator('.switch b').evaluateAll(ns=>ns.reduce((n,b)=>n+Number(b.textContent),0)),17);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),row.id);
      const count=Number(await page.textContent('#pending b'));
      assert.equal(await page.isVisible('#notify'),count>0);
      if (count) {
        await page.click('#notify');
        assert((await page.innerText('#subject')).includes(row.id));
        assert((await page.innerText('#body')).includes(row.name));
        assert.equal((await page.innerText('#body')).match(/^• /gm)?.length,count);
        assert(await page.isVisible('#send'));
        assert(await page.isVisible('#files'));
        assert.equal(await page.textContent('#csv'),'재검토목록.csv');
        assert.equal(await page.getAttribute('#report','href'),'/report/'+row.run+'-'+row.id);
        assert.equal(await page.getAttribute('#draft','href'),'/draft/'+row.run+'-'+row.id);
        assert(await page.isVisible('#draft'));
        if (row.id==='0000210872') {
          const [download]=await Promise.all([page.waitForEvent('download'),page.click('#draft')]);
          const eml=await require('node:fs/promises').readFile(await download.path(),'utf8');
          assert.match(eml,/^X-Unsent: 1/);
          assert.match(eml,/Content-Type: text\/csv/i);
          assert.match(eml,/Content-Type: application\/pdf/i);
          assert.equal((eml.match(/Content-Disposition: attachment/g)||[]).length,2);
          const report=await page.request.get(new URL(await page.getAttribute('#report','href'),base).href);
          assert((await report.body()).subarray(0,5).equals(Buffer.from('%PDF-')));
        }
        await page.keyboard.press('Escape');
      }
    }
    await page.fill('#find','담보대출');
    await page.locator('#product [role=option]').first().click();
    assert(!await page.isVisible('#desk'));
    assert.deepEqual(posts,[]);
    const failed = data.rows['0000212114'];
    failed.state='failed';failed.errors=['PDF 판독 실패'];
    await page.route('**/api/operations',r=>r.fulfill({json:data}));
    await page.click('#opsButton');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'flow');
    assert(await page.isVisible('#flowPane'));
    await page.click('#overview');
    await page.click('[data-scope=failed]');
    await page.locator('.caseRow').filter({hasText:failed.id}).getByText('재시도',{exact:true}).click();
    assert.deepEqual(posts,[[base+'api/deposits','0000212114']]);
    assert.deepEqual(errors,[]);
    console.log('PASS all 62 saved inspections, screenshots, PDFs, isolation, operations, retry target, keyboard and responsive widths');
  } finally {await browser.close();}
})().catch(e=>{console.error(e.stack.slice(0,600));process.exitCode=1;});
