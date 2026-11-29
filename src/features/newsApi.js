import { apiClient } from "../api/client";
import { render as renderNow } from "./workspace.js";

// 검색창에 입력하는 중에 서버 응답으로 화면이 다시 그려져도 커서가 사라지지 않게 한다
function render() {
  const input = document.getElementById("newsSearch");
  const focused = Boolean(input) && document.activeElement === input;
  const start = focused ? input.selectionStart : 0;
  const end = focused ? input.selectionEnd : 0;
  renderNow();
  if (!focused) return;
  const next = document.getElementById("newsSearch");
  if (next && document.activeElement !== next) {
    next.focus({ preventScroll: true });
    if (start != null && end != null) next.setSelectionRange(start, end);
  }
}

const PAGE_SIZE = 10;
const MAX_LISTS = 50;
const RETRY_AFTER_MS = 3000;
const DETAIL_TTL_MS = 5 * 60 * 1000;
const TYPE_BY_KIND = { 뉴스: "NEWS", 법령: "LAW", 고용노동부: "MOEL", 사이렌: "SIREN" };
const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };
const DETAIL_PATH = { NEWS: "news", SIREN: "sirens", LAW: "laws", MOEL: "moel-notices" };

// 데모 모드(VITE_DEMO_LOGIN=true)일 때만 샘플 데이터를 사용합니다
const demoMode = import.meta.env.VITE_DEMO_LOGIN === "true";
export const isServerNews = () => !demoMode;

const lists = new Map();
const details = new Map();
const related = new Map(); // 사이렌 연관 뉴스·법령 (소식 번호별)
let counts = null;
let todayCounts = null;
let todayCountsDate = ""; // 집계한 날짜. 자정이 지나면 다시 센다
let latestKey = null;
let timer = null;
let lastPages = 1;
let gen = 0;
let cacheToken;
let countsLoading = false;
let countsTriedAt = 0;

function localToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function readToken() {
  try {
    return localStorage.getItem("accessToken") || "";
  } catch {
    return "";
  }
}

// 로그아웃·재로그인·세션 만료로 토큰이 바뀌면 캐시를 비웁니다
export function clearNewsCache() {
  gen += 1;
  clearTimeout(timer);
  timer = null;
  lists.clear();
  details.clear();
  related.clear();
  counts = null;
  todayCounts = null;
  todayCountsDate = "";
  countsTriedAt = 0;
  latestKey = null;
  lastPages = 1;
}

function syncToken() {
  const token = readToken();
  if (cacheToken === undefined) {
    cacheToken = token;
    return;
  }
  if (token !== cacheToken) {
    cacheToken = token;
    clearNewsCache();
  }
}

function normalize(item) {
  return {
    id: item.contentId,
    type: item.contentType,
    kind: KIND_BY_TYPE[item.contentType] || item.contentType,
    title: item.title || "",
    org: "",
    body: item.preview || "",
    date: String(item.contentDate || "").slice(0, 10),
    server: true,
  };
}

async function loadList(key, params, g) {
  let result;
  try {
    const res = await apiClient.get("/contents", { params });
    const d = res.data?.data || {};
    result = {
      status: "ok",
      items: (d.items || []).map(normalize),
      total: d.totalElements || 0,
      pages: Math.max(1, d.totalPages || 1),
      counts: d.countByType,
    };
  } catch {
    result = { status: "error", at: Date.now(), items: [], total: 0, pages: lastPages };
  }
  if (g !== gen) return;
  // 가장 최근에 요청한 조건의 응답만 건수·페이지 수를 갱신합니다
  if (result.status === "ok") {
    // 탭 건수는 검색어와 무관한 전체 건수만 저장합니다
    if (!params.keyword && result.counts) counts = result.counts;
    if (key === latestKey) lastPages = result.pages;
  }
  lists.set(key, result);
  render();
}

export function getList(filter, search, page) {
  syncToken();
  const keyword = search.trim();
  const key = [filter, keyword, page].join("\0");
  const prevKey = latestKey;
  latestKey = key;
  const hit = lists.get(key);
  if (hit && !(hit.status === "error" && Date.now() - hit.at > RETRY_AFTER_MS)) return hit;

  if (prevKey && prevKey !== key && lists.get(prevKey)?.status === "loading") {
    lists.delete(prevKey);
  }
  clearTimeout(timer);
  const entry = { status: "loading", items: [], total: 0, pages: lastPages };
  lists.set(key, entry);
  while (lists.size > MAX_LISTS) lists.delete(lists.keys().next().value);
  const params = { page, size: PAGE_SIZE };
  if (TYPE_BY_KIND[filter]) params.type = TYPE_BY_KIND[filter];
  if (keyword) params.keyword = keyword;
  const g = gen;
  timer = setTimeout(() => loadList(key, params, g), keyword ? 300 : 0);
  return entry;
}

