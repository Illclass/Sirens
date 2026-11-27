import { apiClient } from "../api/client";
import { orderedArticles } from "../features/catalog";
import { isServerNews } from "../features/newsApi";
import { render } from "../features/workspace";
import { activeReportDay, setActiveReportDay } from "../features/report";
import { state } from "../features/session";
import { figmaContent } from "../data/reports";
import { issueDate } from "./issue";

// 11월 1~25일 종류별 일별 건수(샘플, 데모 로그인에서만 사용). 서버 모드에서는 아래 서버 집계를 쓴다.
export const monthlyHistory = {
  고용노동부: [2, 3, 1, 4, 2, 0, 0, 3, 2, 1, 4, 2, 1, 0, 0, 3, 5, 2, 4, 0, 0, 3, 2, 4, 3],
  사이렌: [0, 1, 0, 2, 0, 0, 0, 1, 0, 2, 0, 1, 0, 0, 2, 1, 3, 1, 0, 0, 0, 2, 1, 0, 2],
  법령: [0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 2, 0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 0, 1, 0, 1],
  뉴스: [3, 2, 2, 3, 2, 1, 1, 3, 2, 2, 3, 2, 2, 1, 1, 3, 7, 2, 3, 1, 1, 3, 2, 2, 3],
};
// 표시 순서: 중대재해 뉴스 → 사이렌 → 법령 → 고용노동부 소식
export const kindOrder = ["뉴스", "사이렌", "법령", "고용노동부"];
export const kindLabel = { 뉴스: "중대재해 뉴스", 고용노동부: "고용노동부 소식" };

export const dateLabel = (day) => `2026.11.${String(day).padStart(2, "0")}`;
const dateKey = (day) => `2026-11-${String(day).padStart(2, "0")}`;

// 오늘이 2026년 11월이면 그 날짜(일), 아니면 0. 데모는 샘플 기준일(26일)을 오늘로 본다.
const todayDay = () => {
  const now = new Date();
  return now.getFullYear() === 2026 && now.getMonth() === 10 ? now.getDate() : 0;
};
export const isToday = (day) => (isServerNews() ? day === todayDay() : day === 26);

// ---------- 서버 집계 ----------
// /contents를 최신순으로 100건씩 받아 11월 소식만 모은다. 서버에 날짜 조건이 없어서 프론트에서 센다.
const MONTH_PREFIX = "2026-11";
const PAGE_SIZE = 100;
const MAX_PAGES = 12;
const RETRY_AFTER_MS = 3000;
const MAX_FAILURES = 3; // 연속 실패 3번이면 자동 재시도를 멈춘다(새로고침하면 다시 시도)
const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };

let cache = null; // { status: "loading" | "ok" | "error", items, at }
let loading = false;
let cacheToken;
let gen = 0;
let failures = 0;
let picked = false; // 처음 불러온 뒤 기본 선택일을 한 번만 고른다

function reset() {
  cache = null;
  loading = false;
  gen += 1; // 진행 중인 요청과 대기 중인 재시도는 결과를 버린다
  failures = 0;
  picked = false;
}
// 로그인이 풀리면 집계와 재시도를 모두 정리한다
if (typeof window !== "undefined") window.addEventListener("auth-expired", reset);

function readToken() {
  try {
    return localStorage.getItem("accessToken") || "";
  } catch {
    return "";
  }
}

// 홈 화면을 보고 있을 때만 다시 그린다. 로그인 화면이나 다른 화면의 입력값을 날리지 않기 위해서다.
// 첫 인사 연출이 끝나기 전에는 기다렸다가 그린다(연출이 중간에 끊기지 않게).
function renderSoon(g, tries = 0) {
  if (g !== gen) return;
  if (!state.demoUser || state.page !== "home") return;
  const stage = document.querySelector("dialog.arrival-stage");
  if (stage?.open && tries < 40) {
    setTimeout(() => renderSoon(g, tries + 1), 500);
    return;
  }
  render();
}

