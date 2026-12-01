import { orderedArticles } from "../features/catalog";
import { setActiveReportDay } from "../features/report";
import { state } from "../features/session";
import { AgentMark } from "../briefing/AgentMark";
import { Worksites } from "../briefing/Worksites";
import { cases, collectionDigest, sourceColors, issueDate } from "./axIssue";

function SourceLink({ article, children }) {
  if (!article?.url) return children;
  return (
    <a
      className="origin-link"
      onClick={() => { if (cases.some(point => point.id === article.id)) rememberCase(article.id, issueDate); }}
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
              {point && (
                <button
                  type="button"
                  className="trace-link"
                  onClick={() => document.getElementById("point-" + point.id)?.scrollIntoView({ behavior: "smooth", block: "center" })}
                >
                  {point.city} 분석에서 보기 ↑
                </button>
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

function caseReadKey(id) {
  return "sirens:case-open:" + state.demoUser.id + ":" + id;
}
function firstOpenedEdition(id) {
  try { return localStorage.getItem(caseReadKey(id)) || ""; }
  catch { return ""; }
}
function rememberCase(id, edition) {
  try {
    if (!firstOpenedEdition(id)) localStorage.setItem(caseReadKey(id), edition);
  } catch { /* The comparison also works without local storage. */ }
}
/*
 * 리포트 간 비교 기준 | 필요한 근거
 * 지난 판단   | 이전 리포트 발행일과 실제 분석 문장
 * 새 근거     | 이후 수집한 자료의 날짜, 원문, 새로 확인한 작업 조건
 * 달라진 해석 | 새 근거가 지난 판단을 보완·수정·재확인하는 이유
 * 같은 날의 두 사고 원문을 대조하는 아래 표는 리포트 간 비교와 구분한다.
 */
function compareScenes(points) {
  const scenes = points.map(point => ({ ...point, opened: !!firstOpenedEdition(point.id) }));
  const reference = scenes.filter(scene => scene.opened);
  const paired = reference.length === 1 && scenes.length === 2;
  if (paired) scenes.sort((left, right) => Number(right.opened) - Number(left.opened));
  return {
    scenes, paired,
    title: paired ? scenes[0].city + "에서 본 위험, " + scenes[1].city + "에서는?" : "추락 직전, 두 현장은 무엇이 달랐나",
    insight: paired && scenes[0].id === 9
      ? "광주 사례에서 눈에 띄는 지점은 절단이 끝나는 때입니다. 양주 사례를 함께 보면, 작업 장소로 건너가는 도중에도 발을 딛는 곳이 달라진다는 점까지 보입니다."
      : "양주 사례에서는 작업자가 어디로 발을 옮기는지가 보입니다. 광주 사례까지 보면, 작업 중 기대고 있는 부재가 절단 뒤에도 몸을 받쳐 줄 수 있는지로 시선이 넓어집니다."
  };
}
const sceneRows = [
  ["직전 동작", {53:"철골로 건너감", 9:"철판에 기대어 절단"}],
  ["몸을 받친 곳", {53:"발밑의 작업대", 9:"몸을 기댄 측면 철판"}],
  ["결정적 차이", {53:"사람이 발판을 옮김", 9:"몸을 받치던 철판이 잘림"}]
];

export function AxIssueBody() {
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
  const comparison = compareScenes(cases);
  const ring = donutGradient(sectors, collected.length);
  return (
    <section className="model-home">
      <div className="unified-analysis">
        <section className="gather" aria-label="비교에 사용한 수집 소식">
          <div className="risk-edition">
  <header className="reading-brief-head">
    <div className="signal-story">
      <div className="brief-title-line"><strong>오늘의 위험 신호 · 추락</strong><time dateTime={issueDate}>{issueDate.replaceAll("-", ".")}</time></div>
      <h1>몸을 받치던 곳이 바뀌는 순간,<br/><em>추락 위험</em></h1>
      <aside className="condition-map" aria-label="두 추락 사고의 차이"><header><strong>{comparison.title}</strong></header>
        <p className="pair-reason"><strong>비교한 이유</strong> 같은 날 배포된 두 원문에는 추락 직전 작업자의 몸을 무엇이 받치고 있었는지가 모두 기록돼 있습니다.</p>
        <table aria-label="양주와 광주 추락 직전 상황 비교"><thead><tr><th scope="col">비교 기준</th>
          {comparison.scenes.map(scene => <th scope="col" key={scene.id}><span className="scene-heading">{scene.city}{scene.opened && <small>열어봄</small>}</span><time>{collected.find(a=>a.id===scene.id)?.date}</time></th>)}
        </tr></thead><tbody>{sceneRows.map(([label, values]) => <tr key={label} className={label === "결정적 차이" ? "scene-difference" : undefined}><th scope="row">{label}</th>{comparison.scenes.map(scene => <td key={scene.id}>{values[scene.id]}</td>)}</tr>)}
        </tbody><tfoot><tr><th scope="row">출처</th>{comparison.scenes.map(scene => <td key={scene.id}><SourceLink article={collected.find(a=>a.id===scene.id)}>{scene.city} 원문</SourceLink></td>)}</tr></tfoot></table></aside>
      <div className="signal-context"><h2>두 사례를 함께 보면</h2>
        <p>{comparison.insight}</p>
      </div>
    </div>
  </header>
  
</div>
          <p className="gather-summary" hidden></p>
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
          
        </section>
        <h2>두 사고의 현장 기록</h2>
        <figure className="trace-figure">
          <Worksites />
          <figcaption><span className="scene-sources"><span id="point-53">양주 사고</span><span id="point-9">광주 사고</span></span>사례 개념도 · 실제 배치와 다를 수 있습니다</figcaption>
        </figure>
        <section className="reading-notes" aria-label="사고 비교와 관련 자료">
          <p><strong>노동부 동향</strong> 두 사례를{" "}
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
                소식 전체보기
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
