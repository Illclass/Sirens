import { useEffect, useRef, useState } from "react";
import { mappings } from "../features/session.js";
import { fetchAdminReport, fetchReportMailRecipients, fetchReportMails } from "../api/adminMails";
import { customSample } from "../data/inboxSamples.js";
import { serverReportView } from "../features/reportView.js";
import ReportView from "./ReportView";

// 데모 모드(VITE_DEMO_LOGIN=true)에서 보여 주는 샘플 화면입니다. 서버 호출은 없습니다.
const total = {
  title: "전체 메일 · 이번 주 안전보건 소식",
  sentAt: "2026.11.26 08:00 발송",
  recipients: 1000,
  success: 987,
  failed: 13,
  reasons: ["수신 주소 오류 8건", "수신함 용량 초과 3건", "일시적 서버 응답 지연 2건"],
};
// M1~M7은 각각 담당자 한 명에게 가는 리포트입니다. readAt은 담당자가 메일을 확인한 시각(열람), 비어 있으면 아직 읽지 않음
const samples = [
  { id: "M1", title: "경영계획·KPI 소식 리포트", readAt: "11.26 09:12" },
  { id: "M2", title: "정책·감독 동향 리포트", readAt: "11.26 08:47" },
  { id: "M3", title: "협력업체·보호구 리포트", readAt: "" },
  { id: "M4", title: "법정 선임·협의체 리포트", readAt: "11.26 10:30" },
  { id: "M5", title: "위험성평가·중대재해 리포트", readAt: "11.26 08:55" },
  { id: "M6", title: "안전보건 AI·DX 리포트", readAt: "" },
  { id: "M7", title: "그룹 SHE·벤치마킹 리포트", readAt: "11.26 13:05" },
];
const SAMPLE_PDF = "/documents/SIRENS-report-2026-11-26.pdf";
const line = "1px solid var(--sir-line)";
const failButton = {
  font: "inherit",
  fontSize: 14,
  fontWeight: 650,
  color: "var(--sir-risk)",
  background: "transparent",
  border: "1px solid var(--sir-risk)",
  borderRadius: 999,
  padding: "4px 14px",
  cursor: "pointer",
};


const iconButton = {
  width: 32,
  height: 32,
  display: "inline-flex",
  alignItems: "center",
  justifyContent: "center",
  padding: 0,
  border: "1px solid var(--sir-line)",
  borderRadius: 6,
  background: "#fff",
  color: "var(--sir-ink)",
};
// 본문 텍스트(종합 분석·분석 항목 등)가 하나라도 있는지. 없으면 PDF로 보여 준다.
const hasBodyText = (view) =>
  !!(view && (view.headline || view.lead || view.sections?.length || view.otherSections?.length));
