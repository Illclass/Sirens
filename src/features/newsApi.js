import { apiClient } from "../api/client";
import { render } from "./workspace.js";

const PAGE_SIZE = 10;
const TYPE_BY_KIND = { 뉴스: "NEWS", 법령: "LAW", 고용노동부: "MOEL", 사이렌: "SIREN" };
const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };
const DETAIL_PATH = { NEWS: "news", SIREN: "sirens", LAW: "laws", MOEL: "moel-notices" };
const RETRY_AFTER_MS = 3000;

const lists = new Map();
const details = new Map();
let counts = null;
let pendingKey = null;
let timer = null;
let lastPages = 1;

function hasToken() {
  try {
    return Boolean(localStorage.getItem("accessToken"));
  } catch {
    return false;
  }
}

// 로그인 토큰이 있으면 서버 데이터, 없으면(데모 로그인) 기존 샘플 데이터
export const isServerNews = hasToken;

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

async function loadList(key, params) {
  try {
    const res = await apiClient.get("/contents", { params });
    const d = res.data?.data || {};
    if (d.countByType) counts = d.countByType;
    const pages = Math.max(1, d.totalPages || 1);
    lastPages = pages;
    lists.set(key, {
      status: "ok",
      items: (d.items || []).map(normalize),
      total: d.totalElements || 0,
      pages,
    });
  } catch {
    lists.set(key, { status: "error", at: Date.now(), items: [], total: 0, pages: lastPages });
  }
  render();
}

export function getList(filter, search, page) {
  const keyword = search.trim();
  const key = [filter, keyword, page].join("\0");
  const hit = lists.get(key);
  if (hit && !(hit.status === "error" && Date.now() - hit.at > RETRY_AFTER_MS)) return hit;
  if (hit?.status === "loading") return hit;

  if (pendingKey && pendingKey !== key && lists.get(pendingKey)?.status === "loading") {
    lists.delete(pendingKey);
  }
  clearTimeout(timer);
  const entry = { status: "loading", items: [], total: 0, pages: lastPages };
  lists.set(key, entry);
  pendingKey = key;
  const params = { page, size: PAGE_SIZE };
  if (TYPE_BY_KIND[filter]) params.type = TYPE_BY_KIND[filter];
  if (keyword) params.keyword = keyword;
  timer = setTimeout(() => loadList(key, params), keyword ? 300 : 0);
  return entry;
}

export function getCounts() {
  return counts;
}

export function lastKnownPages() {
  return lastPages;
}

export function getDetail(article) {
  const key = article.type + ":" + article.id;
  const hit = details.get(key);
  if (hit) return hit;
  const entry = { status: "loading", data: null };
  details.set(key, entry);
  apiClient
    .get("/" + DETAIL_PATH[article.type] + "/" + article.id)
    .then((res) => details.set(key, { status: "ok", data: res.data?.data || {} }))
    .catch(() => details.set(key, { status: "error", data: null }))
    .finally(() => render());
  return entry;
}

// 로그아웃·세션 만료 때 비웁니다
export function clearNewsCache() {
  lists.clear();
  details.clear();
  counts = null;
}
