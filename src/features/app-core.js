const mappings = [
  {
    id: 'M1',
    name: '경영계획·KPI·CSPO/이사회 보고',
    tasks:
      '안전보건 경영계획·KPI, CSPO/이사회 보고, 안전보건관리비, 관계수급사 역량, 통신4사 협의체'
  },
  {
    id: 'M2',
    name: '이행점검·정책·대외 PR',
    tasks:
      '이행점검, 안전보건 예산, 정부·안전보건공단 동향 및 신규정책, 안전보건 체계 고도화, 대외 PR'
  },
  {
    id: 'M3',
    name: '적격수급업체·협력사·보호구',
    tasks:
      '적격수급업체, 관계수급사 평가·역량, 도급/발주 구조, 산업안전보건관리비, 안전보호구, BP 제재'
  },
  {
    id: 'M4',
    name: '법정 선임·보건·협의체',
    tasks: '법정 선임, 보건관리, 산안위·안전보건협의체, 공중이용시설 중대시민재해, 이행점검'
  },
  {
    id: 'M5',
    name: '위험성평가·중대재해 대응',
    tasks:
      '위험성평가 고도화, 중대재해 대응 매뉴얼, 비상대응훈련, 중대재해감축 로드맵, ESG, 사이렌 사례'
  },
  {
    id: 'M6',
    name: '안전보건 AI·DX·News',
    tasks:
      '안전보건 AT/DT, 위험성평가 고도화, AI 중대재해 News, Safety Moment, 홈페이지, 분당 안전관리'
  },
  {
    id: 'M7',
    name: '그룹 SHE·벤치마킹',
    tasks: '그룹 SHE, 안전보건 예산, 현장 우수사례·포상, NW센터 이슈, 안전보건 BM'
  }
];
const routes = [
  [
    'LAW-RA',
    '위험성평가 법령·제도',
    '위험성평가, 유해·위험요인, 평가 절차, 기록·보존, 정기평가',
    'M5',
    'M6',
    '사내 위험성평가 기준·점검표 영향 검토'
  ],
  [
    'LAW-CS',
    '중대재해처벌·중대재해 대응',
    '중대재해처벌법, 경영책임자, 의무 이행, 기소, 판결, 수사',
    'M5',
    'M4, M6',
    '매뉴얼·증적·비상대응 체계 영향 검토'
  ],
  [
    'LAW-DO',
    '도급·관계수급사·발주',
    '도급, 수급인, 협력사, 적격수급업체, 발주, 원·하청',
    'M3',
    'M1',
    '수급사 평가·계약·관리기준 검토'
  ],
  [
    'LAW-BU',
    '안전보건관리비·예산',
    '산업안전보건관리비, 안전관리비, 계상, 집행, 예산',
    'M1',
    'M3, M2, M7',
    '예산·집행 기준 및 가이드 영향 검토'
  ],
  [
    'LAW-AP',
    '법정 선임·안전보건 조직',
    '안전관리자, 보건관리자, 관리감독자, 안전보건관리책임자, 선임',
    'M4',
    'M2',
    '법정 선임 기준 및 조직별 이행현황 확인'
  ],
  [
    'LAW-HL',
    '산업보건·작업환경',
    '건강진단, 작업환경측정, 보건관리자, 직업성 질병',
    'M4',
    '-',
    '보건관리 및 측정·검진 체계 검토'
  ],
  [
    'LAW-CO',
    '산안위·협의체·합동점검',
    '산업안전보건위원회, 안전보건협의체, 합동점검',
    'M4',
    'M2',
    '회의체·점검 운영기준 반영 여부 검토'
  ],
  [
    'LAW-CI',
    '중대시민재해·공중이용시설',
    '공중이용시설, 중대시민재해, 시설물 안전',
    'M4',
    'M5',
    '시설 안전관리·증빙 체계 점검'
  ],
  [
    'LAW-PPE',
    '보호구·안전장비',
    '보호구, 안전모, 안전대, 지급기준, 착용',
    'M3',
    'M5',
    '보호구 기준·공급·현장 이행 점검'
  ],
  [
    'LAW-EM',
    '비상대응·훈련',
    '비상대응, 사고대응, 매뉴얼, 훈련, 대피, 재난',
    'M5',
    'M4',
    '매뉴얼·훈련 가이드 개정 필요성 검토'
  ],
  [
    'LAW-IN',
    '이행점검·안전보건체계',
    '이행점검, 체크리스트, 안전보건관리체계, 경영책임자',
    'M2',
    'M4, M5',
    '점검표·증적·경영진 보고 영향 검토'
  ],
  [
    'NEWS-AC',
    '중대재해 사고사례',
    '사망사고, 추락, 끼임, 감전, 화재·폭발, 질식',
    'M6',
    'M5, 관련 업무 담당자',
    '유사 작업·사고 예방조치 확인 및 사례 전파'
  ],
  [
    'NEWS-SI',
    '중대재해 사이렌',
    '중대재해 사이렌, 재해사례, 사고 이미지',
    'M5',
    'M6',
    '사례 분석·월간 공유 및 유사 위험 점검'
  ],
  [
    'GOV-PO',
    '정부 정책·감독 동향',
    '고용노동부 정책, 감독, 특별점검, 안전보건공단 공지',
    'M2',
    '관련 업무 담당자',
    '정책 영향 및 내부 공유 필요성 판단'
  ],
  [
    'GOV-PR',
    '대외 보도·PR',
    '보도자료, 언론 대응, 대외 발표, 캠페인',
    'M2',
    'M5',
    '대외 메시지·내부 커뮤니케이션 검토'
  ],
  [
    'ESG-RM',
    'ESG·리스크관리',
    'ESG, DJSI, KCGS, MSCI, RM, 외부평가',
    'M5',
    'M3',
    '외부평가·리스크관리 자료 반영 검토'
  ],
  [
    'PLAN-KPI',
    '경영계획·KPI·CSPO 보고',
    'KPI, 경영계획, CSPO, 이사회, EMD',
    'M1',
    'M2',
    '경영지표·보고사항 반영 검토'
  ],
  [
    'GRP-SHE',
    '그룹 SHE·벤치마킹',
    '그룹 SHE, SK그룹, 통신4사, BM, 우수사례',
    'M7',
    'M1, M5',
    '그룹 대응·우수사례 적용 가능성 검토'
  ]
];
// Verified official MOEL publications, snapshot as of 2026-11-17; not a live feed.
const news = [
  {
    id: 1,
    kind: '고용노동부',
    code: 'GOV-PO',
    date: '2026-11-16',
    title: '[건설업] 동절기 산업재해 예방 사전점검 실시 안내(~12/31)',
    org: '서울강남고용노동지청',
    url: 'https://www.moel.go.kr/local/seoulgangnam/news/notice/noticeView.do?bbs_seq=20261100497',
    body: '강남구 소재 일부 건축현장을 대상으로 동절기 산업재해 예방 사전점검을 안내했다. 한랭질환뿐 아니라 중독·질식, 무너짐, 화재·폭발 위험에 대비한 사전 점검과 의견 제출을 요청한다. 적용 대상은 원문에서 확인해야 한다.'
  },
  {
    id: 2,
    kind: '고용노동부',
    code: 'GOV-PO',
    date: '2026-11-13',
    title: '「작업시간대 조정 집중 지도」 한파 대비 노동자 건강보호 대책 추진',
    org: '고용노동부',
    url: 'https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20249',
    body: '2026년 11월 15일부터 2027년 3월 15일까지 한파 안전 대책기간을 운영한다. 새벽 옥외작업 중심으로 작업시간 조정 및 한랭질환 예방수칙 이행을 집중 지도하고, 취약사업장 자율점검을 추진한다고 발표했다.'
  },
  {
    id: 3,
    kind: '법령',
    code: 'LAW-IN',
    date: '2026-11-12',
    title: '「산업안전보건법 시행규칙」 일부개정령(안) 입법예고',
    org: '고용노동부',
    url: 'https://moel.go.kr/info/lawinfo/lawmaking/view.do?bbs_seq=20261100364',
    body: '산업안전보건법 시행규칙 일부개정령안을 입법예고했다. 이는 확정·시행된 법령이 아니라 의견 수렴을 위한 개정안이며 실제 업무 적용 여부는 공고문 및 추후 확정 내용을 확인해야 한다.'
  },
  {
    id: 4,
    kind: '법령',
    code: 'LAW-IN',
    date: '2026-11-12',
    title: '「산업안전보건법 시행령」 일부개정령(안) 입법예고',
    org: '고용노동부',
    url: 'https://moel.go.kr/info/lawinfo/lawmaking/view.do?bbs_seq=20261100363',
    body: '산업안전보건법 시행령 일부개정령안을 입법예고했다. 확정된 의무사항으로 간주하지 말고 개정안과 공고된 의견 제출 절차 등을 확인해야 한다.'
  },
  {
    id: 5,
    kind: '고용노동부',
    code: 'NEWS-AC',
    date: '2026-11-12',
    title: '중대재해 취약현장 일제 불시점검',
    org: '고용노동부',
    url: 'https://moel.go.kr/news/enews/report/enewsView.do?news_seq=20244',
    body: '전국 중대재해 취약사업장 불시점검에서 끼임·부딪힘·떨어짐 등 사고 예방 조치를 확인했다. 동절기 화재·폭발 예방을 위한 점검도 함께 추진했다.'
  },
  {
    id: 6,
    kind: '고용노동부',
    code: 'LAW-RA',
    date: '2026-11-04',
    title: '안전 필수템 ‘위험성평가’를 통해 모든 일터를 안전하게!',
    org: '고용노동부',
    url: 'https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20194',
    body: '사업장 위험성평가에 관한 지침 전부개정고시 발령을 알렸다. 노동자 참여와 사업주 책임 강화 등 위험성평가 제도 개편 내용을 설명한다.'
  },
  {
    id: 7,
    kind: '고용노동부',
    code: 'LAW-IN',
    date: '2026-10-27',
    title: '산업안전보건법 개정·공포',
    org: '고용노동부',
    url: 'https://moel.go.kr/news/enews/report/enewsView.do?news_seq=20147',
    body: '안전한일터위원회, 작업중지권 등 안전보건 관련 제도 개선 내용을 담은 산업안전보건법 개정·공포 보도자료다. 각 항목의 시행 시점은 서로 다를 수 있어 공식 원문 확인이 필요하다.'
  },
  {
    id: 8,
    kind: '고용노동부',
    code: 'GOV-PO',
    date: '2026-11-07',
    title: '산업안전 대응 강화를 위한 긴급 기관장 회의 개최',
    org: '고용노동부',
    url: 'https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20212',
    body: '고용노동부 장관이 전국 지방관서장과 안전관리 및 중대재해 재발 방지 대응 강화를 논의했다고 발표했다.'
  }
];
const state = {
  role: 'planner',
  page: 'home',
  filter: '전체',
  search: '',
  current: 1,
  selected: [],
  person: 'M5',
  routeFilter: '전체',
  subject: '',
  receiver: '',
  body: '',
  sent: [],
  counter: 1,
  taskState: {},
  workerChecks: {},
  workerResult: {},
  workerSubmitted: {},
  workerArticle: null,
  recipients: [],
  season: '11월 · 동절기 진입',
  draftReady: false
};
const el = (id) => document.getElementById(id);
const safe = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]
  );
