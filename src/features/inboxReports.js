import { useSyncExternalStore } from "react";
import { fetchMail, fetchMails } from "../api/mail";
import { customSample, dailySample, demoMailItems } from "../data/inboxSamples.js";
import { dotDate, serverReportView } from "./reportView.js";
import { canSend, persist, state } from "./session.js";

// 받은 소식(정기 리포트 메일) 목록·상세·읽음 상태. 받은 소식 화면, 홈, 마이페이지가 같이 쓴다.
// 서버 모드는 MAIL-01·MAIL-02를 쓰고, VITE_DEMO_LOGIN=true면 샘플 데이터를 쓴다.
const demoMode = import.meta.env.VITE_DEMO_LOGIN === "true";
const LIST_SIZE = 100;
const STALE_MS = 30 * 1000;
const PREVIEW_SIZE = 3;

let snap = fresh();
let token;
const listeners = new Set();
const pending = new Set();
// 이 화면에서 읽은 메일. 먼저 보낸 목록 응답이 늦게 도착해도 읽음 표시가 되돌아가지 않게 한다.
const readIds = new Set();
// 목록·미리보기 요청 순번: 가장 나중에 보낸 요청의 응답만 반영한다
let listSeq = 0;
let previewSeq = 0;

function fresh() {
  return {
    list: { status: "idle", items: [], at: 0 },
    counts: { DAILY: 0, CUSTOM: 0 },
    unreadCount: 0,
    preview: { status: "idle", items: [], at: 0 },
    details: {},
  };
}
function set(patch) {
  snap = { ...snap, ...patch };
  listeners.forEach((fn) => fn());
}
const subscribe = (fn) => {
  listeners.add(fn);
  return () => listeners.delete(fn);
};
const EMPTY = fresh();
export function useMailStore() {
  const current = useSyncExternalStore(subscribe, () => snap);
  // 계정이 바뀐 직후 첫 화면에서 이전 사용자의 메일이 잠깐 보이지 않게 한다
  return token !== undefined && currentKey() !== token ? EMPTY : current;
}

function readToken() {
  try {
    return localStorage.getItem("accessToken") || "";
  } catch {
    return "";
  }
}
// 사용자 구분 키. 액세스 토큰은 자동 재발급으로 바뀌므로 키로 쓰지 않고, 로그인한 사용자 id를 쓴다.
// 로그인 토큰이 없으면(서버 모드) 로그아웃 상태로 본다.
const currentKey = () => (!demoMode && !readToken() ? "" : String(state.demoUser?.id ?? ""));
function resetAll() {
  pending.clear();
  readIds.clear();
  listSeq += 1; // 진행 중이던 요청의 응답은 버린다
  previewSeq += 1;
  snap = fresh();
  listeners.forEach((fn) => fn());
}
// 로그아웃·재로그인으로 사용자가 바뀌면 이전 사용자의 메일이 남지 않게 비운다
function syncUser() {
  const key = currentKey();
  if (token === undefined) token = key;
  if (key !== token) {
    token = key;
    resetAll();
  }
}
export function clearMailCache() {
  token = undefined;
  resetAll();
}
// 로그인이 풀리면(토큰 재발급 실패) 받은 소식도 비운다
if (typeof window !== "undefined") window.addEventListener("auth-expired", clearMailCache);

export const mailKind = (item) => (item.reportType === "DAILY" ? "daily" : "mine");
export const mailDay = (item) => Number(String(item.reportDate).slice(8, 10));

// ---- 데모: 읽음 상태는 기존처럼 localStorage에 둔다 ----
function demoReadIds() {
  state.reportRead ??= {};
  return (state.reportRead[state.demoUser?.id ?? "guest"] ??= []);
}
function demoItems() {
  const read = demoReadIds();
  return demoMailItems(!canSend()).map((m) => ({ ...m, isRead: read.includes(m.notificationId) }));
}
function demoCounts(items) {
  return {
    DAILY: items.filter((m) => m.reportType === "DAILY").length,
    CUSTOM: items.filter((m) => m.reportType === "CUSTOM").length,
  };
}

