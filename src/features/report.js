import { shortRoleNames } from "./subscriptions.js";
import { state } from "./session.js";
import { figmaContent } from "../data/reports";
let activeReportDay = 26;
const areaName = () =>
  shortRoleNames[state.demoUser.person] || state.demoUser.person;
const editorialPhotos = {
  고용노동부: "/assets/82816194843a4f35.webp",
  뉴스: "/assets/f74f09a06036e873.webp",
  법령: "/assets/5ee3f6bcc7618675.webp",
  사이렌: "/assets/87cab89828b051b8.webp",
};

function setActiveReportDay(value) {
  activeReportDay = value;
}
// 홈 달력은 1일~오늘을 고를 수 있지만 발행된 리포트는 일부 날짜뿐이다.
// 발행되지 않은 날짜면 그 날짜 이전의 가장 최근 발행일(없으면 가장 이른 발행일)로 대신 보여준다.
function publishedReportDay(day) {
  const days = Object.keys(figmaContent.reports).map(Number);
  if (days.includes(day)) return day;
  const earlier = days.filter((d) => d < day);
  return earlier.length ? Math.max(...earlier) : Math.min(...days);
}
export {
  activeReportDay,
  areaName,
  editorialPhotos,
  publishedReportDay,
  setActiveReportDay,
};
