import { state } from "./session.js";

// 화면 주소: 화면마다 #home, #news, #report, #inbox, #stats, #profile, #dispatch 를 붙인다.
// 새로고침해도 보던 화면이 유지되고, 브라우저의 뒤로가기·앞으로가기가 화면 이동으로 동작한다.
const ROUTES = ["home", "news", "report", "inbox", "stats", "profile", "dispatch"];
const policyOpen = () => ["#terms", "#privacy"].includes(location.hash);

// 주소(#inbox 등)에 해당하는 화면 이름. 없거나 모르는 주소면 null
export function pageFromHash() {
  const name = location.hash.slice(1);
  return ROUTES.includes(name) ? name : null;
}

let followingHash = false;
export const isFollowingHash = () => followingHash;

// 화면을 그린 뒤 주소를 현재 화면에 맞춘다. 로그아웃 상태에서는 주소의 화면 이름을 지운다.
export function syncHash() {
  if (policyOpen()) return; // 이용약관·개인정보처리방침은 자기 주소(#terms, #privacy)를 쓴다
  const want = state.demoUser ? "#" + state.page : "";
  if (location.hash === want) return;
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
