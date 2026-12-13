'use strict';
const $ = id => document.getElementById(id);
const text = (id, value) => { if ($(id).textContent !== value) $(id).textContent = value; };
const label = (id, value) => { $(id).querySelector('span').textContent = value; };
const active = (id, value) => $(id).setAttribute('aria-pressed', String(value));
const ops = $('ops'), mail = $('mail');
let desk, state, selected, timer, generation = 0;
let posting = false, requestError = false, online = false, showingLog = true, opsRequest = 0;
const reviews = () => desk.items.filter(item => item.pending);
const blocked = () => !online || posting || state.running || state.failed || state.inspection !== desk.id;

async function read(path) {
  const response = await fetch(path);
  if (!response.ok) throw Error();
  return response.json();
}
function alertUser(value) {
  text('alert', value);
  $('alert').hidden = !value;
}
function select(item, move = false) {
  selected = item;
  const condition = item.group === '거래 조건';
  const [left, right] = condition ? ['홈페이지', '상품설명서 1쪽'] : ['설명서 본문', '이미지 인식 (OCR)'];
  for (const row of $('list').querySelectorAll('button')) {
    row.setAttribute('aria-current', String(row.value === String(desk.items.indexOf(item))));
  }
  text('item', item.name);
  text('tag', item.label);
  $('tag').classList.toggle('review', item.pending);
  text('first', left);
  text('second', right);
  const displayValue = v => /^[0-9]+원$/.test(v) ? Number(v.slice(0,-1)).toLocaleString('ko-KR') + '원' : v;
  text('web', displayValue(item.values[0]));
  text('pdf', displayValue(item.values[1]));
  text('reason', item.pending ? '확인이 필요한 이유' : '점검 결과');
  text('why', item.why);
  text('phrase', item.script);
  text('feedback', '');
  $('evidence').open = false;
  text('note', item.note);
  text('native', left);
  text('scan', right);
  for (const [index, id] of ['excerpt', 'recognized'].entries()) {
    text(id, item.excerpts[index].replace(/[\uE000-\uF8FF]/g, '').trim() || '검색 조건을 충족하는 문구를 찾지 못했습니다.');
  }
  $('preview').href = '/result#item-' + (desk.items.indexOf(item) + 1);
  $('original').href = '/data/product.pdf' + (item.page ? '#page=' + item.page : '');
  text('original', '설명서 ' + (item.page ? item.page + '쪽' : '원본') + ' · ' + desk.edition + ' 작성 ↗');
  if (move) {
    if (matchMedia('(max-width:820px)').matches) {
      $('item').focus({preventScroll:true});
      $('item').scrollIntoView({block:'start'});
    }
  }
}
function filter(only) {
  active('pending', only);
  active('all', !only);
  const items = only ? reviews() : desk.items;
  $('list').replaceChildren();
  let group;
  for (const item of items) {
    if (group !== item.group) {
      group = item.group;
      const title = document.createElement('h3');
      title.textContent = group;
      $('list').append(title);
    }
    const row = document.createElement('button'), tag = document.createElement('span');
    tag.className = item.pending ? 'tag review' : 'tag';
    tag.textContent = item.label;
    row.value = desk.items.indexOf(item);
    row.append(item.name, tag);
    row.onclick = () => select(item, true);
    $('list').append(row);
  }
  select(items.includes(selected) ? selected : items[0]);
  const current = $('list').querySelector('[aria-current=true]');
  $('list').scrollTop = current.offsetTop - $('list').offsetTop - $('list').clientHeight / 2;
}
$('pending').onclick = () => filter(true);
$('all').onclick = () => filter(false);
$('copy').onclick = async () => {
  const item = selected;
  try {
    await navigator.clipboard.writeText(item.script);
    if (item === selected) text('feedback', '안내 문구를 복사했습니다.');
  } catch {
    if (item !== selected) return;
    getSelection().selectAllChildren($('phrase'));
    text('feedback', '선택한 문구를 복사해 주세요. (⌘C 또는 Ctrl+C)');
  }
};

