import { useEffect, useRef, useState } from "react";
import { mappings } from "../features/session.js";
import { fetchReportMailRecipients, fetchReportMails } from "../api/adminMails";

// 데모 모드(VITE_DEMO_LOGIN=true)에서 보여 주는 샘플 화면입니다. 서버 호출은 없습니다.
const total = {
  title: "전체 메일 · 이번 주 안전보건 소식",
  sentAt: "2026.11.26 08:00 발송",
  recipients: 1000,
  success: 987,
  failed: 13,
  reasons: ["수신 주소 오류 8건", "수신함 용량 초과 3건", "일시적 서버 응답 지연 2건"],
};
// M1~M7은 각각 담당자 한 명에게 가는 리포트입니다.
const samples = [
  { id: "M1", title: "경영계획·KPI 소식 리포트" },
  { id: "M2", title: "정책·감독 동향 리포트", reasons: ["수신 주소 오류: 메일이 반송되었습니다."] },
  { id: "M3", title: "협력업체·보호구 리포트" },
  { id: "M4", title: "법정 선임·협의체 리포트", reasons: ["수신함 용량 초과: 받는 사람의 메일함이 가득 찼습니다."] },
  { id: "M5", title: "위험성평가·중대재해 리포트" },
  { id: "M6", title: "안전보건 AI·DX 리포트" },
  { id: "M7", title: "그룹 SHE·벤치마킹 리포트", reasons: ["일시적 서버 응답 지연: 잠시 후 다시 발송이 필요합니다."] },
];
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

function SampleDispatch() {
  const dialog = useRef(null);
  const [popup, setPopup] = useState({ title: "", reasons: [] });
  const rate = ((total.success / total.recipients) * 100).toFixed(1);
  function openReasons(title, reasons) {
    setPopup({ title, reasons });
    dialog.current?.showModal();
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
            <li
              key={item.id}
              style={{ display: "flex", alignItems: "center", gap: 16, padding: "16px 0", borderTop: line }}
            >
              <strong style={{ width: 36, color: "var(--sir-accent)" }}>{item.id}</strong>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 15 }}>{item.title}</div>
                <small style={{ color: "var(--sir-muted)" }}>{mapping?.name}</small>
              </div>
              {item.reasons ? (
                <button type="button" style={failButton} onClick={() => openReasons(item.id + " " + item.title, item.reasons)}>
                  실패
                </button>
              ) : (
                <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>발송 성공</span>
              )}
            </li>
          );
        })}
      </ul>

      <dialog
        ref={dialog}
        aria-label="실패 사유"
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
function popupErrorText(error) {
  const status = error?.response?.status;
  if (status === 403) return "기획담당자 계정만 볼 수 있습니다.";
  if (status === 401) return "로그인이 만료되었습니다. 다시 로그인해 주세요.";
  if (status === 404) return "해당 리포트의 발송 내역을 찾을 수 없습니다.";
  return "실패 사유를 불러오지 못했습니다.";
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
  const ticket = useRef(0);
  const [date, setDate] = useState("");
  const [retry, setRetry] = useState(0);
  const [load, setLoad] = useState({ status: "loading" });
  const [popup, setPopup] = useState({ title: "", status: "idle", items: [], total: 0 });

  useEffect(() => {
    let alive = true;
    setLoad({ status: "loading" });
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

  const reports = load.status === "ok" ? load.reports : [];
  const daily = reports.find((r) => r.reportType === "DAILY");
  const custom = new Map(reports.filter((r) => r.reportType === "CUSTOM" && r.domainCode).map((r) => [r.domainCode, r]));
  // M1~M7을 항상 보여 주고, 그날 리포트가 없는 분야는 "리포트 없음"으로 채웁니다
  const codes = [...new Set([...mappings.map((m) => m.id), ...custom.keys()])];

  return (
    <section aria-label="발송 현황" style={{ maxWidth: 960, margin: "0 auto", padding: "32px 0 64px" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <h2 style={{ margin: 0, fontSize: 22 }}>발송 현황</h2>
        <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, color: "var(--sir-muted)" }}>
          리포트 날짜
          <input
            type="date"
            value={date || (load.status === "ok" ? load.date : "")}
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

      {load.status === "loading" ? <p role="status">불러오는 중입니다.</p> : null}
      {load.status === "error" ? (
        <p role="alert">
          {load.message}{" "}
          <button type="button" style={failButton} onClick={() => setRetry((n) => n + 1)}>
            다시 시도
          </button>
        </p>
      ) : null}

      {load.status === "ok" ? (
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
              return (
                <li key={code} style={{ display: "flex", alignItems: "center", gap: 16, padding: "16px 0", borderTop: line }}>
                  <strong style={{ width: 36, color: "var(--sir-accent)" }}>{code}</strong>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 15 }}>{report ? report.title : "리포트 없음"}</div>
                    <small style={{ color: "var(--sir-muted)" }}>{report?.domainName || mapping?.name}</small>
                  </div>
                  {!report ? (
                    <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>-</span>
                  ) : report.failedCount ? (
                    <button type="button" style={failButton} onClick={() => openFailures(report)}>
                      실패 {report.failedCount.toLocaleString()}명
                    </button>
                  ) : report.pendingCount ? (
                    <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>발송 중 {report.pendingCount}명</span>
                  ) : report.sentCount ? (
                    <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>발송 성공</span>
                  ) : (
                    <span style={{ color: "var(--sir-muted)", fontSize: 14 }}>발송 전</span>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      ) : null}

      <dialog
        ref={dialog}
        aria-label="실패 사유"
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