// 팝업 바깥(어두운 배경)을 누르면 닫는다. 안쪽 여백은 닫지 않도록 좌표로 구분한다
function closeOnBackdrop(e) {
  const r = e.currentTarget.getBoundingClientRect();
  const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
  if (!inside) e.currentTarget.close();
}
function DownloadIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3v12" />
      <path d="m7 11 5 5 5-5" />
      <path d="M4 20h16" />
    </svg>
  );
}
// 열람 여부(네이버 메일처럼): 열었으면 열린 편지 아이콘과 연 시각, 아직이면 "읽지않음".
// readAt이 undefined면 서버에 정보가 없다는 뜻이라 "-"로 둔다.
// label이 있으면 그 문구를 그대로 보여 준다(실패·발송 중·"1/2명 열람" 등)
function ReadState({ readAt, label }) {
  if (label)
    return (
      <span style={{ color: "var(--sir-ink)", fontSize: 14, whiteSpace: "nowrap", flexShrink: 0 }}>{label}</span>
    );
  if (readAt === undefined)
    return (
      <span style={{ color: "var(--sir-muted)", fontSize: 14, whiteSpace: "nowrap", flexShrink: 0 }} title="열람 정보는 서버에서 받아오면 표시됩니다">
        -
      </span>
    );
  return readAt ? (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8, fontSize: 14, color: "var(--sir-muted)", whiteSpace: "nowrap", flexShrink: 0 }} title="열람">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#8a93c9" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" role="img" aria-label="열람">
        <path d="M21 9 12 3 3 9v10a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2z" />
        <path d="m3 9 9 6 9-6" />
      </svg>
      {readAt}
    </span>
  ) : (
    <span style={{ color: "var(--sir-ink)", fontSize: 14, whiteSpace: "nowrap", flexShrink: 0 }}>읽지않음</span>
  );
}
// 서버가 준 시각(+09:00)을 "11.26 09:12" 모양으로 바꾼다
function shortTime(value) {
  const match = /^\d{4}-(\d{2})-(\d{2})[T ](\d{2}:\d{2})/.exec(String(value || ""));
  return match ? `${match[1]}.${match[2]} ${match[3]}` : String(value || "");
}
// 분야별 한 줄에 보일 열람 상태. 담당자별 리포트는 성공·실패를 따지지 않고 열람 여부만 보여 주며(요사정),
// 실패율·사유는 일일 브리핑에서만 다룬다. 열람 정보가 없으면 undefined("-")
function readSummary(report) {
  if (!report) return {};
  if (!report.sentCount) {
    // 발송 성공이 0건이면 열람 여부는 따질 수 없다. 실패·진행 중이면 그 상태를 보여 주고, 아니면 "-"
    if (report.failedCount) return { label: `발송 실패 ${report.failedCount}건` };
    if (report.pendingCount) return { label: "발송 중" };
    return {};
  }
  if (report.readCount === undefined) return {};
  if (report.sentCount > 1) return report.readCount ? { label: `${report.readCount}/${report.sentCount}명 열람` } : { readAt: null };
  return { readAt: report.lastReadAt ? shortTime(report.lastReadAt) : null };
}
// 담당 분야별 리포트 한 줄. 줄을 누르면 리포트가 팝업으로 열리고, PDF 다운로드는 팝업 안에서 한다.
function ReportRow({ code, title, sub, readAt, readLabel, ready, onOpen, failedCount, onFailures }) {
  const notReady = "리포트를 여는 연결이 준비되면 사용할 수 있어요";
  return (
    <li style={{ display: "flex", alignItems: "center", gap: 16, padding: "10px 0", borderTop: line }}>
      <strong style={{ width: 36, color: "var(--sir-accent)" }}>{code}</strong>
      <button
        type="button"
        disabled={!ready}
        onClick={onOpen}
        title={ready ? "리포트 보기" : notReady}
        style={{ flex: 1, minWidth: 0, textAlign: "left", font: "inherit", color: "inherit", background: "none", border: 0, padding: "6px 0", cursor: ready ? "pointer" : "default" }}
      >
        <div style={{ fontSize: 15 }}>{title}</div>
        <small style={{ color: "var(--sir-muted)" }}>{sub}</small>
      </button>
      {failedCount && onFailures ? (
        <button type="button" style={failButton} onClick={onFailures}>
          실패 {failedCount.toLocaleString()}명
        </button>
      ) : null}
      <ReadState readAt={readAt} label={readLabel} />
    </li>
  );
}
// 리포트 본문 팝업 (사이렌 원본 이미지 크게 보기처럼 화면 위에 열린다)
function ReportDialog({ dialogRef, report, onDownload }) {
  // 샘플(데모)은 상태 없이 내려받고, 서버는 리포트가 열리고 PDF 주소가 있을 때만 받을 수 있다
  const canDownload = report ? (report.status === undefined || (report.status === "ok" && !!(report.pdfDownloadUrl || report.pdfUrl))) : false;
  return (
    <dialog
      ref={dialogRef}
      className="dispatch-dialog"
      aria-label="리포트 보기"
      onClick={(e) => e.target === dialogRef.current && dialogRef.current.close()}
      style={{ border: 0, borderRadius: 12, padding: 0, width: "min(980px, 94vw)", maxHeight: "92vh", color: "var(--sir-ink)", overflow: "auto" }}
    >
      <header style={{ position: "sticky", top: 0, zIndex: 2, display: "flex", alignItems: "center", gap: 12, padding: "14px 20px", background: "#fff", borderBottom: line }}>
        <strong style={{ flex: 1, minWidth: 0, fontSize: 16 }}>{report ? `${report.code} ${report.title}` : ""}</strong>
        <button
          type="button"
          onClick={onDownload}
          disabled={!canDownload}
          title={canDownload ? "PDF 다운로드" : "다운로드할 PDF가 없습니다"}
          aria-label="PDF 다운로드"
          style={{ ...iconButton, cursor: canDownload ? "pointer" : "not-allowed", opacity: canDownload ? 1 : 0.4 }}
        >
          <DownloadIcon />
        </button>
        <button
          type="button"
          onClick={() => dialogRef.current?.close()}
          style={{ font: "inherit", fontWeight: 650, color: "#fff", background: "var(--sir-deep)", border: 0, borderRadius: 8, padding: "8px 18px", cursor: "pointer" }}
        >
          닫기
        </button>
      </header>
      <div style={{ padding: 20 }}>
        {report?.status === "loading" ? <p role="status">불러오는 중입니다.</p> : null}
        {report?.status === "error" ? <p role="alert">{report.message}</p> : null}
        {report?.view && (hasBodyText(report.view) || !report.pdfUrl) ? <ReportView view={report.view} /> : null}
        {report?.view && !hasBodyText(report.view) && report.pdfUrl ? (
          // 서버가 본문 텍스트 없이 PDF 주소만 주면 PDF를 팝업 안에서 바로 보여 준다
          // 툴바·썸네일 칸을 닫고 페이지를 폭에 맞춘다(# 뒤 값은 서버로 가지 않아 서명 주소에 영향 없음). 저장은 팝업 위 다운로드 버튼으로 한다
          <iframe title="리포트 PDF" src={`${report.pdfUrl}#toolbar=0&navpanes=0&view=FitH`} style={{ display: "block", width: "100%", height: "70vh", border: 0 }} />
        ) : null}
      </div>
    </dialog>
  );
}

