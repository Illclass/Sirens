import { apiClient } from "../api/client";
import { suggestedShareReason } from "./mail.js";
import { render } from "./workspace.js";
import { contentFromHash, followHash, openContentLink, pageFromHash, takePendingContent, takePendingInbox } from "./router.js";
import { setAgentMode } from "./mode.js";
import { resetViewMonth } from "../briefing/monthData";
const mappings = [
  {
    id: "M1",
    name: "경영계획·KPI·CSPO/이사회 보고",
    tasks:
      "안전보건 경영계획·KPI, CSPO/이사회 보고, 안전보건관리비, 관계수급사 역량, 통신4사 협의체",
  },
  {
    id: "M2",
    name: "이행점검·정책·대외 PR",
    tasks:
      "이행점검, 안전보건 예산, 정부·안전보건공단 동향 및 신규정책, 안전보건 체계 고도화, 대외 PR",
  },
  {
    id: "M3",
    name: "적격수급업체·협력사·보호구",
    tasks:
      "적격수급업체, 관계수급사 평가·역량, 도급/발주 구조, 산업안전보건관리비, 안전보호구, BP 제재",
  },
  {
    id: "M4",
    name: "법정 선임·보건·협의체",
    tasks:
      "법정 선임, 보건관리, 산안위·안전보건협의체, 공중이용시설 중대시민재해, 이행점검",
  },
  {
    id: "M5",
    name: "위험성평가·중대재해 대응",
    tasks:
      "위험성평가 고도화, 중대재해 대응 매뉴얼, 비상대응훈련, 중대재해감축 로드맵, ESG, 사이렌 사례",
  },
  {
    id: "M6",
    name: "안전보건 AI·DX·News",
    tasks:
      "안전보건 AT/DT, 위험성평가 고도화, AI 중대재해 News, Safety Moment, 홈페이지, 분당 안전관리",
  },
  {
    id: "M7",
    name: "그룹 SHE·벤치마킹",
    tasks:
      "그룹 SHE, 안전보건 예산, 현장 우수사례·포상, NW센터 이슈, 안전보건 BM",
  },
];
const routes = [
  [
    "LAW-RA",
    "위험성평가 법령·제도",
    "위험성평가, 유해·위험요인, 평가 절차, 기록·보존, 정기평가",
    "M5",
    "M6",
    "사내 위험성평가 기준·점검표 영향 검토",
  ],
  [
    "LAW-CS",
    "중대재해처벌·중대재해 대응",
    "중대재해처벌법, 경영책임자, 의무 이행, 기소, 판결, 수사",
    "M5",
    "M4, M6",
    "매뉴얼·증적·비상대응 체계 영향 검토",
  ],
  [
    "LAW-DO",
    "도급·관계수급사·발주",
    "도급, 수급인, 협력사, 적격수급업체, 발주, 원·하청",
    "M3",
    "M1",
    "수급사 평가·계약·관리기준 검토",
  ],
  [
    "LAW-BU",
    "안전보건관리비·예산",
    "산업안전보건관리비, 안전관리비, 계상, 집행, 예산",
    "M1",
    "M3, M2, M7",
    "예산·집행 기준 및 가이드 영향 검토",
  ],
  [
    "LAW-AP",
    "법정 선임·안전보건 조직",
    "안전관리자, 보건관리자, 관리감독자, 안전보건관리책임자, 선임",
    "M4",
    "M2",
    "법정 선임 기준 및 조직별 이행현황 확인",
  ],
  [
    "LAW-HL",
    "산업보건·작업환경",
    "건강진단, 작업환경측정, 보건관리자, 직업성 질병",
    "M4",
    "-",
    "보건관리 및 측정·검진 체계 검토",
  ],
  [
    "LAW-CO",
    "산안위·협의체·합동점검",
    "산업안전보건위원회, 안전보건협의체, 합동점검",
    "M4",
    "M2",
    "회의체·점검 운영기준 반영 여부 검토",
  ],
  [
    "LAW-CI",
    "중대시민재해·공중이용시설",
    "공중이용시설, 중대시민재해, 시설물 안전",
    "M4",
    "M5",
    "시설 안전관리·증빙 체계 점검",
  ],
  [
    "LAW-PPE",
    "보호구·안전장비",
    "보호구, 안전모, 안전대, 지급기준, 착용",
    "M3",
    "M5",
    "보호구 기준·공급·현장 이행 점검",
  ],
  [
    "LAW-EM",
    "비상대응·훈련",
    "비상대응, 사고대응, 매뉴얼, 훈련, 대피, 재난",
    "M5",
    "M4",
    "매뉴얼·훈련 가이드 개정 필요성 검토",
  ],
  [
    "LAW-IN",
    "이행점검·안전보건체계",
    "이행점검, 체크리스트, 안전보건관리체계, 경영책임자",
    "M2",
    "M4, M5",
    "점검표·증적·경영진 보고 영향 검토",
  ],
  [
    "NEWS-AC",
    "중대재해 사고사례",
    "사망사고, 추락, 끼임, 감전, 화재·폭발, 질식",
    "M6",
    "M5, 관련 업무 담당자",
    "유사 작업·사고 예방조치 확인 및 사례 전파",
  ],
  [
    "NEWS-SI",
    "중대재해 사이렌",
    "중대재해 사이렌, 재해사례, 사고 이미지",
    "M5",
    "M6",
    "사례 분석·월간 공유 및 유사 위험 점검",
  ],
  [
    "GOV-PO",
    "정부 정책·감독 동향",
    "고용노동부 정책, 감독, 특별점검, 안전보건공단 공지",
    "M2",
    "관련 업무 담당자",
    "정책 영향 및 내부 공유 필요성 판단",
  ],
  [
    "GOV-PR",
    "대외 보도·PR",
    "보도자료, 언론 대응, 대외 발표, 캠페인",
    "M2",
    "M5",
    "대외 메시지·내부 커뮤니케이션 검토",
  ],
  [
    "ESG-RM",
    "ESG·리스크관리",
    "ESG, DJSI, KCGS, MSCI, RM, 외부평가",
    "M5",
    "M3",
    "외부평가·리스크관리 자료 반영 검토",
  ],
  [
    "PLAN-KPI",
    "경영계획·KPI·CSPO 보고",
    "KPI, 경영계획, CSPO, 이사회, EMD",
    "M1",
    "M2",
    "경영지표·보고사항 반영 검토",
  ],
  [
    "GRP-SHE",
    "그룹 SHE·벤치마킹",
    "그룹 SHE, SK그룹, 통신4사, BM, 우수사례",
    "M7",
    "M1, M5",
    "그룹 대응·우수사례 적용 가능성 검토",
  ],
];
const news = [
  {
    id: 1,
    kind: "고용노동부",
    code: "GOV-PO",
    date: "2026-11-16",
    title: "[건설업] 동절기 산업재해 예방 사전점검 실시 안내(~12/31)",
    org: "서울강남고용노동지청",
    url: "https://www.moel.go.kr/local/seoulgangnam/news/notice/noticeView.do?bbs_seq=20261100497",
    body: "강남구 소재 일부 건축현장을 대상으로 동절기 산업재해 예방 사전점검을 안내했다. 한랭질환뿐 아니라 중독·질식, 무너짐, 화재·폭발 위험에 대비한 사전 점검과 의견 제출을 요청한다. 적용 대상은 원문에서 확인해야 한다.",
  },
  {
    id: 2,
    kind: "고용노동부",
    code: "GOV-PO",
    date: "2026-11-13",
    title: "「작업시간대 조정 집중 지도」 한파 대비 노동자 건강보호 대책 추진",
    org: "고용노동부",
    url: "https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20249",
    body: "2026년 11월 15일부터 2027년 3월 15일까지 한파 안전 대책기간을 운영한다. 새벽 옥외작업 중심으로 작업시간 조정 및 한랭질환 예방수칙 이행을 집중 지도하고, 취약사업장 자율점검을 추진한다고 발표했다.",
  },
  {
    id: 3,
    kind: "법령",
    code: "LAW-IN",
    date: "2026-11-12",
    title: "「산업안전보건법 시행규칙」 일부개정령(안) 입법예고",
    org: "고용노동부",
    url: "https://moel.go.kr/info/lawinfo/lawmaking/view.do?bbs_seq=20261100364",
    body: "산업안전보건법 시행규칙 일부개정령안을 입법예고했다. 이는 확정·시행된 법령이 아니라 의견 수렴을 위한 개정안이며 실제 업무 적용 여부는 공고문 및 추후 확정 내용을 확인해야 한다.",
  },
  {
    id: 4,
    kind: "법령",
    code: "LAW-IN",
    date: "2026-11-12",
    title: "「산업안전보건법 시행령」 일부개정령(안) 입법예고",
    org: "고용노동부",
    url: "https://moel.go.kr/info/lawinfo/lawmaking/view.do?bbs_seq=20261100363",
    body: "산업안전보건법 시행령 일부개정령안을 입법예고했다. 확정된 의무사항으로 간주하지 말고 개정안과 공고된 의견 제출 절차 등을 확인해야 한다.",
  },
  {
    id: 5,
    kind: "고용노동부",
    code: "NEWS-AC",
    date: "2026-11-12",
    title: "중대재해 취약현장 일제 불시점검",
    org: "고용노동부",
    url: "https://moel.go.kr/news/enews/report/enewsView.do?news_seq=20244",
    body: "전국 중대재해 취약사업장 불시점검에서 끼임·부딪힘·떨어짐 등 사고 예방 조치를 확인했다. 동절기 화재·폭발 예방을 위한 점검도 함께 추진했다.",
  },
  {
    id: 6,
    kind: "고용노동부",
    code: "LAW-RA",
    date: "2026-11-04",
    title: "안전 필수템 ‘위험성평가’를 통해 모든 일터를 안전하게!",
    org: "고용노동부",
    url: "https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20194",
    body: "사업장 위험성평가에 관한 지침 전부개정고시 발령을 알렸다. 노동자 참여와 사업주 책임 강화 등 위험성평가 제도 개편 내용을 설명한다.",
  },
  {
    id: 7,
    kind: "고용노동부",
    code: "LAW-IN",
    date: "2026-10-27",
    title: "산업안전보건법 개정·공포",
    org: "고용노동부",
    url: "https://moel.go.kr/news/enews/report/enewsView.do?news_seq=20147",
    body: "안전한일터위원회, 작업중지권 등 안전보건 관련 제도 개선 내용을 담은 산업안전보건법 개정·공포 보도자료다. 각 항목의 시행 시점은 서로 다를 수 있어 공식 원문 확인이 필요하다.",
  },
  {
    id: 8,
    kind: "고용노동부",
    code: "GOV-PO",
    date: "2026-11-07",
    title: "산업안전 대응 강화를 위한 긴급 기관장 회의 개최",
    org: "고용노동부",
    url: "https://www.moel.go.kr/news/enews/report/enewsView.do?news_seq=20212",
    body: "고용노동부 장관이 전국 지방관서장과 안전관리 및 중대재해 재발 방지 대응 강화를 논의했다고 발표했다.",
  },
];
const state = {
  role: "planner",
  page: "home",
  filter: "전체",
  search: "",
  current: 1,
  selected: [],
  person: "M5",
  routeFilter: "전체",
  subject: "",
  receiver: "",
  body: "",
  sent: [],
  counter: 1,
  taskState: {},
  workerChecks: {},
  workerResult: {},
  workerSubmitted: {},
  workerArticle: null,
  recipients: [],
  season: "11월 · 동절기 진입",
  draftReady: false,
};
const el = (id) => document.getElementById(id);
const safe = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[c],
  );
