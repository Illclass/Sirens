import { useRef, useState } from "react";
import { mappings } from "../features/session.js";

// 발송 API가 나오기 전까지 보여 주는 샘플 화면입니다. 서버 호출은 없습니다.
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

export default function DispatchStatus() {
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
        샘플 데이터입니다. 발송 API가 연결되면 실제 결과로 바뀝니다.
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
