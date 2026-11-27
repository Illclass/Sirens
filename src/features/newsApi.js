import { apiClient } from "../api/client";
import { render } from "./workspace.js";
import { toast } from "./session.js";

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
let counts = null;
let todayCounts = null;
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
  counts = null;
  todayCounts = null;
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
    const reachedOlder = !last || String(last.contentDate || "").slice(0, 10) < today;
    if (reachedOlder || page >= (data.totalPages || 1)) break;
    const res = await apiClient.get("/contents", { params: { page: page + 1, size: 100 } });
    if (g !== gen) return;
    data = res.data?.data || {};
  }
  if (g === gen) todayCounts = found;
}

export function getCounts() {
  syncToken();
  // 탭 숫자(counts)가 목록 응답으로 먼저 채워져도 오늘 신규 집계(todayCounts)가 없으면 다시 시도한다
  if ((!counts || !todayCounts) && !countsLoading && Date.now() - countsTriedAt > RETRY_AFTER_MS) {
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
  if (!todayCounts) return null;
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

// 홈 목록의 소식을 누르면 원문 주소를 받아 새 탭으로 연다. 목록 응답에는 원문 주소가 없어 상세에서 가져온다.
// 이미 받아 둔 상세가 있으면 탭을 먼저 열지 않고 바로 판단하고, 없으면 팝업 차단을 피하려고 탭을 먼저 연 뒤 주소를 넣는다.
// 원문 주소가 없거나 요청이 실패하면 빈 탭을 닫고 안내를 보여 준다.
export function openSourceUrl(article) {
  syncToken();
  const valid = (url) => typeof url === "string" && /^https?:\/\//i.test(url);
  const none = () => toast("원문 링크가 없습니다.");
  const key = article.type + ":" + article.id;
  const hit = details.get(key);
  if (hit?.status === "ok") {
    const url = hit.data?.sourceUrl;
    if (valid(url)) window.open(url, "_blank", "noopener,noreferrer");
    else none();
    return;
  }
  const win = window.open("", "_blank");
  const g = gen;
  const go = (url, failed = false) => {
    if (g !== gen) {
      if (win) win.close();
      return; // 그 사이 로그인이 바뀌었다
    }
    if (valid(url)) {
      if (win) {
        win.opener = null;
        win.location.href = url;
      } else window.open(url, "_blank", "noopener,noreferrer");
    } else {
      if (win) win.close();
      toast(failed ? "원문을 불러오지 못했습니다." : "원문 링크가 없습니다.");
    }
  };
  apiClient
    .get("/" + DETAIL_PATH[article.type] + "/" + article.id)
    .then((res) => {
      const data = res.data?.data || {};
      if (g === gen) details.set(key, { status: "ok", data, at: Date.now() });
      go(data.sourceUrl);
    })
    .catch(() => go("", true));
}