function intro(name, desc, right = '') {
  return `<div class="page-intro"><div><h1>${name}</h1><p class="lead">${desc}</p></div>${right}</div>`;
}
function btn(text, action, secondary = false, small = false) {
  return `<button class="button ${secondary ? '' : 'primary'} ${small ? 'sm' : ''}" data-action="${action}">${text}</button>`;
}


function recommendedRecipients() {
  const all = assignedNews().filter((n) => state.selected.includes(n.id));
  const primary = [...new Set(all.map((n) => n.primary).filter(Boolean))];
  const refs = [...new Set(all.flatMap((n) => n.refs).filter((id) => !primary.includes(id)))];
  return { primary, refs };
}

function generateAssignmentDraft() {
  const subset = assignedNews().filter((n) => state.selected.includes(n.id));
  if (!subset.length) {
    alert('전달할 소식을 선택해 주세요.');
    return;
  }
  const rec = recommendedRecipients();
  state.recipients = [...new Set([...rec.primary, ...rec.refs])];
  state.receiver = state.recipients.join(', ');
  state.subject =
    '[안전보건] ' +
    subset[0].title +
    (subset.length > 1 ? ' 외 ' + (subset.length - 1) + '건' : '') +
    ' · 점검 안내';
  const actionLines = subset
    .map(
      (n, i) =>
        `${i + 1}. ${n.title}\n- ${n.body}\n- 검토 사항: ${n.route ? n.route[5] : '업무 적용 여부 확인'}\n- 공식 출처: ${n.url}`
    )
    .join('\n\n');
  state.body = `안녕하세요.\n\n${state.season} 안전관리 점검과 관련해 아래 공식 소식 및 확인 요청사항을 전달드립니다.\n\n${actionLines}\n\n[현장 확인 요청]\n- 해당 작업과 유사 위험요인이 관할 현장에 있는지 확인\n- 현장 안전관리 기준에 따라 점검 필요사항 검토\n- 이상 사항 발견 시 현장 승인 절차에 따라 조치·보고\n\n검토 후 점검 결과 및 관련 증빙을 회신 부탁드립니다.\n\n※ 본 초안은 자동 생성된 제안이며 대상, 법적 적용 여부, 점검 방법과 기한은 담당자 확인 후 확정해야 합니다.`;
  state.draftReady = true;
  render();
}

