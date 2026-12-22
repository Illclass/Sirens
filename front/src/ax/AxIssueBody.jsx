import { ListIcon } from "./ListIcon";
import { CollectionDonut } from "../briefing/CollectionDonut";
import { useState } from "react";
import { collectedFor, collectedForDate, dateLabel, kindLabel, kindOrder, monthStatus, selectedDay } from "../briefing/monthData";
import { isServerNews } from "../features/newsApi";
import { orderedArticles } from "../features/catalog";
import { state } from "../features/session";
import { Worksites } from "../briefing/Worksites";
import { cases, collectionDigest, sourceColors, issueDate } from "./axIssue";
import { arrowLinkStyle } from "./arrowLink";
import { todaySummarySample } from "./todaySummary";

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
  return <section className="category-brief">
    <h4 id={"digest-kind-" + kind} tabIndex={-1}>{kind}<small>{count}건</small></h4>
    <div className="category-stories">
      {digest ? <div><strong>{digest[0]}</strong><p>{digest[1]}</p></div> : articles.slice(0, 2).map((article, index) => {
        const title = article.title?.trim();
        const summary = article.summary?.trim();
        const description = summary || article.body?.trim();
        const long = description && description.length > 220 && title;
        return <div key={article.id ?? index}>
          {title && <strong>{title}</strong>}
          {description && description !== title && (long
            ? <details><summary>{summary ? "요약 펼쳐보기" : "본문 펼쳐보기"}</summary><p>{description}</p></details>
            : <p>{description}</p>)}
        </div>;
      })}
    </div>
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

function WeatherGuidance({ advice }) {
  const lines = [advice].flat().filter(line => typeof line === "string")
    .flatMap(line => line.split(/\r?\n|(?<=[.!?。])\s+/))
    .map(line => line.trim()).filter(Boolean);
  if (!lines.length) return null;
  if (lines.length === 1) return <p className="weather-guidance">{lines[0]}</p>;
  return <ul className="weather-guidance-list">
    {lines.map((line, i) => <li key={i}>{line}</li>)}
  </ul>;
}

// 이맘때의 날씨 위험. 분류·제목·문장은 받은 그대로 보여 주고, 날씨 항목이 없으면 그리지 않는다.
function WeatherRisk({ date, weather }) {
  const items = [].concat(weather || []).filter(item => item?.title);
  if (!items.length) return null;
  const month = Number(String(date).split(".")[1]);
  return <section className="weather-risk" aria-label="이맘때의 날씨 위험" >
    <h3 style={{ margin: "0 0 14px" }}>이맘때의 날씨 위험{month > 0 && <small className="stream-meta" style={{ marginLeft: 8, fontWeight: 700 }}>{month}월 계절 항목</small>}</h3>
    {items.map((item, i) => <div key={i} style={{ margin: i ? "22px 0 0" : 0 }}>
      {item.category && <p className="weather-category">{item.category}</p>}
      <strong style={{ display: "block", margin: "0 0 12px", lineHeight: 1.5 }}>{item.title}</strong>
      <WeatherGuidance advice={item.advice ?? item.text}/>
    </div>)}
  </section>;
}

export function AxIssueBody({ mode, summary = todaySummarySample }) {
  const [expanded, setExpanded] = useState(false);
  const collected = orderedArticles.filter(
    (article) => article.date <= issueDate,
  );
  const day = selectedDay();
  // 서버 응답 도넛(home.counts)이 브리핑 대상일(target_date) 기준이라 아래 목록도 같은 날짜로 불러와 건수를 맞춘다.
  const daily = summary.countsKey ? collectedForDate(summary.countsKey) : collectedFor(day);
  const sectors = Object.entries(sourceColors).map(([kind, color]) => {
    const articles = daily.filter((a) => a.kind === kind);
    return { kind, color, articles, count: articles.length };
  });
  const distribution = sectors
    .filter((group) => group.count)
    .sort((a, b) => b.count - a.count);
  const comparison = compareScenes(cases);
  const [selectedKind, setSelectedKind] = useState(null);
  // 서버 응답(home.counts)이 있으면 그 건수로 도넛·범례를 그리고, 없으면 선택한 날짜의 수집 소식으로 계산한다.
  const sourceGroups = kindOrder.map(kind => summary.counts?.length
    ? { kind, color: sourceColors[kind], articles: [], count: summary.counts.find(c => c.kind === kind)?.count ?? 0 }
    : sectors.find(group => group.kind === kind));
  const sourceTotal = summary.counts?.length ? (summary.total ?? sourceGroups.reduce((sum, g) => sum + g.count, 0)) : daily.length;
  // 하단 분야별 목록에 없는 분야(도넛 건수와 집계 기준일이 다른 경우)는 눌러도 이동할 곳이 없어 비활성화한다.
  const disabledKinds = summary.counts?.length ? kindOrder.filter(kind => !sectors.find(group => group.kind === kind)?.count) : [];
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
            <div className="digest-byline"><h3 className="digest-section-title" tabIndex={-1}>{summary.title}</h3><small>{summary.countsDate || dateLabel(day)}</small></div>
            <div className="digest-intro">
              <strong className="digest-lead">{summary.headline || daily[0]?.title || (monthStatus() === "ok" ? "수집된 소식이 없습니다." : "수집 자료를 확인할 수 없습니다.")}</strong>
              {(summary.issues || []).map((issue, i) => (issue.title || issue.text) && <div key={i} className="stream-insight digest-issue">
                <b>{issue.label}</b>
                {issue.title && <strong>{issue.title}</strong>}
                {issue.text && <p>{issue.text}</p>}
              </div>)}
              {summary.background && <details className="digest-context"><summary>핵심 판단의 배경</summary><p>{summary.background}</p></details>}
            </div>
            <figure className="digest-distribution">
              <figcaption>수집 소식 구성{summary.countsDate && <small className="stream-meta" style={{ marginLeft: 8 }}>{summary.countsDate} 기준</small>}</figcaption>
              <CollectionDonut showTotal sectors={sourceGroups} total={sourceTotal}
                selectedKind={selectedKind} goToKind={openKind} headingPrefix="digest-kind-" disabledKinds={disabledKinds}/>
              <p className="stream-meta digest-source-legend">{sourceGroups.map(({ kind, count, color }) =>
                <span key={kind}><i aria-hidden="true" style={{ backgroundColor: color }}/>
                  {summary.counts?.find(c => c.kind === kind)?.label || kindLabel[kind] || kind} {count}
                </span>
              )}</p>
            </figure>
          </div>
          <WeatherRisk date={dateLabel(day)} weather={summary.weather}/>
          <section className="digest-categories" aria-labelledby="digest-categories-title">
            <header className="digest-category-head">
              <h3 id="digest-categories-title">분야별 소식 분석</h3>
              <button type="button" data-content-go="news" style={arrowLinkStyle}>
                <ListIcon/>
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
          </section>
        </div>
      </section>}
    </section>
  );
}