function intro(name, desc, right = "") {
  return `<div class="page-intro"><div><h1>${name}</h1><p class="lead">${desc}</p></div>${right}</div>`;
}
let mobileNewsDetail = false;
const assignmentOverrides = {};
const assignmentReviews = {};
function assignedNews() {
  return news.map((n) => {
    const matched = routes.find((r) => r[0] === n.code);
    const primary = assignmentOverrides[n.id] || matched?.[3] || null;
    const refs = (matched?.[4] || "")
      .split(",")
      .map((x) => x.trim())
      .filter((x) => /^M[1-7]$/.test(x));
    const confidence = matched ? "분류코드 일치" : "검토 필요";
    return {
      ...n,
      route: matched,
      primary,
      refs,
      confidence,
    };
  });
}
const STORE = "sirens-demo-v9";
const persist = () => {
  try {
    localStorage.setItem(
      STORE,
      JSON.stringify({
        state,
        overrides: assignmentOverrides,
        reviews: assignmentReviews,
      }),
    );
  } catch {
    if (document.getElementById("storage-note"))
      document.getElementById("storage-note").textContent =
        "저장 불가: 현재 창에서만 상태 유지";
  }
};
function toast(s) {
  el("toast").textContent = s;
  el("toast").hidden = false;
  setTimeout(() => (el("toast").hidden = true), 4200);
}
const POLICY_TERMS = [
  ["제1조 (목적과 서비스 내용)", "<p>SIRENS는 중대재해 사이렌, 법령·고시, 뉴스, 재해 통계를 모아 보여 주고, 일일 브리핑과 담당 분야 리포트를 이메일로 보내 드리는 안전보건 정보 서비스입니다. 이 약관은 서비스 이용에 관한 운영자와 이용자의 권리·의무를 정합니다.</p>"],
  ["제2조 (계정과 이용자 의무)", "<ol><li>서비스는 운영자가 발급한 계정으로만 이용할 수 있으며, 계정은 타인에게 빌려주거나 공유할 수 없습니다.</li><li>이용자는 서비스의 정보를 업무 목적 외로 복제·배포하거나 정상 운영을 방해해서는 안 됩니다.</li></ol>"],
  ["제3조 (정보의 성격과 원문 확인)", "<p>서비스가 보여 주는 법령·뉴스·통계와 AI 요약은 업무 참고용이며 법률 자문이 아닙니다. 실무에 적용하기 전에 반드시 원문과 최신 기준을 확인해야 합니다. 수집 소식의 저작권은 각 원저작자에게 있으며 서비스는 출처와 원문 링크를 함께 표시합니다.</p>"],
  ["제4조 (서비스 변경·중단과 면책)", "<p>운영자는 점검, 장애, 외부 제공처의 사정 등으로 서비스를 변경·중단할 수 있으며 가능한 경우 미리 알립니다. 운영자의 고의·과실이 없는 한, 천재지변이나 외부 제공처의 오류, 원문 확인 없이 정보를 이용해 생긴 손해에 책임지지 않습니다.</p>"],
  ["제5조 (약관의 개정)", "<p>약관을 바꾸면 적용일 7일 전부터 서비스 안에 알립니다. 이용자에게 불리한 변경은 30일 전부터 알립니다.</p>"],
  ["제6조 (문의)", "<p>서비스 이용 문의: 안전보건 브리핑 운영팀 (시연용) · support@example.com</p>"],
];
const POLICY_PRIVACY = [
  ["1. 수집하는 개인정보", "<table><thead><tr><th>구분</th><th>항목</th></tr></thead><tbody><tr><td>계정 정보</td><td>이름, 소속 팀, 역할, 로그인 아이디</td></tr><tr><td>메일 수신 정보</td><td>업무용 이메일, 수신·읽음 여부와 시각</td></tr><tr><td>이용 기록</td><td>접속 일시, 인증 쿠키</td></tr></tbody></table><p>주민등록번호 등 민감정보는 수집하지 않습니다.</p>"],
  ["2. 이용 목적", "<p>이용자 확인과 로그인 유지, 관리자·일반 권한 구분, 일일 브리핑·담당 분야 리포트 메일 발송과 수신 확인, 장애 대응과 부정 이용 방지에 이용합니다.</p>"],
  ["3. 보유 기간", "<p>계정이 유지되는 동안 보유하고, 계정 삭제 시 지체 없이 파기합니다. 접속 기록은 6개월 동안 보관합니다.</p>"],
  ["4. 이용자의 권리", "<p>이용자는 언제든 자신의 개인정보에 대해 열람·정정·삭제·처리정지를 요구할 수 있으며, 아래 보호책임자에게 요청하면 지체 없이 조치합니다.</p>"],
  ["5. 기타 안내", "<p>개인정보는 동의나 법령 근거 없이 제3자에게 제공하지 않으며, 메일 발송·서버 운영을 외부에 맡기는 경우 그 업체와 맡기는 업무를 이 방침에 미리 알립니다. 보유 기간이 끝난 정보는 복구할 수 없는 방법으로 파기합니다. 로그인 유지를 위한 쿠키만 사용하며 HTTPS와 역할별 접근 권한으로 보호합니다.</p>"],
  ["6. 개인정보 보호책임자", "<p>성명·직위: 홍길동 · 안전보건 브리핑 운영팀장 (시연용)<br>연락처: privacy@example.com</p>"],
];
export function policyMarkup() {
  if (!["#terms", "#privacy"].includes(location.hash)) return;
  const privacy = location.hash === "#privacy";
  const items = (privacy ? POLICY_PRIVACY : POLICY_TERMS)
    .map(([title, body], i) => `<details class="policy-item"${i === 0 ? " open" : ""}><summary>${title}</summary><div class="policy-body">${body}</div></details>`)
    .join("");
  return `<article class="policy-page"><button type="button" class="policy-back" data-policy-back>← 돌아가기</button><h1>${privacy ? "개인정보처리방침" : "이용약관"}</h1><p class="policy-date">시행일 2026년 12월 9일</p>${items}</article>`;
}
const partners = ["협력업체 A", "협력업체 B"];
function prepareInformation(id) {
  const n = assignedNews().find((n) => n.id === id) || assignedNews()[0];
  state.mailQueue.push({
    id: "info-" + Date.now(),
    ids: [n.id],
    subject: "[안전보건 소식] " + n.title,
    body: suggestedShareReason(n),
    receiver: [n.primary, ...n.refs]
      .filter(Boolean)
      .filter((x, i, a) => a.indexOf(x) === i)
      .join(", "),
    partner: partners[0],
    status: "pending",
  });
}
const accounts = {
  sender: {
    id: "sender",
    name: "기획담당자",
    email: "planner@sirens.example",
    permission: "sender",
    person: "M5",
  },
  reader: {
    id: "reader",
    name: "담당자",
    email: "reader@sirens.example",
    permission: "reader",
    person: "M3",
  },
};
function canSend() {
  return state.demoUser?.permission === "sender";
}
const localWorkspaceKeys = [
  "homeLayout",
  "customHomeWidgets",
  "savedNews",
  "homePerson",
  "expandedWidgets",
  "person",
];
function saveUserWorkspace() {
  if (state.demoUser)
    state.userWorkspaces[state.demoUser.id] = Object.fromEntries(
      localWorkspaceKeys.map((k) => [
        k,
        JSON.parse(JSON.stringify(state[k] ?? null)),
      ]),
    );
}
function loginDemo(id) {
  // 계정을 바꾸기 전에 현재 사용자의 위젯 배치와 저장 목록을 보관한다.
  saveUserWorkspace();
  state.demoUser = {
    ...accounts[id],
    ...(state.profiles?.[id] || {}),
  };
  const saved = state.userWorkspaces[id];
  if (saved) Object.assign(state, saved);
  else
    Object.assign(state, {
      homeLayout: ["ministry", "law", "siren"],
      customHomeWidgets: [],
      savedNews: [],
      homePerson: state.demoUser.person,
      expandedWidgets: [],
      person: state.demoUser.person,
    });
  state.role = "planner";
  resetViewMonth(); // 이전 로그인에서 고른 날짜가 아니라 최신 날짜로 시작한다
  state.loginStamp = Date.now(); // 로그아웃 뒤 재로그인하면 인사 연출을 다시 보여 주기 위한 구분값
  state.pickerNotice = "";
  state.page = "pick"; // 로그인하면 먼저 어떤 화면으로 볼지 고른다
  // 로그인 전에 메일 주소(#inbox/번호)로 들어왔다면 로그인 뒤 그 메일을 연다
  const pendingMail = takePendingInbox();
  if (pendingMail) {
    state.page = "inbox";
    state.inboxSelected = pendingMail;
  } else {
    // 로그인 전에 소식 주소(#news/종류/번호)로 들어왔다면 로그인 뒤 그 소식을 연다
    const pendingLink = takePendingContent();
    if (pendingLink) openContentLink(pendingLink);
  }
  render();
}
// 서버 응답을 기존 demoUser 모양으로 바꿔 로그인 처리한다. (필드명은 실제 응답으로 확인 필요)
function accountFromMe(me) {
  return {
    id: String(me.userId ?? me.id),
    name: me.name ?? "",
    email: me.email ?? "",
    permission: me.role === "ADMIN" ? "sender" : "reader",
    person: me.domainCode ?? me.domain?.code ?? null, // 분야가 없는 계정(기획담당자)은 null
    team: me.teamName ?? me.team?.name,
    avatar: me.profileImageUrl ?? null, // 없으면 기본 아바타(이름 첫 글자)
  };
}
export function loginFromServer(me) {
  const account = accountFromMe(me);
  accounts[account.id] = account;
  loginDemo(account.id);
  // 로그인 응답에 사진 필드가 없으면 /users/me로 한 번 더 받아 사진을 채운다.
  if (me.profileImageUrl === undefined) refreshSession({ onlyIfChanged: true });
}