const newsSources = [
  ['전체', '전체'],
  ['뉴스', '중대재해 Daily News'],
  ['법령', '입법예고'],
  ['사이렌', '중대재해 사이렌'],
  ['고용노동부', '고용노동부 동향']
];
let mobileNewsDetail = false;

// 시연용 규칙 기반 라우팅: 뉴스에 부여된 분류코드와 매트릭스가 주 담당/참조 담당을 결정합니다.
// 실제 운영 시에는 AI 분류 결과와 공식 원문, 조직 업무분장을 검증하고 모호한 건 검토 대기로 전환합니다.
const assignmentOverrides = {};
const assignmentReviews = {};
function assignedNews() {
  return news.map((n) => {
    const matched = routes.find((r) => r[0] === n.code);
    const primary = assignmentOverrides[n.id] || matched?.[3] || null;
    const refs = (matched?.[4] || '')
      .split(',')
      .map((x) => x.trim())
      .filter((x) => /^M[1-7]$/.test(x));
    const confidence = matched ? '분류코드 일치' : '검토 필요';
    return { ...n, route: matched, primary, refs, confidence };
  });
}
function assignmentReportItem(n, person) {
  const primary = n.primary === person;
  const ref = n.refs.includes(person);
  const action = n.route?.[5] || '담당 업무와 연관성 확인 후 검토';
  let steps = [];
  if (n.code === 'LAW-RA')
    steps = [
      '공식 고시 및 적용 시점 확인',
      '내부 위험성평가 지침·점검표와 차이 비교',
      '변경 필요 항목과 증적 관리 방식 정리'
    ];
  else if (n.code === 'LAW-IN')
    steps = [
      '확정된 법령인지 입법예고인지 먼저 구분',
      '시행일·경과조치·영향 부서 확인',
      '사내 점검표·지침의 반영 필요성 검토'
    ];
  else if (n.code === 'NEWS-AC')
    steps = [
      '유사 작업·위험요인이 당사 현장에 있는지 확인',
      '기존 예방조치와 사례의 사고 원인 비교',
      '필요한 조치·사례 공유 대상 정리'
    ];
  else if (n.code === 'GOV-PO')
    steps = [
      '공식 정책의 대상 사업장과 기간 확인',
      '관련 사내 업무·현장 적용 가능성 검토',
      '대응 필요 시 담당 부서에 확인 과제 배정'
    ];
  else
    steps = ['공식 원문·발표일 확인', '사내 기준과 영향 범위 비교', '검토 결과·담당자 의견 기록'];
  return `<div class="section"><div class="between"><div><span class="badge ${primary ? '' : 'gray'}">${primary ? '주 담당' : '공동·참조'}</span> <span class="badge gray">${safe(n.code)}</span></div><span class="micro muted">${n.date}</span></div><h3 style="font-size:15px;margin:11px 0 5px">${safe(n.title)}</h3><div class="micro muted">분류 근거: ${safe(n.route?.[1] || '수동 확인 필요')} · ${n.confidence}</div><p style="margin:12px 0 6px"><strong>업무상 해야 할 일</strong> · ${safe(action)}</p><div class="notice"><b>실행 순서 제안</b><br>${steps.map((t, i) => `${i + 1}. ${safe(t)}`).join('<br>')}</div><div style="margin-top:11px" class="info-list"><span>주 담당</span><b>${safe(n.primary || '배정 대기')}</b><span>참조 대상</span><span>${safe(n.refs.join(', ') || '없음')}</span><span>확인 근거</span><span>공식 원문 · 시행/게시일 · 사내 업무기준</span></div><div class="between" style="margin-top:13px"><span class="badge ${assignmentReviews[n.id] ? 'green' : 'gold'}">${assignmentReviews[n.id] ? '배정 검토 완료' : '배정 확인 대기'}</span>${btn(assignmentReviews[n.id] ? '검토 완료' : '배정 검토 완료', 'reviewassign:' + n.id, !!assignmentReviews[n.id], true)}</div></div>`;
}

