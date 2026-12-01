import { officialQuarters } from "../data/statistics";
import { periodKey } from "../features/statistics";
import { getStats, isServerStats } from "../features/statsApi";
import { state } from "../features/session";
import { render } from "../features/workspace";

function goStats() {
  state.page = "stats";
  render();
}

export function AxStatsSummary() {
  // 서버 모드: 통계 화면에서 고른 기간과 상관없이 항상 가장 최근 기간을 불러온다
  const res = isServerStats()
    ? getStats("")
    : { status: "ready", data: officialQuarters[periodKey] || officialQuarters["2026-3"], key: officialQuarters[periodKey] ? periodKey : "2026-3" };
  if (res.status !== "ready" || !res.data) {
    return (
      <aside
        className="stats-rail stats-rail-link"
        role="link"
        tabIndex={0}
        aria-label="재해 통계 · 재해 통계 화면으로 이동"
        onClick={goStats}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            goStats();
          }
        }}
      >
        <h2>재해 통계</h2>
        <p style={{ margin: "8px 0 0", fontSize: 13 }}>
          {res.status === "loading" ? "불러오는 중이에요." : "통계를 불러오지 못했어요. 눌러서 다시 확인해 주세요."}
        </p>
      </aside>
    );
  }
  const data = res.data;
  const [year, quarter] = res.key.split("-");
  const [current, previous, deaths] = data.total;
  const delta = current - previous;
  const maximum = Math.max(1, current, previous);
  const ranking = [...data["유형"]].sort((a, b) => b[1] - a[1]).slice(0, 3);
  return (
    <aside className="stats-rail" aria-label="재해 통계 요약">
      <h2>재해 통계</h2>

      <p>
        {Number(year) - 1}년·{year}년 각 1~{Number(quarter) * 3}월 누적
      </p>
      <figure className="yoy-figure">
        <figcaption>{year}년 사망사고 <strong>{current}건</strong></figcaption>
        {[
          [Number(year) - 1, previous],
          [year, current],
        ].map(([label, n]) => (
          <div className="yoy-row" key={label}>
            <span>{label}</span>
            <i aria-hidden="true">
              <b style={{ width: (n / maximum) * 100 + "%" }} />
              {n < maximum && <em />}
            </i>
            <strong>{n}건</strong>
          </div>
        ))}
      </figure>
      <p>{delta === 0 ? "전년 동기와 동일" : `빗금은 전년 동기 대비 ${Math.abs(delta)}건 ${delta > 0 ? "증가" : "감소"}분`}</p>
      <p>
        사망자 <b>{deaths}명</b>
      </p>
      <h3>사고 유형 상위 3개</h3>
      <ol className="mini-types">
        {ranking.map(([kind, n]) => (
          <li key={kind}>
            <span>{kind}</span>
            <i aria-hidden="true">
              <em style={{ width: (n / (ranking[0][1] || 1)) * 100 + "%" }} />
            </i>
            <b>{n}건</b>
          </li>
        ))}
      </ol>
      <button className="home-go" data-content-go="stats">
        재해 통계 보기 <span>↗</span>
      </button>
    </aside>
  );
}