// 앱을 열거나 새로고침할 때 저장된 로그인이 아직 유효한지 /users/me로 다시 확인한다.
// 유효하면 서버 정보로 갱신하고, 토큰이 없거나 만료(401·403)면 로그아웃한다.
// 네트워크 오류처럼 판단할 수 없는 경우에는 로그인 상태를 그대로 둔다.
function endSession() {
  localStorage.removeItem("accessToken");
  state.search = "";
  // auth-expired를 받는 쪽(캐시·선택한 달 정리, 화면 전환)을 수동 로그아웃과 토큰 만료가 함께 쓴다
  window.dispatchEvent(new Event("auth-expired"));
}
export async function refreshSession({ onlyIfChanged = false } = {}) {
  if (!state.demoUser) return;
  if (!localStorage.getItem("accessToken")) return endSession();
  try {
    const { data } = await apiClient.get("/users/me");
    if (!state.demoUser) return; // 응답을 기다리는 동안 로그아웃된 경우
    const account = accountFromMe(data.data);
    if (account.id !== state.demoUser.id) return loginFromServer(data.data);
    accounts[account.id] = account;
    // 서버 값을 우선하고 아바타·수신 설정 같은 로컬 값은 유지한다.
    const before = JSON.stringify(state.demoUser);
    state.demoUser = { ...state.demoUser, ...account };
    takePendingInbox(); // 세션이 유효하면 더 기억해 둘 필요가 없다
    takePendingContent();
    // 로그인 직후 보충 조회는 값이 바뀐 때만 다시 그린다(시작 화면 연출이 다시 재생되지 않게)
    if (!onlyIfChanged || JSON.stringify(state.demoUser) !== before) render();
  } catch (error) {
    const status = error.response?.status;
    if (status === 401 || status === 403) endSession();
  }
}