function pageInbox() {
  return (
    intro('받은 안전보건 소식', '정기 안전보건 소식과 기획담당자가 전달한 내용을 확인합니다.') +
    `<div class="card"><div class="between"><h2>정기 안전보건 소식</h2><span class="badge green">정보 메일링 예시</span></div><p class="small muted">공식 게시물의 제목과 요약을 메일 형식으로 확인할 수 있습니다.</p>${news
      .slice(0, 4)
      .map(
        (n) =>
          `<div class="mailrow"><div class="between"><span class="badge">${n.kind}</span><span class="micro muted">${n.date}</span></div><h3 style="margin:12px 0 8px">${safe(n.title)}</h3><p class="small">${safe(n.body)}</p></div>`
      )
      .join(
        ''
      )}</div>${state.sent.map((m) => `<div class="card" style="margin-top:15px"><span class="badge">기획담당자 전달</span><h2 style="margin:15px 0">${safe(m.subject)}</h2><div class="article-body">${safe(m.body)}</div></div>`).join('')}`
  );
}
function pageTasks() {
  const msgs = state.sent.filter((x) => state.taskState[x.id]);
  return (
    intro('현장 점검 업무', '업무 등록이 승인된 요청만 확인하고 결과를 작성할 수 있습니다.') +
    (msgs.length
      ? msgs
          .map(
            (m) =>
              `<div class="card" style="margin-bottom:17px"><div class="between"><h2>${safe(m.subject)}</h2><span class="badge ${state.workerSubmitted[m.id] ? 'green' : 'gold'}">${state.workerSubmitted[m.id] ? '결과 제출 시연 완료' : '점검 요청'}</span></div><p class="small muted">요청: 기획담당자 · 수신: ${safe(m.receiver)}</p><div class="notice" style="white-space:pre-wrap">${safe(m.body)}</div><label>점검 결과 및 특이사항</label><textarea class="input" data-workreport="${m.id}" placeholder="현장 점검 결과, 이상 사항, 후속 조치 필요 여부를 입력하세요">${safe(state.workerResult[m.id] || '')}</textarea><div style="margin-top:15px">${btn('결과 제출 시연', 'submit:' + m.id)}</div></div>`
          )
          .join('')
      : `<div class="card empty">아직 등록된 점검 업무가 없습니다.<br>기획담당자가 메일 발송 후 업무 등록을 선택하면 표시됩니다.</div>`)
  );
}
function generate() {
  const subset = news.filter((n) => state.selected.includes(n.id));
  if (!subset.length) {
    alert('먼저 전달할 소식을 선택하세요.');
    return;
  }
  state.subject =
    '[안전보건 공유] ' +
    subset[0].title +
    (subset.length > 1 ? ' 외 ' + (subset.length - 1) + '건' : '');
  state.body =
    '안녕하십니까.\n\n다음 공식 안전보건 소식을 공유드립니다.\n\n' +
    subset
      .map((n, i) => `${i + 1}. ${n.title}\n발행: ${n.org} (${n.date})\n${n.body}\n출처: ${n.url}`)
      .join('\n\n') +
    '\n\n관할 현장에 해당 정보가 적용되는지 확인해 주시고, 필요한 점검 또는 내부 대응 사항을 검토하여 회신 부탁드립니다.\n\n※ 점검 대상·방법·기한은 현장 안전기준에 따라 검토 후 확정해 주세요.\n\n감사합니다.';
  render();
}
function doAction(action) {
  if (action === 'generate' || action === 'redraft') generateAssignmentDraft();
  else if (action === 'send') {
    state.subject = el('subject').value;
    state.receiver = el('receiver').value;
    state.body = el('body').value;
    if (!state.subject.trim() || !state.receiver.trim() || !state.body.trim()) {
      alert('제목, 수신 대상, 본문을 입력해 주세요.');
      return;
    }
    state.sent.unshift({
      id: state.counter++,
      subject: state.subject,
      receiver: state.receiver,
      body: state.body,
      ids: [...state.selected]
    });
    state.subject = '';
    state.body = '';
    state.selected = [];
    state.page = 'manage';
    render();
  } else if (action.startsWith('register:')) {
    state.taskState[Number(action.split(':')[1])] = true;
    render();
  } else if (action.startsWith('submit:')) {
    const id = Number(action.split(':')[1]);
    const val = state.workerResult[id] || '';
    if (!val.trim()) {
      alert('점검 결과를 입력해 주세요.');
      return;
    }
    state.workerSubmitted[id] = true;
    render();
  } else if (action.startsWith('reviewassign:')) {
    assignmentReviews[Number(action.split(':')[1])] = true;
    render();
  } else if (['compose', 'report', 'home'].includes(action)) {
    state.page = action;
    render();
  }
}
window.addEventListener('DOMContentLoaded', () => {
  el('role').addEventListener('change', (e) => {
    state.role = e.target.value;
    state.page = state.role === 'planner' ? 'home' : 'inbox';
    render();
  });
  el('menu').addEventListener('click', (e) => {
    const b = e.target.closest('[data-page]');
    if (!b) return;
    state.page = b.dataset.page;
    if (state.page === 'news') mobileNewsDetail = false;
    render();
  });
  el('app').addEventListener('click', (e) => {
    const a = e.target.closest('[data-action]');
    if (a) {
      doAction(a.dataset.action);
      return;
    }
    const sn = e.target.closest('[data-season]');
    if (sn) {
      state.season = sn.dataset.season;
      render();
      return;
    }
    const f = e.target.closest('[data-filter]');
    if (f) {
      state.filter = f.dataset.filter;
      state.current = null;
      mobileNewsDetail = false;
      render();
      document.querySelector('[data-filter][aria-pressed="true"]')?.focus({ preventScroll: true });
      return;
    }
    if (e.target.closest('[data-news-clear]')) {
      state.search = '';
      mobileNewsDetail = false;
      render();
      el('newsSearch')?.focus();
      return;
    }
    if (e.target.closest('[data-news-back]')) {
      mobileNewsDetail = false;
      render();
      document.querySelector('[data-article][aria-current="true"]')?.focus();
      return;
    }
    const n = e.target.closest('[data-article]');
    if (n) {
      const scroll = n.closest('.news-rows')?.scrollTop;
      state.current = +n.dataset.article;
      mobileNewsDetail = true;
      render();
      const rows = document.querySelector('.news-rows');
      if (rows && scroll != null) rows.scrollTop = scroll;
      if (window.matchMedia('(max-width: 820px)').matches) el('news-story-title')?.focus();
      else
        document
          .querySelector('[data-article][aria-current="true"]')
          ?.focus({ preventScroll: true });
    }
  });
  el('app').addEventListener('input', (e) => {
    if (e.target.id === 'newsSearch') {
      state.search = e.target.value;
      mobileNewsDetail = false;
      const c = e.target.selectionStart;
      render();
      const next = el('newsSearch');
      if (next) {
        next.focus();
        next.setSelectionRange(c, c);
      }
    }
    if (e.target.id === 'subject') state.subject = e.target.value;
    if (e.target.id === 'body') state.body = e.target.value;
    if (e.target.id === 'receiver') state.receiver = e.target.value;
    if (e.target.dataset.workreport) {
      state.workerResult[+e.target.dataset.workreport] = e.target.value;
    }
  });
  el('app').addEventListener('change', (e) => {
    if (e.target.id === 'person') {
      state.person = e.target.value;
      render();
    }
    if (e.target.dataset.reassign) {
      assignmentOverrides[+e.target.dataset.reassign] = e.target.value;
      assignmentReviews[+e.target.dataset.reassign] = false;
      render();
    }
    if (e.target.dataset.select) {
      const id = +e.target.dataset.select;
      state.selected = e.target.checked
        ? [...new Set([...state.selected, id])]
        : state.selected.filter((x) => x !== id);
      state.recipients = [...recommendedRecipients().primary, ...recommendedRecipients().refs];
      state.receiver = state.recipients.join(', ');
      state.draftReady = false;
      render();
    }
    if (e.target.dataset.recipient) {
      const id = e.target.dataset.recipient;
      state.recipients = e.target.checked
        ? [...new Set([...state.recipients, id])]
        : state.recipients.filter((x) => x !== id);
      state.receiver = state.recipients.join(', ');
      render();
    }
  });
  render();
});