// ---- 목록 (MAIL-01) ----
export async function ensureList(force = false) {
  syncUser();
  const cur = snap.list;
  if (cur.status === "loading") return;
  if (cur.status === "ok" && !force && Date.now() - cur.at < STALE_MS) return;
  if (demoMode) {
    const items = demoItems();
    set({
      list: { status: "ok", items, at: Date.now() },
      counts: demoCounts(items),
      unreadCount: items.filter((m) => !m.isRead).length,
    });
    return;
  }
  const mine = token;
  const seq = ++listSeq;
  // 이미 받은 목록이 있으면 새로 고치는 동안에도 계속 보여준다
  set({ list: { ...cur, status: cur.status === "ok" ? "ok" : "loading" } });
  try {
    const data = await fetchMails({ type: "ALL", page: 1, size: LIST_SIZE });
    if (mine !== token || seq !== listSeq) return;
    const raw = data.items || [];
    // 요청을 보낸 뒤에 읽은 메일은 응답이 늦게 와도 읽음으로 유지한다
    const stale = raw.filter((m) => !m.isRead && readIds.has(m.notificationId)).length;
    set({
      list: {
        status: "ok",
        items: raw.map((m) => (readIds.has(m.notificationId) ? { ...m, isRead: true } : m)),
        at: Date.now(),
        total: data.totalElements,
        page: 1,
      },
      counts: { DAILY: data.countByType?.DAILY ?? 0, CUSTOM: data.countByType?.CUSTOM ?? 0 },
      unreadCount: Math.max(0, (data.unreadCount ?? 0) - stale),
    });
  } catch (error) {
    if (mine !== token || seq !== listSeq) return;
    set({ list: { status: "error", items: cur.items, at: 0, code: error?.response?.status } });
  }
}

// 목록이 LIST_SIZE건을 넘으면 다음 쪽을 이어서 붙인다("더 보기")
export async function loadMoreList() {
  const cur = snap.list;
  if (demoMode || cur.status !== "ok" || cur.loadingMore) return;
  if (!(cur.total > cur.items.length)) return;
  const mine = token;
  const next = (cur.page || 1) + 1;
  set({ list: { ...cur, loadingMore: true, moreFailed: false } });
  try {
    const data = await fetchMails({ type: "ALL", page: next, size: LIST_SIZE });
    if (mine !== token) return;
    const have = new Set(snap.list.items.map((m) => m.notificationId));
    const added = (data.items || [])
      .filter((m) => !have.has(m.notificationId))
      .map((m) => (readIds.has(m.notificationId) ? { ...m, isRead: true } : m));
    // 서버가 새 메일 없이 빈 쪽을 주면 더 받을 게 없는 것이니 "더 보기"가 남지 않게 총수를 현재 개수로 맞춘다
    const items = [...snap.list.items, ...added];
    set({ list: { ...snap.list, items, page: next, loadingMore: false, ...(added.length ? {} : { total: items.length }) } });
  } catch {
    if (mine !== token) return;
    set({ list: { ...snap.list, loadingMore: false, moreFailed: true } });
  }
}

// ---- 홈·마이페이지 미리보기: 안 읽은 메일 3건 + 안 읽은 수 ----
export async function ensurePreview(force = false) {
  syncUser();
  const cur = snap.preview;
  if (cur.status === "loading") return;
  if (cur.status === "ok" && !force && Date.now() - cur.at < STALE_MS) return;
  if (demoMode) {
    const all = demoItems();
    const unread = all.filter((m) => !m.isRead);
    set({
      preview: { status: "ok", items: unread.slice(0, PREVIEW_SIZE), at: Date.now() },
      unreadCount: unread.length,
    });
    return;
  }
  const mine = token;
  const seq = ++previewSeq;
  set({ preview: { ...cur, status: cur.status === "ok" ? "ok" : "loading" } });
  try {
    const data = await fetchMails({ unread: true, page: 1, size: PREVIEW_SIZE });
    if (mine !== token || seq !== previewSeq) return;
    const raw = data.items || [];
    const stale = raw.filter((m) => readIds.has(m.notificationId)).length;
    set({
      preview: { status: "ok", items: raw.filter((m) => !readIds.has(m.notificationId)), at: Date.now() },
      unreadCount: Math.max(0, (data.unreadCount ?? 0) - stale),
    });
  } catch {
    if (mine !== token || seq !== previewSeq) return;
    set({ preview: { status: "error", items: cur.items, at: 0 } });
  }
}

