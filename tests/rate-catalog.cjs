const {chromium} = require('../automation/node_modules/playwright-core');
const {candidates} = require('../automation/capture.cjs');
const assert = require('node:assert/strict');
(async()=>{
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({javaScriptEnabled:false});
    const html = `<span id="TOT_CNT_SHOW">3</span>
      <a onclick="goDetail('0000211992')">경남은행 다시 ON 정기예금</a>
      <a onclick="goDetail('0000999900')">경남은행「다시 on」정기 예금</a>
      <a onclick="goDetail('0000999901')">경남은행 다시 ON 정기예금Ⅱ</a>`;
    const numbers = await candidates(page,html,'0000211861',[]);
    assert.deepEqual(numbers,['0000211861','0000211992','0000999900']);
    await assert.rejects(candidates(page,html.replace('>3<','>4<'),'0000211861',[]));
    console.log('PASS exact name, unseen number, duplicate and incomplete catalog');
  } finally { await browser.close(); }
})();
