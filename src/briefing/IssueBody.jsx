import { useEffect, useState } from "react";
import { state } from "../features/session";
import { AgentMark } from "./AgentMark";
import { Worksites } from "./Worksites";
import { cases, sourceColors, issueDate } from "./issue";
import { activeReportDay } from "../features/report";
import { isServerNews, openSourceUrl } from "../features/newsApi";
import { collectedFor, dateLabel, kindLabel, kindOrder, monthRetrying, monthStatus, monthTotal, sampleCollectedFor } from "./monthData";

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
function Category({ group: { kind, count, articles, color }, scale, day }) {
  const total = monthTotal(kind, count, day);
  // 모든 줄: 제목 + 오른쪽 끝 같은 모양의 ↗. 원문이 없으면 흐리게 표시한다.
  const renderRow = (article) => (
    <div
      key={article.id}
      className="share-source-row"
      id={"origin-" + article.id}
    >
      {kind === "사이렌" ? (
        <button
          type="button"
          className="origin-link"
          data-content-go="news"
          data-analysis-kind="사이렌"
          style={{ border: 0, font: "inherit", textAlign: "left", cursor: "pointer" }}
        >
          <span className="row-title">{article.title}</span>
          <span className="source-arrow" aria-hidden="true">↗</span>
        </button>
      ) : article.server ? (
        <button
          type="button"
          className="origin-link"
          onClick={() => openSourceUrl(article)}
          style={{ border: 0, font: "inherit", textAlign: "left", cursor: "pointer" }}
        >
          <span className="row-title">{article.title}</span>
          <span className="source-arrow" aria-hidden="true">↗</span>
        </button>
      ) : article.url ? (
        <SourceLink article={article}>
          <span className="row-title">{article.title}</span>
          <span className="source-arrow" aria-hidden="true">↗</span>
        </SourceLink>
      ) : (
        <span className="origin-link is-static">
          <span className="row-title">{article.title}</span>
          <span className="source-arrow" aria-hidden="true">↗</span>
        </span>
      )}
    </div>
  );
  return (
    <section className="kind-digest" style={{ "--source-color": color, ...(count ? {} : { opacity: 0.55 }) }}>
      <h4 className="kind-head">
        <span className="kind-name">
          <i aria-hidden="true" style={{ background: color }} />
          {kindLabel[kind] || kind}
        </span>
        <span className="kind-stat">
          <span className="kind-track" role="img" aria-label={`${kind} 11월 누적 ${total}건`}>
            <span style={{ width: count ? (100 * total) / scale + "%" : 0 }} />
          </span>
          <span className="month-total">
            {day === 26 ? "오늘" : `${day}일`} <em style={count ? undefined : { color: "#222" }}>{count}건</em> · 11월 누적 <strong>{total}건</strong>
          </span>
        </span>
      </h4>
      <div className="kind-items">
        {!count && (
          <p className="empty-note" style={{ margin: 0, padding: "10px 0 14px", fontSize: 13, color: "#777" }}>
            {day === 26 ? "오늘" : `${day}일`} 수집된 {kind === "뉴스" || kind === "고용노동부" ? kindLabel[kind] : kind + " 소식"}{kind === "뉴스" ? "가" : "이"} 없습니다.
          </p>
        )}
        {articles.slice(0, 3).map(renderRow)}
        {articles.length > 3 && (
          <details className="more-items">
            <summary>{articles.length - 3}건 더 보기</summary>
            {articles.slice(3).map(renderRow)}
          </details>
        )}
      </div>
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

const briefingSteps = [
  "수집 소식 읽기",
  "두 사고 사례 비교",
  "위험 요인 정리",
  "확인할 점 정리",
  "리포트 구성",
];
// 버튼을 누르면 AI가 만드는 것처럼 단계가 진행되고, 끝나면 전체 브리핑이 리포트로 나타난다(시연용).
function RiskBriefing({ count, day, children }) {
  const [phase, setPhase] = useState("idle");
  const [step, setStep] = useState(0);
  const [time, setTime] = useState("");
  useEffect(() => {
    if (phase !== "working") return undefined;
    const id = setInterval(() => setStep((n) => n + 1), 900);
    return () => clearInterval(id);
  }, [phase]);
  useEffect(() => {
    if (phase === "working" && step >= briefingSteps.length) {
      setTime(
        new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false }),
      );
      setPhase("done");
    }
  }, [phase, step]);
  const start = () => {
    setStep(0);
    setPhase("working");
  };
  return (
    <section className="ai-brief" data-phase={phase} aria-live="polite">
      <header className="ai-brief-head">
        <div>
          <h3>
            {phase === "idle" ? "정보가 더 필요하신가요?" : "AI 위험 브리핑"}
            {phase === "working" && <span className="ai-badge">생성 중…</span>}
            {phase === "done" && (
              <span className="ai-badge">
                AI 생성 · {dateLabel(day)} {time}
              </span>
            )}
          </h3>
          {phase === "idle" && (
            <p>
              {day === 26 ? "오늘" : `11월 ${day}일`} 수집한 {count}건을 바탕으로 AI가 사고 사례 비교와 위험 요인을 정리해
              리포트로 만들어 줍니다.
            </p>
          )}
        </div>
        {phase === "idle" && (
          <button type="button" className="ai-generate" onClick={start}>
            ✦ AI 위험 브리핑 생성
          </button>
        )}
        {phase === "done" && (
          <div className="ai-actions">
            <button type="button" className="ai-ghost" onClick={start}>
              다시 생성
            </button>
            <button type="button" className="ai-generate" data-report-download>
              ⬇ PDF 다운로드
            </button>
          </div>
        )}
      </header>
      {phase === "working" && (
        <>
          <ol className="ai-steps">
            {briefingSteps.map((label, i) => (
              <li key={label} data-state={i < step ? "done" : i === step ? "now" : "wait"}>
                <i aria-hidden="true">{i < step ? "✓" : i === step ? "●" : ""}</i>
                {label}
                {i === step ? " 중…" : ""}
              </li>
            ))}
          </ol>
          <div className="ai-progress" aria-hidden="true">
            <i style={{ width: (100 * step) / briefingSteps.length + "%" }} />
          </div>
        </>
      )}
      <div className="ai-brief-body" hidden={phase !== "done"}>
        {children}
      </div>
    </section>
  );
}

