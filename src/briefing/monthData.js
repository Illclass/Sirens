import { orderedArticles } from "../features/catalog";
import { issueDate } from "./issue";

// 11월 1~25일 종류별 일별 건수(샘플). 24~26일은 아래 collectedFor()로 센다.
export const monthlyHistory = {
  고용노동부: [2, 3, 1, 4, 2, 0, 0, 3, 2, 1, 4, 2, 1, 0, 0, 3, 5, 2, 4, 0, 0, 3, 2, 4, 3],
  사이렌: [0, 1, 0, 2, 0, 0, 0, 1, 0, 2, 0, 1, 0, 0, 2, 1, 3, 1, 0, 0, 0, 2, 1, 0, 2],
  법령: [0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 2, 0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 0, 1, 0, 1],
  뉴스: [3, 2, 2, 3, 2, 1, 1, 3, 2, 2, 3, 2, 2, 1, 1, 3, 7, 2, 3, 1, 1, 3, 2, 2, 3],
};
// 표시 순서: 중대재해 뉴스 → 사이렌 → 법령 → 고용노동부 소식
export const kindOrder = ["뉴스", "사이렌", "법령", "고용노동부"];
export const kindLabel = { 뉴스: "중대재해 뉴스", 고용노동부: "고용노동부 소식" };

// 샘플 자료의 날짜가 11/18까지라서, 24·25일은 그보다 앞선 자료까지만 수집된 것으로 보여 준다.
const cutoff = { 24: "2026-11-16", 25: "2026-11-17" };
export const collectedFor = (day) =>
  orderedArticles.filter((article) => article.date <= (cutoff[day] || issueDate));

export const dateLabel = (day) => `2026.11.${String(day).padStart(2, "0")}`;

// 선택한 날까지의 11월 누적(종류별). 선택한 날 건수는 수집 소식에서 센 값이다.
export const monthTotal = (kind, todayCount, day) =>
  (monthlyHistory[kind] || []).slice(0, day - 1).reduce((sum, n) => sum + n, 0) + todayCount;

// 11/1~11/26 일별 건수
export const monthDays = () =>
  Array.from({ length: 26 }, (_, i) => {
    const day = i + 1;
    return day >= 24
      ? collectedFor(day).length
      : Object.values(monthlyHistory).reduce((sum, h) => sum + (h[i] || 0), 0);
  });