function SampleDispatch() {
  const dialog = useRef(null);
  const reportDialog = useRef(null);
  const [popup, setPopup] = useState({ title: "", reasons: [] });
  const [opened, setOpened] = useState(null);
  const rate = ((total.success / total.recipients) * 100).toFixed(1);
  function openReasons(title, reasons) {
    setPopup({ title, reasons });
    if (!dialog.current?.open) dialog.current?.showModal();
  }
  function openReport(item, mapping) {
    // 샘플에는 맞춤 리포트가 한 종류뿐이라, 분야 이름만 바꿔 같은 본문을 보여 준다
    setOpened({ code: item.id, title: item.title, view: { ...customSample, domain: { code: item.id, name: mapping?.name || customSample.domain.name } } });
    if (!reportDialog.current?.open) reportDialog.current?.showModal();
  }
  function downloadSample(item) {
    const link = document.createElement("a");
    link.href = SAMPLE_PDF;
    link.download = `SIRENS-${item.id}-report-2026-11-26.pdf`;
    document.body.append(link);
    link.click();
    link.remove();
  }
  return (
    <section aria-label="발송 현황" style={{ maxWidth: 960, margin: "0 auto", padding: "32px 0 64px" }}>
      <h2 style={{ margin: 0, fontSize: 22 }}>발송 현황</h2>
      <p style={{ margin: "6px 0 28px", color: "var(--sir-muted)", fontSize: 14 }}>
        샘플 데이터입니다. 데모 모드에서는 서버 결과를 보여 주지 않습니다.
      </p>

      <div style={{ borderTop: line, padding: "20px 0 28px" }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <strong style={{ fontSize: 16 }}>{total.title}</strong>
          <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>{total.sentAt}</span>
        </div>
        <div style={{ display: "flex", alignItems: "flex-end", gap: 40, margin: "18px 0 0", flexWrap: "wrap" }}>
          <div>
            <small style={{ color: "var(--sir-muted)" }}>수신자</small>
            <div style={{ fontSize: 30, fontWeight: 700 }}>{total.recipients.toLocaleString()}명</div>
          </div>
          <div>
            <small style={{ color: "var(--sir-muted)" }}>성공</small>
            <div style={{ fontSize: 30, fontWeight: 700 }}>{total.success}명</div>
          </div>
          <div>
            <small style={{ color: "var(--sir-muted)" }}>성공률</small>
            <div style={{ fontSize: 30, fontWeight: 700 }}>{rate}%</div>
          </div>
          <button type="button" style={{ ...failButton, marginBottom: 6 }} onClick={() => openReasons(total.title, total.reasons)}>
            실패 {total.failed}명
          </button>
        </div>
      </div>

      <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>담당자별 리포트</h3>
      <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {samples.map((item) => {
          const mapping = mappings.find((m) => m.id === item.id);
          return (
            <ReportRow
              key={item.id}
              code={item.id}
              title={item.title}
              sub={mapping?.name}
              readAt={item.readAt}
              ready
              onOpen={() => openReport(item, mapping)}
            />
          );
        })}
      </ul>

      <ReportDialog dialogRef={reportDialog} report={opened} onDownload={() => opened && downloadSample({ id: opened.code })} />

      <dialog
        ref={dialog}
        className="dispatch-dialog"
        aria-label="실패 사유"
        onClick={closeOnBackdrop}
        style={{ border: 0, borderRadius: 12, padding: 28, width: "min(440px, 90vw)", color: "var(--sir-ink)" }}
      >
        <h3 style={{ margin: "0 0 4px", fontSize: 18 }}>실패 사유</h3>
        <p style={{ margin: "0 0 16px", color: "var(--sir-muted)", fontSize: 14 }}>{popup.title}</p>
        <ul style={{ margin: 0, paddingLeft: 20, lineHeight: 1.8 }}>
          {popup.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
        <div style={{ textAlign: "right", marginTop: 20 }}>
          <button
            type="button"
            onClick={() => dialog.current?.close()}
            style={{ font: "inherit", fontWeight: 650, color: "#fff", background: "var(--sir-deep)", border: 0, borderRadius: 8, padding: "8px 20px", cursor: "pointer" }}
          >
            닫기
          </button>
        </div>
      </dialog>
    </section>
  );
}

const DEMO = import.meta.env.VITE_DEMO_LOGIN === "true";

function errorText(error) {
  const status = error?.response?.status;
  if (status === 403) return "기획담당자 계정만 볼 수 있습니다.";
  if (status === 401) return "로그인이 만료되었습니다. 다시 로그인해 주세요.";
  if (status === 400) return "날짜 형식이 올바르지 않습니다.";
  return "발송 현황을 불러오지 못했습니다.";
}
// 실패 사유 팝업(ADMIN-02)용 문구: 날짜 파라미터가 없으니 400은 날짜 오류가 아닙니다
function popupErrorText(error, fallback = "실패 사유를 불러오지 못했습니다.") {
  const status = error?.response?.status;
  if (status === 403) return "기획담당자 계정만 볼 수 있습니다.";
  if (status === 401) return "로그인이 만료되었습니다. 다시 로그인해 주세요.";
  if (status === 404) return "해당 리포트의 발송 내역을 찾을 수 없습니다.";
  return fallback;
}

function sentTime(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(iso || "");
  return m ? `${m[1]}.${m[2]}.${m[3]} ${m[4]}:${m[5]} 발송` : "";
}
// 성공률 = 성공 ÷ (성공 + 실패). 진행 중은 빼고, 분모가 0이면 "-"
function successRate(report) {
  const base = report.sentCount + report.failedCount;
  return base ? ((report.sentCount / base) * 100).toFixed(1) + "%" : "-";
}

function ServerDispatch() {
  const dialog = useRef(null);
  const reportDialog = useRef(null);
  const reportTicket = useRef(0);
  const ticket = useRef(0);
  const [opened, setOpened] = useState(null);
  const [date, setDate] = useState("");
  const [retry, setRetry] = useState(0);
  const [load, setLoad] = useState({ status: "loading" });
  const [popup, setPopup] = useState({ title: "", status: "idle", items: [], total: 0 });

  useEffect(() => {
    let alive = true;
    setLoad((prev) => (prev.reports ? { ...prev, status: "loading", refreshing: true } : { status: "loading" }));
    fetchReportMails(date || undefined)
      .then((data) => {
        if (!data) throw new Error("empty response");
        if (alive) setLoad({ status: "ok", date: data.date, reports: data.reports || [] });
      })
      .catch((error) => alive && setLoad({ status: "error", message: errorText(error) }));
    return () => {
      alive = false;
    };
  }, [date, retry]);

  async function openFailures(report) {
    const mine = ++ticket.current;
    setPopup({ title: report.title, status: "loading", items: [], total: 0 });
    if (!dialog.current?.open) dialog.current?.showModal();
    try {
      const data = await fetchReportMailRecipients(report.reportId, { status: "FAILED", size: 100 });
      if (mine === ticket.current)
        setPopup({ title: report.title, status: "ok", items: data.items || [], total: data.totalElements || 0 });
    } catch (error) {
      if (mine === ticket.current)
        setPopup({ title: report.title, status: "error", items: [], total: 0, message: popupErrorText(error) });
    }
  }

  // ADMIN-03: 수신자에게 간 분야별 리포트를 팝업으로 연다
  async function openReport(report) {
    const mine = ++reportTicket.current;
    const base = { code: report.domainCode, title: report.title, reportId: report.reportId };
    setOpened({ ...base, status: "loading" });
    if (!reportDialog.current?.open) reportDialog.current?.showModal();
    try {
      const data = await fetchAdminReport(report.reportId);
      if (mine !== reportTicket.current) return;
      setOpened({
        ...base,
        status: "ok",
        view: serverReportView(data),
        pdfUrl: data.pdfUrl || null,
        pdfDownloadUrl: data.pdfDownloadUrl || null,
        expiresIn: data.pdfExpiresIn || 600,
        at: Date.now(),
      });
    } catch (error) {
      if (mine !== reportTicket.current) return;
      setOpened({ ...base, status: "error", message: popupErrorText(error, "리포트를 불러오지 못했습니다.") });
    }
  }
  // PDF 주소는 10분 정도만 유효해서, 오래 열어 둔 팝업이면 새 주소를 받아 연다
  async function downloadReport() {
    if (!opened || opened.status !== "ok") return;
    // 비동기 호출 뒤에는 팝업이 막힐 수 있어서 창을 먼저 열어 둔다
    const win = window.open("", "_blank");
    if (!win) return;
    try {
      let url = opened.pdfDownloadUrl || opened.pdfUrl;
      if (Date.now() - (opened.at || 0) >= ((opened.expiresIn || 600) - 30) * 1000) {
        const data = await fetchAdminReport(opened.reportId);
        url = data.pdfDownloadUrl || data.pdfUrl;
        setOpened((prev) =>
          prev && prev.reportId === opened.reportId
            ? { ...prev, pdfUrl: data.pdfUrl || null, pdfDownloadUrl: data.pdfDownloadUrl || null, expiresIn: data.pdfExpiresIn || 600, at: Date.now() }
            : prev,
        );
      }
      if (url && /^https?:\/\//i.test(url)) {
        win.opener = null;
        win.location.href = url;
        return;
      }
      win.close();
    } catch {
      win.close();
    }
  }

  const hasData = load.status === "ok" || Boolean(load.refreshing);
  const reports = hasData ? load.reports || [] : [];
  const daily = reports.find((r) => r.reportType === "DAILY");
  const custom = new Map(reports.filter((r) => r.reportType === "CUSTOM" && r.domainCode).map((r) => [r.domainCode, r]));
  // M1~M7을 항상 보여 주고, 그날 리포트가 없는 분야는 "리포트 없음"으로 채웁니다
  const codes = [...new Set([...mappings.map((m) => m.id), ...custom.keys()])];
  // 그날 발송된 리포트가 하나도 없으면 빈 줄을 늘어놓지 않고 안내 한 줄만 보여 준다
  const empty = hasData && !daily && !custom.size;

  return (
    <section aria-label="발송 현황" style={{ maxWidth: 960, margin: "0 auto", padding: "32px 0 64px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ margin: 0, fontSize: 22 }}>발송 현황</h2>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, color: "var(--sir-muted)" }}>
          리포트 날짜
          <input
            type="date"
            value={date || (hasData ? load.date || "" : "")}
            onChange={(event) => setDate(event.target.value)}
            style={{ font: "inherit", padding: "4px 8px", border: line, borderRadius: 8 }}
          />
          {date ? (
            <button type="button" onClick={() => setDate("")} style={{ ...failButton, color: "var(--sir-ink)", borderColor: "var(--sir-line)" }}>
              최신
            </button>
          ) : null}
        </label>
      </div>
      <p style={{ margin: "6px 0 28px", color: "var(--sir-muted)", fontSize: 14 }}>
        정기 리포트 메일의 발송 결과입니다.
      </p>

      {load.status === "loading" && !load.refreshing ? <p role="status">불러오는 중입니다.</p> : null}
      {load.status === "error" ? (
        <p role="alert">
          {load.message}{" "}
          <button type="button" style={failButton} onClick={() => setRetry((n) => n + 1)}>
            다시 시도
          </button>
        </p>
      ) : null}

      {hasData ? (
        <div
          aria-busy={load.refreshing || undefined}
          style={load.refreshing ? { opacity: 0.6, transition: "opacity 120ms ease" } : undefined}
        >
          {empty ? (
            <p style={{ borderTop: line, padding: "20px 0", color: "var(--sir-muted)" }}>{load.date}에 발송된 리포트가 없습니다.</p>
          ) : (
            <>
              {daily ? (
                <div style={{ borderTop: line, padding: "20px 0 28px" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
                    <strong style={{ fontSize: 16 }}>{daily.title}</strong>
                    <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>{sentTime(daily.lastSentAt)}</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "flex-end", gap: 40, margin: "18px 0 0", flexWrap: "wrap" }}>
                    <div>
                      <small style={{ color: "var(--sir-muted)" }}>수신자</small>
                      <div style={{ fontSize: 30, fontWeight: 700 }}>{daily.totalCount.toLocaleString()}명</div>
                    </div>
                    <div>
                      <small style={{ color: "var(--sir-muted)" }}>성공</small>
                      <div style={{ fontSize: 30, fontWeight: 700 }}>{daily.sentCount.toLocaleString()}명</div>
                    </div>
                    <div>
                      <small style={{ color: "var(--sir-muted)" }}>성공률</small>
                      <div style={{ fontSize: 30, fontWeight: 700 }}>{successRate(daily)}</div>
                    </div>
                    {daily.pendingCount ? (
                      <div>
                        <small style={{ color: "var(--sir-muted)" }}>진행 중</small>
                        <div style={{ fontSize: 30, fontWeight: 700 }}>{daily.pendingCount.toLocaleString()}명</div>
                      </div>
                    ) : null}
                    {daily.failedCount ? (
                      <button type="button" style={{ ...failButton, marginBottom: 6 }} onClick={() => openFailures(daily)}>
                        실패 {daily.failedCount.toLocaleString()}명
                      </button>
                    ) : (
                      <span style={{ color: "var(--sir-muted)", fontSize: 14, marginBottom: 8 }}>실패 없음</span>
                    )}
                  </div>
                </div>
              ) : (
                <p style={{ borderTop: line, padding: "20px 0", color: "var(--sir-muted)" }}>
                  {load.date}에 발송된 전체 리포트가 없습니다.
                </p>
              )}

              <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>담당 분야별 리포트</h3>
              <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
                {codes.map((code) => {
                  const report = custom.get(code);
                  const mapping = mappings.find((m) => m.id === code);
                  // 열람 정보는 서버가 보내 주면 표시하고, 줄을 누르면 그 분야 리포트를 연다(ADMIN-03)
                  const read = readSummary(report);
                  return (
                    <ReportRow
                      key={code}
                      code={code}
                      title={report ? report.title : "리포트 없음"}
                      sub={report?.domainName || mapping?.name}
                      readAt={read.readAt}
                      readLabel={read.label}
                      ready={!!report}
                      onOpen={() => report && openReport(report)}
                      failedCount={report?.failedCount}
                      onFailures={() => report && openFailures(report)}
                    />
                  );
                })}
              </ul>
            </>
          )}
        </div>
      ) : null}

      <ReportDialog dialogRef={reportDialog} report={opened} onDownload={downloadReport} />

      <dialog
        ref={dialog}
        className="dispatch-dialog"
        aria-label="실패 사유"
        onClick={closeOnBackdrop}
        style={{ border: 0, borderRadius: 12, padding: 28, width: "min(480px, 90vw)", color: "var(--sir-ink)" }}
      >
        <h3 style={{ margin: "0 0 4px", fontSize: 18 }}>실패 사유</h3>
        <p style={{ margin: "0 0 16px", color: "var(--sir-muted)", fontSize: 14 }}>{popup.title}</p>
        {popup.status === "loading" ? <p role="status">불러오는 중입니다.</p> : null}
        {popup.status === "error" ? <p role="alert">{popup.message}</p> : null}
        {popup.status === "ok" && !popup.items.length ? <p>실패한 수신자가 없습니다.</p> : null}
        {popup.items.length ? (
          <ul style={{ margin: 0, paddingLeft: 0, listStyle: "none", maxHeight: "50vh", overflowY: "auto" }}>
            {popup.items.map((item) => (
              <li key={item.notificationId} style={{ padding: "10px 0", borderTop: line }}>
                <strong>{item.userName}</strong> <small style={{ color: "var(--sir-muted)" }}>{item.userEmail}</small>
                <div style={{ fontSize: 14, lineHeight: 1.6 }}>{item.emailLastError || "사유가 기록되지 않았습니다."}</div>
              </li>
            ))}
          </ul>
        ) : null}
        {popup.status === "ok" && popup.total > popup.items.length ? (
          <p style={{ color: "var(--sir-muted)", fontSize: 14 }}>외 {popup.total - popup.items.length}명</p>
        ) : null}
        <div style={{ textAlign: "right", marginTop: 20 }}>
          <button
            type="button"
            onClick={() => dialog.current?.close()}
            style={{ font: "inherit", fontWeight: 650, color: "#fff", background: "var(--sir-deep)", border: 0, borderRadius: 8, padding: "8px 20px", cursor: "pointer" }}
          >
            닫기
          </button>
        </div>
      </dialog>
    </section>
  );
}

export default function DispatchStatus() {
  return DEMO ? <SampleDispatch /> : <ServerDispatch />;
}
