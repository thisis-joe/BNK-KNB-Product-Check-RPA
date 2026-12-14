'use strict';
let flowTimer, clockTimer, flowData, clockAt, runId='', selectedStep='', following=true;
let flowRequest=0, submitting=false, connected=false;
const stateLabel={waiting:'대기', running:'진행 중', done:'완료', failed:'실패', skipped:'미실행', interrupted:'중단', blocked:'시작 실패'};
let targetsRequest=0;
const targetList=$('inspectionTarget');
const targetNames=new Map(), targetGroups=new Map();
function enableStart() {
  $('startInspection').disabled=!connected || submitting || flowData?.busy || targetList.disabled;
  label('startInspection',submitting?'요청 중…':flowData?.busy?'점검 중':'점검 실행');
}
async function loadTargets() {
  targetList.disabled=true;
  $('startInspection').disabled=true;
  const ticket=++targetsRequest;
  targetList.replaceChildren(new Option('전체','',true,true));
  try {
    const products=await read('/api/products');
    if (ticket!==targetsRequest || !ops.open) return;
    if (!products.length) throw Error();
    targetNames.clear();
    targetGroups.clear();
    const options=document.createDocumentFragment();
    for (const p of products) {
      targetGroups.set(p.id,p.group);
      targetNames.set(p.id,p.name);
      options.append(new Option('['+p.group+'] '+p.name+' · '+p.id,p.id));
    }
    targetList.append(options);
    targetList.disabled=false;
  } catch {
    text('startNotice','상품 목록을 불러오지 못했습니다. 새로고침으로 다시 시도하세요.');
  }
  enableStart();
}
const runLabel=r=>r.precise?'다시 ON 정밀 점검':r.selected?(targetNames.get(r.selected)||'개별 점검')+' · '+r.selected:r.scope==='all'?'전체 상품 점검':'예금 전체 점검';
function clock(ms) {
  if (ms==null) return '—';
  const t=Math.max(0,ms);
  if (t<1000) return Math.floor(t)+'ms';
  const tenths=Math.round(t/100);
  const min=Math.floor(tenths/600);
  return (min?min+'분 ':'')+(tenths%600/10).toFixed(1)+'초';
}
function elapsedOf(step) {
  return step.state==='running' && connected ? flowData.now+performance.now()-clockAt-step.start : step.ms;
}
function paintTimes() {
  if (!connected || opsTab!=='flow' || !flowData?.current) return;
  const r=flowData.current;
  const elapsed=r.running?flowData.now+performance.now()-clockAt-r.start*1000:r.duration*1000;
  text('elapsed',r.interrupted || !Number.isFinite(elapsed)?'시간 미확인':clock(elapsed));
  for (const step of r.steps) {
    const label=clock(elapsedOf(step));
    if ($('time-'+step.key)) text('time-'+step.key,label);
    if (selectedStep===step.key && $('stepTime')) text('stepTime',label);
  }
}
function monitorFlow() {
  text('startNotice','');
  document.querySelector('.inspectControls').hidden=legacy;
  if (legacy) return;
  flowData=null;
  $('flowSummary').hidden=$('flowPane').querySelector('.flowGrid').hidden=true;
  text('flowIssue','');
  text('syncState','연결 중…');
  loadTargets();
  runId=''; selectedStep=''; following=true;
  clockTimer=setInterval(paintTimes,200);
}
function stopFlow() {
  clearTimeout(flowTimer);
  clearInterval(clockTimer);
  ++flowRequest;
  connected=false;
  $('startInspection').disabled=true;
}
async function updateFlow() {
  clearTimeout(flowTimer);
  if (!ops.open) return;
  const req=++flowRequest;
  try {
    const data=await read('/api/flow'+(runId?'/'+runId:''));
    if (req!==flowRequest || !ops.open) return;
    clockAt=performance.now();
    connected=true;
    const previous=flowData?.current;
    flowData=data;
    enableStart();
    if (opsTab==='flow') drawFlow(previous);
  } catch {
    if (req!==flowRequest) return;
    connected=false;
    enableStart();
    $('flowPane').dataset.live='false';
    text('syncState','연결 끊김 · 재연결 중');
  } finally {
    if (req===flowRequest && ops.open) flowTimer=setTimeout(updateFlow,opsTab==='flow'||flowData?.busy?1000:4000);
  }
}
$('startInspection').onclick=async()=>{
  if (submitting || $('startInspection').disabled) return;
  const target=targetList.value;
  const headers={'X-Run':'1'};
  if (target) headers['X-Product']=encodeURIComponent(target);
  text('startNotice','');
  submitting=true;
  $('startInspection').disabled=true;
  label('startInspection','요청 중…');
  try {
    const response=await fetch(target?'/api/deposits':'/api/deposits/all',{method:'POST',headers});
    if (!response.ok && response.status!==409) throw Error();
    if (response.ok) await response.json();
    runId=''; selectedStep=''; following=true;
    if (ops.open) {
      $('flow').focus();
      await loadOps('flow');
      if (response.status===409) text('startNotice','실행 중인 점검이 있어 기존 진행 상황을 표시합니다.');
    }
    await poll();
  } catch {
    text('startNotice','점검 접수 여부를 확인할 수 없습니다. 실행 이력을 확인하세요.');
  } finally {
    submitting=false;
    if (ops.open) updateFlow();
  }
};
$('flowRun').onchange=()=>{
  runId=$('flowRun').value;
  following=true;
  selectedStep='';
  updateFlow();
};
$('followStep').onclick=()=>{
  following=!following;
  drawFlow();
};
function drawFlow(previous) {
  const {current:r,runs}=flowData;
  $('flowPane').dataset.live=String(!!r?.running);
  text('syncState',r?.running?'실시간 · 1초 간격':'최근 기록');
  const choices=$('flowRun');
  const signature=JSON.stringify(runs);
  if (choices.dataset.signature!==signature) {
    choices.replaceChildren(new Option('최신 실행 자동 표시',''),...runs.map(x=>
      new Option(x.started.slice(5)+' · '+x.trigger+' · '+runLabel(x)+' · '+x.state,x.id)));
    choices.dataset.signature=signature;
    choices.value=runId;
  }
  const hasSteps=!!r?.steps.length;
  $('flowPane').querySelector('.flowGrid').hidden=!hasSteps;
  $('flowSummary').hidden=!r;
  text('flowIssue',!r?'아직 조회할 실행 기록이 없습니다.':!hasSteps?
    (r.running?'실행 정보를 준비하고 있습니다.':'단계별 시간 기록을 시작하기 전의 실행입니다. 전체 소요 시간만 제공합니다.'):
    [r.interrupted?'실행이 중단되었습니다. 확인되지 않은 소요 시간은 표시하지 않습니다.':'',...(r.errors||[])].filter(Boolean).join(' '));
  if (!r) return;
  const current=r.steps.find(s=>['failed','interrupted','running','blocked'].includes(s.state)) ||
    r.steps.filter(s=>s.state==='done').at(-1) || r.steps[0];
  const priorStep=selectedStep;
  const changed=r.id!==previous?.id;
  if (changed && previous) following=true;
  if (following || !selectedStep) selectedStep=current?.key;
  active('followStep',following);
  text('flowName',r.trigger+' · '+runLabel(r)+' · '+(r.running?'진행 중':r.state||'중단'));
  text('flowTime',r.started+(r.completed?' ~ '+r.completed.slice(11):' 시작')+' · '+r.id.slice(0,10));
  if (!hasSteps) { paintTimes(); return; }
  if ($('steps').dataset.id!==r.id || !$('steps').children.length) {
    $('steps').dataset.id=r.id;
    $('steps').replaceChildren(...r.steps.map((s,i)=>{
      const li=node('li','');
      const button=node('button','');
      button.dataset.key=s.key;
      const time=node('span','','stepTime');
      time.id='time-'+s.key;
      button.append(node('b',String(i+1).padStart(2,'0')),node('span',modules[s.key]?.[0]||s.name,'stepName'),node('span','','stepState'),time);
      button.onclick=()=>{
        selectedStep=s.key;
        following=false;
        drawFlow();
      };
      li.append(button);
      return li;
    }));
  }
  r.steps.forEach((step,i)=>{
    const button=$('steps').children[i].firstChild;
    button.dataset.state=step.state;
    button.setAttribute('aria-pressed',String(selectedStep===step.key));
    button.querySelector('.stepState').textContent=stateLabel[step.state];
  });
  const selected=r.steps.find(s=>s.key===selectedStep);
  if (selected) renderStep(selected,r);
  if (following && (changed || priorStep!==selectedStep)) {
    const list=$('steps');
    const selectedButton=list.querySelector('[aria-pressed=true]');
    if (selectedButton) {
      const y=selectedButton.getBoundingClientRect().top-list.getBoundingClientRect().top;
      if (y<0 || y+selectedButton.offsetHeight>list.clientHeight)
        list.scrollTop+=y-(list.clientHeight-selectedButton.offsetHeight)/2;
    }
  }
  paintTimes();
}
// User-facing descriptions follow the module keys read from the two XAML entry points.
const modules={
  Build:['실행 환경 준비','Verify.csproj','프로젝트 설정과 의존성','UiPath 실행 파일','디스크 여유 공간과 .NET 빌드 로그를 확인하세요.'],
  Load:['워크플로 로드','UiPath.Workflow','XAML 정의','실행 가능한 워크플로','XAML 구문과 활동 참조를 확인하세요.'],
  PublicAudit:['상품별 공시 수집 및 대조','disclosures.py · PDFium · Tesseract','상품번호, 공시 목록과 설명서','상품별 근거, 미확인 항목 및 차이','공시의 제목과 번호, 판매 클래스, 첨부파일 상태를 확인하세요.'],
  DepositCatalog:['예금 목록 대조','deposits.cjs','은행 예금 목록과 저장된 상품번호','점검 대상 및 비교용 번호','공식 목록의 건수와 저장된 상품번호를 확인하세요.'],
  DepositCapture:['홈페이지·첨부 수집','deposits.cjs · Chrome','상품명과 상품번호','홈페이지 캡처, 상품설명서, 특약','상품번호, 제목, 첨부 주소와 Chrome 연결을 확인하세요.'],
  DepositDocuments:['PDF 판독·OCR','reader.py · PDFium · Tesseract','중복을 제외한 첨부 PDF','본문, 페이지 이미지, OCR 텍스트','PDF 손상 여부와 OCR 판독 로그를 확인하세요.'],
  DepositAudit:['금리·가입 조건 대조','deposits.py','홈페이지 표시값, 설명서, 특약','상품별 판정 및 근거','조회일과 가입기간, 납입 단위, 지급 방식을 확인하세요.'],
  Publish:['결과 저장','실행 기록','완료된 점검 자료','상품별 원문, 결과와 실행 이력','저장 경로의 쓰기 권한과 남은 공간을 확인하세요.'],
  Collect:['공식 원문 수집','Collect.xaml','등록한 홈페이지와 첨부 주소','검증된 HTML 및 PDF','공식 첨부 번호와 기준 해시를 확인하세요.'],
  Ocr:['문서 판독·OCR','Ocr.xaml · Vision','상품설명서 PDF','쪽별 본문과 인식 결과','PDF 열기와 OCR 시간 초과 여부를 확인하세요.'],
  Search:['근거 검색','Search.xaml','필수 안내 검색어와 판독 결과','항목별 근거 문구와 쪽수','검색어와 판독 텍스트를 확인하세요.'],
  Compare:['거래 조건 비교','Compare.xaml','홈페이지 및 설명서 조건','거래 조건 7개 비교 결과','가입기간과 표시 단위를 확인하세요.'],
  Review:['필수 안내 대조','Review.xaml','근거 문구와 실습 기준','필수 안내 10개 판정 및 생성 대상','점검 기준과 발췌 문구를 확인하세요.'],
  Generate:['상담 초안 처리','Generate.xaml · RAG.swift','검토를 통과한 근거','로컬 모델 응답 또는 생략 사유','모델 사용 가능 여부를 확인하세요. 초안은 판정에 사용하지 않습니다.'],
  Report:['보고서 작성','Report.xaml','거래 조건과 필수 안내 결과','검토 보고서와 재검토 목록','보고서 출력 경로를 확인하세요.'],
  Capture:['동일 상품명 공시 수집','capture.cjs · Chrome','기준 공시 및 같은 이름의 상품번호','번호별 화면과 첨부 PDF','기준 공시 제목과 설명서 링크를 확인하세요.'],
  Documents:['첨부 PDF 판독','documents.swift · PDFKit','상품설명서와 특약','문서별 본문과 페이지 이미지','첨부 PDF의 잠금이나 손상 여부를 확인하세요.'],
  Audit:['시행일·금리 검증','audit.py','공시 금리와 특약 부칙','상품번호별 교차 검증 결과','특약의 시행일과 공시 날짜를 확인하세요.'],
  Preview:['결과 화면 구성','build.swift','점검 결과와 원문 이미지','창구 화면과 오프라인 미리보기','결과 파일과 이미지 위치를 확인하세요.']
};
function stepResult(s) {
  const p=s.progress, a=s.result;
  if (p) return [p.name,p.id,p.detail].filter(Boolean).join(' · ');
  if (!a || !Object.keys(a).length) return s.note;
  if (s.key==='DepositCatalog') return ['상품 '+(a.total-a.alternate)+'개 · 비교용 번호 '+a.alternate+'개',...a.errors].join(' · ');
  if (s.key==='DepositCapture') return '캡처 '+a.shots+'장 · PDF '+a.documents+'개 · 오류 '+a.errors+'건';
  if (s.key==='DepositDocuments') return '문서 '+a.read+' / '+a.total+'개 · '+a.pages+'쪽';
  if (s.key==='Publish') return a.total!==undefined ? '대상 '+a.total+'개 · 기술 실패 '+a.failed+'개 · 업무 검토 '+a.review+'개' :
    a.conditions!=null?'거래 조건 '+a.conditions+'건 · 필수 안내 '+a.notices+'건 · 재검토 '+a.rechecks+'건':'';
  return s.note;
}
function timeKst(value) {
  if (!value) return '—';
  return new Date(value+9*3600000).toISOString().slice(11,23);
}
function renderStep(s,r) {
  const [name,module,input,output,action]=modules[s.key]||[s.name,s.key,'—','—','실행 기록을 확인하세요.'];
  const detail=$('stepInfo');
  const signature=JSON.stringify([r.id,s.key,s.state,s.progress,s.result,s.note]);
  if (detail.dataset.signature===signature) return;
  detail.dataset.signature=signature;
  const head=node('div','','row stageHead');
  head.append(node('h3',name),node('span',stateLabel[s.state],'stepState'));
  detail.dataset.state=s.state;
  const expanded=detail.querySelector('details')?.open && detail.dataset.key===s.key;
  detail.dataset.key=s.key;
  detail.replaceChildren(head,node('p',s.name,'activityName'));
  const p=s.progress;
  const result=stepResult(s);
  if (result || p) {
    const info=node('div','','stageResult');
    if (p && p.total) {
      const counter=node('div','','row');
      counter.append(node('strong',p.done+' / '+p.total+(s.key==='DepositDocuments'?'개 문서 완료':'개 공시 완료')),
        node('span',Math.floor(100*p.done/p.total)+'%'));
      const progress=node('progress','');
      progress.max=p.total;
      progress.value=p.done;
      progress.setAttribute('aria-label',name);
      info.append(counter,progress);
    }
    if (result) info.append(node('p',result));
    detail.append(info);
  }
  const dl=node('dl','');
  for (const [key,value] of [['시작 시각',timeKst(s.start)],['종료 시각',timeKst(s.end)],
      ['소요 시간','—'],['실행 위치',s.file],['실행 모듈',module],['입력',input],['출력',output]]) {
    const v=node('dd',value);
    if (key==='소요 시간') v.id='stepTime';
    dl.append(node('dt',key),v);
  }
  detail.append(dl);
  if (['interrupted','failed','blocked'].includes(s.state) || s.result?.errors?.length || Number(s.result?.errors)>0) {
    detail.append(node('p',action,'stageAction'));
  }
  if (s.start) {
    const events=node('details','','stepEvents');
    events.open=!!expanded;
    events.append(node('summary','단계별 실행 기록'));
    events.append(node('p',timeKst(s.start)+'  '+s.key+' 시작'));
    if (s.end) events.append(node('p',timeKst(s.end)+'  '+s.key+' '+stateLabel[s.state]));
    detail.append(events);
  }
}

