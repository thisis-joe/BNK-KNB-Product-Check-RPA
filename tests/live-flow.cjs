// Use the server's actual saved inspections. Intercept every write, including retries.
'use strict';
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const base = process.env.BASE || 'http://127.0.0.1:8773/';
(async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const p = await browser.newPage({viewport:{width:1330,height:910}});
    p.setDefaultTimeout(45000);
    const errors=[], posts=[];
    p.on('pageerror',e=>errors.push(e.message));
    let simulated=null;
    await p.route('**/*',r=>{
      const request=r.request(), url=new URL(request.url());
      if (request.method()!=='GET') {
        posts.push([url.pathname,request.headers()['x-product'],request.headers()['x-run']]);
        return r.fulfill({status:202,json:{id:'test'}});
      }
      if (url.pathname.startsWith('/api/flow') && simulated) return r.fulfill({json:simulated});
      return r.continue();
    });
    const state=await (await p.request.get(base+'api/flow')).json();
    // Replaying archived sources doesn't execute the capture stages exercised here.
    const full=state.runs.find(r=>!r.precise && !r.selected && r.state==='완료' && r.trigger!=='수집 원문 재점검');
    const record=await (await p.request.get(base+'api/flow/'+full.id)).json();
    await p.goto(base);
    await p.click('#opsButton');
    assert.deepEqual(await p.locator('#ops .tabs button[aria-pressed]').allTextContents(),
      ['UiPath(자동화흐름)','상품별 점검 결과','점검 기준','실행 이력','로그']);
    assert.equal(await p.getAttribute('#flow','aria-pressed'),'true');
    assert(await p.isVisible('#flowPane'));
    assert(!await p.isVisible('#monitoring'));
    await p.waitForSelector('#steps button');
    await p.waitForSelector('#inspectionTarget:enabled');
    const select=p.locator('#inspectionTarget');
    assert.equal(await select.inputValue(),'');
    assert.equal(await select.locator('option').first().textContent(),'전체');
    assert.equal(await select.locator('option').count(),require('../data/products.json').length+1);
    await p.click('#overview');
    await p.waitForSelector('#planned:not(:empty)');
    assert.match(await p.innerText('#planned'),/UiPath/);
    await p.click('#flow');
    await p.waitForSelector('#flowRun option:nth-child(2)',{state:'attached'});
    await p.selectOption('#flowRun',full.id);
    await p.waitForFunction(id=>document.querySelector('#steps').dataset.id===id,full.id);
    assert.equal(await p.locator('#steps [data-state=done]').count(),record.current.scope==='all'?8:7);
    await p.click('[data-key=DepositCapture]');
    assert.match(await p.innerText('#stepInfo'),/캡처 .*장/);
    const capture=record.current.steps.find(s=>s.key==='DepositCapture');
    const expected=new Date(capture.start+9*3600000).toISOString().slice(11,23);
    assert((await p.innerText('#stepInfo')).includes(expected));
    await p.click('#rules');
    await select.selectOption('0000212114');
    await p.waitForFunction(()=>document.querySelector('.ruleIntro').innerText.includes('0000212114'));
    assert.equal(await p.locator('#rulesPane .rule').count(),6);
    for (const width of [320,390,768,1330]) {
      await p.setViewportSize({width,height:850});
      for (const id of ['rules','flow']) {
        await p.click('#'+id);
        assert(await p.locator('#ops,#ops .tabs,#'+id+'Pane').evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth)));
      }
    }
    await p.click('#runs');
    await p.keyboard.press('Escape');
    await p.waitForSelector('#ops',{state:'hidden'});
    assert(await p.locator('#opsButton').evaluate(b=>b===document.activeElement));
    simulated=structuredClone(record);
    simulated.busy=false;
    await p.click('#opsButton');
    assert.equal(await p.getAttribute('#flow','aria-pressed'),'true');
    assert(await p.isVisible('#flowPane'));
    await p.waitForSelector('#startInspection:enabled');
    assert.equal(await select.inputValue(),'');
    await p.click('#startInspection');
    await p.waitForSelector('#flowPane');
    await select.selectOption('0000212114');
    await p.click('#startInspection');
    await p.waitForSelector('#startInspection:enabled');
    assert.deepEqual(posts,[['/api/deposits/all',undefined,'1'],['/api/deposits','0000212114','1']]);
    simulated.busy=simulated.current.running=true;
    const stage=simulated.current.steps[3];
    Object.assign(stage,{state:'running',start:simulated.now-3000,end:null});
    simulated.current.steps=simulated.current.steps.slice(0,4);
    await p.click('#reload');
    await p.waitForSelector('#startInspection:disabled');
    await p.click('[data-key=Load]');
    const old=await p.innerText('#time-DepositCapture');
    await p.waitForFunction(t=>document.querySelector('#time-DepositCapture').innerText!==t,old);
    assert.equal(await p.getAttribute('[data-key=Load]','aria-pressed'),'true');
    await p.click('#followStep');
    assert.equal(await p.getAttribute('[data-key=DepositCapture]','aria-pressed'),'true');
    simulated.busy=simulated.current.running=false;
    stage.state='failed';
    await p.click('#reload');
    await p.waitForSelector('#stepInfo .stageAction');
    simulated.current.steps=[];
    await p.click('#reload');
    await p.waitForSelector('#flowIssue:not(:empty)');
    assert(!await p.isVisible('#steps'));
    assert.deepEqual(errors,[]);
    console.log('PASS default, single/all, live timing, history, busy, errors, rules, keyboard, widths');
  } finally {await browser.close();}
})().catch(e=>{console.error(e.stack.slice(0,680));process.exitCode=1;});
