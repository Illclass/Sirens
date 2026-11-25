import { orderedArticles } from "../features/catalog";
import { setActiveReportDay } from "../features/report";
import { canSend } from "../features/session";
import { AgentMark } from "./AgentMark";
import { Worksites } from "./Worksites";
import { cases, collectionDigest, sourceColors, issueDate } from "./issue";

function SourceLink({ article, children }) {
  if (!article?.url) return children;
  return (
    <a
      className="origin-link"
      href={article.url}
      target="_blank"
      rel="noopener noreferrer"
    >
      {children}
    </a>
  );
}
function Category({ group: { kind, count, articles, color }, maximum }) {
  const [title, description] = collectionDigest[kind];
  return (
    <section className="kind-digest" style={{ "--source-color": color }}>
      <h4>
        <span>{kind}</span>
        <i aria-hidden="true">
          <b style={{ width: (100 * count) / maximum + "%" }} />
        </i>
        <strong>{count}건</strong>
      </h4>
      <p className="digest-headline">{title}</p>
      <p>{description}</p>
      <details>
        <summary>
          {kind} 원문 {count}건 보기
        </summary>
        {articles.map((article) => {
          const point = cases.find((item) => item.id === article.id);
          return (
            <div
              key={article.id}
              className="share-source-row"
              id={"origin-" + article.id}
            >
              <SourceLink article={article}>
                {article.title}
                <span className="source-arrow" aria-hidden="true">
                  ↗
                </span>
              </SourceLink>
              {canSend() && (
                <button
                  type="button"
                  className="share-source"
                  data-sync-compose={article.id}
                  aria-label={article.title + " 공유하기"}
                >
                  공유하기
                </button>
              )}
              {point && (
                <a className="trace-link" href={"#point-" + point.id}>
                  {point.city} 분석에서 보기 ↑
                </a>
              )}
            </div>
          );
        })}
      </details>
    </section>
  );
}

function donutGradient(sectors, total) {
  let offset = 0;
  const stops = sectors
    .filter((group) => group.count)
    .map(({ count, color }, i, groups) => {
      const start = offset;
      offset += (count / total) * 100;
      const next = groups[Math.min(i + 1, groups.length - 1)].color;
      const edge = Math.min(0.22, (offset - start) / 8);
      return `white ${start}%, ${color} ${start + edge}%, color-mix(in srgb, ${color} 76%, ${next}) ${offset - edge}%, white ${offset}%`;
    });
  return total ? `conic-gradient(${stops.join(",")})` : "#dce4ef";
}