// Read examples from the inspection evidence for this selector, never from a
// previously opened teller card. Selecting a product here does not start a job.
let rulesRequest=0;
targetList.onchange=()=>{
  text('startNotice','');
  if (opsTab==='rules') renderRules();
};
function criteria(data) {
  const product=data?.audit.products[0];
  const fields=product?.fields||{};
  const value=v=>v||'미확인';
  const itemList=items=>items.map(i=>i.name+' · '+i.values.join(' / ')+' · '+i.state).join('\n');
  const rates=items=>items.map(c=>c.label+' · 홈페이지 '+value(c.web)+' / 설명서 '+value(c.pdf)+
    (c.terms?' / 특약 '+c.terms:'')+' · '+c.status).join('\n');
  const checks=product?.checks||[];
  const items=data?.items||[];
  const notices=items.filter(i=>i.group==='필수 안내');
  return [
    ['기본·약정 금리','동일한 기간과 지급 방식에서 금리 수치를 비교합니다.',
      '홈페이지 상단과 금리표를 각각 설명서 기본이율과 대조합니다. 정기 상품은 세전 기준과 만기 지급 여부를 확인합니다. 입출금식은 잔액 구간을 구분합니다.',
      '기간이 겹치거나 금리 근거가 하나로 정해지지 않으면 비교를 보류합니다. 수치가 같아도 고객의 가입일 고시금리를 확정하지 않습니다.',
      rates(checks.slice(0,2))],
    ['우대·최고 금리','우대와 최고 금리를 분리해 비교합니다.',
      '기본금리와 같은 조건을 확인한 후 홈페이지와 설명서의 수치를 대조합니다. 우대금리는 특약에서 확인한 수치도 함께 비교합니다.',
      '자료에 없는 우대금리를 0으로 간주하지 않습니다. 다시 ON 상품은 거래감사 특별금리와 기본·우대 합계도 확인합니다.',
      rates(checks.slice(2))],
    ['제·개정일과 시행일','최종 부칙과 기존 가입자 적용 여부를 확인합니다.',
      '홈페이지 제·개정 기록, 설명서 작성일, 특약 제·개정일, 마지막 부칙의 시행일과 금리표 조회일을 구분합니다.',
      '존재하지 않는 날짜는 원문 표기를 남기고 오류로 표시합니다. 날짜 차이만으로 계약 적용 여부를 확정하지 않습니다.',
      '홈페이지 '+value(fields.webRevision)+' · 설명서 '+value(fields.edition)+' · 금리표 조회 '+value(fields.lookup)+
      '\n특약 제·개정 '+value(fields.revision)+' · 시행 '+value(fields.effective)+' · 기존 가입자 '+value(fields.existing)],
    ['가입기간·금액','기간과 납입 단위를 포함한 표기를 대조합니다.',
      '홈페이지 상품안내와 설명서의 가입기간, 최소·최대 가입금액을 비교합니다. 일 납입과 월 납입의 기준을 구분합니다.',
      '한쪽의 근거가 불분명하면 보류합니다. 서로 다른 단위나 표기는 원문에서 다시 확인합니다.',
      itemList(items.filter(i=>i.group==='거래 조건').slice(4))],
    ['필수 안내 10개','본문과 OCR로 읽은 문구를 같은 쪽에서 비교합니다.',
      '가입대상, 가입금액, 가입기간, 기본이율, 우대이율 조건, 이자 지급방식, 중도해지 산식, 만기 후 이율, 예금자보호, 민원 연락처를 찾습니다.',
      '예금 일괄 점검에서는 발췌가 같으면 정확히 일치, 일부 구분 기호만 다르면 의미 일치로 분류합니다. 쪽수나 내용이 다르면 근거를 확인합니다.',
      notices.map(i=>i.name+' · '+(i.pending?'확인 필요':i.state==='일치'?'정확히 일치':'의미 일치')).join('\n')],
    ['원문과 첨부','공시 번호와 제목, 첨부 문서의 표제와 해시를 확인합니다.',
      '같은 상품명도 번호별로 보관합니다. 내려받은 PDF의 SHA-256을 대조하고 상품명과 문서 유형을 검토합니다.',
      '특약 미게시나 표제 불일치는 업무 검토로 남깁니다. 브라우저 실행이나 다운로드에 실패한 경우 기술 실패로 분류합니다.',
      (product?.notes||[]).join(' · ') || '캡처 '+Object.keys(product?.shots||{}).length+'장 · 설명서 '+(product?.files.description?'확보':'미확인')+' · 특약 '+(product?.files.terms?'확보':'미확인')]
  ];
}
async function renderRules() {
  const request=++rulesRequest;
  const selected=targetList.value;
  const panel=$('rulesPane');
  const intro=node('div','','ruleIntro');
  const group=targetGroups.get(selected);
  if (selected && group && group!=='예금') {
    intro.append(node('h3',group+' 점검 기준'),node('p',targetNames.get(selected)+' · '+selected));
    panel.replaceChildren(intro);
    const rules={
      '퇴직연금 수익증권':'펀드명·판매 클래스·운용사가 확인된 설명서의 위험등급을 공시와 비교합니다. 기준가·수익률·설정일은 공시에서 확인합니다.',
      '퇴직연금 원리금보장':'제공기관과 상품 종류를 확인하고 금리 적용기간과 만기별 DB·DC·IRP 금리 기재 여부를 점검합니다.',
      '펀드':'펀드코드와 명칭으로 공시를 찾고 간이투자설명서 또는 투자설명서의 위험·목적·수수료·환매·예금자보호 문구를 확인합니다.'
    };
    panel.append(node('p',rules[group]||'상품 상세와 대표 첨부에서 항목별 문구를 찾고 발췌에 포함된 수치와 단위를 비교합니다. 문구가 양쪽에 있어도 조건 전체가 같다고 판정하지 않습니다.'));
    try {
      const report=await read('/api/deposits/'+encodeURIComponent(selected)+'/desk');
      if (request!==rulesRequest || !ops.open || opsTab!=='rules') return;
      for (const check of report.public.checks) panel.append(node('p',check.label+' · '+check.status));
    } catch {
      if (request===rulesRequest) intro.append(node('p','저장된 점검 사례가 없습니다.'));
    }
    return;
  }
  if (!selected) intro.append(node('h3','전체 상품 점검 기준'),node('p','상품군별로 공시·첨부를 확인합니다. 점검 대상에서 상품을 선택하면 해당 기준과 결과를 볼 수 있습니다.'));
  intro.append(node('h3','예금 점검 기준'),node('p','거래 조건 7개 · 필수 안내 10개 · 제·개정일과 첨부 검증'));
  const example=node('p','저장된 점검 사례를 불러오는 중…','ruleExample');
  intro.append(example);
  panel.replaceChildren(intro);
  let data, evidence;
  try {
    const snapshot=await read('/api/operations');
    const id=selected || enabledProduct;
    evidence=snapshot.rows[id];
    if (evidence?.run && (evidence.lastSuccess || evidence.shots)) {
      data=await read('/api/deposits/'+id+'/desk');
      if (data.id!==evidence.run+'-'+id) throw Error();
    }
    example.textContent=data ? '저장된 사례 · '+data.product+' · '+id+' · '+(evidence.lastSuccess||evidence.completed) :
      '이 대상의 저장된 사례가 없어 판정 기준만 표시합니다.';
  } catch {
    data=null;
    example.textContent='사례를 불러오지 못했습니다. 새로고침으로 다시 시도하세요.';
  }
  if (request!==rulesRequest || !ops.open || opsTab!=='rules') return;
  const rows=criteria(data);
  rows.forEach(([title,summary,condition,exception,actual],index)=>{
    const block=node('details','','rule');
    const heading=node('summary','');
    heading.append(node('strong',title),node('span',summary));
    const dl=node('dl','');
    dl.append(node('dt','판정 방법'),node('dd',condition),node('dt','예외 처리'),node('dd',exception));
    if (data && actual) dl.append(node('dt','실제 점검 결과'),node('dd',actual,'ruleExample'));
    block.open=index===0;
    block.append(heading,dl);
    panel.append(block);
  });
  panel.append(node('p','다시 ON 정밀 점검은 별도 기준과 근거 검색을 사용합니다. 로컬 모델의 상담 초안은 일치 여부에 영향을 주지 않습니다.'));
}
