// Exercise the configured dialog without forwarding any write to the service.
'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const base = process.env.BASE || 'http://127.0.0.1:8774/';
(async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const p = await browser.newPage({viewport:{width:390,height:830}});
    const id='0000210872', endpoint=new URL('/api/deposits/'+id, base).href;
    const data = await (await p.request.get(endpoint+'/desk')).json();
    const status = await (await p.request.get(endpoint)).json();
    const posts=[];
    assert(data.mail.attachments.length===2);
    Object.assign(data.mail,{ready:true,sender:'desk@example.org',to:'owner@example.org'});
    await p.route('**/*',route=>{
      const req=route.request();
      if (req.method()!=='GET') {
        posts.push([new URL(req.url()).pathname,req.headers()['x-inspection']]);
        status.delivery='sent';
        return route.fulfill({json:{}});
      }
      if (req.url()===endpoint) return route.fulfill({json:status});
      if (req.url()===endpoint+'/desk') return route.fulfill({json:data});
      return route.continue();
    });
    await p.goto(base);
    await p.fill('#find','The든든예금');
    await p.press('#find','Enter');
    await p.waitForSelector('#snapshot[alt^="'+id+' "]');
    await p.click('#notify');
    assert.equal(await p.textContent('#recipient'),data.mail.to);
    assert.equal(await p.getAttribute('#report','href'),'/report/'+data.id);
    for (const width of [320,390,1200]) {
      await p.setViewportSize({width,height:820});
      assert(await p.locator('#mail, .letter, #mail footer').evaluateAll(ls=>ls.every(l=>l.scrollWidth<=l.clientWidth)));
    }
    assert(await p.isEnabled('#send'));
    assert.deepEqual(posts,[]);
    await p.click('#send');
    await p.waitForSelector('#send',{state:'hidden'});
    assert.deepEqual(posts,[['/api/send',data.id]]);
    assert(await p.isHidden('#draft'));
    assert.match(await p.textContent('#notice'),/접수했습니다/);
    await p.keyboard.press('Escape');
    await p.fill('#find','포춘적금');
    await p.press('#find','Enter');
    await p.waitForSelector('#snapshot[alt^="0000212114 "]');
    await p.click('#notify');
    assert.doesNotMatch(await p.textContent('#body'),/0000210872/);
    assert((await p.getAttribute('#report','href')).endsWith('-0000212114'));
    console.log('PASS configured send, receipt, no duplicate, product switch and responsive widths');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
