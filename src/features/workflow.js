/* 정보 공유 준비와 발송 처리 */
const partners = ['협력업체 A', '협력업체 B'];
if (!state.flowVersion) {
  state.flowVersion = 10;
  state.regular = true;
  state.stage = 5;
  state.partner = partners[0];
  state.requests = [];
  state.mailQueue = [
    {
      id: 'q1',
      ids: [9],
      subject: '[검토 요청] 개구부·작업발판 추락 위험 확인',
      body: '추락 사례와 유사한 작업이 있는지 확인이 필요합니다.\n\n개구부 덮개, 난간, 작업발판 상태를 확인하고 현장 적용 여부를 회신해 주세요.\n\n동절기 결빙 여부와 작업 전 확인 기록도 함께 검토해 주세요.\n관련 기준: 사내 작업 절차와 관련 안전보건 기준의 적용 여부 확인 필요.',
      receiver: 'M5, M6',
      partner: partners[0],
      status: 'pending'
    }
  ];
}
state.requests ??= [];
state.mailQueue ??= [];
state.partner ??= partners[0];
const flowSave = () => persist();
function proposalFromMail(m) {
  return {
    id: 'R' + m.id,
    mailId: m.id,
    title: '추락 위험 작업 현장 확인',
    partner: m.partner || partners[0],
    owner: 'M5',
    due: '2026-11-20',
    items: [
      '유사 작업과 개구부 위치 확인',
      '덮개·난간·작업발판 및 결빙 상태 확인',
      '미조치 사항과 후속 계획 기록'
    ],
    reason:
      '공유한 사고 사례와 유사한 작업의 존재 여부를 먼저 확인하고, 예방조치 공백을 점검할 필요가 있습니다.',
    status: 'proposed',
    checks: [],
    result: '',
    evidence: '',
    reviewNote: '',
    history: ['AI가 후속 조치 초안을 준비했습니다.']
  };
}

const statusName = {
  proposed: '조치 승인 대기',
  active: '현장 점검 중',
  submitted: '결과 검토 대기',
  revision: '보완 요청',
  closed: '최종 확인 완료'
};

function partnerChooser() {
  return `<label style="margin-top:0">현재 협력업체<select class="input" id="partner-view">${partners.map((p) => `<option ${state.partner === p ? 'selected' : ''}>${p}</option>`).join('')}</select></label>`;
}
pageInbox = function () {
  return (
    intro('받은 메일', '현재 협력업체에 전달된 정보와 승인된 업무 요청만 표시됩니다.') +
    partnerChooser() +
    `<section class="card"><details><summary>정기 안전보건 메일링 · 자동 발송</summary>${news
      .slice(0, 4)
      .map(
        (n) =>
          `<h3 style="margin-top:16px">${safe(n.title)}</h3><p class="small">${safe(n.body)}</p>`
      )
      .join(
        ''
      )}<p class="notice">정보 전달 메일입니다. 별도 점검 제출은 필요하지 않습니다.</p></details>${state.sent
      .filter((m) => m.partner === state.partner)
      .map(
        (m) =>
          `<details><summary>${safe(m.subject)}</summary><p class="article-body">${safe(m.body)}</p></details>`
      )
      .join('')}${state.requests
      .filter((r) => r.partner === state.partner && r.status !== 'proposed')
      .map(
        (r) =>
          `<details><summary>[업무 요청] ${safe(r.title)}</summary><p>기한 ${r.due} · ${statusName[r.status]}</p><button class="button primary" data-flow="tasks">점검 업무 열기</button></details>`
      )
      .join('')}</section>`
  );
};
pageTasks = function () {
  const tasks = state.requests.filter(
    (r) => r.partner === state.partner && r.status !== 'proposed'
  );
  return (
    intro(
      '현장 점검 업무',
      '승인된 요청을 수행하고 결과를 제출하세요. 보완 요청은 같은 업무에서 이어집니다.'
    ) +
    partnerChooser() +
    (tasks.length
      ? tasks
          .map(
            (r) =>
              `<section class="card" style="margin-bottom:20px"><span class="badge">${statusName[r.status]} · MOCK-${r.id}</span><h2 style="margin-top:16px">${safe(r.title)}</h2><p>제출 기한 ${r.due}</p>${r.status === 'revision' ? `<p class="notice">보완 요청: ${safe(r.reviewNote)}</p>` : ''}${r.items.map((item, i) => `<label class="check"><input type="checkbox" data-flow-check="${r.id}" data-index="${i}" ${r.checks.includes(i) ? 'checked' : ''}>${safe(item)}</label>`).join('')}<label>점검 결과·특이사항<textarea class="input" data-request="${r.id}" data-field="result">${safe(r.result)}</textarea></label><label>증빙 기록 · 사진 파일명, 확인 기록 등<input class="input" data-request="${r.id}" data-field="evidence" value="${safe(r.evidence)}" placeholder="예: 개구부 점검 사진 3장, 현장 점검대장 11/17 (시연)"></label><p class="micro muted">실제 파일 업로드 없이 증빙 설명만 저장하는 시연입니다.</p>${['active', 'revision'].includes(r.status) ? `<button class="button primary" data-flow-action="submit:${r.id}">${r.status === 'revision' ? '보완 결과 제출' : '결과 제출'}</button>` : `<p class="notice">${r.status === 'closed' ? '기획담당자가 이행을 최종 확인했습니다.' : '제출되었습니다. 기획담당자 검토를 기다리고 있습니다.'}</p>`}</section>`
          )
          .join('')
      : '<section class="card empty">이 업체에 배정된 점검 업무가 없습니다.</section>')
  );
};