for (const dialog of [mail, ops]) {
  dialog.querySelectorAll('.close').forEach(button => button.onclick = () => dialog.close());
  const outside = event => {
    const r = dialog.getBoundingClientRect();
    return event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom;
  };
  let backdrop = false;
  dialog.onpointerdown = event => { backdrop = outside(event); };
  dialog.onclick = event => { if (backdrop && outside(event)) dialog.close(); };
}
function renderMail() {
  const m = desk.mail;
  const locked = blocked() || !['idle', 'failed'].includes(state.delivery) || !!m.error;
  $('send').hidden = !m.ready || ['sent', 'unknown'].includes(state.delivery);
  $('send').disabled = locked;
  $('draft').hidden = locked;
  $('draft').classList.toggle('primary', !m.ready);
  const notices = {
    sending:'메일을 보내고 있습니다.',
    sent:'메일 서버가 발송 요청을 접수했습니다.',
    unknown:'접수 여부를 확인할 수 없습니다. 중복 발송을 막기 위해 재전송을 중지했습니다. 담당자에게 수신 여부를 확인하세요.',
    failed:'발송에 실패했습니다. 메일 설정을 확인한 뒤 다시 시도하거나 초안을 저장하세요.'
  };
  const normal = m.ready ? '확인 필요 항목 전체를 한 통의 메일로 보냅니다.' :
    '자동 발송이 설정되지 않았습니다. 첨부가 포함된 초안(.eml)을 메일 앱에서 열어 수신자를 확인하고 보내세요.';
  text('notice', !online ? '연결이 끊겼습니다. 복구 후 발송 상태를 확인하세요.' :
    posting ? '메일을 보내고 있습니다.' : blocked() ? '현재 이 결과로는 발송할 수 없습니다. 최신 점검을 확인하세요.' :
    m.error || notices[state.delivery] || (requestError ? '발송 요청을 확인하지 못했습니다. 현재 접수된 내역이 없습니다.' : normal));
}
$('notify').onclick = () => {
  const m = desk.mail;
  $('sender').hidden = $('from').hidden = !m.sender;
  text('sender', m.sender);
  text('recipient', m.to || '상품 담당자 · 메일 앱에서 주소 입력');
  text('subject', m.subject);
  text('body', m.body);
  $('files').hidden = !!m.error;
  text('csv', m.attachments[0]);
  text('report', m.attachments[1] + ' ↗');
  $('report').href = '/report/' + desk.id;
  $('draft').href = '/draft/' + desk.id;
  renderMail();
  mail.showModal();
  mail.querySelector('.letter').scrollTop = 0;
};
$('send').onclick = async () => {
  if (blocked() || !desk.mail.ready || $('send').disabled) return;
  posting = true;
  requestError = false;
  renderMail();
  $('rerun').disabled = true;
  try {
    const response = await fetch('/api/send', {method:'POST', headers:{'X-Run':'1','X-Inspection':desk.id}});
    if (!response.ok && ![409,502].includes(response.status)) throw Error();
  } catch {
    requestError = true;
  } finally {
    posting = false;
    await poll();
  }
};

async function loadOps(log, refresh = false) {
  const request = ++opsRequest;
  showingLog = log;
  active('logs', log);
  active('runs', !log);
  $('log').hidden = !log;
  $('history').hidden = log;
  if (!refresh) text('hint', '불러오는 중…');
  try {
    const data = await read(log ? '/api/log' : '/api/history');
    if (request !== opsRequest || !ops.open) return;
    if (log) {
      const panel = $('log');
      const follow = !refresh || panel.scrollHeight - panel.scrollTop - panel.clientHeight < 30;
      text('hint', state?.message || '실행 상태 확인 중');
      text('log', data.join('\n') || '아직 기록된 로그가 없습니다.');
      if (follow) panel.scrollTop = panel.scrollHeight;
    } else {
      $('records').replaceChildren(...data.map(r => {
        const row = document.createElement('tr');
        if (!r.success) row.className = 'failed';
        const counts = [r.conditions,r.notices,r.rechecks].map(n => n === null ? '—' : n+'건');
        for (const value of [new Date(r.started).toLocaleString('ko-KR'),r.success?'성공':'실패',
          (r.duration_ms/1000).toFixed(1)+'초',...counts,r.error||'—']) row.insertCell().textContent = value;
        return row;
      }));
      text('hint', data.length ? '최근 웹 점검 20회까지 표시합니다. 집계 전이거나 오류가 없는 칸은 —로 표시합니다.' : '아직 실행 이력이 없습니다.');
    }
  } catch {
    if (request !== opsRequest) return;
    $(log ? 'log' : 'records').replaceChildren();
    text('hint', '불러오지 못했습니다. 새로고침으로 다시 시도하세요.');
  }
}
$('opsButton').onclick = () => {
  ops.showModal();
  loadOps(true);
  $('logs').focus();
};
$('logs').onclick = () => loadOps(true);
$('runs').onclick = () => loadOps(false);
$('reload').onclick = () => loadOps(showingLog);

