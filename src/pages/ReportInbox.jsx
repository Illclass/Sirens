import { useEffect, useState } from "react";
import { activeReportDay } from "../features/report";
import { canSend, state } from "../features/session.js";
import { inboxReportItems, isReportRead, markReportRead, reportDays as days } from "../features/inboxReports.js";
import { downloadPdf } from "../features/actions.js";
import { publishedReportDay } from "../features/report";
import { ReportAnalysis, ReportDigest } from "./Report";

// 받은 소식: 날짜별로 쌓이는 리포트. 샘플 데이터(reports.js)를 사용합니다.
// 화면 틀은 정보 리포트 화면(.report-reader)과 같고, 달력 자리에 목록이 들어갑니다.
// daily = 매일 1,000명이 받는 리포트, 내 담당 = 담당자별 리포트(형식 미정, 수정 중 표시)
const chips = [
  ["all", "전체"],
  ["daily", "daily"],
  ["mine", "내 담당"],
];
const line = "1px solid #d9dfe8";

export default function ReportInbox() {
  const [filter, setFilter] = useState("all");
  // 홈·마이페이지에서 특정 리포트를 눌러 들어오면 그 리포트를 먼저 연다.
  const [selectedId, setSelectedId] = useState(
    () => state.inboxSelected || "daily-" + (days.includes(activeReportDay) ? activeReportDay : days[0]),
  );
  useEffect(() => {
    state.inboxSelected = null;
  }, []);
  const person = state.demoUser?.person || "";
  // admin은 담당 분야가 없어서 daily 리포트만 받는다.
  const admin = canSend();
  const items = inboxReportItems();
  const visible = items.filter((i) => filter === "all" || i.kind === filter);
  const selected = visible.find((i) => i.id === selectedId) || visible[0];
  // 화면에 열려 있는 리포트는 읽은 것으로 본다.
  useEffect(() => {
    if (selected) markReportRead(selected.id);
  }, [selected?.id]);
  const unread = (id) => id !== selected?.id && !isReportRead(id);
  const count = (kind) => items.filter((i) => kind === "all" || i.kind === kind).length;
  return (
    <>
      <h1 className="visually-hidden">받은 소식</h1>
      <div className="report-reader">
        <div className="report-edition-tools">
          <section className="card" aria-label="받은 소식" style={{ padding: "20px 8px 8px", borderRadius: 0 }}>
            <header style={{ display: "flex", alignItems: "baseline", gap: 8, padding: "0 12px" }}>
              <h2 style={{ margin: 0, fontSize: 20 }}>받은 소식</h2>
              <span style={{ color: "#535f73", fontSize: 13 }}>{visible.length}건</span>
              {selected && (
                <button
                  type="button"
                  title="PDF 저장"
                  aria-label="열려 있는 리포트를 PDF로 저장"
                  onClick={() =>
                    downloadPdf("정보 리포트", `SIRENS-report-2026-11-${publishedReportDay(selected.day)}`)
                  }
                  style={{
                    marginLeft: "auto",
                    alignSelf: "center",
                    width: 32,
                    height: 32,
                    display: "inline-flex",
                    alignItems: "center",
                    justifyContent: "center",
                    padding: 0,
                    cursor: "pointer",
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
                  {name} {count(id)}
                </button>
              ))}
            </div>
            <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
              {visible.map((item) => {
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
                        {unread(item.id) && <i aria-label="안 읽음" style={{ width: 7, height: 7, borderRadius: "50%", background: "var(--sir-accent)", alignSelf: "center" }} />}
                        <small style={{ color: "#536075" }}>2026.11.{item.day}</small>
                        <small style={{ color: item.kind === "mine" ? "var(--sir-accent)" : "#536075", fontWeight: 650 }}>
                          {item.kind === "daily" ? "daily" : "내 담당"}
                        </small>
                      </span>
                      <strong style={{ display: "block", marginTop: 3, fontSize: 15, lineHeight: 1.45, fontWeight: unread(item.id) ? 700 : 400 }}>
                        {item.title}
                      </strong>
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        </div>
        <div className="report-paper">
          {selected?.kind === "daily" && (
            <>
              <ReportDigest day={selected.day} />
              <ReportAnalysis day={selected.day} />
            </>
          )}
          {selected?.kind === "mine" && (
            <section
              className="card"
              style={{ padding: "64px 24px", textAlign: "center", color: "var(--sir-muted)" }}
            >
              <strong style={{ display: "block", fontSize: 20, color: "var(--sir-ink)" }}>리포트 수정 중</strong>
              <p style={{ margin: "8px 0 0" }}>
                {person} 담당 리포트는 아직 구성 중입니다. 2026.11.{selected.day}
              </p>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
