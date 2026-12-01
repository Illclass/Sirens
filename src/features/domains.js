import { getDomains } from "../api/domains";
import { mappings, state } from "./session.js";
import { shortRoleNames } from "./subscriptions.js";
import { render } from "./workspace.js";
import { briefingBusy } from "./briefingBusy.js";

// 담당 분야 이름은 서버(GET /domains)가 기준이다. 서버 로그인 뒤 한 번 받아 샘플 이름을 덮어쓴다.
// 데모 로그인이거나 불러오지 못하면 샘플 이름을 그대로 쓴다.
const isDemo = () => import.meta.env.VITE_DEMO_LOGIN === "true";
let loadedFor = "";
// 응답이 늦게 와도 연출·입력·팝업을 끊지 않는다: 로그아웃/선택 화면이면 그리지 않고, 연출 중이면 끝난 뒤에 그린다.
function renderSoon(who, tries = 0) {
  if (!state.demoUser || String(state.demoUser.id) !== who || state.page === "pick") return;
  if (briefingBusy() && tries < 120) {
    setTimeout(() => renderSoon(who, tries + 1), 500);
    return;
  }
  render();
}
export function ensureDomains() {
  if (isDemo() || !state.demoUser) return;
  const who = String(state.demoUser.id);
  if (loadedFor === who) return;
  loadedFor = who;
  getDomains()
    .then((res) => {
      const list = res.data?.data;
      if (!Array.isArray(list) || !list.length) return;
      mappings.splice(0, mappings.length, ...list.map((d) => ({ id: d.code, name: d.name, tasks: d.tasksDescription || "" })));
      for (const key of Object.keys(shortRoleNames)) delete shortRoleNames[key];
      for (const d of list) shortRoleNames[d.code] = d.name;
      renderSoon(who);
    })
    .catch(() => {
      loadedFor = ""; // 다음 화면 갱신 때 다시 시도한다
    });
}