// ---- 상세 (MAIL-02): 처음 열면 서버가 읽음 처리한다 ----
function markRead(id) {
  readIds.add(id);
  const wasUnread =
    snap.list.items.some((m) => m.notificationId === id && !m.isRead) ||
    snap.preview.items.some((m) => m.notificationId === id);
  set({
    list: { ...snap.list, items: snap.list.items.map((m) => (m.notificationId === id ? { ...m, isRead: true } : m)) },
    preview: { ...snap.preview, items: snap.preview.items.filter((m) => m.notificationId !== id) },
    unreadCount: wasUnread ? Math.max(0, snap.unreadCount - 1) : snap.unreadCount,
  });
  // 미리보기는 3건만 가져오므로 읽은 만큼 다음 메일로 채운다
  if (wasUnread) ensurePreview(true);
}
export async function ensureDetail(id, force = false) {
  syncUser();
  const cur = snap.details[id];
  // PDF 주소는 10분 정도만 유효해서, 오래된 캐시를 다시 열 때는 본문은 그대로 두고 주소를 새로 받는다
  const stale =
    cur?.status === "ok" && !demoMode && (cur.pdfDownloadUrl || cur.pdfUrl) && Date.now() - cur.at >= ((cur.pdfExpiresIn || 600) - 30) * 1000;
  if (!force && !stale && (cur?.status === "ok" || cur?.status === "loading")) return cur;
  const key = "d" + id;
  if (pending.has(key)) return cur;
  const setDetail = (value) => set({ details: { ...snap.details, [id]: value } });
  if (demoMode) {
    const item = demoItems().find((m) => m.notificationId === id);
    if (!item) return setDetail({ status: "error", code: 404 });
    const base = item.reportType === "DAILY" ? dailySample : customSample;
    const ids = demoReadIds();
    if (!ids.includes(id)) {
      ids.push(id);
      persist();
    }
    setDetail({ status: "ok", view: { ...base, publishedDate: dotDate(item.reportDate) }, pdfUrl: null, at: Date.now() });
    markRead(id);
    return;
  }
  const mine = token;
  pending.add(key);
  setDetail({ ...(cur || {}), status: cur?.status === "ok" ? "ok" : "loading" });
  try {
    const data = await fetchMail(id);
    if (mine !== token) return;
    const report = data.report || {};
    setDetail({
      status: "ok",
      view: serverReportView(report),
      pdfUrl: report.pdfUrl || null,
      pdfDownloadUrl: report.pdfDownloadUrl || null,
      pdfExpiresIn: report.pdfExpiresIn || 600,
      at: Date.now(),
    });
    markRead(id);
  } catch (error) {
    if (mine !== token) return;
    // 이미 열려 있던 본문은 다시 받기에 실패해도 그대로 둔다
    if (cur?.status === "ok") return;
    setDetail({ status: "error", code: error?.response?.status });
  } finally {
    pending.delete(key);
  }
}
// PDF 주소는 10분 정도만 유효해서 오래 열어 둔 화면이면 다시 받아 온다
export async function freshPdfUrl(id) {
  const cur = snap.details[id];
  if (cur?.status === "ok" && (cur.pdfDownloadUrl || cur.pdfUrl) && Date.now() - cur.at < ((cur.pdfExpiresIn || 600) - 30) * 1000) return cur.pdfDownloadUrl || cur.pdfUrl;
  if (demoMode) return null;
  // 본문은 그대로 두고 PDF 주소만 새로 받는다. 실패하면 오류를 던져서 화면이 안내하게 한다.
  const mine = token;
  const data = await fetchMail(id);
  const report = data.report || {};
  const prev = snap.details[id];
  if (mine === token && prev?.status === "ok") {
    set({
      details: {
        ...snap.details,
        [id]: { ...prev, pdfUrl: report.pdfUrl || null, pdfDownloadUrl: report.pdfDownloadUrl || null, pdfExpiresIn: report.pdfExpiresIn || 600, at: Date.now() },
      },
    });
  }
  return report.pdfDownloadUrl || report.pdfUrl || null;
}
