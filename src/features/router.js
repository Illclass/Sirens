import { state } from "./session.js";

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

// 메일 한 건을 여는 주소: #inbox/메일번호(notificationId). 메일의 "보기" 버튼이 이 주소로 받은 소식을 연다.
const INBOX_MAIL = /^#inbox\/(\d+)$/;
export function inboxIdFromHash() {
  const match = INBOX_MAIL.exec(location.hash);
  return match ? Number(match[1]) : null;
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
  if (rest !== undefined && name !== "inbox") return null;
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
  const url = location.pathname + location.search + want;
  // 처음 들어왔을 때, 주소를 따라 화면을 바꿨을 때, 로그아웃할 때는 기록을 새로 쌓지 않고 바꿔 둔다
  if (followingHash || !want || !pageFromHash()) history.replaceState(null, "", url);
  else history.pushState(null, "", url);
}

// 뒤로가기·앞으로가기·주소 직접 변경으로 주소가 바뀌면 그 화면으로 바꾼다
export function followHash(render) {
  const page = pageFromHash();
  if (state.demoUser && page) state.page = page;
  followingHash = true;
  try {
    render();
  } finally {
    followingHash = false;
  }
}
