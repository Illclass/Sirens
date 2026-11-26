import { officialQuarters } from "../data/statistics";
import { periodKey } from "../features/statistics";

export function StatsSummary() {
  const [year, quarter] = periodKey.split("-");
  const data = officialQuarters[periodKey];
  const [current, previous, deaths] = data.total;
  const delta = current - previous;
  const maximum = Math.max(1, current, previous);
  return (
    <aside className="stats-rail" aria-label="재해 통계 요약">
      <h2>재해 통계</h2>
      <span className="stats-basis">최신 공식 통계 · {year}년 {quarter}분기 기준</span>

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
      <button className="home-go" data-content-go="stats">
        재해 통계 보기 <span>→</span>
      </button>
    </aside>
  );
}
