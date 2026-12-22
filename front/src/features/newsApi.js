import { apiClient } from "../api/client";
import { state } from "./session.js";
import { render as renderNow } from "./workspace.js";

// 검색창에 입력하는 중에 서버 응답으로 화면이 다시 그려져도 커서가 사라지지 않게 한다
function render() {
  // 소식 화면을 보고 있을 때만 다시 그린다. 로그아웃했거나 다른 화면의 입력값·팝업을 날리지 않기 위해서다.
  if (!state.demoUser || state.page !== "news") return;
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
const related = new Map(); // 연관 뉴스와 사이렌 연관 법령 (소식 번호별)
const ranges = new Map(); // 기간별 소식 전체 ("시작~끝" 키)
let counts = null;
let latestKey = null;
let timer = null;
let lastPages = 1;
let gen = 0;
let cacheToken;
let countsLoading = false;
let countsTriedAt = 0;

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
  ranges.clear();
  counts = null;
  countsTriedAt = 0;
  latestKey = null;
  lastPages = 1;
}

function syncToken() {
  // 액세스 토큰은 자동 재발급으로 바뀌므로 키로 쓰지 않고, 로그인한 사용자 id로 구분한다(토큰이 없으면 로그아웃 상태)
  const token = !readToken() ? "" : String(state.demoUser?.id ?? "");
  if (cacheToken === undefined) {
    cacheToken = token;
    return;
  }
  if (token !== cacheToken) {
    cacheToken = token;
    clearNewsCache();
  }
}
// 로그인이 풀리면 캐시와 재시도를 정리한다
if (typeof window !== "undefined") window.addEventListener("auth-expired", clearNewsCache);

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

export function getCounts() {
  syncToken();
  if (!counts && !countsLoading && Date.now() - countsTriedAt > RETRY_AFTER_MS) {
    countsLoading = true;
    countsTriedAt = Date.now();
    const g = gen;
    apiClient
      .get("/contents", { params: { page: 1, size: 1 } }) // 종류별 건수(countByType)만 필요해서 1건이면 충분하다
      .then((res) => {
        if (g !== gen) return;
        const data = res.data?.data || {};
        counts = data.countByType || null;
      })
      .catch(() => {})
      .finally(() => {
        countsLoading = false;
        if (g === gen) render();
      });
  }
  return counts;
}

// ---------- 기간별 소식 ----------
// 서버 /contents에는 날짜 조건이 없어서, 최신순으로 100건씩 받다가 시작일보다 오래된 소식이 나오면 멈춘다.
const RANGE_PAGE_SIZE = 100;
const MAX_RANGE_PAGES = 30;
const MAX_RANGES = 20;
const RANGE_TTL_MS = 60 * 1000;
const rangeKey = (range) => range.from + "~" + range.to;

async function loadRange(key, range, g) {
  const items = [];
  let ok = true;
  let done = false; // 시작일까지(또는 마지막 페이지까지) 다 받았는지
  try {
    for (let page = 1; page <= MAX_RANGE_PAGES; page++) {
      const res = await apiClient.get("/contents", { params: { page, size: RANGE_PAGE_SIZE } });
      // 로그아웃·캐시 초기화가 되었으면 남은 페이지는 요청하지 않는다
      syncToken();
      if (g !== gen) return;
      const data = res.data?.data || {};
      const list = data.items || [];
      for (const item of list) {
        const n = normalize(item);
        if (n.date >= range.from && n.date <= range.to) items.push(n);
      }
      const lastDate = String(list[list.length - 1]?.contentDate || "").slice(0, 10);
      if (!list.length || page >= (data.totalPages || 1) || (lastDate && lastDate < range.from)) {
        done = true;
        break;
      }
    }
  } catch {
    ok = false;
  }
  if (g !== gen) return;
  const prev = ranges.get(key);
  if (ok) ranges.set(key, { status: "ok", items, truncated: !done, at: Date.now() });
  // 갱신에 실패해도 이전 내용이 있으면 계속 보여 줍니다
  else if (prev?.status === "ok") ranges.set(key, { ...prev, fetching: false, at: Date.now() });
  else ranges.set(key, { status: "error", items: [], at: Date.now() });
  render();
}

export function getRange(range) {
  syncToken();
  const key = rangeKey(range);
  const hit = ranges.get(key);
  const age = hit ? Date.now() - hit.at : 0;
  const stale =
    hit &&
    !hit.fetching &&
    ((hit.status === "error" && age > RETRY_AFTER_MS) || (hit.status === "ok" && age > RANGE_TTL_MS));
  if (hit && !stale) return hit;
  const entry = hit ? { ...hit, fetching: true } : { status: "loading", items: [], at: Date.now(), fetching: true };
  ranges.set(key, entry);
  while (ranges.size > MAX_RANGES) ranges.delete(ranges.keys().next().value);
  loadRange(key, range, gen);
  return entry;
}

export function lastKnownPages() {
  return lastPages;
}

export function getDetail(article) {
  syncToken();
  // 알 수 없는 종류면 /api/undefined/{id}를 부르지 않고 오류 상태로 돌려준다
  if (!DETAIL_PATH[article?.type]) return { status: "error", data: null, at: Date.now() };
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
async function loadRelated(article, key, g) {
  const { id, type } = article;
  // 한쪽만 실패해 재시도할 때는 이미 성공한 쪽을 다시 요청하지 않고 그대로 둡니다
  const prev = related.get(key);
  const bothOk = prev?.news.status === "ok" && prev?.laws.status === "ok";
  const keep = (part) => !bothOk && prev?.[part]?.status === "ok";
  const [news, laws] = await Promise.allSettled([
    keep("news") ? Promise.resolve(null) : apiClient.get(`/contents/${id}/related-contents`),
    type !== "SIREN" || keep("laws") ? Promise.resolve(null) : apiClient.get(`/contents/${id}/related-laws`),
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
    loadRelated(article, key, gen);
    return hit;
  }
  const entry = {
    news: { status: "loading", items: [] },
    laws: { status: article.type === "SIREN" ? "loading" : "ok", items: [] },
    at: Date.now(),
    loading: true,
  };
  related.set(key, entry);
  loadRelated(article, key, gen);
  return entry;
}