async function loadMonth(g) {
  const items = [];
  try {
    for (let page = 1; page <= MAX_PAGES; page += 1) {
      const res = await apiClient.get("/contents", { params: { page, size: PAGE_SIZE } });
      const data = res.data?.data || {};
      const list = data.items || [];
      for (const item of list) {
        const date = String(item.contentDate || "").slice(0, 10);
        if (!date.startsWith(MONTH_PREFIX)) continue;
        items.push({
          id: item.contentId,
          type: item.contentType,
          kind: KIND_BY_TYPE[item.contentType] || item.contentType,
          title: item.title || "",
          org: "",
          body: item.preview || "",
          date,
          server: true,
        });
      }
      const lastDate = String(list[list.length - 1]?.contentDate || "").slice(0, 10);
      // 최신순이라 11월 1일보다 오래된 소식이 나오면 더 받을 필요가 없다
      if (!list.length || page >= (data.totalPages || 1) || (lastDate && lastDate < MONTH_PREFIX + "-01")) break;
    }
    if (g !== gen) return;
    failures = 0;
    cache = { status: "ok", items, at: Date.now() };
    // 처음에는 오늘을 고른다(오늘 소식이 아직 없으면 0건으로 보인다). 오늘이 11월이 아니면 소식이 있는 가장 최근 날을 고른다
    if (!picked) {
      picked = true;
      const days = items.map((article) => Number(article.date.slice(8, 10)));
      if (todayDay()) setActiveReportDay(todayDay());
      else if (days.length && !days.includes(activeReportDay)) setActiveReportDay(Math.max(...days));
    }
  } catch {
    if (g !== gen) return;
    failures += 1;
    cache = { status: "error", items: [], at: Date.now() };
    if (failures < MAX_FAILURES) setTimeout(() => renderSoon(g), RETRY_AFTER_MS + 50);
  }
  loading = false;
  renderSoon(g);
}

function month() {
  const token = readToken();
  if (cacheToken !== undefined && token !== cacheToken) reset(); // 로그아웃·재로그인
  cacheToken = token;
  if (cache?.status === "ok") return cache;
  if (loading) return cache || { status: "loading", items: [] };
  if (cache?.status === "error" && (failures >= MAX_FAILURES || Date.now() - cache.at < RETRY_AFTER_MS)) return cache;
  loading = true;
  cache = { status: "loading", items: [] };
  loadMonth(gen);
  return cache;
}

// 서버 모드에서 홈 데이터를 불러오는 상태: "loading" | "ok" | "error" (데모는 항상 "ok")
export const monthStatus = () => (isServerNews() ? month().status : "ok");
// 실패했지만 자동으로 다시 시도하는 중인지(3번 연속 실패하면 멈춘다)
export const monthRetrying = () => failures < MAX_FAILURES;

// ---------- 샘플(데모 로그인) ----------
// 샘플 자료의 날짜가 11/18까지라서, 24·25일은 그보다 앞선 자료까지만 수집된 것으로 보여 준다.
const cutoff = { 24: "2026-11-16", 25: "2026-11-17" };
// AI 위험 브리핑 시연 본문은 샘플 기사(번호 고정)를 참조하므로 서버 모드에서도 샘플 목록을 따로 쓴다.
export const sampleCollectedFor = (day) =>
  orderedArticles.filter((article) => article.date <= (cutoff[day] || issueDate));

// ---------- 홈이 쓰는 값 ----------
// 선택한 날(게시일이 그날인 소식)
export const collectedFor = (day) =>
  isServerNews() ? month().items.filter((article) => article.date === dateKey(day)) : sampleCollectedFor(day);

// 선택한 날까지의 11월 누적(종류별)
export const monthTotal = (kind, todayCount, day) =>
  isServerNews()
    ? month().items.filter((article) => article.kind === kind && article.date <= dateKey(day)).length
    : (monthlyHistory[kind] || []).slice(0, day - 1).reduce((sum, n) => sum + n, 0) + todayCount;

// 11월 일별 건수. 서버 모드는 오늘(또는 소식이 있는 마지막 날짜)까지, 데모는 11/26까지
export const monthDays = () => {
  if (isServerNews()) {
    const loaded = month();
    if (loaded.status !== "ok") return [];
    // 11월 소식이 0건이어도 오늘까지는 0건으로 채워 선택할 수 있게 한다
    const items = loaded.items;
    const lastDay = Math.max(todayDay(), ...items.map((article) => Number(article.date.slice(8, 10))));
    if (!lastDay) return [];
    const days = Array.from({ length: lastDay }, () => 0);
    items.forEach((article) => {
      days[Number(article.date.slice(8, 10)) - 1] += 1;
    });
    return days;
  }
  return Array.from({ length: 26 }, (_, i) => {
    const day = i + 1;
    return day >= 24
      ? sampleCollectedFor(day).length
      : Object.values(monthlyHistory).reduce((sum, h) => sum + (h[i] || 0), 0);
  });
};

// 달력에서 누를 수 있는 날: 서버 모드는 오늘까지 모든 날(소식이 없으면 0건으로 보인다), 데모는 리포트가 있는 날
export const isDayOpen = (day, counts) =>
  isServerNews() ? day <= counts.length : Boolean(figmaContent.reports[day]);
