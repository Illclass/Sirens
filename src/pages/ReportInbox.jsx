import { useEffect, useRef, useState } from "react";
import { canSend, state } from "../features/session.js";
import { inboxIdFromHash } from "../features/router.js";
import { ensureDetail, ensureList, freshPdfUrl, loadMoreList, mailKind, useMailStore } from "../features/inboxReports.js";
import ReportView from "./ReportView";

// 받은 소식: 내가 받은 정기 리포트 메일(MAIL-01 목록, MAIL-02 상세).
// 화면 틀은 정보 리포트 화면(.report-reader)과 같고, 달력 자리에 목록이 들어갑니다.
// daily = 모두가 받는 일일 브리핑, 내 담당 = 담당자별 맞춤 리포트
const chips = [
  ["all", "전체"],
  ["daily", "데일리"],
  ["mine", "내 담당"],
];
const line = "1px solid #d9dfe8";
const dotted = (iso) => String(iso || "").slice(0, 10).replaceAll("-", ".");

// 목록은 한 쪽에 10건씩 보여 주고, 아래 번호로 쪽을 옮긴다(오른쪽 리포트 영역 높이와 비슷하다).
const PAGE_SIZE = 10;
const pagerBtn = (active, disabled) => ({
  font: "inherit",
  fontSize: 13,
  fontWeight: 650,
  minWidth: 32,
  height: 32,
  padding: "0 8px",
  borderRadius: 6,
  cursor: disabled ? "not-allowed" : "pointer",
  opacity: disabled ? 0.4 : 1,
  border: "1px solid " + (active ? "var(--sir-deep)" : "var(--sir-line)"),
  background: active ? "var(--sir-deep)" : "#fff",
  color: active ? "#fff" : "var(--sir-ink)",
});

// 서버는 발송에 성공한 메일만 준다. 실제 발송된 리포트만 목록으로 만든다.
function buildRows(items) {
  return items.map((m) => ({
    id: m.notificationId,
    kind: mailKind(m),
    date: m.reportDate,
    title: m.subject,
    isRead: m.isRead,
  }));
}

// 본문 텍스트(종합 분석·분석 항목 등)가 하나라도 있는지. 없으면 PDF로 보여 준다.
const hasBodyText = (view) =>
  !!(view && (view.headline || view.lead || view.sections?.length || view.otherSections?.length));

// PDF 뷰어는 열릴 때마다 검은 배경·툴바가 잠깐 보였다가 사라진다.
// 다 뜰 때까지 숨겨서 흰 카드만 보이게 하고, load가 안 와도 3초 뒤에는 보여 준다.
function PdfFrame({ src: nextSrc, fresh }) {
  // 저장 버튼으로 서명 주소가 새로 받아져도 보고 있던 PDF를 다시 불러오지 않게 처음 주소를 그대로 쓴다(메일이 바뀌면 key로 새로 그린다)
  // 다만 처음 주소가 이미 만료된 캐시였으면 새로 받은 주소로 한 번 바꾼다
  const [shown, setShown] = useState({ src: nextSrc, fresh });
  if (!shown.fresh && nextSrc !== shown.src) setShown({ src: nextSrc, fresh: true });
  const src = shown.src;
  const [ready, setReady] = useState(false);
  const loadTimer = useRef(null);
  useEffect(() => {
    const fallback = setTimeout(() => setReady(true), 3000);
    return () => {
      clearTimeout(fallback);
      clearTimeout(loadTimer.current);
    };
  }, []);
  return (
    <iframe
      className="report-pdf"
      title="리포트 PDF"
      src={src}
      onLoad={() => {
        clearTimeout(loadTimer.current);
        loadTimer.current = setTimeout(() => setReady(true), 250);
      }}
      style={{ display: "block", width: "100%", height: "88vh", border: 0, visibility: ready ? "visible" : "hidden" }}
    />
  );
}

function Notice({ title, children, action }) {
  return (
    <section className="card" style={{ padding: "64px 24px", textAlign: "center", color: "var(--sir-muted)" }}>
      <strong style={{ display: "block", fontSize: 20, color: "var(--sir-ink)" }}>{title}</strong>
      {children && <p style={{ margin: "8px 0 0" }}>{children}</p>}
      {action}
    </section>
  );
}