export function IssueBody() {
  const day = activeReportDay;
  const collected = collectedFor(day);
  const status = monthStatus();
  const sample = sampleCollectedFor(day); // AI 위험 브리핑 시연 본문이 쓰는 샘플 기사
  const sectors = kindOrder.map((kind) => {
    const articles = collected.filter((a) => a.kind === kind);
    return { kind, color: sourceColors[kind], articles, count: articles.length };
  });
  const distribution = sectors.filter((group) => group.count);
  const comparison = compareScenes(cases);
  const ring = donutGradient(sectors, collected.length);
  const scale = Math.max(...sectors.map((g) => monthTotal(g.kind, g.count, day)), 1);
  return (
    <section className="model-home">
      <section className="rank-collection">
        
        <div className="rank-list">
          <section className="ai-summary" aria-label="AI 전체 요약">
            <header className="ai-summary-head">
              <h4 className="ai-summary-title">
                <span aria-hidden="true">✦</span> AI 전체 요약
              </h4>
              {collected.length > 0 && (
                <span className="ai-summary-meta">
                  수집 자료 {collected.length}건을 읽고 정리했어요 · {distribution.length}개 주제
                </span>
              )}
            </header>
            <div className="ai-summary-body">
              <div className="digest-distribution">
                <div className="digest-wheel" style={{ "--segments": ring }}>
                  <b>
                    {collected.length}
                    <small>건</small>
                  </b>
                  <span className="wheel-label">{day === 26 ? "오늘" : `${day}일`} 수집</span>
                </div>
              </div>
              <div className="ai-summary-text">
                {day === 26 && !isServerNews() ? (
                  <>
                    <p>
                      <b>사고와 점검</b> 추락·끼임 사례는 사고 직전의 동작을, 노동부
                      자료는 그 위험을 찾고 점검 뒤 개선을 확인하는 과정을 보여줍니다.
                    </p>
                    <p>
                      <b>한파·법령</b> 새벽 작업시간 조정과 외국인 근로자 예방 정보
                      전달을 다루며, 시행령·시행규칙 개정안 2건은 발행일 기준 의견 수렴
                      단계입니다.
                    </p>
                  </>
                ) : (
                  distribution.length ? (
                    <p>
                      <b>수집 현황</b>{" "}
                      {distribution
                        .map(({ kind, count }) => `${kindLabel[kind] || kind} ${count}건`)
                        .join(", ")}
                      을 모았습니다.
                    </p>
                  ) : (
                    <p>
                      {status === "loading"
                        ? "이달 소식을 불러오는 중입니다…"
                        : status === "error"
                          ? "소식을 불러오지 못했습니다."
                          : "이 날 수집된 소식이 없습니다."}
                    </p>
                  )
                )}
                <ul className="ai-chips">
                  {sectors.map(({ kind, color, count }) => (
                    <li key={kind}>
                      <i aria-hidden="true" style={{ background: color }} />
                      {kindLabel[kind] || kind} <strong>{count}</strong>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </section>
          <div className="collection-date-row">
            <h3 className="collection-date">
              {dateLabel(day)} 수집 소식 <small>{collected.length}건</small>
            </h3>
            <button type="button" className="collection-all" data-content-go="news">
              전체 아카이빙 →
            </button>
          </div>
          {status === "loading" && <p className="empty-note">이달 소식을 불러오는 중입니다…</p>}
          {status === "error" && (
            <p className="empty-note">
              {monthRetrying() ? "소식을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다." : "소식을 불러오지 못했습니다. 새로고침해 주세요."}
            </p>
          )}
          {status === "ok" && !collected.length && <p className="empty-note">이 날 수집된 소식이 없습니다.</p>}
          {(collected.length ? sectors : []).map((group) => (
            <Category
              key={group.kind}
              group={group}
              scale={scale}
              day={day}
            />
          ))}
        </div>
      </section>
      <RiskBriefing key={day} count={collected.length} day={day}>
      <div className="unified-analysis">
        <section className="gather" aria-label="비교에 사용한 수집 소식">
          <div className="risk-edition">
  <header className="reading-brief-head">
    <div className="signal-story">
      <div className="brief-title-line"><strong>오늘의 위험 신호 · 추락</strong><time dateTime={"2026-11-" + day}>{dateLabel(day)}</time></div>
      <h1>몸을 받치던 곳이 바뀌는 순간,<br/><em>추락 위험</em></h1>
      <aside className="condition-map" aria-label="두 추락 사고의 차이"><header><strong>{comparison.title}</strong></header>
        <p className="pair-reason"><strong>비교한 이유</strong> 같은 날 배포된 두 원문에는 추락 직전 작업자의 몸을 무엇이 받치고 있었는지가 모두 기록돼 있습니다.</p>
        <table aria-label="양주와 광주 추락 직전 상황 비교"><thead><tr><th scope="col">비교 기준</th>
          {comparison.scenes.map(scene => <th scope="col" key={scene.id}><span className="scene-heading">{scene.city}{scene.opened && <small>열어봄</small>}</span><time>{sample.find(a=>a.id===scene.id)?.date}</time></th>)}
        </tr></thead><tbody>{sceneRows.map(([label, values]) => <tr key={label} className={label === "결정적 차이" ? "scene-difference" : undefined}><th scope="row">{label}</th>{comparison.scenes.map(scene => <td key={scene.id}>{values[scene.id]}</td>)}</tr>)}
        </tbody><tfoot><tr><th scope="row">출처</th>{comparison.scenes.map(scene => <td key={scene.id}><SourceLink article={sample.find(a=>a.id===scene.id)}>{scene.city} 원문</SourceLink></td>)}</tr></tfoot></table></aside>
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
            <SourceLink article={sample.find((a) => a.id === 6)}>
              근로자 참여에 관한 노동부 발표
            </SourceLink>
            와 함께 보면, ‘용접·절단’이라는 공정명만으로 알기 어려운 이동 경로와
            자세가 작업자의 설명을 통해 드러납니다.
          </p>
          <p>
            <strong>관련 법령</strong> 함께 수집된{" "}
            <SourceLink article={sample.find((a) => a.id === 3)}>
              11월 12일 시행규칙 개정안
            </SourceLink>
            은 발행일 기준 의견 수렴 단계여서, 이 자료만으로 두 사고 당시의 법적
            책임을 판단하기는 어렵습니다.
          </p>
        </section>
        <section className="weather-priority" aria-label="11월 주의할 날씨 위험"><h2>주의할 날씨 위험 <small>11월</small></h2><dl className="weather-pairs"><div><dt><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg><span>건조한 날 · 화재</span></dt><dd>난방기 주변 가연물과 화기 작업 구역의 화재 위험</dd></div><div><dt><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><path d="M10 14.5V5a2.5 2.5 0 0 1 5 0v9.5a5 5 0 1 1-5 0ZM12.5 8v9M17 7h3m-3 4h2"/></svg><span>한파 · 밀폐 공간</span></dt><dd>환기가 줄어든 밀폐 작업장의 산소결핍 위험</dd></div><div><dt><svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><path d="M6 14a4 4 0 0 1-1-7.9 6 6 0 0 1 11.4-1A4.5 4.5 0 1 1 18 14ZM8 17l-2 4m7-4-2 4m7-4-2 4"/></svg><span>눈·비 뒤 영하권 · 결빙</span></dt><dd>젖은 발판과 옥외 통로의 결빙·미끄러짐 위험</dd></div></dl></section>
      </div>
      </RiskBriefing>
    </section>
  );
}
