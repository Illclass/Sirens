import { officialQuarters } from "../data/statistics";
import { periodKey } from "../features/statistics";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 재해 통계 박스 어디를 눌러도 재해 통계 화면으로 이동한다.
function goStats() {
  state.page = "stats";
  render();
}

export function StatsSummary() {
  const [year, quarter] = periodKey.split("-");
  const data = officialQuarters[periodKey];
  const [current, previous, deaths] = data.total;
  const delta = current - previous;
  return (
    <aside
      className="stats-rail stats-rail-link"
      role="link"
      tabIndex={0}
      aria-label="재해 통계 요약 · 재해 통계 화면으로 이동"
      onClick={goStats}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          goStats();
        }
      }}
    >
      <h2>재해 통계</h2>
      <span className="stats-basis">
        {year}년 1~{Number(quarter) * 3}월 누적 공식 통계
      </span>
      <strong style={{ display: "block", marginTop: 8, fontSize: 28, fontWeight: 800, lineHeight: 1.1 }}>{current}건</strong>
      <p style={{ margin: "4px 0 12px", fontSize: 13 }}>
        사망사고 ·{" "}
        {delta === 0 ? (
          "전년 동기와 동일"
        ) : (
          <>
            전년 동기 대비{" "}
            <b style={{ color: "var(--sir-accent)" }}>{delta > 0 ? "▲" : "▼"} {Math.abs(delta)}건</b>
          </>
        )}
      </p>
      <p style={{ display: "flex", justifyContent: "space-between", margin: "0 0 8px", paddingTop: 10, borderTop: "1px solid var(--sir-line)", fontSize: 13 }}>
        <span>사망자</span>
        <b>{deaths}명</b>
      </p>
    </aside>
  );
}
