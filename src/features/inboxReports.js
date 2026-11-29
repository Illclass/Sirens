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
export const useMailStore = () => useSyncExternalStore(subscribe, () => snap);

function readToken() {
  try {
    return localStorage.getItem("accessToken") || "";
  } catch {
    return "";
  }
}
// 로그아웃·재로그인으로 사용자가 바뀌면 이전 사용자의 메일이 남지 않게 비운다
function syncUser() {
  const key = demoMode ? String(state.demoUser?.id ?? "") : readToken();
  if (token === undefined) token = key;
  if (key !== token) {
    token = key;
    pending.clear();
    snap = fresh();
    listeners.forEach((fn) => fn());
  }
}
export function clearMailCache() {
  token = undefined;
  pending.clear();
  snap = fresh();
  listeners.forEach((fn) => fn());
}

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
  // 이미 받은 목록이 있으면 새로 고치는 동안에도 계속 보여준다
  set({ list: { ...cur, status: cur.status === "ok" ? "ok" : "loading" } });
  try {
    const data = await fetchMails({ type: "ALL", page: 1, size: LIST_SIZE });
    if (mine !== token) return;
    set({
      list: { status: "ok", items: data.items || [], at: Date.now(), total: data.totalElements },
      counts: { DAILY: data.countByType?.DAILY ?? 0, CUSTOM: data.countByType?.CUSTOM ?? 0 },
      unreadCount: data.unreadCount ?? 0,
    });
  } catch (error) {
    if (mine !== token) return;
    set({ list: { status: "error", items: cur.items, at: 0, code: error?.response?.status } });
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
  set({ preview: { ...cur, status: cur.status === "ok" ? "ok" : "loading" } });
  try {
    const data = await fetchMails({ unread: true, page: 1, size: PREVIEW_SIZE });
    if (mine !== token) return;
    set({
      preview: { status: "ok", items: data.items || [], at: Date.now() },
      unreadCount: data.unreadCount ?? 0,
    });
  } catch {
    if (mine !== token) return;
    set({ preview: { status: "error", items: cur.items, at: 0 } });
  }
}

// ---- 상세 (MAIL-02): 처음 열면 서버가 읽음 처리한다 ----
function markRead(id) {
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
  if (!force && (cur?.status === "ok" || cur?.status === "loading")) return cur;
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
      pdfExpiresIn: report.pdfExpiresIn || 600,
      at: Date.now(),
    });
    markRead(id);
  } catch (error) {
    if (mine !== token) return;
    setDetail({ status: "error", code: error?.response?.status });
  } finally {
    pending.delete(key);
  }
}
// PDF 주소는 10분 정도만 유효해서 오래 열어 둔 화면이면 다시 받아 온다
export async function freshPdfUrl(id) {
  const cur = snap.details[id];
  if (cur?.status === "ok" && cur.pdfUrl && Date.now() - cur.at < ((cur.pdfExpiresIn || 600) - 30) * 1000) return cur.pdfUrl;
  await ensureDetail(id, true);
  return snap.details[id]?.pdfUrl || null;
}