export default function ReportInbox() {
  const store = useMailStore();
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pdfMsg, setPdfMsg] = useState("");
  // 홈·마이페이지에서 특정 메일을 눌러 들어오면 그 메일을 먼저 연다.
  // 주소(#inbox/번호)로 들어와도 그 메일을 연다.
  const [selectedId, setSelectedId] = useState(() => state.inboxSelected ?? inboxIdFromHash());
  const requestedId = state.inboxSelected;
  useEffect(() => {
    if (requestedId == null) return;
    state.inboxSelected = null;
    setFilter("all");
    setSelectedId(requestedId);
  }, [requestedId]);
  useEffect(() => {
    ensureList(true);
  }, []);
  // 기획담당자(admin)는 담당 분야가 없어서 daily만 받는다.
  const admin = canSend();
  const { list, counts } = store;
  const rows = buildRows(list.items);
  const visible = rows.filter((r) => filter === "all" || r.kind === filter);
  const pageCount = Math.max(1, Math.ceil(visible.length / PAGE_SIZE));
  const curPage = Math.min(page, pageCount);
  const pageRows = visible.slice((curPage - 1) * PAGE_SIZE, curPage * PAGE_SIZE);
  const firstNo = Math.max(1, Math.min(curPage - 2, pageCount - 4));
  const pageNumbers = Array.from({ length: Math.min(5, pageCount) }, (_, i) => firstNo + i);
  // 링크로 받은 메일 번호가 목록(최근 100건)에 없거나 목록이 아직 오기 전이어도, 엉뚱한 최신 메일을 열지 않고 그 번호를 직접 조회한다
  const selected =
    visible.find((r) => r.id === selectedId) ||
    (selectedId != null && !rows.some((r) => r.id === selectedId) ? { id: selectedId, kind: "daily", isRead: true } : visible[0]);
  // 칩을 바꾸거나 목록이 도착하면, 열려 있는 메일이 있는 쪽으로 이동한다(목록에 없으면 1쪽)
  useEffect(() => {
    const at = visible.findIndex((r) => r.id === selected?.id);
    setPage(at >= 0 ? Math.floor(at / PAGE_SIZE) + 1 : 1);
  }, [filter, selected?.id, list.status]);
  const detail = selected ? store.details[selected.id] : null;
  // 화면에 열려 있는 메일은 서버에서 읽음 처리된다(MAIL-02).
  useEffect(() => {
    setPdfMsg("");
    if (selected) ensureDetail(selected.id);
  }, [selected?.id]);
  // 열려 있는 메일의 주소를 #inbox/번호로 맞춘다(새로고침·링크 복사에 쓰인다). 기록은 쌓지 않는다.
  useEffect(() => {
    if (!selected) return;
    const want = "#inbox/" + selected.id;
    if (location.hash !== want) history.replaceState(null, "", location.pathname + location.search + want);
  }, [selected?.id]);
  const unread = (r) => !r.isRead && r.id !== selected?.id;
  const total = { all: counts.DAILY + counts.CUSTOM, daily: counts.DAILY, mine: counts.CUSTOM };
  const pdfReady = detail?.status === "ok" && !!(detail.pdfDownloadUrl || detail.pdfUrl);
  const openPdf = async () => {
    setPdfMsg("");
    // 서버가 저장용 주소(파일로 내려받는 주소)를 주면 새 창 없이 이 화면에서 바로 저장한다
    if (detail?.pdfDownloadUrl) {
      try {
        const url = await freshPdfUrl(selected.id);
        if (url && /^https?:\/\//i.test(url) && /response-content-disposition=attachment/i.test(url)) {
          // 지금 탭을 이동시키지 않고 숨은 프레임으로 받는다(S3가 403·404를 내도 이 화면은 그대로 남는다)
          const frame = document.createElement("iframe");
          frame.style.display = "none";
          frame.src = url;
          document.body.append(frame);
          setTimeout(() => frame.remove(), 60000);
          return;
        }
      } catch {
        setPdfMsg("PDF 주소를 새로 받지 못했어요. 네트워크를 확인하고 다시 시도해 주세요.");
        return;
      }
      // 저장용 주소가 아니면(pdfUrl로 대체된 경우 등) 아래 새 창 열기로 넘어간다
    }
    // 비동기 호출 뒤에는 팝업이 막힐 수 있어서 창을 먼저 열어 둔다
    const win = window.open("", "_blank");
    if (!win) {
      setPdfMsg("팝업이 막혀 있어요. 브라우저의 팝업 차단을 풀고 다시 눌러 주세요.");
      return;
    }
    try {
      const url = await freshPdfUrl(selected.id);
      if (url && /^https?:\/\//i.test(url)) {
        win.opener = null;
        win.location.href = url;
        return;
      }
      win.close();
      setPdfMsg("PDF를 아직 열 수 없어요. 잠시 후 다시 시도해 주세요.");
    } catch {
      win.close();
      setPdfMsg("PDF 주소를 새로 받지 못했어요. 네트워크를 확인하고 다시 시도해 주세요.");
    }
  };
  return (
    <>
      <h1 className="visually-hidden">받은 소식</h1>
      <div className="report-reader">
        <div className="report-edition-tools">
          <section className="card" aria-label="받은 소식" style={{ padding: "20px 8px 8px", borderRadius: 0 }}>
            <header style={{ display: "flex", alignItems: "baseline", gap: 8, padding: "0 12px" }}>
              <h2 style={{ margin: 0, fontSize: 20 }}>받은 소식</h2>
              <span style={{ color: "#535f73", fontSize: 13 }}>{total.all}건</span>
              {selected && (
                <button
                  type="button"
                  title={pdfReady ? "PDF로 저장" : "PDF 준비 중"}
                  aria-label={pdfReady ? "열려 있는 리포트를 PDF로 저장" : "PDF 준비 중"}
                  disabled={!pdfReady}
                  onClick={openPdf}
                  style={{
                    marginLeft: "auto",
                    alignSelf: "center",
                    width: 32,
                    height: 32,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    padding: 0,
                    cursor: pdfReady ? "pointer" : "not-allowed",
                    opacity: pdfReady ? 1 : 0.45,
                    border: "1px solid var(--sir-line)",
                    borderRadius: 6,
                    background: "#fff",
                    color: "var(--sir-ink)",
                  }}
                >
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 3v12" />
                    <path d="m7 11 5 5 5-5" />
                    <path d="M4 20h16" />
                  </svg>
                </button>
              )}
            </header>
            {pdfMsg && (
              <p role="status" style={{ margin: "8px 12px 0", color: "#b42318", fontSize: 13 }}>
                {pdfMsg}
              </p>
            )}
            <div role="group" aria-label="리포트 종류" style={{ display: admin ? "none" : "flex", gap: 6, flexWrap: "wrap", padding: "14px 12px 12px" }}>
              {chips.map(([id, name]) => (
                <button
                  key={id}
                  type="button"
                  aria-pressed={filter === id}
                  onClick={() => setFilter(id)}
                  style={{
                    font: "inherit",
                    fontSize: 13,
                    fontWeight: 650,
                    cursor: "pointer",
                    padding: "5px 12px",
                    borderRadius: 999,
                    border: "1px solid " + (filter === id ? "var(--sir-deep)" : "var(--sir-line)"),
                    background: filter === id ? "var(--sir-deep)" : "#fff",
                    color: filter === id ? "#fff" : "var(--sir-ink)",
                  }}
                >
                  {name} {total[id]}
                </button>
              ))}
            </div>
            {list.status === "loading" && !rows.length && (
              <p style={{ margin: 0, padding: "18px 12px", color: "#535f73" }} role="status">받은 소식을 불러오는 중입니다.</p>
            )}
            {list.status === "error" && (
              <p style={{ margin: 0, padding: "18px 12px", color: "#535f73" }} role="alert">
                받은 소식을 불러오지 못했습니다.{" "}
                <button type="button" onClick={() => ensureList(true)} style={{ font: "inherit", textDecoration: "underline", background: "none", border: 0, cursor: "pointer", color: "inherit" }}>
                  다시 시도
                </button>
              </p>
            )}
            {list.status === "ok" && !visible.length && (
              <p style={{ margin: 0, padding: "18px 12px", color: "#535f73" }}>받은 소식이 없습니다.</p>
            )}
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {pageRows.map((item) => {
                const active = item.id === selected?.id;
                return (
                  <li key={item.id} style={{ borderTop: line }}>
                    <button
                      type="button"
                      aria-current={active ? "true" : undefined}
                      onClick={() => setSelectedId(item.id)}
                      style={{
                        display: "block",
                        width: "100%",
                        textAlign: "left",
                        font: "inherit",
                        cursor: "pointer",
                        border: 0,
                        borderRadius: 0,
                        padding: "11px 12px",
                        background: active ? "#edf1f7" : "transparent",
                        color: "var(--sir-ink)",
                      }}
                    >
                      <span style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
                        {unread(item) && <i aria-label="안 읽음" style={{ width: 7, height: 7, borderRadius: "50%", background: "var(--sir-accent)", alignSelf: "center" }} />}
                        <small style={{ color: "#536075" }}>{dotted(item.date)}</small>
                        <small style={{ color: item.kind === "daily" ? "#536075" : "var(--sir-accent)", fontWeight: 650 }}>
                          {item.kind === "daily" ? "데일리" : "내 담당"}
                        </small>
                      </span>
                      <strong style={{ display: "block", marginTop: 3, fontSize: 15, lineHeight: 1.45, fontWeight: unread(item) ? 700 : 400 }}>
                        {item.title}
                      </strong>
                    </button>
                  </li>
                );
              })}
            </ul>
            {list.status === "ok" && pageCount > 1 && (
              <nav aria-label="받은 소식 쪽 이동" style={{ display: "flex", justifyContent: "center", alignItems: "center", gap: 4, padding: "14px 8px 6px", borderTop: line }}>
                <button type="button" aria-label="이전 쪽" disabled={curPage === 1} onClick={() => setPage(curPage - 1)} style={pagerBtn(false, curPage === 1)}>
                  ‹
                </button>
                {pageNumbers.map((n) => (
                  <button key={n} type="button" aria-label={`${n}쪽`} aria-current={n === curPage ? "page" : undefined} onClick={() => setPage(n)} style={pagerBtn(n === curPage, false)}>
                    {n}
                  </button>
                ))}
                <button type="button" aria-label="다음 쪽" disabled={curPage === pageCount} onClick={() => setPage(curPage + 1)} style={pagerBtn(false, curPage === pageCount)}>
                  ›
                </button>
              </nav>
            )}
            {list.status === "ok" && curPage === pageCount && list.total > list.items.length && (
              <div style={{ padding: "12px", textAlign: "center" }}>
                {list.moreFailed && <p role="alert" style={{ margin: "0 0 8px", color: "#b42318", fontSize: 13 }}>더 불러오지 못했습니다.</p>}
                <button type="button" className="button" disabled={list.loadingMore} onClick={loadMoreList}>
                  {list.loadingMore ? "불러오는 중…" : `더 보기 (${list.total - list.items.length}건 남음)`}
                </button>
              </div>
            )}
          </section>
        </div>
        <div className="report-paper">
          {detail?.status === "ok" && (hasBodyText(detail.view) || !detail.pdfUrl ? (
            <ReportView view={detail.view} />
          ) : (
            // 서버가 본문 텍스트 없이 PDF 주소만 주면 PDF를 화면 안에서 바로 보여 준다
            // 툴바·썸네일 칸을 닫고 페이지를 폭에 맞춘다(# 뒤 값은 서버로 가지 않아 서명 주소에 영향 없음). 저장은 목록 위 PDF 저장 버튼으로 한다
            <PdfFrame
              key={selected.id}
              src={`${detail.pdfUrl}#toolbar=0&navpanes=0&view=FitH`}
              fresh={Date.now() - detail.at < ((detail.pdfExpiresIn || 600) - 30) * 1000}
            />
          ))}
          {!selected && list.status === "ok" && list.total > 0 && <Notice title="받은 소식이 없습니다">새 리포트가 발송되면 여기에서 볼 수 있어요.</Notice>}
          {detail?.status === "loading" && <Notice title="리포트를 불러오는 중입니다" />}
          {selected && !detail && <Notice title="리포트를 불러오는 중입니다" />}
          {detail?.status === "error" && (
            <Notice
              title={detail.code === 404 ? "열 수 없는 메일입니다" : "리포트를 불러오지 못했습니다"}
              action={
                detail.code === 404 ? null : (
                  <button type="button" className="button" style={{ marginTop: 14 }} onClick={() => ensureDetail(selected.id, true)}>
                    다시 시도
                  </button>
                )
              }
            >
              {detail.code === 404 ? "삭제되었거나 내 메일이 아닙니다." : "잠시 뒤 다시 시도해 주세요."}
            </Notice>
          )}
        </div>
      </div>
    </>
  );
}
