import { setMobileNewsDetail, state } from "./session.js";
import { setCurrentNewsPage, setPinnedArticle, setShowArticleAnalysis } from "./news.js";
import { isServerNews } from "./newsApi.js";

// 화면 주소: 화면마다 #home, #news, #report, #inbox, #stats, #profile, #dispatch 를 붙인다.
// 새로고침해도 보던 화면이 유지되고, 브라우저의 뒤로가기·앞으로가기가 화면 이동으로 동작한다.
const ROUTES = ["pick", "home", "ax", "news", "report", "inbox", "stats", "profile", "dispatch"];
const policyOpen = () => ["#terms", "#privacy"].includes(location.hash);

// 이용약관·개인정보처리방침이 열린 상태에서 상단 버튼·메뉴를 누르면 먼저 정책 주소를 지워 화면을 빠져나온다
let exitedPolicy = false;
export function takePolicyExit() {
  const v = exitedPolicy;
  exitedPolicy = false;
  return v;
}
if (typeof document !== "undefined") {
  document.addEventListener(
    "click",
    (e) => {
      if (!policyOpen() || !(e.target instanceof Element)) return;
      if (!e.target.closest(".side button, .side a, #menu button, #menu a, [data-content-go]")) return;
      history.replaceState(null, "", location.pathname + location.search);
      exitedPolicy = true;
    },
    true,
  );
}

// 약관 화면의 "돌아가기": 정책 주소를 지우고 그 전 화면(로그인 전이면 로그인)으로 돌아간다
if (typeof document !== "undefined") {
  document.addEventListener("click", (e) => {
    if (!(e.target instanceof Element) || !e.target.closest("[data-policy-back]")) return;
    history.replaceState(null, "", location.pathname + location.search);
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  });
}

// 메일 한 건을 여는 주소: #inbox/메일번호(notificationId). 메일의 "보기" 버튼이 이 주소로 받은 소식을 연다.
const INBOX_MAIL = /^#inbox\/(\d+)$/;
export function inboxIdFromHash() {
  const match = INBOX_MAIL.exec(location.hash);
  return match ? Number(match[1]) : null;
}
// 소식 한 건을 여는 주소: #news/종류/소식번호 (예: #news/LAW/1234). 데일리 리포트(메일·PDF)의 소식 제목 링크가 쓴다.
// 종류는 /contents 응답의 contentType과 같은 값이다.
const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };
const NEWS_CONTENT = /^#news\/(NEWS|LAW|MOEL|SIREN)\/(\d+)$/;
export function contentFromHash() {
  const match = NEWS_CONTENT.exec(location.hash);
  return match ? { contentType: match[1], contentId: Number(match[2]) } : null;
}
// 로그인 전에(또는 세션이 만료돼) 소식 주소로 들어왔다면, 로그인 직후 그 소식을 열 수 있게 기억해 둔다
let pendingContent = contentFromHash();
export function takePendingContent() {
  const link = pendingContent;
  pendingContent = null;
  return link;
}
// 소식 한 건을 수집 소식(아카이빙)에서 열도록 상태를 맞춘다. 저장돼 있던 마지막 탭이 아니라 그 소식의 종류 탭이 열린다.
// 그린 뒤의 처리는 부르는 쪽 몫이다(render 호출).
export function openContentLink({ contentId, contentType, title }) {
  const kind = KIND_BY_TYPE[contentType];
  if (!kind || contentId == null) return false;
  setShowArticleAnalysis(false);
  state.filter = kind;
  state.search = "";
  setCurrentNewsPage(1);
  state.current = contentId;
  // 아카이빙 상세가 쓰는 필드를 모두 채워 둔다(date가 없으면 상세 화면에서 오류가 난다)
  setPinnedArticle({ id: contentId, type: contentType, kind, title: title || "", date: "", body: "", server: isServerNews() });
  setMobileNewsDetail(true);
  state.page = "news";
  return true;
}

// 로그인 전에 메일 주소로 들어왔다면, 로그인 직후 그 메일을 열 수 있게 기억해 둔다
let pendingInbox = inboxIdFromHash();
export function takePendingInbox() {
  const id = pendingInbox;
  pendingInbox = null;
  return id;
}

// 주소(#inbox 등)에 해당하는 화면 이름. 없거나 모르는 주소면 null
export function pageFromHash() {
  const [name, rest] = location.hash.slice(1).split("/");
  if (rest !== undefined && name !== "inbox" && !(name === "news" && NEWS_CONTENT.test(location.hash))) return null;
  return ROUTES.includes(name) ? name : null;
}

let followingHash = false;
export const isFollowingHash = () => followingHash;

// 화면을 그린 뒤 주소를 현재 화면에 맞춘다. 로그아웃 상태에서는 주소의 화면 이름을 지운다.
export function syncHash() {
  if (policyOpen()) return; // 이용약관·개인정보처리방침은 자기 주소(#terms, #privacy)를 쓴다
  const want = state.demoUser ? "#" + state.page : "";
  if (location.hash === want) return;
  // 받은 소식에서 메일을 열어 둔 주소(#inbox/번호)는 그대로 둔다
  if (state.page === "inbox" && state.demoUser && INBOX_MAIL.test(location.hash)) return;
  // 소식 주소(#news/종류/번호)도 그 소식을 보고 있는 동안에는 #news로 덮어쓰지 않는다
  const link = contentFromHash();
  if (link && state.page === "news" && state.demoUser && state.current === link.contentId && state.filter === KIND_BY_TYPE[link.contentType]) return;
  const url = location.pathname + location.search + want;
  // 처음 들어왔을 때, 주소를 따라 화면을 바꿨을 때, 로그아웃할 때는 기록을 새로 쌓지 않고 바꿔 둔다
  if (followingHash || !want || !pageFromHash()) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
}

// 뒤로가기·앞으로가기·주소 직접 변경으로 주소가 바뀌면 그 화면으로 바꾼다
export function followHash(render) {
  const page = pageFromHash();
  const link = contentFromHash();
  if (link && !state.demoUser) pendingContent = link; // 로그아웃 상태면 로그인 직후 열 수 있게 기억
  if (state.demoUser && link) openContentLink(link);
  else if (state.demoUser && page) state.page = page;
  followingHash = true;
  try {
    render();
  } finally {
    followingHash = false;
  }
}