// 토큰 재발급이 실패하면 로그인 화면으로 돌아간다.
window.addEventListener("auth-expired", () => {
  setAgentMode(false);
  state.demoUser = null;
  state.page = "home";
  render();
});

// 서버 계정이 준비되기 전 개발용: 예전 데모 로그인
export function loginDemoByEmail(address) {
  const target = address.trim().toLowerCase();
  const account = Object.values(accounts).find(
    ({ id, email }) =>
      (state.profiles?.[id]?.email || email).trim().toLowerCase() === target,
  );
  if (!account) return false;
  loginDemo(account.id);
  return true;
}

const mailViews = [
  ["inbox", "받은 소식"],
  ["dispatch", "발송 현황"],
];
function startBlankShare() {
  for (const draft of state.mailQueue)
    if (draft.status === "pending") draft.status = "replaced";
  state.page = "compose";
  render();
}
export function initSession() {
  Object.assign(state, {
    stage: 5,
    runState: "idle",
    regular: false,
    decisions: {},
    checkedApproval: false,
    activeStep: null,
  });
  try {
    const saved = JSON.parse(localStorage.getItem(STORE) || "null");
    if (saved) {
      Object.assign(state, saved.state);
      Object.assign(assignmentOverrides, saved.overrides);
      Object.assign(assignmentReviews, saved.reviews);
      state.runState = "idle";
    }
  } catch {
    // 저장된 작업 공간이 깨져 있으면 무시하고 기본값으로 시작한다
  }
  if (state.informationVersion !== 1) {
    state.informationVersion = 1;
    state.mailQueue = [
      {
        id: "info-1",
        ids: [9],
        subject: "[안전보건 정보 공유] 추락 사례와 동절기 유의사항",
        body: "안녕하세요.\n\n최근 안전보건 소식 중 추락 위험과 관련해 참고하실 내용을 공유드립니다.\n\n[주요 내용]\n개구부와 작업발판 주변의 추락 사례는 이동 경로와 작업 공간의 상태가 사고 위험에 영향을 줄 수 있음을 보여줍니다. 아래 내용은 시연용 사례를 바탕으로 정리했습니다.\n\n[유의할 점]\n동절기에는 결빙이나 미끄러운 바닥이 추락 위험과 함께 나타날 수 있습니다. 개구부·작업발판 주변 이동 시 이러한 조건에 유의하시기 바랍니다.\n\n[함께 참고할 사항]\n사례의 작업 환경이 각 현장과 다를 수 있습니다. 관련 법령과 사내 기준의 적용 범위는 원문 및 최신 기준을 참고해 주세요.\n\n이 메일은 안전보건 정보 공유용이며, 별도의 점검 결과나 회신을 요청하지 않습니다.",
        receiver: "M5, M6",
        partner: partners[0],
        status: "pending",
      },
    ];
    state.page = state.role === "worker" ? "inbox" : "home";
  }
  if (
    !["home", "news", "report", "compose", "manage", "inbox"].includes(
      state.page,
    )
  )
    state.page = state.role === "worker" ? "inbox" : "home";
  // 주소에 화면 이름(#inbox 등)이 있으면 새로고침해도 그 화면을 연다
  const hashPage = pageFromHash();
  if (hashPage && state.demoUser) state.page = hashPage;
  // 소식 주소(#news/종류/번호)면 저장된 마지막 탭이 아니라 그 소식의 탭을 연다
  const hashContent = contentFromHash();
  if (hashContent && state.demoUser) openContentLink(hashContent);
  // 토큰이 있으면 서버에서 로그인 상태를 확인(refreshSession)하기 전까지 메일 주소를 기억해 둔다.
  // 세션이 만료돼 로그인 화면으로 돌아와도, 다시 로그인하면 그 메일을 열 수 있다.
  // (실서버에서는 refreshSession이 서버 확인을 마친 뒤에만 비운다. 만료로 로그아웃돼도 재로그인 때 그 메일을 열 수 있게)
  if (state.demoUser && import.meta.env.VITE_DEMO_LOGIN === "true") {
    takePendingInbox();
    takePendingContent();
  }
  state.savedNews ??= [];
  state.demoUser ??= null;
  state.loginError = "";
  for (const [id, oldName] of [
    ["reader", "정보 열람자"],
    ["sender", "발송 담당자"],
  ]) {
    for (const profile of [
      state.profiles?.[id],
      state.demoUser?.id === id && state.demoUser,
    ]) {
      if (profile && profile.name === oldName) profile.name = accounts[id].name;
    }
  }
  state.homeLayout ??= ["ministry", "law", "siren"];
  state.expandedWidgets ??= [];
  state.customHomeWidgets ??= [];
  state.homePerson ??= "M5";
  state.userWorkspaces ??= {};
  window.addEventListener("DOMContentLoaded", () => {
    el("role").addEventListener("change", (e) => {
      state.role = e.target.value;
      state.page = state.role === "planner" ? "home" : "inbox";
      render();
    });
    el("menu").addEventListener("click", (e) => {
      const b = e.target.closest("[data-page]");
      if (!b) return;
      state.page = b.dataset.page;
      if (state.page === "news") mobileNewsDetail = false;
      render();
    });
    el("app").addEventListener("click", (e) => {
      const f = e.target.closest("[data-filter]");
      if (f) {
        state.filter = f.dataset.filter;
        state.current = null;
        mobileNewsDetail = false;
        render();
        const rows = document.querySelector(".news-rows");
        if (rows) rows.scrollTop = 0;
        document.querySelector('[data-filter][aria-pressed="true"]')?.focus({
          preventScroll: true,
        });
        return;
      }
      if (e.target.closest("[data-news-clear]")) {
        state.search = "";
        mobileNewsDetail = false;
        render();
        el("newsSearch")?.focus();
        return;
      }
      if (e.target.closest("[data-news-back]")) {
        mobileNewsDetail = false;
        render();
        document.querySelector('[data-article][aria-current="true"]')?.focus();
        return;
      }
      const n = e.target.closest("[data-article]");
      if (n) {
        const scroll = n.closest(".news-rows")?.scrollTop;
        state.current = +n.dataset.article;
        mobileNewsDetail = true;
        render();
        const rows = document.querySelector(".news-rows");
        if (rows && scroll != null) rows.scrollTop = scroll;
        el("news-story-title")?.focus({ preventScroll: true });
      }
    });
    let newsComposing = false;
    const renderNewsSearch = () => {
      const input = el("newsSearch");
      if (!input) return;
      const c = input.selectionStart;
      render();
      const next = el("newsSearch");
      if (next) {
        next.focus();
        next.setSelectionRange(c, c);
      }
    };
    el("app").addEventListener("compositionstart", (e) => {
      if (e.target.id === "newsSearch") newsComposing = true;
    });
    el("app").addEventListener("compositionend", (e) => {
      if (e.target.id !== "newsSearch") return;
      newsComposing = false;
      state.search = e.target.value;
      mobileNewsDetail = false;
      // 다음 글자 조합이 바로 이어지면 그때는 다시 그리지 않습니다
      setTimeout(() => {
        if (!newsComposing) renderNewsSearch();
      }, 50);
    });
    el("app").addEventListener("input", (e) => {
      if (e.target.id !== "newsSearch") return;
      state.search = e.target.value;
      mobileNewsDetail = false;
      // 한글 조합 중에는 입력칸을 다시 만들지 않도록 화면을 그리지 않습니다
      if (e.isComposing || newsComposing) return;
      renderNewsSearch();
    });
    const app = el("app");
    app.addEventListener("click", async (event) => {
      if (event.target.closest('[data-info-action="new"]')) startBlankShare();
      if (event.target.closest("[data-demo-logout]")) {
        saveUserWorkspace();
        await apiClient.post("/auth/logout").catch(() => {});
        localStorage.removeItem("accessToken");
        takePendingInbox(); // 직접 로그아웃하면 남은 메일 주소는 버린다
        takePendingContent();
        endSession(); // 캐시·선택한 달·검색어 정리와 화면 전환은 한 곳에서 한다
      }
    });
    window.addEventListener("hashchange", () => followHash(render));
  });
}
function setMobileNewsDetail(value) {
  mobileNewsDetail = value;
}
export {
  accounts,
  assignedNews,
  canSend,
  el,
  intro,
  loginDemo,
  mailViews,
  mappings,
  mobileNewsDetail,
  news,
  persist,
  prepareInformation,
  safe,
  saveUserWorkspace,
  setMobileNewsDetail,
  startBlankShare,
  state,
  toast,
};