document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('input', (e) => {
    const t = e.target;
    if (t.dataset.queue) {
      const q = state.mailQueue.find((q) => q.status === 'pending');
      if (q) q[t.dataset.queue] = t.value;
      const c = el('q-approve');
      if (c) c.checked = false;
    }
    if (t.dataset.request) {
      const r = state.requests.find((r) => r.id === t.dataset.request);
      if (r) r[t.dataset.field] = t.dataset.field === 'items' ? t.value.split('\n') : t.value;
    }
    flowSave();
  });
  el('app').addEventListener('change', (e) => {
    const t = e.target;
    if (t.id === 'partner-view') {
      state.partner = t.value;
      render();
    }
    if (t.dataset.flowCheck) {
      const r = state.requests.find((r) => r.id === t.dataset.flowCheck);
      const i = +t.dataset.index;
      r.checks = t.checked ? [...new Set([...r.checks, i])] : r.checks.filter((j) => j !== i);
    }
    flowSave();
  });
  el('app').addEventListener('click', (e) => {
    const nav = e.target.closest('[data-flow]');
    if (nav) {
      state.page = nav.dataset.flow;
      if (state.page === 'inbox') state.role = 'worker';
      render();
      return;
    }
    const b = e.target.closest('[data-flow-action]');
    if (!b) return;
    handleFlow(b.dataset.flowAction);
  });
  render();
});
function handleFlow(action) {
  if (action === 'send') {
    const q = state.mailQueue.find((q) => q.status === 'pending');
    if (!q) return;
    if (!el('q-approve').checked || !q.subject.trim() || !q.body.trim() || !q.receiver.trim()) {
      toast('수신자·제목·본문을 확인하고 승인 확인란에 체크하세요.');
      return;
    }
    const m = {
      id: state.counter++,
      subject: q.subject,
      body: q.body,
      receiver: q.receiver,
      partner: q.partner,
      ids: q.ids,
      time: '2026.11.17 · 시연'
    };
    state.sent.unshift(m);
    q.status = 'sent';
    state.requests.push(proposalFromMail(m));
    state.page = 'manage';
    render();
    toast('메일을 발송했습니다. 후속 조치 제안을 별도로 검토하세요.');
    return;
  }
  const [cmd, id] = action.split(':');
  const r = state.requests.find((r) => r.id === id);
  if (!r) return;
  if (cmd === 'approve' && r.status === 'proposed') {
    r.items = r.items.map((x) => x.trim()).filter(Boolean);
    if (!r.title.trim() || !r.due || !r.items.length) {
      toast('제목·기한·점검 항목을 입력하세요.');
      return;
    }
    r.status = 'active';
    r.history.push('기획담당자가 조치를 승인하고 Mock 업무를 등록·전달했습니다.');
  }
  if (cmd === 'submit' && ['active', 'revision'].includes(r.status)) {
    if (!r.result.trim() || !r.evidence.trim() || !r.items.every((_, i) => r.checks.includes(i))) {
      toast('모든 점검 항목, 결과와 증빙 기록을 확인하세요.');
      return;
    }
    r.status = 'submitted';
    r.history.push('협력업체가 결과와 증빙 기록을 제출했습니다.');
  }
  if (cmd === 'revise' && r.status === 'submitted') {
    if (!r.reviewNote.trim()) {
      toast('보완이 필요한 내용을 작성하세요.');
      return;
    }
    r.status = 'revision';
    r.history.push('기획담당자가 보완을 요청했습니다: ' + r.reviewNote);
  }
  if (cmd === 'close' && r.status === 'submitted') {
    r.status = 'closed';
    r.history.push('기획담당자가 실제 이행 여부를 최종 확인했습니다.');
  }
  render();
  flowSave();
}



const actionFlow = doAction;
doAction = function (a) {
  if (a === 'run') {
    state.lastAnalysis = new Date().toLocaleTimeString('ko-KR');
    state.regular = true;
    state.stage = 5;
    render();
    toast('수집·분석·정기 발송 결과를 갱신했습니다. ' + state.lastAnalysis + ' · 시연');
    return;
  }
  actionFlow(a);
};
