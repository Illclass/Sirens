import { figmaContent } from "../data/reports";
import { canSend, persist, state } from "./session.js";

// 받은 소식(리포트) 목록과 읽음 상태. 받은 소식 화면, 홈, 마이페이지가 같이 쓴다.
// daily = 모두가 받는 리포트, mine = 담당자별 리포트(admin은 없음)
export const reportDays = Object.keys(figmaContent.reports)
  .map(Number)
  .sort((a, b) => b - a);

export function inboxReportItems() {
  const person = state.demoUser?.person || "";
  const admin = canSend();
  return reportDays.flatMap((day) => [
    { id: "daily-" + day, kind: "daily", day, title: figmaContent.reports[day].summary[0] },
    ...(admin ? [] : [{ id: "mine-" + day, kind: "mine", day, title: person + " 담당 리포트" }]),
  ]);
}

function readIds() {
  state.reportRead ??= {};
  return (state.reportRead[state.demoUser?.id ?? "guest"] ??= []);
}
export const isReportRead = (id) => readIds().includes(id);
export function markReportRead(id) {
  const ids = readIds();
  if (ids.includes(id)) return;
  ids.push(id);
  persist();
}
export const unreadReports = () => inboxReportItems().filter((item) => !isReportRead(item.id));
