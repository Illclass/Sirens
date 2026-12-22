import { apiClient } from "../api/client";
import { orderedArticles } from "../features/catalog";
import { isServerNews } from "../features/newsApi";
import { render } from "../features/workspace";
import { briefingBusy } from "../features/briefingBusy";
import { activeReportDay, setActiveReportDay } from "../features/report";
import { state } from "../features/session";
import { figmaContent } from "../data/reports";
import { issueDate } from "./issue";
import { seoulToday } from "../features/seoulTime";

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

const pad = (n) => String(n).padStart(2, "0");
const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };
const TYPE_BY_KIND = { 뉴스: "NEWS", 법령: "LAW", 고용노동부: "MOEL", 사이렌: "SIREN" };
const RETRY_AFTER_MS = 3000;
const MAX_DAY_PAGES = 50; // 하루 소식 불러오기 상한(100건 × 50쪽)
const MAX_FAILURES = 3; // 연속 실패 3번이면 자동 재시도를 멈춘다(새로고침하면 다시 시도)

// ---------- 보고 있는 달 ----------
// 서버 모드는 오늘이 속한 달로 시작하고 달력에서 다른 달을 고를 수 있다. 데모는 샘플이 있는 2026년 11월부터 시작한다.
// 달력 컴포넌트는 화면이 다시 그려질 때마다 새로 만들어지므로, 고른 달은 여기에 보관한다.
let viewOwner;
let view = null; // { year, month }

function today() {
  return seoulToday();
}
const daysIn = (year, month) => new Date(year, month, 0).getDate();
const isCurrentMonth = (v) => {
  const t = today();
  return v.year === t.year && v.month === t.month;
};

function selectionKey() {
  return `sirens.briefing-date.${isServerNews() ? "server" : "demo"}.${state.demoUser?.id ?? "guest"}`;
}

// 사용자별로 저장해 둔 선택 날짜를 모두 지운다(로그아웃·재로그인 때 이전 선택이 남지 않게)
function clearSavedSelections() {
  try {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith("sirens.briefing-date.")) sessionStorage.removeItem(key);
  } catch { /* Storage may be unavailable in private browsing. */ }
}

export function selectBriefingDay(day) {
  const { year, month } = viewMonth();
  setActiveReportDay(day);
  try {
    sessionStorage.setItem(selectionKey(), JSON.stringify({ year, month, day }));
  } catch { /* Storage may be unavailable in private browsing. */ }
}

export function viewMonth() {
  const owner = selectionKey();
  if (owner !== viewOwner) {
    view = null;
    viewOwner = owner;
  }
  if (!view) {
    try {
      const saved = JSON.parse(sessionStorage.getItem(owner));
      if (saved && Number.isInteger(saved.year) && saved.year >= 1000 && saved.year <= 9999 &&
          Number.isInteger(saved.month) && saved.month >= 1 && saved.month <= 12 &&
          Number.isInteger(saved.day) && saved.day >= 1 && saved.day <= daysIn(saved.year, saved.month)) {
        view = { year: saved.year, month: saved.month };
        setActiveReportDay(saved.day);
        return view;
      }
    } catch { /* Use the initial date if the saved selection is unavailable. */ }
    if (isServerNews()) {
      const t = today();
      view = { year: t.year, month: t.month };
      setActiveReportDay(t.day);
    } else {
      view = { year: 2026, month: 11 };
      setActiveReportDay(26);
    }
  }
  return view;
}
function isSampleMonth() {
  const { year, month } = viewMonth();
  return year === 2026 && month === 11;
}
// 달력에서 다른 달을 고르면: 이번 달은 오늘, 지난 달은 그 달의 마지막 날(한 달 누적이 다 보인다), 앞으로 올 달은 1일
export function setViewMonth(year, month) {
  viewOwner = selectionKey();
  view = { year, month };
  if (!isServerNews()) {
    selectBriefingDay(isSampleMonth() ? 26 : 1);
    return;
  }
  const t = today();
  if (isCurrentMonth(view)) selectBriefingDay(t.day);
  else if (year * 12 + month < t.year * 12 + t.month) selectBriefingDay(daysIn(year, month));
  else selectBriefingDay(1);
}
// 로그인할 때 달력을 처음 상태(서버 모드는 오늘)로 되돌린다. 로그아웃 전에 고른 날짜가 다음 로그인에 남지 않게 한다.
export function resetViewMonth() {
  clearSavedSelections();
  view = null;
  // viewMonth()를 거치지 않고 오늘 날짜를 직접 쓴다(저장된 이전 선택이 되살아나 0일이 되던 문제)
  setActiveReportDay(isServerNews() ? today().day : 26);
}
export const monthLabel = () => `${viewMonth().month}월`;
// 선택한 날(일). 처음 열 때 서버 모드는 오늘로 맞춰지므로, 읽기 전에 보고 있는 달부터 정한다.
export const selectedDay = () => (viewMonth(), activeReportDay);

const dateKey = (day) => {
  const v = viewMonth();
  return `${v.year}-${pad(v.month)}-${pad(day)}`;
};
export const dateLabel = (day) => dateKey(day).replaceAll("-", ".");

