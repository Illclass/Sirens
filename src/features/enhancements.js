/* SIRENS prototype: browser-only state, no external requests. */
const STORE = 'sirens-demo-v9';
Object.assign(state, {
  stage: 5,
  runState: 'idle',
  regular: false,
  decisions: {},
  checkedApproval: false,
  activeStep: null
});
try {
  const saved = JSON.parse(localStorage.getItem(STORE) || 'null');
  if (saved) {
    Object.assign(state, saved.state);
    Object.assign(assignmentOverrides, saved.overrides);
    Object.assign(assignmentReviews, saved.reviews);
    state.runState = 'idle';
  }
} catch {}
const samples = [
  [
    'NEWS-SI',
    '사이렌',
    '개구부 인근 작업 중 추락 사례',
    '작업발판과 개구부 주변 작업을 가정한 재해사례입니다. 현장별 난간·덮개 상태와 작업 전 확인 기록을 비교합니다.'
  ],
  [
    'LAW-DO',
    '뉴스',
    '협력업체 정기평가와 보호구 지급 점검',
    '수급업체 평가 주기에 맞춰 계약서, 적격성 평가와 보호구 지급대장을 대조하는 시연 사례입니다.'
  ],
  [
    'PLAN-KPI',
    '뉴스',
    '분기 안전보건 KPI와 경영 보고 준비',
    '미완료 개선조치와 점검 이행률을 확인하고 경영진 보고자료에 반영하는 시연 사례입니다.'
  ],
  [
    'LAW-HL',
    '뉴스',
    '동절기 옥외작업 보건관리 확인',
    '작업시간, 휴게시설과 건강 이상 보고 체계를 확인하는 시연 사례입니다.'
  ],
  [
    'GRP-SHE',
    '뉴스',
    '그룹 SHE 우수사례 적용 검토',
    '현장 우수사례의 적용 조건과 비용을 비교하고 시범 적용 후보를 정리하는 시연 사례입니다.'
  ]
];
samples.forEach((s, i) =>
  news.push({
    id: 9 + i,
    code: s[0],
    kind: s[1],
    title: '[시연] ' + s[2],
    body: s[3],
    date: '2026-11-17',
    org: 'SIRENS 시연 데이터',
    url: ''
  })
);
const persist = () => {
  try {
    localStorage.setItem(
      STORE,
      JSON.stringify({ state, overrides: assignmentOverrides, reviews: assignmentReviews })
    );
  } catch {
    document.getElementById('storage-note').textContent = '저장 불가: 현재 창에서만 상태 유지';
  }
};


const stageTitles = [
  '안전보건 정보 수집',
  '정보 구조화·업무영역 분류',
  '통합 안전보건 메일링 생성·발송',
  '담당자 자동 매칭',
  '담당자별 업무 분석 리포트 생성',
  '검토 및 승인'
];

const roleActions = {
  M1: ['경영 보고에 반영할 지표와 예산 영향 정리', 'KPI 변경안과 경영진 보고자료'],
  M2: ['정책 적용 범위와 이행점검 일정 비교', '정책 영향 검토서와 점검 일정'],
  M3: ['수급사 계약·적격성 평가·보호구 지급 기준 대조', '수급사 평가표와 개선 요청 목록'],
  M4: ['보건관리·법정 선임·협의체 운영 기록 확인', '보건관리 점검 기록과 회의 안건'],
  M5: ['위험성평가와 비상대응 절차 변경 필요성 검토', '위험성평가 개정안과 개선조치 대장'],
  M6: ['사례 전파 대상과 AI 분류 데이터 검증', '사례 공유자료와 분류 검증 기록'],
  M7: ['그룹 SHE 기준과 현장 적용 조건 비교', '벤치마킹 비교표와 시범 적용 계획']
};
const oldItem = assignmentReportItem;
assignmentReportItem = function (n, p) {
  let html = oldItem(n, p);
  const action = roleActions[p];
  return (
    html +
    `<div class="report-detail"><h3>업무 영향 · ${p}</h3><p>${safe(action[0])}. ${safe(n.route?.[5] || '내부 기준 확인')} 결과에 따라 변경 범위와 담당 부서 협의를 기록하세요.</p><div class="info-list"><span>관련 법령·기준</span><span>${n.code.startsWith('LAW') ? '산업안전보건법 및 관련 하위 규정 · 적용 조문·시행일 확인 필요' : '사내 안전보건 관리기준 및 원문 관련 기준 확인 필요'} (법적 판단이 아닌 검토 후보)</span><span>확인할 결과물</span><span>${action[1]}</span><span>AI 판단 근거</span><span>${safe(n.code)} 코드가 ${safe(n.route?.[1])} 규칙과 일치하여 ${n.primary} 주 담당, ${safe(n.refs.join(', ') || '없음')} 참조 배정</span></div><h3 style="margin-top:16px">점검 체크리스트</h3>${['적용 대상과 시행·게시일 확인', '사내 기준과 차이 및 영향 기록', action[1] + ' 준비'].map((s, i) => `<label class="check"><input type="checkbox" data-reportcheck="${p}-${n.id}-${i}" ${state.workerChecks[p + '-' + n.id + '-' + i] ? 'checked' : ''}>${s}</label>`).join('')}</div>`
  );
};

