'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright-core');
const {listingRows, capture, catalog, normalize, download, digest, attachment, home} = require('./capture.cjs');
const archive = require('./products.json');

function save(dir, file, data) {
  const name = path.join(dir,file);
  fs.writeFileSync(name+'.tmp', JSON.stringify(data));
  fs.renameSync(name+'.tmp',name);
}
function targets(saved, live, selected) {
  const rows = new Map();
  for (const row of [...saved.filter(p=>p.group==='예금'), ...live]) {
    if (!/^\d{10}$/.test(row.id) || !row.name.trim()) throw Error('예금 목록 형식 오류');
    rows.set(row.id, {id:row.id,name:row.name.trim()});
  }
  const primary = rows.get(selected);
  if (selected && !primary) throw Error('점검 대상 아님');
  for (const id of archive.archivedNumbers) {
    if (!rows.has(id)) rows.set(id,{id,name:archive.name,alternate:true});
  }
  return [...rows.values()].filter(row=>!primary || normalize(primary.name)===normalize(row.name));
}

function address(link, id) {
  const regular = link.action?.match(/fileDown\(['"](\d+)['"]\)/);
  const library = link.action?.match(/fileDown2\(['"](\d+)['"],\s*['"]19['"]\)/);
  if (library) {
    const url = new URL(attachment);
    url.searchParams.set('ANEX_FIL_SRNO',library[1]);
    return url;
  }
  if (!regular) throw Error('첨부 주소 형식 변경');
  const url = new URL('/ib20/fil/MBWSFM021DETA01M',home);
  url.search = new URLSearchParams({action_type:'act',ib20_cur_mnu:'MBWSFM020101000',FPM_ACTION_TYPE:'D',
    PRD_ANEX_FIL_NO:regular[1],FNC_PRD_NO:id,ib20_cur_mnu_file:'MBWSFM020101000',updownloadType:'download'});
  return url;
}
function attachments(dir,row,documents) {
  for (const [type,pattern] of [['description',/설명서/],['terms',/특약/]]) {
    const matches = row.links.filter(l=>pattern.test(normalize(l.name)));
    const exact = matches.filter(l=>normalize(l.name).includes(normalize(row.title)));
    const options = exact.length ? exact : matches;
    if (options.length !== 1) {
      row.notes.push((type==='terms'?'특약':'설명서')+(options.length?' 후보 복수 · 자동 선택 보류':' 링크 없음'));
      continue;
    }
    try {
      const url = address(options[0],row.id);
      const pdf = download(url);
      if (pdf.subarray(0,5).toString()!=='%PDF-') throw Error('첨부 PDF 형식 오류');
      const hash = digest(pdf);
      const serial = String(BigInt('0x'+hash.slice(0,24)));
      if (!documents[serial]) {
        fs.writeFileSync(path.join(dir,serial+'.pdf'),pdf);
        documents[serial] = {type,source:url.href,sha256:hash};
      }
      row.files[type] = serial;
    } catch (error) {
      row.errors.push((type==='terms'?'특약':'설명서')+' 다운로드 실패 · '+error.message.split('\n')[0].slice(0,50));
    }
  }
}
async function run(dir) {
  if (home.origin!=='https://m.knbank.co.kr' || attachment.origin!==home.origin) throw Error('원문 주소 확인 필요');
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const mode = process.argv[3];
    if (mode !== '--capture') {
      const parser = await browser.newPage({javaScriptEnabled:false});
      const saved = JSON.parse(fs.readFileSync('data/products.json'));
      let live = [];
      const errors = [];
      try { live = await listingRows(parser,download(catalog).toString()); }
      catch { errors.push('공식 목록 확인 실패 · 저장된 목록 사용'); }
      await parser.close();
      const rows = targets(saved,live,process.env.DEPOSIT_ID);
      save(dir,'targets.json',rows);
      save(dir,'catalog.json',{errors,total:rows.length,alternate:rows.filter(p=>p.alternate).length});
      if (mode === '--catalog') return;
    }
    const rows = JSON.parse(fs.readFileSync(path.join(dir,'targets.json')));
    const {errors} = JSON.parse(fs.readFileSync(path.join(dir,'catalog.json')));
    const result = {catalog,products:[],documents:{},errors};
    for (const entry of rows) {
      const start = Date.now();
      const row = {...entry,errors:[],notes:[]};
      save(dir,'progress.json',{key:'DepositCapture',step:'공시 수집',id:row.id,name:row.name,done:result.products.length,total:rows.length});
      try {
        Object.assign(row,await capture(browser,dir,row.id,null,result.documents,row));
        attachments(dir,row,result.documents);
      } catch (error) {
        row.errors.push('홈페이지 수집 실패 · '+error.message.split('\n')[0].slice(0,85));
      }
      row.elapsed = Date.now()-start;
      result.products.push(row);
      save(dir,'capture.json',result);
      console.log('공시 수집',row.id,row.name,Object.keys(row.shots||{}).length,'장',row.errors.join(' '));
    }
    save(dir,'progress.json',{key:'DepositCapture',step:'공시 수집',done:rows.length,total:rows.length});
    save(dir,'captured.json',{total:rows.length,shots:result.products.reduce((n,r)=>n+Object.keys(r.shots||{}).length,0),
      documents:Object.keys(result.documents).length, errors:result.products.filter(r=>r.errors.length).length});
  } finally { await browser.close(); }
}
if (require.main === module) run(process.argv[2]).catch(e=>{console.error(e);process.exitCode=1;});
module.exports = {targets,address};