// 보고 있는 달이 이번 달이면 오늘(일), 아니면 0. 데모는 샘플 기준일(26일)을 오늘로 본다.
const todayDay = () => {
  const v = viewMonth();
  return isCurrentMonth(v) ? today().day : 0;
};
export const isToday = (day) => (isServerNews() ? day === todayDay() : day === 26);

// ---------- 서버 집계 ----------
// 달력: GET /contents/calendar?month=YYYY-MM (한 달치 일별·종류별 건수), 그날 소식 목록: GET /contents?date=YYYY-MM-DD
const calendars = new Map(); // "2026-12" → { status, total, byType, days: Map(날짜 → { total, countByType }), failures, at }
const dayLists = new Map(); // "2026-12-01" → { status, items, failures, at }
let cacheToken;
let gen = 0;

function reset() {
  calendars.clear();
  dayLists.clear();
  gen += 1; // 진행 중인 요청과 대기 중인 재시도는 결과를 버린다
  view = null;
  clearSavedSelections();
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
  if (!state.demoUser || !["home", "ax"].includes(state.page)) return;
  if (briefingBusy() && tries < 120) {
    setTimeout(() => renderSoon(g, tries + 1), 500);
    return;
  }
  render();
}

// 캐시에서 찾고, 없으면 불러온다. 실패하면 3초 뒤 다시 시도하고 연속 3번 실패하면 멈춘다.
function entryFor(map, key, fetcher, empty) {
  // 액세스 토큰은 자동 재발급으로 바뀌므로 키로 쓰지 않고, 로그인한 사용자 id로 구분한다(토큰이 없으면 로그아웃 상태)
  const token = isServerNews() && !readToken() ? "" : String(state.demoUser?.id ?? "");
  if (cacheToken !== undefined && token !== cacheToken) reset(); // 로그아웃·재로그인
  cacheToken = token;
  const hit = map.get(key);
  if (hit?.status === "ok" || hit?.status === "loading") return hit;
  if (hit?.status === "error" && (hit.failures >= MAX_FAILURES || Date.now() - hit.at < RETRY_AFTER_MS)) return hit;
  const failures = hit?.failures || 0;
  const loading = { ...empty, status: "loading", failures, at: Date.now() };
  map.set(key, loading);
  const g = gen;
  fetcher()
    .then((data) => {
      if (g === gen) map.set(key, { ...empty, ...data, status: "ok", failures: 0, at: Date.now() });
    })
    .catch(() => {
      if (g !== gen) return;
      map.set(key, { ...empty, status: "error", failures: failures + 1, at: Date.now() });
      if (failures + 1 < MAX_FAILURES) setTimeout(() => renderSoon(g), RETRY_AFTER_MS + 50);
    })
    .finally(() => renderSoon(g));
  return loading;
}

const monthKey = () => {
  const v = viewMonth();
  return `${v.year}-${pad(v.month)}`;
};

async function fetchCalendar(key) {
  const res = await apiClient.get("/contents/calendar", { params: { month: key } });
  const d = res.data?.data || {};
  const days = new Map();
  for (const item of d.days || []) {
    days.set(String(item.date || "").slice(0, 10), { total: Number(item.total) || 0, countByType: item.countByType || {} });
  }
  return { total: Number(d.total) || 0, byType: d.totalByType || {}, days };
}
const calendar = () => entryFor(calendars, monthKey(), () => fetchCalendar(monthKey()), { total: 0, byType: {}, days: new Map() });