const MAX_TODAY_PAGES = 5;
async function countToday(first, g) {
  const today = localToday();
  const found = { NEWS: 0, LAW: 0, MOEL: 0, SIREN: 0 };
  let data = first;
  for (let page = 1; page <= MAX_TODAY_PAGES; page++) {
    const items = data.items || [];
    for (const item of items) {
      if (String(item.contentDate || "").slice(0, 10) === today && item.contentType in found)
        found[item.contentType]++;
    }
    const last = items[items.length - 1];
    // 최신순이라 마지막 항목이 오늘보다 이전 날짜가 되면 더 볼 필요가 없다(오늘보다 미래 날짜 항목은 계속 본다)
    const lastDate = String(last?.contentDate || "").slice(0, 10);
    const reachedOlder = !last || (lastDate && lastDate < today);
    if (reachedOlder || page >= (data.totalPages || 1)) break;
    const res = await apiClient.get("/contents", { params: { page: page + 1, size: 100 } });
    if (g !== gen) return;
    data = res.data?.data || {};
  }
  if (g === gen) {
    todayCounts = found;
    todayCountsDate = today;
  }
}

export function getCounts() {
  syncToken();
  // 탭 숫자(counts)가 목록 응답으로 먼저 채워져도 오늘 신규 집계(todayCounts)가 없으면 다시 시도한다
  if ((!counts || !todayCounts || todayCountsDate !== localToday()) && !countsLoading && Date.now() - countsTriedAt > RETRY_AFTER_MS) {
    countsLoading = true;
    countsTriedAt = Date.now();
    const g = gen;
    apiClient
      .get("/contents", { params: { page: 1, size: 100 } })
      .then((res) => {
        if (g !== gen) return;
        const data = res.data?.data || {};
        counts = data.countByType || null;
        // 서버에 날짜 조건이 없어서, 최신순으로 오늘 날짜 소식만 종류별로 센다
        return countToday(data, g);
      })
      .catch(() => {})
      .finally(() => {
        countsLoading = false;
        if (g === gen) render();
      });
  }
  return counts;
}

// 오늘 새로 수집된 소식 수(type: NEWS/LAW/MOEL/SIREN, 없으면 전체). 아직 모르면 null
export function getTodayCount(type) {
  getCounts();
  if (!todayCounts || todayCountsDate !== localToday()) return null;
  return type ? todayCounts[type] ?? 0 : Object.values(todayCounts).reduce((a, b) => a + b, 0);
}

export function lastKnownPages() {
  return lastPages;
}

export function getDetail(article) {
  syncToken();
  const key = article.type + ":" + article.id;
  const hit = details.get(key);
  const age = hit ? Date.now() - hit.at : 0;
  const stale =
    hit &&
    !hit.fetching &&
    ((hit.status === "error" && age > RETRY_AFTER_MS) ||
      (hit.status === "ok" && age > DETAIL_TTL_MS));
  if (hit && !stale) return hit;

  const entry = hit
    ? { ...hit, fetching: true }
    : { status: "loading", data: null, at: Date.now(), fetching: true };
  details.set(key, entry);
  const g = gen;
  apiClient
    .get("/" + DETAIL_PATH[article.type] + "/" + article.id)
    .then((res) => {
      if (g === gen) details.set(key, { status: "ok", data: res.data?.data || {}, at: Date.now() });
    })
    .catch(() => {
      if (g !== gen) return;
      // 갱신에 실패해도 이전 내용이 있으면 계속 보여 줍니다
      if (hit?.status === "ok") details.set(key, { ...hit, fetching: false, at: Date.now() });
      else details.set(key, { status: "error", data: null, at: Date.now() });
    })
    .finally(() => {
      if (g === gen) render();
    });
  return entry;
}

// 연관 뉴스(CONTENT-07)와 연관 법령(CONTENT-06). 한쪽이 실패해도 다른 쪽은 보여 줍니다
async function loadRelated(id, key, g) {
  // 한쪽만 실패해 재시도할 때는 이미 성공한 쪽을 다시 요청하지 않고 그대로 둡니다
  const prev = related.get(key);
  const bothOk = prev?.news.status === "ok" && prev?.laws.status === "ok";
  const keep = (part) => !bothOk && prev?.[part]?.status === "ok";
  const [news, laws] = await Promise.allSettled([
    keep("news") ? Promise.resolve(null) : apiClient.get(`/contents/${id}/related-contents`),
    keep("laws") ? Promise.resolve(null) : apiClient.get(`/contents/${id}/related-laws`),
  ]);
  if (g !== gen) return;
  // 실패해도 이전에 성공한 데이터가 있으면 덮어쓰지 않습니다
  const pick = (r, old) =>
    r.status === "fulfilled"
      ? r.value === null
        ? old
        : { status: "ok", items: Array.isArray(r.value.data?.data) ? r.value.data.data : [] }
      : old?.status === "ok"
        ? old
        : { status: "error", items: [] };
  related.set(key, { news: pick(news, prev?.news), laws: pick(laws, prev?.laws), at: Date.now(), loading: false });
  render();
}

export function getRelated(article) {
  syncToken();
  const key = String(article.id);
  const hit = related.get(key);
  if (hit) {
    const failed = hit.news.status === "error" || hit.laws.status === "error";
    const stale = !hit.loading && (Date.now() - hit.at > (failed ? RETRY_AFTER_MS : DETAIL_TTL_MS));
    if (!stale) return hit;
    // 갱신하는 동안에는 이전 결과를 그대로 보여 줍니다
    related.set(key, { ...hit, loading: true });
    loadRelated(article.id, key, gen);
    return hit;
  }
  const entry = { news: { status: "loading", items: [] }, laws: { status: "loading", items: [] }, at: Date.now(), loading: true };
  related.set(key, entry);
  loadRelated(article.id, key, gen);
  return entry;
}
