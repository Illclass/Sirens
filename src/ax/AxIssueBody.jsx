import { useState } from "react";
import { CollectionDonut } from "../briefing/CollectionDonut";
import { kindOrder } from "../briefing/monthData";
import { collectedFor, dateLabel, selectedDay, monthStatus } from "../briefing/monthData";
import { figmaContent } from "../data/reports";
import { isServerNews } from "../features/newsApi";
import { orderedArticles } from "../features/catalog";
import { state } from "../features/session";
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
function Category({ group: { kind, count, articles }, edition }) {
  const digest = edition ? collectionDigest[kind] : null;
  const summary = digest?.[1] || articles.slice(0, 2).map(article =>
    (article.summary || article.body || article.title).trim().split(/\n|(?<=[.!?])\s/)[0]
  ).join(" ");
  return <section className="category-brief">
    <h4 id={"digest-kind-" + kind} tabIndex={-1}>{kind}<small>{count}건</small></h4>
    <p>{summary}</p>
  </section>;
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
const riskJudgment = "두 현장 모두 작업자의 몸을 받치던 곳이 바뀌는 순간에 추락이 발생했습니다.";
const sceneRows = [
  ["직전 동작", {53:"철골로 건너감", 9:"철판에 기대어 절단"}],
  ["몸을 받친 곳", {53:"발밑의 작업대", 9:"몸을 기댄 측면 철판"}],
  ["결정적 차이", {53:"사람이 발판을 옮김", 9:"몸을 받치던 철판이 잘림"}]
];

function SeasonalOutlook({ date }) {
  const lateNovember = /^2026\.11\.(2[0-9]|30)$/.test(date);
  return <section className="seasonal-outlook" aria-label="동시기 위험 전망">
    <h3 className="digest-section-title">이맘때의 위험 전망</h3>
    <p className="stream-meta">{lateNovember ? "11월 하순 · 2025년 사고 알림과 2024년 기상 예보를 바탕으로 본 유사 작업 조건" : "선택일과 같은 시기의 지난 두 해 자료를 대조합니다."}</p>
    <div>{[
      ["작업 과정에서의 위험", "발판 이동 중 추락 · 설비 해체 중 감전",
        "2025년 11월 21일 영천에서는 고정 전인 지붕 패널을 밟다가 추락했고, 26일 전주에서는 전신주에서 고압전선을 절단하던 중 감전됐습니다.",
        "통신 설비 보수에서도 발을 옮기는 곳이 고정되지 않았거나 해체할 전선에 전기가 흐르면 비슷한 위험이 생길 수 있습니다.", "2025년 11월 사고 알림 · 건설", "20251200389"],
      ["날씨로 인한 위험", "눈·비 뒤 미끄러짐 · 적설에 따른 붕괴",
        "2024년 11월 26일 사이렌은 26~28일 강수·강설을 예보하며 미끄러운 통로와 눈이 쌓이는 가시설물을 위험 지점으로 안내했습니다.",
        "올해도 눈이나 비가 내린 뒤 기온이 떨어지면 옥외 설비 접근로가 얼 수 있습니다. 임시 구조물 위에 눈이 쌓이면 하중도 커집니다.", "2024년 11월 강수·강설 예보", "20241200135"]
    ].map(([label,title,evidence,outlook,source,id]) => <article key={label}><h4>{label}</h4>
      {lateNovember ? <><strong>{title}</strong><p>{outlook}</p><details><summary>동시기 근거 보기</summary><p>{evidence}</p>
        <a href={"https://www.moel.go.kr/policy/policydata/view.do?bbs_seq="+id} target="_blank" rel="noreferrer">{source} ↗</a></details></> : <p>이 시기에 대조할 사례가 아직 연결되지 않았습니다.</p>}
    </article>)}</div>
  </section>;
}

export function AxIssueBody({ mode }) {
  const [expanded, setExpanded] = useState(false);
  const collected = orderedArticles.filter(
    (article) => article.date <= issueDate,
  );
  const day = selectedDay();
  const daily = collectedFor(day);
  const report = daily.length && !isServerNews() ? figmaContent.reports[day] : null;
  const sectors = Object.entries(sourceColors).map(([kind, color]) => {
    const articles = daily.filter((a) => a.kind === kind);
    return { kind, color, articles, count: articles.length };
  });
  const distribution = sectors
    .filter((group) => group.count)
    .sort((a, b) => b.count - a.count);
  const comparison = compareScenes(cases);
  const [selectedKind, setSelectedKind] = useState(null);
  function openKind(kind) {
    const heading = document.getElementById("digest-kind-" + kind);
    if (!heading) return;
    setSelectedKind(kind);
    heading.focus({ preventScroll: true });
    heading.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }
  return (
    <section className="model-home">
      {mode === "risk" ? <>
      <div className="unified-analysis">
        <section className="gather" aria-label="비교에 사용한 수집 소식">
          <div className="risk-edition">
  <header className="reading-brief-head">
    <div className="signal-story">
      <div className="brief-title-line"><strong>오늘의 위험 신호 · 추락</strong><time dateTime={issueDate}>{issueDate.replaceAll("-", ".")}</time></div>
      <h1 className="risk-judgment">{riskJudgment}</h1>
      <figure className="risk-scenes">
        <Worksites />
        <figcaption>
          <div className="risk-scene-captions">
            <span tabIndex={-1} id="point-53"><strong>양주</strong>고소작업대에서 철골로 건너던 중 추락했습니다.</span>
            <span tabIndex={-1} id="point-9"><strong>광주</strong>작업자가 기대던 측면 철판이 절단된 직후 추락했습니다.</span>
          </div>
          <small>사례 개념도 · 실제 배치와 다를 수 있습니다</small>
        </figcaption>
      </figure>
      <div className="ax-comparison">
        <button type="button" className="ax-compare-toggle" aria-expanded={expanded} aria-controls="ax-case-comparison" onClick={() => setExpanded(!expanded)}>
          두 사고 비교 <span aria-hidden="true">{expanded ? "−" : "+"}</span>
        </button>
        <div id="ax-case-comparison" className="ax-compare-slide" inert={!expanded} aria-hidden={!expanded}>
          <div className="ax-compare-clip">
      <aside className="condition-map" aria-label="두 추락 사고의 차이"><header><strong>{comparison.title}</strong></header>
        <p className="pair-reason"><strong>비교한 이유</strong> 같은 날 배포된 두 원문에는 추락 직전 작업자의 몸을 무엇이 받치고 있었는지가 모두 기록돼 있습니다.</p>
        <table aria-label="양주와 광주 추락 직전 상황 비교"><thead><tr><th scope="col">비교 기준</th>
          {comparison.scenes.map(scene => <th scope="col" key={scene.id}><span className="scene-heading">{scene.city}{scene.opened && <small>열어봄</small>}</span><time>{collected.find(a=>a.id===scene.id)?.date}</time></th>)}
        </tr></thead><tbody>{sceneRows.map(([label, values]) => <tr key={label} className={label === "결정적 차이" ? "scene-difference" : undefined}><th scope="row">{label}</th>{comparison.scenes.map(scene => <td key={scene.id}>{values[scene.id]}</td>)}</tr>)}
        </tbody><tfoot><tr><th scope="row">출처</th>{comparison.scenes.map(scene => <td key={scene.id}><SourceLink article={collected.find(a=>a.id===scene.id)}>{scene.city} 원문</SourceLink></td>)}</tr></tfoot></table></aside>
          </div>
        </div>
      </div>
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
      </> : <section className="rank-collection">
        
        <div className="rank-list">
          <div className="digest-opening">
            <div className="digest-intro">
              <div className="digest-byline"><h3 className="digest-section-title">AI 전체 요약</h3><small>{dateLabel(day)}</small></div>
              <strong className="digest-lead">{report?.summary[0] || daily[0]?.title || (monthStatus() === "ok" ? "수집된 소식이 없습니다." : "수집 자료를 확인할 수 없습니다.")}</strong>
              {daily.length > 0 && <p>{daily.some(a => a.id === 53) && daily.some(a => a.id === 2) && !isServerNews()
                ? "오늘은 작업 중 추락·끼임을 다룬 사이렌, 새벽 옥외작업자를 위한 한파 대책, 산업안전보건법 하위 규정 개정안과 겨울철 노동자 보호 소식을 담았습니다."
                : distribution.map(group => group.kind + "에서는 ‘" + group.articles[0].title + "’").join(", ") + " 소식을 담았습니다."}</p>}
              {report && <details className="digest-context"><summary>핵심 판단의 배경</summary><p>{report.summary[1]}</p></details>}

            </div>
            <figure className="digest-distribution">
              <figcaption>수집 소식 구성</figcaption>
              <CollectionDonut showTotal sectors={kindOrder.map(kind => sectors.find(group => group.kind === kind))} total={daily.length}
                selectedKind={selectedKind} goToKind={openKind} headingPrefix="digest-kind-" />
            </figure>
          </div>
          <SeasonalOutlook date={dateLabel(day)}/>
            <header className="digest-category-head"><h3>분야별 소식 분석</h3>
              <button type="button" data-content-go="news">
                소식 전체보기
              </button>
            </header>
          {distribution.map((group) => (
            <Category
              key={group.kind}
              group={group}
              edition={!isServerNews() && group.count === collected.filter(article => article.kind === group.kind).length}
            />
          ))}
        </div>
      </section>}
    </section>
  );
}