async function fetchDay(key) {
  // 하루 소식이 100건을 넘으면 뒤 페이지도 모두 가져온다(달력 건수와 목록이 어긋나지 않게)
  // 첫 페이지로 전체 쪽 수를 알아낸 뒤, 나머지는 한꺼번에 불러온다(순차 호출로 오래 걸리지 않게)
  const get = async (page) => (await apiClient.get("/contents", { params: { date: key, page, size: 100 } })).data?.data || {};
  const first = await get(1);
  let list = first.items || [];
  const totalPages = Math.min(Number(first.totalPages) || 1, MAX_DAY_PAGES);
  if (totalPages > 1) {
    const rest = await Promise.all(Array.from({ length: totalPages - 1 }, (_, i) => get(i + 2)));
    for (const data of rest) list = list.concat(data.items || []);
  }
  const items = [];
  for (const item of list) {
    const date = String(item.contentDate || "").slice(0, 10);
    if (date !== key) continue; // 서버가 날짜 조건을 무시하더라도 다른 날 소식이 섞이지 않게 한다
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
  return { items };
}
const dayList = (day) => {
  const key = dateKey(day);
  return entryFor(dayLists, key, () => fetchDay(key), { items: [] });
};

// 서버 모드에서 달력 집계·선택일 소식 목록의 로딩 상태 분리: "loading" | "ok" | "error" (데모는 항상 "ok")
export const calendarStatus = () => (isServerNews() ? calendar().status : "ok");
export const dayStatus = (day = activeReportDay) => (isServerNews() ? dayList(day).status : "ok");
export const dayRetrying = (day = activeReportDay) => (dayList(day).failures || 0) < MAX_FAILURES;

// 네트워크 요청을 새로 띄우지 않고 캐시 준비 여부만 확인한다(View Transition 분기용)
export const isCalendarReady = () => !isServerNews() || calendars.get(monthKey())?.status === "ok";
export const isDayReady = (day) => !isServerNews() || dayLists.get(dateKey(day))?.status === "ok";

// 달력 캐시가 준비돼 있으면 그날의 총 건수·유형별 건수를 즉시 반환한다(일별 목록 로딩 중 상단 요약·도넛 유지용)
export const daySummary = (day) => {
  if (!isServerNews()) return null;
  const loaded = calendar();
  if (loaded.status !== "ok") return null;
  const info = loaded.days.get(dateKey(day));
  const byKind = {};
  for (const kind of kindOrder) {
    byKind[kind] = Number(info?.countByType?.[TYPE_BY_KIND[kind]]) || 0;
  }
  return { total: info ? Number(info.total) || 0 : 0, byKind };
};

// 서버 모드에서 선택한 날의 소식을 불러오는 상태: "loading" | "ok" | "error" (데모는 항상 "ok")
export const monthStatus = () => {
  const a = calendarStatus();
  const b = dayStatus();
  return a === "error" || b === "error" ? "error" : a === "loading" || b === "loading" ? "loading" : "ok";
};
// 실패했지만 자동으로 다시 시도하는 중인지(3번 연속 실패하면 멈춘다)
export const monthRetrying = () => Math.max(dayList(activeReportDay).failures || 0, calendar().failures || 0) < MAX_FAILURES;

// ---------- 샘플(데모 로그인) ----------
// 샘플 자료의 날짜가 11/18까지라서, 24·25일은 그보다 앞선 자료까지만 수집된 것으로 보여 준다.
const cutoff = { 24: "2026-11-16", 25: "2026-11-17" };
// AI 위험 브리핑 시연 본문은 샘플 기사(번호 고정)를 참조하므로 서버 모드에서도 샘플 목록을 따로 쓴다.
export const sampleCollectedFor = (day) =>
  orderedArticles.filter((article) => article.date <= (cutoff[day] || issueDate));

// ---------- 홈이 쓰는 값 ----------
// 선택한 날(게시일이 그날인 소식)
// 날짜(YYYY-MM-DD)로 직접 가져온다. 에이전트 홈 도넛이 브리핑 대상일(target_date) 기준이라 아래 목록도 같은 날짜로 맞출 때 쓴다.
export const collectedForDate = (key) => (isServerNews() ? entryFor(dayLists, key, () => fetchDay(key), { items: [] }).items : []);
export const collectedFor = (day) => (isServerNews() ? dayList(day).items : isSampleMonth() ? sampleCollectedFor(day) : []);

// 선택한 날까지의 누적(종류별)
export const monthTotal = (kind, todayCount, day) => {
  if (!isServerNews() && !isSampleMonth()) return 0;
  if (!isServerNews()) return (monthlyHistory[kind] || []).slice(0, day - 1).reduce((sum, n) => sum + n, 0) + todayCount;
  const until = dateKey(day);
  let sum = 0;
  for (const [date, info] of calendar().days) if (date <= until) sum += Number(info.countByType?.[TYPE_BY_KIND[kind]]) || 0;
  return sum;
};

// 일별 건수. 서버 모드는 이번 달이면 오늘까지, 지난 달이면 그 달 끝까지(앞으로 올 달은 없음), 데모는 11/26까지
export const monthDays = () => {
  if (isServerNews()) {
    const v = viewMonth();
    const t = today();
    const lastDay = isCurrentMonth(v) ? t.day : v.year * 12 + v.month < t.year * 12 + t.month ? daysIn(v.year, v.month) : 0;
    const loaded = calendar();
    if (!lastDay) return [];
    if (loaded.status !== "ok") return Array(lastDay).fill(null);
    // 소식이 없는 날은 서버가 주지 않으므로 0건으로 채운다
    return Array.from({ length: lastDay }, (_, i) => loaded.days.get(dateKey(i + 1))?.total || 0);
  }
  if (!isSampleMonth()) return [];
  return Array.from({ length: 26 }, (_, i) => {
    const day = i + 1;
    return day >= 24
      ? sampleCollectedFor(day).length
      : Object.values(monthlyHistory).reduce((sum, h) => sum + (h[i] || 0), 0);
  });
};

// 달력 아래 "수집 현황"의 한 달 누적 건수. 서버 모드는 서버가 준 total을 그대로 쓴다.
export const monthCollected = () => (isServerNews() ? calendar().total : monthDays().reduce((sum, n) => sum + n, 0));

// 달력에서 누를 수 있는 날: 서버 모드는 오늘까지 모든 날(소식이 없으면 0건으로 보인다), 데모는 리포트가 있는 날
export const isDayOpen = (day, counts) =>
  isServerNews() ? day <= counts.length : Boolean(figmaContent.reports[day]);
