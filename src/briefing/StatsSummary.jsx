import { officialQuarters } from "../data/statistics";
import { periodKey } from "../features/statistics";

export function StatsSummary() {
  const [year, quarter] = periodKey.split("-");
  const data = officialQuarters[periodKey];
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