pageInbox = function () {
  return (
    intro('받은 안전보건 소식', '정기 메일링과 개별 요청의 협력업체 시연용 사본입니다.') +
    `<section class="card"><h2>정기 안전보건 메일링</h2>${state.regular ? `<p class="badge green">08:00 · 발송 완료</p>${news.map((n) => `<details><summary>${safe(n.title)}</summary><p class="article-body">${safe(n.body)}</p></details>`).join('')}` : '<p class="muted">아직 정기 메일링이 없습니다. 기획담당자 홈에서 전체 흐름을 실행하세요.</p>'}</section>` +
    state.sent
      .map(
        (m) =>
          `<section class="card" style="margin-top:18px"><details><summary>${safe(m.subject)}</summary><p class="article-body">${safe(m.body)}</p></details><p class="small muted">원 수신자: ${safe(m.receiver)} · 협력업체 사본</p></section>`
      )
      .join('')
  );
};
pageTasks = function () {
  const tasks = state.sent.filter((m) => state.taskState[m.id]);
  return (
    intro('현장 점검 업무', '요청 내용을 확인하고 점검 결과와 후속 조치를 기록하세요.') +
    (tasks.length
      ? tasks
          .map(
            (m) =>
              `<section class="card" style="margin-bottom:18px"><span class="badge ${state.workerSubmitted[m.id] ? 'green' : 'gold'}">${state.workerSubmitted[m.id] ? '제출 완료' : '점검 요청'} · MOCK-SIR-${m.id}</span><h2 style="margin:16px 0">${safe(m.subject)}</h2><details><summary>요청 메일 확인</summary><p class="article-body">${safe(m.body)}</p></details>${['요청 대상 작업과 현장 적용 여부 확인', '위험요인·예방조치 및 증빙 확인', '미조치 항목과 후속 담당자 기록'].map((s, i) => `<label class="check"><input type="checkbox" data-taskcheck="${m.id}-${i}" ${state.workerChecks[m.id + '-' + i] ? 'checked' : ''}>${s}</label>`).join('')}<label for="result-${m.id}">점검 결과 · 해당 없음인 항목은 사유 기록</label><textarea class="input" id="result-${m.id}" data-workreport="${m.id}" placeholder="점검 장소, 결과, 미조치 사항, 후속 담당자와 기한을 기록하세요.">${safe(state.workerResult[m.id] || '')}</textarea><p>${btn(state.workerSubmitted[m.id] ? '수정 결과 제출' : '점검 결과 제출', 'submit:' + m.id)}</p></section>`
          )
          .join('')
      : '<div class="card empty">등록된 업무가 없습니다. 기획담당자가 발송 이력에서 업무를 등록하면 표시됩니다.</div>')
  );
};
const oldAction = doAction;
let runToken = 0;
doAction = function (action) {
  if (action === 'run') {
    if (state.runState === 'running') {
      toast('현재 자동 처리 중입니다.');
      return;
    }
    const token = ++runToken;
    state.stage = 0;
    state.runState = 'running';
    render();
    const next = () => {
      if (token !== runToken) return;
      state.stage++;
      if (state.stage === 3) state.regular = true;
      if (state.stage < 5) setTimeout(next, 650);
      else state.runState = 'idle';
      render();
    };
    setTimeout(next, 650);
    return;
  }
  if (action === 'fail') {
    runToken++;
    state.stage = 0;
    state.runState = 'failed';
    render();
    toast('수집 실패 시연: 전체 흐름 실행으로 재시도하세요.');
    return;
  }
  if (action.startsWith('step:')) {
    state.activeStep = +action.split(':')[1];
    render();
    return;
  }
  if (action === 'send') {
    if (!state.selected.length) {
      toast('발송할 소식을 선택하세요.');
      return;
    }
    if (!state.checkedApproval) {
      toast('발송 전 검토 확인란에 체크하세요.');
      return;
    }
  }
  if (action.startsWith('submit:')) {
    const id = +action.split(':')[1];
    if (![0, 1, 2].every((i) => state.workerChecks[id + '-' + i])) {
      toast('점검 항목 3개를 확인하고 결과를 작성하세요.');
      return;
    }
  }
  oldAction(action);
  if (action === 'send' && state.page === 'manage') {
    state.sent[0].time = new Date().toLocaleString('ko-KR');
    state.checkedApproval = false;
    toast('발송 완료. 후속 업무 등록 여부를 선택하세요.');
    render();
  }
  if (action.startsWith('register:')) {
    state.decisions[action.split(':')[1]] = 'Jira 업무 등록';
    render();
  }
  persist();
};
function toast(s) {
  el('toast').textContent = s;
  el('toast').hidden = false;
  setTimeout(() => (el('toast').hidden = true), 4200);
}
document.addEventListener('DOMContentLoaded', () => {
  document.querySelector('.sidebottom').innerHTML =
    '프론트엔드 시뮬레이션<br>AI · 메일 · Jira 실제 연동 없음<br><a href="#terms">이용약관</a> · <a href="#privacy">개인정보처리방침</a><br><button class="linkbutton" id="reset">시연 데이터 초기화</button><p id="storage-note">이 브라우저에 시연 상태 저장</p>';
  document.body.insertAdjacentHTML('beforeend', '<div id="toast" role="status" hidden></div>');
  el('reset').onclick = () => {
    if (confirm('작성한 초안, 발송 이력과 제출 결과를 모두 삭제할까요?')) {
      localStorage.removeItem(STORE);
      location.hash = '';
      location.reload();
    }
  };
  el('app').addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset.taskcheck) state.workerChecks[t.dataset.taskcheck] = t.checked;
    if (t.dataset.reportcheck) state.workerChecks[t.dataset.reportcheck] = t.checked;
    if (t.id === 'approval-check') state.checkedApproval = t.checked;
    if (t.dataset.decision) {
      const id = t.dataset.decision;
      if (state.taskState[id] && t.value !== 'Jira 업무 등록') {
        toast('등록된 업무는 유지됩니다. 업무 등록 취소는 이 시연의 범위 밖입니다.');
        render();
        return;
      }
      state.decisions[id] = t.value;
      if (t.value === 'Jira 업무 등록') state.taskState[id] = true;
      render();
    }
    persist();
  });
  el('app').addEventListener('input', (e) => {
    if (['subject', 'body', 'receiver'].includes(e.target.id)) {
      state.checkedApproval = false;
      const c = el('approval-check');
      if (c) c.checked = false;
      if (e.target.id === 'receiver') {
        state.recipients = e.target.value
          .split(',')
          .map((x) => x.trim())
          .filter(Boolean);
        document
          .querySelectorAll('[data-recipient]')
          .forEach((c) => (c.checked = state.recipients.includes(c.dataset.recipient)));
      }
    }
    persist();
  });
  window.addEventListener('hashchange', showPolicy);
  showPolicy();
  render();
});
function showPolicy() {
  if (!['#terms', '#privacy'].includes(location.hash)) return;
  const privacy = location.hash === '#privacy';
  el('app').innerHTML =
    intro(
      privacy ? '개인정보처리방침 · 시연 안내' : '이용약관 · 시연 안내',
      '운영 서비스의 확정 정책이 아닌 프로토타입 안내입니다.'
    ) +
    `<section class="card"><h2>${privacy ? '브라우저 내 데이터 처리' : '이용 범위'}</h2><p class="article-body">${privacy ? '메일 초안, 수신자 입력, 점검 결과와 시연 상태를 이 브라우저의 localStorage에 저장합니다. 앱은 입력 내용을 서버로 전송하지 않습니다. 시연 데이터 초기화 또는 브라우저 사이트 데이터 삭제로 제거할 수 있습니다. 실제 개인정보나 민감정보 대신 가상 데이터를 입력하세요.' : '업무 흐름 평가를 위한 시연 프로그램입니다. 실제 AI 판단, 메일 발송, 크롤링, Jira 연결을 제공하지 않습니다. 제공된 법령·소식은 실무 적용 전 원문과 최신 기준을 확인해야 합니다.'}</p><h3>운영 전 입력·확인 필요</h3><p class="article-body">사업자명 · 연락처 · 운영 책임자: [입력 필요]\n${privacy ? '실제 수집 항목·처리 목적·보유 기간·수탁사·권리 행사 절차: [운영 방식 확정 후 검토 필요]' : '서비스 이용 조건·책임 범위·분쟁 처리 절차: [운영 방식 확정 후 검토 필요]'}</p><a href="#home" class="button" onclick="state.page='home';render()">홈으로 돌아가기</a></section>`;
}
// Keep approval tied to the exact selected content and generated draft.
const originalDraft = generateAssignmentDraft;
generateAssignmentDraft = function () {
  state.checkedApproval = false;
  const keep = [...state.recipients];
  originalDraft();
  if (keep.length) {
    state.recipients = keep;
    state.receiver = keep.join(', ');
    render();
  }
};
document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('change', (e) => {
    if (e.target.dataset.select || e.target.dataset.recipient) {
      state.checkedApproval = false;
      const c = el('approval-check');
      if (c) c.checked = false;
      persist();
    }
  });
  el('app').addEventListener('click', (e) => {
    if (e.target.closest('[data-season]')) {
      state.checkedApproval = false;
      const c = el('approval-check');
      if (c) c.checked = false;
      persist();
    }
  });
  showPolicy();
});
// Report presentation: show interpreted outcomes; routing remains internal.
function reportInsight(n, p) {
  const text = n.title + ' ' + n.body;
  const topic = /추락|개구부|떨어짐/.test(text)
    ? [
        '추락 위험 작업',
        '개구부·작업발판 상태와 작업 전 확인 기록',
        '난간·덮개 누락이 있는 작업 구간'
      ]
    : /한파|동절기|옥외|건강/.test(text)
      ? [
          '동절기 작업 조건',
          '옥외작업 시간과 휴게·방한 조치',
          '한파에 노출되는 작업과 보호조치 공백'
        ]
      : /수급|협력|도급/.test(text)
        ? [
            '협력업체 관리',
            '적격성 평가와 계약·보호구 지급 기록',
            '평가 기준과 현장 이행 사이의 차이'
          ]
        : /위험성평가/.test(text)
          ? [
              '위험성평가 절차',
              '근로자 참여 방식과 위험요인 기록',
              '현재 평가 절차에 반영되지 않은 항목'
            ]
          : /KPI|경영/.test(text)
            ? [
                '안전보건 성과 관리',
                '미완료 개선조치와 점검 이행률',
                '지표 집계와 실제 완료 증빙의 차이'
              ]
            : /SHE|우수사례/.test(text)
              ? [
                  '현장 우수사례 적용',
                  '사례의 적용 조건·비용·작업 환경',
                  '우리 현장에 그대로 적용하기 어려운 조건'
                ]
              : [
                  '안전보건 제도 대응',
                  '적용 대상·일정과 사내 운영 기준',
                  '변경 내용 중 당사에 영향을 주는 항목'
                ];
  const byRole = {
    M1: {
      why: '현장 조치가 예산과 경영 보고에 미치는 영향을 정리할 필요가 있습니다.',
      impact: '추가 자원 투입이나 지표 변경이 필요한지 판단해야 합니다.',
      steps: [
        topic[1] + '에서 자원·비용 영향을 추출하세요.',
        '현행 예산과 KPI에 반영된 범위를 대조하세요.',
        '미반영 사항과 의사결정 요청을 경영 보고 안건으로 정리하세요.'
      ],
      out: '예산 영향 검토와 KPI 반영안'
    },
    M2: {
      why: '정책 변화의 적용 범위를 확인하고 이행점검 일정에 연결할 필요가 있습니다.',
      impact: '대상 사업장과 적용 일정이 확정되면 점검 우선순위가 달라질 수 있습니다.',
      steps: [
        '원문에서 대상·시행 여부·적용 일정을 확인하세요.',
        topic[1] + '를 기존 이행점검 항목과 비교하세요.',
        '영향 부서와 확인 기한을 정리하고 점검 계획을 조정하세요.'
      ],
      out: '적용 범위 검토서와 이행점검 변경안'
    },
    M3: {
      why: '협력업체 평가와 현장 이행 사이에 관리 공백이 있는지 확인할 필요가 있습니다.',
      impact: '평가·계약 기준 또는 현장 확인 요청을 보완해야 할 수 있습니다.',
      steps: [
        topic[1] + '를 관련 협력업체별로 확인하세요.',
        '평가·계약·지급 기록과 실제 현장 운영을 대조하세요.',
        '차이가 있는 업체의 개선 요청과 재확인 일정을 정리하세요.'
      ],
      out: '업체별 차이 분석과 개선 요청 목록'
    },
    M4: {
      why: '작업자 보호와 보건·협의체 운영에 연결되는 확인 사항이 있습니다.',
      impact: '보건관리 계획과 현장 협의 안건에 추가 검토가 필요할 수 있습니다.',
      steps: [
        topic[1] + '에 해당하는 작업자·사업장을 확인하세요.',
        '보건관리 기록과 담당자·협의체 운영 체계를 대조하세요.',
        '보완이 필요한 조치를 회의 안건과 후속 확인 항목으로 정리하세요.'
      ],
      out: '사업장별 보건 점검 기록과 협의 안건'
    },
    M5: {
      why: '기존 위험성평가와 사고 예방조치가 이번 소식의 위험을 충분히 다루는지 확인해야 합니다.',
      impact: topic[2] + '이 있다면 평가표와 대응 절차 보완이 필요합니다.',
      steps: [
        topic[1] + '를 현재 위험성평가 기록과 비교하세요.',
        topic[2] + '을 구분하고 현장 담당자에게 사실 확인을 요청하세요.',
        '확인된 차이에 대해 개선조치와 완료 증빙을 정의하세요.'
      ],
      out: '위험요인별 평가 보완안과 개선조치 대장'
    },
    M6: {
      why: '이 내용을 현장에서 활용할 사례와 정보 서비스에 반영할 필요가 있습니다.',
      impact: '일반적인 기사 요약보다 작업별 확인 포인트가 드러나도록 정보를 재구성해야 합니다.',
      steps: [
        topic[1] + '와 연결되는 핵심 문장을 추출하세요.',
        '현장 담당자가 확인할 질문과 원문 근거를 짝지으세요.',
        '사례 전파 자료를 작성하고 분류·추천 결과의 누락을 검토하세요.'
      ],
      out: '현장 공유자료와 정보 분류 검증 기록'
    },
    M7: {
      why: '그룹 SHE 관점에서 유사 현장의 적용 가능성을 비교할 필요가 있습니다.',
      impact: '적용 환경과 자원 조건에 따라 전사 확산보다 시범 적용이 적절할 수 있습니다.',
      steps: [
        topic[1] + '의 현장 조건을 그룹 기준과 비교하세요.',
        '유사 사업장의 운영 방식과 적용 비용을 확인하세요.',
        '시범 적용 후보와 성과 확인 방법을 정리하세요.'
      ],
      out: '현장 비교표와 시범 적용 제안'
    }
  };
  return { ...byRole[p], topic: topic[0] };
}