function display(s) {
  const prev = state;
  state = s;
  online = true;
  const disabled = s.running || posting || s.delivery === 'sending';
  $('run').disabled = $('rerun').disabled = disabled;
  $('intro').hidden = !!desk;
  $('desk').hidden = !desk;
  alertUser(s.failed && !s.running ? '점검에 실패했습니다. ' +
    (desk ? '직전 성공 결과를 표시합니다. ' : '') + '다시 점검하거나 RPA 담당자에게 문의하세요.' : '');
  text('warning', s.historyWarning);
  const stage = s.message.includes('UiPath') ? '공식 자료를 수집하고 있습니다.' : s.message;
  if (ops.open && (s.running || prev?.running || prev?.inspection !== s.inspection)) loadOps(showingLog, true);
  if (!desk) {
    label('run', s.running ? '점검 중…' : s.failed ? '다시 점검' : '점검 실행');
    text('progress', s.running ? stage : '');
    return;
  }
  if (prev?.inspection !== s.inspection) {
    $('source').href = desk.source;
    text('source', '홈페이지 금리표 · ' + desk.date + ' 조회 ↗');
    $('pending').querySelector('b').textContent = reviews().length;
    $('all').querySelector('b').textContent = desk.items.length;
    $('pending').disabled = !reviews().length;
    filter(!!reviews().length);
  }
  text('stamp', (s.failed || s.running ? '직전 완료 ' : '') + s.completed);
  text('state', s.running ? stage : s.failed ? '이전 결과' : '점검 완료');
  $('state').className = s.running ? 'busy' : s.failed ? 'old' : '';
  label('rerun', s.running ? '점검 중…' : '다시 점검');
  $('notify').hidden = !reviews().length;
  $('notify').disabled = s.running || s.failed;
  label('notify', ({sending:'메일 발송 중…',sent:'발송 내역 보기',unknown:'발송 상태 확인'})[s.delivery] || '담당자에게 안내');
  text('requestInfo', s.running || s.failed ? '' : ({sent:'담당자 확인 요청을 메일 서버가 접수했습니다.',
    unknown:'메일 접수 여부를 담당자에게 확인하세요.',failed:'담당자 메일 발송에 실패했습니다.'})[s.delivery] || '');
  if (mail.open) renderMail();
}
async function poll() {
  clearTimeout(timer);
  const seq = ++generation;
  try {
    const s = await read('/api/status');
    if (seq !== generation) return;
    if (s.inspection !== (desk?.id || '')) {
      const next = s.inspection ? await read('/api/desk') : null;
      if (seq !== generation) return;
      if (next && next.id !== s.inspection) return;
      if (mail.open) mail.close();
      desk = next;
      requestError = false;
    }
    display(s);
  } catch {
    if (seq !== generation) return;
    online = false;
    alertUser('서비스 연결이 끊겼습니다. 자동으로 다시 연결합니다.');
    $('run').disabled = $('rerun').disabled = $('notify').disabled = true;
    if (mail.open) renderMail();
  } finally {
    if (seq === generation) timer = setTimeout(poll, state?.running || state?.delivery === 'sending' ? 850 : 3000);
  }
}
$('run').onclick = $('rerun').onclick = async () => {
  $('run').disabled = $('rerun').disabled = $('notify').disabled = true;
  clearTimeout(timer);
  ++generation;
  try {
    const response = await fetch('/api/run', {method:'POST', headers:{'X-Run':'1'}});
    if (!response.ok && response.status !== 409) throw Error();
  } catch {
    alertUser('점검을 요청하지 못했습니다. 연결을 확인하세요.');
    timer = setTimeout(poll, 3000);
    return;
  }
  await poll();
};
poll();
