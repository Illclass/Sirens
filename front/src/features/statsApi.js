import { apiClient } from "../api/client";
import { isServerNews } from "./newsApi.js";
import { state } from "./session.js";
import { render } from "./workspace.js";
import { briefingBusy } from "./briefingBusy.js";
import { arrows } from "../ax/agentAdapters.js";

// 재해 통계 (명세서 STATS-01, GET /stats/fatal-accidents)
// 서버 모드에서만 호출하고, 샘플 모드(VITE_DEMO_LOGIN=true)는 내장 데이터(data/statistics.js)를 씁니다.
export const isServerStats = isServerNews;

const LATEST = "latest"; // year를 생략해서 서버가 가장 최근 기간을 고르게 한 요청
const cache = new Map(); // "2026-3" → 화면용 데이터
const failed = new Map(); // 요청 키 → "notfound" | "error"
const loading = new Set();
let periods = []; // [{ year: "2026", quarters: [1, 2, 3] }] 최근 연도 먼저
let latest = ""; // 서버가 고른 가장 최근 기간 ("2026-3")
let cacheToken;
let gen = 0;

function readToken() {
  try {
    return localStorage.getItem("accessToken") || "";
  } catch {
    return "";
  }
}

// 로그아웃·재로그인이면 캐시를 비웁니다(액세스 토큰은 자동 재발급으로 바뀌므로 사용자 id로 구분)
function clearStats() {
  gen += 1;
  cache.clear();
  failed.clear();
  loading.clear();
  periods = [];
  latest = "";
}
function syncToken() {
  const token = !readToken() ? "" : String(state.demoUser?.id ?? "");
  if (cacheToken === undefined) {
    cacheToken = token;
    return;
  }
  if (token !== cacheToken) {
    cacheToken = token;
    clearStats();
  }
}
if (typeof window !== "undefined") window.addEventListener("auth-expired", clearStats);

// 홈에서는 첫 인사 연출이 끝난 뒤에 그려 연출이 끊기지 않게 한다
function renderSoon(g, tries = 0) {
  if (g !== gen) return;
  if (!state.demoUser || !["home", "ax", "stats"].includes(state.page)) return;
  if (briefingBusy() && tries < 120) {
    setTimeout(() => renderSoon(g, tries + 1), 500);
    return;
  }
  render();
}

const num = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
const rows = (list) =>
  (Array.isArray(list) ? list : []).map((r) => [
    String(r?.name ?? ""),
    num(r?.count),
    num(r?.prevCount),
  ]);

// 통계 AI 요약(ai)과 날씨(weather). 없으면 null이라 화면에서 해당 영역을 숨긴다.
function toAi(ai) {
  const flow = (Array.isArray(ai?.flow) ? ai.flow : []).map((t) => arrows(t)).filter(Boolean);
  const notable = (Array.isArray(ai?.notable) ? ai.notable : [])
    .filter((n) => n?.text)
    .map((n) => ({ category: String(n.category || "").replace(/^target:\d+\s*/, ""), text: arrows(n.text) }));
  return flow.length || notable.length ? { flow, notable } : null;
}
function toWeather(weather) {
  const items = (Array.isArray(weather?.items) ? weather.items : [])
    .filter((i) => i?.name)
    .map((i) => ({ code: String(i.code || ""), name: String(i.name), risk: String(i.risk || "") }));
  return items.length ? { month: num(weather.month), items } : null;
}

// 서버 응답을 기존 통계 화면이 쓰는 모양([이름, 올해, 전년] 배열)으로 바꿉니다
function toView(d) {
  const s = d.summary || {};
  const b = d.breakdowns || {};
  return {
    total: [
      num(s.accidentCount),
      num(s.prevAccidentCount),
      num(s.fatalityCount),
      num(s.prevFatalityCount),
    ],
    업종: rows(b.industry),
    유형: rows(b.accidentType),
    지역: rows(b.region),
    규모: rows(b.sizeManufacturing),
    "건설업(공사금액)": rows(b.sizeConstruction),
    "기타 업종": rows(b.sizeOther),
    ai: toAi(d.ai),
    weather: toWeather(d.weather),
  };
}

function toPeriods(list) {
  // 같은 연도가 여러 번 오거나 같은 분기가 겹쳐 와도 연도·분기마다 한 번만 보여 준다
  const byYear = new Map();
  for (const p of Array.isArray(list) ? list : []) {
    const year = String(p?.year ?? "");
    if (!year) continue;
    const set = byYear.get(year) || new Set();
    for (const q of Array.isArray(p?.quarters) ? p.quarters : []) {
      const n = Number(q);
      if (n >= 1 && n <= 4) set.add(n);
    }
    byYear.set(year, set);
  }
  return [...byYear]
    .map(([year, set]) => ({ year, quarters: [...set].sort((x, y) => x - y) }))
    .filter((p) => p.quarters.length)
    .sort((x, y) => Number(y.year) - Number(x.year));
}

async function load(key) {
  const fk = key || LATEST;
  if (loading.has(fk)) return;
  loading.add(fk);
  const g = gen;
  try {
    const params = {};
    if (key) {
      const [year, quarter] = key.split("-");
      params.year = Number(year);
      params.quarter = Number(quarter);
    }
    const res = await apiClient.get("/stats/fatal-accidents", { params });
    const d = res.data?.data;
    if (g !== gen) return;
    if (!d || !d.summary || !d.year || !d.quarter) {
      throw new Error("통계 응답 형식이 올바르지 않습니다");
    }
    const actual = `${d.year}-${d.quarter}`;
    const view = toView(d);
    cache.set(actual, view);
    if (key) cache.set(key, view);
    const list = toPeriods(d.availablePeriods);
    if (list.length) periods = list;
    if (!key) latest = actual;
    failed.delete(fk);
  } catch (e) {
    if (g !== gen) return;
    failed.set(fk, e?.response?.status === 404 ? "notfound" : "error");
  } finally {
    loading.delete(fk);
    // 응답이 늦게 와도 지금 보고 있는 다른 화면을 다시 그리지 않는다(팝업·입력 상태 보존)
    renderSoon(g);
  }
}

// key가 ""이면 가장 최근 기간. 반환: { status: "ready" | "loading" | "notfound" | "error", data, key }
export function getStats(key = "") {
  syncToken();
  const k = key || latest;
  if (k && cache.has(k)) return { status: "ready", data: cache.get(k), key: k };
  const fk = k || LATEST;
  if (failed.has(fk)) return { status: failed.get(fk), data: null, key: k };
  load(k);
  return { status: "loading", data: null, key: k };
}

export function retryStats(key = "") {
  failed.delete(key || latest || LATEST);
  failed.delete(LATEST);
  render();
}

export const statsPeriods = () => periods;
