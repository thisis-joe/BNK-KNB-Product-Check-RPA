const {chromium} = require('../automation/node_modules/playwright-core');
const {expandedCapture} = require('../automation/capture.cjs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),'expanded-'));
  try {
    const page = await browser.newPage({viewport:{width:480,height:400}});
    await page.setContent('<main>'+[1,2,3,7].map(i=>
      `<div class="accordion-title" aria-expanded="false" onclick="this.setAttribute('aria-expanded','true');this.nextElementSibling.hidden=false">열기</div>
       <div id="sect${i}" class="accordion-panel" hidden style="height:420px">${i}</div>`).join('')+
      '<button data-irt-tab="D1" onclick="this.nextElementSibling.hidden=false">기본</button><div data-irt-tabpanel="D1" hidden>적용이율</div></main>');
    const file = path.join(dir,'test.png');
    const regions = await expandedCapture(page,file);
    assert(regions.info.y < regions.rates.y && regions.rates.y < regions.history.y);
    assert(regions.history.y + regions.history.h <= 1);
    assert(regions.rates.h > 0 && regions.info.w > 0);
    assert.equal(await page.locator('main .accordion-panel:visible').count(),4);
    assert.equal(await page.locator('[data-irt-tabpanel]:visible').count(),1);
    assert(fs.readFileSync(file).readUInt32BE(20) >= 1680);
    console.log('PASS full screenshot includes all four open panels and the default rates tab');
  } finally {
    await browser.close();
    fs.rmSync(dir,{recursive:true});
  }
})();
