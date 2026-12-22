import { officialQuarters } from "../data/statistics";
import { periodKey } from "../features/statistics";
import { getStats, isServerStats } from "../features/statsApi";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 재해 통계 박스 어디를 눌러도 재해 통계 화면으로 이동한다.
function goStats() {
  state.page = "stats";
  render();
}

function goStatsKey(e) {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    goStats();
  }
}

export function StatsSummary() {
  // 서버 모드: 통계 화면에서 고른 기간(없으면 서버가 고른 가장 최근 기간)을 불러온다
  const res = isServerStats()
    ? getStats("") // 홈 카드는 통계 화면에서 고른 기간과 상관없이 항상 가장 최근 기간

    : { status: "ready", data: officialQuarters[periodKey] || officialQuarters["2026-3"], key: officialQuarters[periodKey] ? periodKey : "2026-3" };
  if (res.status !== "ready" || !res.data) {
    return (
      <aside
        className="stats-rail stats-rail-link"
        role="link"
        tabIndex={0}
        aria-label="재해 통계 · 재해 통계 화면으로 이동"
        onClick={goStats}
        onKeyDown={goStatsKey}
      >
        <h2>재해 통계</h2>
        <p style={{ margin: "8px 0 0", fontSize: 13 }}>
          {res.status === "loading"
            ? "불러오는 중이에요."
            : "통계를 불러오지 못했어요. 눌러서 다시 확인해 주세요."}
        </p>
      </aside>
    );
  }
  const [year, quarter] = res.key.split("-");
  const [current, previous, deaths] = res.data.total;
  const delta = current - previous;
  return (
    <aside
      className="stats-rail stats-rail-link"
      role="link"
      tabIndex={0}
      aria-label="재해 통계 요약 · 재해 통계 화면으로 이동"
      onClick={goStats}
      onKeyDown={goStatsKey}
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