export function IssueBody() {
  const collected = orderedArticles.filter(
    (article) => article.date <= issueDate,
  );
  const sectors = Object.entries(sourceColors).map(([kind, color]) => {
    const articles = collected.filter((a) => a.kind === kind);
    return { kind, color, articles, count: articles.length };
  });
  const distribution = sectors
    .filter((group) => group.count)
    .sort((a, b) => b.count - a.count);
  const ring = donutGradient(sectors, collected.length);
  return (
    <section className="model-home">
      <div className="unified-analysis">
        <section className="gather" aria-label="비교에 사용한 수집 소식">
          <p className="gather-summary">
            수집 {collected.length}건 중 사고 직전 동작을 비교한 {cases.length}
            건
          </p>
          <div className="source-meter" hidden>
            <div className="source-lanes"></div>
            <p className="incoming-title"></p>
          </div>
          <ul hidden>
            {collected.map((article) => (
              <li
                key={article.id}
                data-kind={article.kind}
                data-article-id={article.id}
                data-chosen={cases.some((point) => point.id === article.id)}
              >
                <span>{article.title}</span>
              </li>
            ))}
          </ul>
          <section className="delivery-reason">
            <h3>이 두 사례를 고른 이유</h3>
            <table className="signal-table">
              <caption>비교 기준 · 추락 직전의 동작과 지지점</caption>
              <thead>
                <tr>
                  <th>원문에서 확인한 항목</th>
                  <th scope="col" data-case-key="53">
                    양주
                  </th>
                  <th scope="col" data-case-key="9">
                    광주
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row">사고 유형</th>
                  <td>추락</td>
                  <td>추락</td>
                </tr>
                <tr>
                  <th scope="row">직전 동작</th>
                  <td>작업대에서 철골로 이동</td>
                  <td>기대던 철판 절단</td>
                </tr>
                <tr>
                  <th scope="row">달라진 지지점</th>
                  <td>발을 디디는 곳</td>
                  <td>몸을 기대는 곳</td>
                </tr>
              </tbody>
            </table>
            <p>
              <strong>비교 결과</strong> 서로 다른 작업에서 몸을 받치던 조건이
              달라진 순간이 드러납니다.
            </p>
            <small>
              비교 범위 밖 · 영동은 끼임 사고, 월간 모음은 여러 사건을 묶은
              자료입니다.
            </small>
          </section>
        </section>
        <h2>추락 직전</h2>
        <p className="analysis-lead">
          양주에서는 <mark className="steel-term">발 디딜 곳</mark>이,
          광주에서는 <mark className="plate-term">몸을 기대던 곳</mark>이
          바뀌었습니다.
        </p>
        <figure className="trace-figure">
          <Worksites />
          <figcaption>사례 개념도 · 실제 배치와 다를 수 있습니다</figcaption>
        </figure>
        <section className="reading-notes" aria-label="사고 비교와 관련 자료">
          <p>
            <strong>사고 비교</strong>{" "}
            <span id="point-53">
              <SourceLink article={collected.find((a) => a.id === 53)}>
                양주 사고
              </SourceLink>
            </span>
            에서는 작업자가 용접을 하러 고소작업대에서 철골로 건너던 중
            추락했습니다.{" "}
            <span id="point-9">
              <SourceLink article={collected.find((a) => a.id === 9)}>
                광주 사고
              </SourceLink>
            </span>
            에서는 작업자가 기대고 있던 측면 철판의 절단이 끝나자 균형을
            잃었습니다.
          </p>
          <p>
            <strong>노동부 동향</strong> 두 사례를{" "}
            <SourceLink article={collected.find((a) => a.id === 6)}>
              근로자 참여에 관한 노동부 발표
            </SourceLink>
            와 함께 보면, ‘용접·절단’이라는 공정명만으로 알기 어려운 이동 경로와
            자세가 작업자의 설명을 통해 드러납니다.
          </p>
          <p>
            <strong>관련 법령</strong> 함께 수집된{" "}
            <SourceLink article={collected.find((a) => a.id === 3)}>
              11월 12일 시행규칙 개정안
            </SourceLink>
            은 발행일 기준 의견 수렴 단계여서, 이 자료만으로 두 사고 당시의 법적
            책임을 판단하기는 어렵습니다.
          </p>
        </section>
      </div>
      <div className="collection-nav">
        <button
          type="button"
          data-content-go="report"
          onClick={() => setActiveReportDay(Number(issueDate.slice(-2)))}
        >
          리포트 자세히 보기 →
        </button>
      </div>
      <section className="rank-collection">
        <div className="rank-heading">
          <h3>수집 소식</h3>
          <p>
            총 <strong>{collected.length}건</strong>
          </p>
        </div>
        <div className="rank-list">
          <div className="collection-abstract">
            <header className="digest-agent">
              <AgentMark />
              <div>
                <small>SIRENS Agent · 수집 자료 {collected.length}건</small>
                <h4>AI 전체 요약</h4>
              </div>
              <span className="digest-progress">3개 주제 요약 완료</span>
            </header>
            <div className="digest-copy">
              <p>
                <b>사고와 점검</b> 추락·끼임 사례는 사고 직전의 동작을, 노동부
                자료는 그 위험을 찾고 점검 뒤 개선을 확인하는 과정을 보여줍니다.
              </p>
              <p>
                <b>한파 대응</b> 최근 발표는 새벽 작업시간 조정을, 2024년 기사는
                외국인 근로자에게 예방 정보를 전달하는 방법을 다룹니다.
              </p>
              <p>
                <b>법령 변화</b> 시행령과 시행규칙 개정안 2건은 발행일 기준 의견
                수렴 단계입니다.
              </p>
            </div>
            <figure className="digest-distribution">
              <figcaption>수집 소식 구성</figcaption>
              <div className="digest-wheel" style={{ "--segments": ring }}>
                <b>
                  {collected.length}
                  <small>건</small>
                </b>
              </div>
              <ul>
                {sectors.map(({ kind, count, color }) => (
                  <li key={kind}>
                    <i aria-hidden="true" style={{ background: color }} />
                    <span>{kind}</span>
                    <strong>{count}건</strong>
                  </li>
                ))}
              </ul>
            </figure>
            <footer className="digest-source-footer">
              <button type="button" data-content-go="news">
                소식 전체보기 <span aria-hidden="true">→</span>
              </button>
            </footer>
          </div>
          {distribution.map((group) => (
            <Category
              key={group.kind}
              group={group}
              maximum={distribution[0].count}
            />
          ))}
        </div>
      </section>
    </section>
  );
}
