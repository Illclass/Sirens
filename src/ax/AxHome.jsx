import { useEffect, useLayoutEffect, useId, useRef, useState } from "react";
import { Worksites } from "../briefing/Worksites";
import { collectedFor, dateLabel, monthStatus, selectedDay } from "../briefing/monthData";
import { orderedArticles } from "../features/catalog";
import { isServerNews } from "../features/newsApi";
import { AxIssueBody } from "./AxIssueBody";
import { state } from "../features/session";
import { perspectives } from "./briefingPerspectives";
import { TypeTrend } from "./AxStatsSummary";
import { officialQuarters } from "../data/statistics";
import ScrollIndex from "@/components/kokonutui/scroll-index";
import "./scroll-index.css";
import "./stream.css";

const scenes = [
  { id: 53, city: "양주", title: "작업대에서 철골로", hazard: "지지점이 바뀌는 이동", detail: "고소작업대에서 철골 상부로 건너가던 중 추락했습니다." },
  { id: 9, city: "광주", title: "절단 직후의 지지점", hazard: "절단 부위에 몸을 기댐", detail: "몸을 기대던 측면 철판이 절단되면서 개구부로 추락했습니다." }
];
// 동월 기상·재해 결합 API 연결 전 사용하는 화면 검증용 수치.
const history = [[2023, 8, 4], [2024, 10, 5], [2025, 12, 7]];

function Insight({ children, label = "Agent 인사이트" }) {
  return <span className="stream-insight"><b>✦ {label}</b>{children}</span>;
}

function StreamingDiagnosis({ text, started }) {
  const [length, setLength] = useState(0);
  useEffect(() => {
    if (!started) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame;
    const start = performance.now();
    function tick(now) {
      const count = motion.matches ? text.length : Math.min(text.length, Math.floor((now - start) / 18));
      setLength(count);
      if (count < text.length) frame = requestAnimationFrame(tick);
    }
    tick(start);
    return () => cancelAnimationFrame(frame);
  }, [started, text]);
  return <Insight label="Agent 긴급 위험 진단"><span className="visually-hidden">{text}</span>
    <span aria-hidden="true">{text.slice(0,length)}{started && <i className="typing-cursor" data-done={length === text.length}>▍</i>}</span></Insight>;
}

function useAnalysisRun(run, ready) {
  const [phase, setPhase] = useState(0);
  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const timers = [];
    const clear = () => timers.splice(0).forEach(clearTimeout);
    const observer = new MutationObserver(start);
    function start() {
      clear();
      if (!ready || document.querySelector(".agent-sequence")) {
        setPhase(0);
        observer.observe(document.body, { childList: true });
        return;
      }
      observer.disconnect();
      if (motion.matches) { setPhase(4); return; }
      setPhase(1);
      for (let step = 2; step <= 4; step++) {
        timers.push(setTimeout(() => setPhase(step), (step - 1) * 350));
      }
    }
    start();
    motion.addEventListener("change", start);
    return () => { clear(); observer.disconnect(); motion.removeEventListener("change", start); };
  }, [run, ready]);
  return phase;
}

function Evidence({ title, children, className = "" }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return <div className={"stream-evidence " + className}>
    <button type="button" className="stream-disclosure" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
      <span>{title}</span><span aria-hidden="true" className="stream-chevron">⌄</span>
    </button>
    <div id={id} className="stream-fold" inert={!open} aria-hidden={!open}><div>{children}</div></div>
  </div>;
}

function StepLabel({ number, children }) {
  const step = `Step ${number}`;
  return <p className="briefing-step-label" data-briefing-index={`${step} · ${children}`}><b>{step}</b> · {children}</p>;
}

function Origin({ article }) {
  return article?.url ? <a href={article.url} target="_blank" rel="noreferrer">원문 보기 ↗</a> : null;
}

function RiskSignal({ started, diagnosis }) {
  const [spot, setSpot] = useState(null);
  return <section className="stream-signal">
    <div className="risk-lead"><div><div className="signal-alert"><i aria-hidden="true"/>고위험 · 84점<small>시연 등급</small></div>
      <h1>두 현장 모두 <mark>몸을 지지하던 곳이 바뀐 순간</mark> 추락했습니다.</h1>
      <StreamingDiagnosis started={started} text={diagnosis}/></div>
      <Evidence title="현장 수칙 2가지"><ol>
        <li>작업대 밖으로 임의로 건너가지 않고 현장에 정해진 안전한 이동 경로를 이용합니다.</li>
        <li>절단할 부재에 기대지 않고 작업 중에도 안정적인 발판이 유지되는지 확인합니다.</li>
      </ol></Evidence>
    </div><div className="risk-exhibit">
    <div>
    <figure><div className="stream-illustration"><Worksites />
    </div><figcaption>{scenes.map((s,i) => <button key={s.id} aria-expanded={spot === i} onClick={() => setSpot(spot === i ? null : i)}><b>{s.city}</b> · {s.hazard}</button>)}</figcaption></figure>
    {spot !== null && <p role="status"><b>{scenes[spot].city}</b>　{scenes[spot].detail}　<Origin article={orderedArticles.find(a => a.id === scenes[spot].id)} /></p>}
    </div><Evidence title="두 사고의 근거 비교"><table><thead><tr><th>현장</th><th>추락 직전의 변화</th><th>사고 기록</th></tr></thead><tbody>{scenes.map(s => <tr key={s.id}><th>{s.city}</th><td>{s.detail}</td><td><Origin article={orderedArticles.find(a => a.id === s.id)} /></td></tr>)}</tbody></table></Evidence></div>
  </section>;
}

function ContextStats({ voice, showTitle = true }) {
  const latest = history.at(-1)[1];
  const previous = history.at(-2)[1];
  const increase = previous > 0 ? Math.round((latest - previous) / previous * 100) : null;
  const peak = Math.max(...history.map(row => row[1]));
  return <section className="season-report">{showTitle && <h2>11월의 추락 위험, 3년의 기록</h2>}
    <p className="stream-meta">동월 비교 시연 데이터 · 2023–2025년 11월</p>
    <div className="stream-stats"><div><small>2025년 11월 추락 사고</small><p className="stream-kpi">{history.at(-1)[1]}<small>건</small></p><span className="trend-alert">{increase !== null && (increase > 0 ? "▲ +" : increase < 0 ? "▼ " : "")}{increase !== null ? increase + "%" : "비교 기준 없음"}{latest === peak && " · 최근 3년 중 최고치"}</span></div>
      <figure className="stream-bars"><figcaption><span>추락 사고 건수</span>{showTitle && <span className="cold-evidence" tabIndex={0}>영하 일수</span>}</figcaption>{history.map(([year, count, cold]) => <div key={year}><span>{year}</span><span className="stream-series" aria-hidden="true"><i style={{width: count / 12 * 100 + "%"}}/>{showTitle && <i style={{width: cold / 12 * 100 + "%"}}/>}</span><b>{count}건{showTitle && ` · ${cold}일`}</b></div>)}</figure></div>
    <Insight>{voice.weather}</Insight>
    <Evidence title="집계 조건과 유사 사례"><p>각 연도 11월 한 달의 추락 사고 건수와 일 최저기온이 영하인 날을 짝지은 예시입니다. 세 관측값만으로 한파와 사고의 상관성은 판단할 수 없습니다. 당일 현장 기상은 미연동입니다.</p>
      <ul>{scenes.map(s => <li key={s.id}>{s.city} · {s.detail} <Origin article={orderedArticles.find(a => a.id === s.id)} /></li>)}</ul>
      <button data-content-go="stats">전체 재해 통계 보기 ›</button></Evidence>
  </section>;
}

const quarter = officialQuarters["2026-3"];
function StatisticsReport() {
  const [view, setView] = useState("사고유형별");
  const ranking = [...quarter.유형].sort((a,b) => b[1] - a[1]).slice(0,3);
  const years = [2024, 2025, 2026];
  const totals = years.map(year => officialQuarters[year + "-3"].total);
  return <section className="fatal-report">
    <header className="fatal-report-heading">
      <h2>사망사고 현황</h2>
      <button type="button" data-content-go="stats">전체 통계 보기 <span aria-hidden="true">→</span></button>
    </header>
    <p className="stream-meta">2024–2026년 · 각 연도 1–9월 누적</p>
    <div className="fatal-comparisons">{[["사망사고",0,"건"],["사망자",2,"명"]].map(([label,column,unit]) => {
      const peak = Math.max(...totals.map(row => row[column]));
      const change = totals[2][column] - totals[1][column];
      return <figure key={label}><figcaption><strong>{label}</strong><span>전년 대비 {Math.abs(change)}{unit} {change < 0 ? "감소" : change > 0 ? "증가" : "변동"}</span></figcaption>
        {years.map((year,i) => <div className="fatal-bar-row" key={year}><span>{year}</span><i aria-hidden="true"><b style={{width:totals[i][column]/peak*100+"%"}}/></i><strong>{totals[i][column]}{unit}</strong></div>)}
      </figure>;
    })}</div>
    <div className="report-chips" role="group" aria-label="통계 보기">{["사고유형별","11월 추락 추이","두 현장의 설비"].map(label => <button key={label} aria-pressed={view===label} onClick={() => setView(label)}>{label}</button>)}</div>
    {view === "사고유형별" ? <div className="fatal-trends">
      <h3>2026년 사망사고 상위 3개 유형</h3>
      <p className="stream-meta">각 연도 1–9월 기준 · 실선은 집계, 점선은 2027년 같은 기간 예상</p>
      <ol>{ranking.map(([kind,count,previous]) => <TypeTrend key={kind} kind={kind} count={count} previous={previous} year={2026} quarter={3}/>)}</ol>
      <p className="stream-meta">예상치는 2024–2026년의 연평균 증감 건수를 2026년 값에 더해 반올림한 시나리오입니다.</p>
    </div> : view === "11월 추락 추이" ? <ContextStats voice={{weather:"각 연도의 11월 한 달을 비교한 시연 자료입니다. 이 자료만으로 추위와 추락 사고의 인과관계를 판단하기 어렵습니다."}}/> :
      <div className="fatal-breakdown"><h3>오늘 브리핑에서 비교한 추락 사고 2건</h3>
        <dl className="fatal-cases">{scenes.map((scene,i) => <div key={scene.id}><dt>{scene.city} · {i === 0 ? "고소작업대" : "컨베이어 측면 철판"}</dt><dd>{scene.detail} <Origin article={orderedArticles.find(item => item.id === scene.id)}/></dd></div>)}</dl>
      </div>}
  </section>;
}

function scrollToReport(id) {
  const target = document.getElementById(id);
  target?.focus({ preventScroll: true });
  target?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start" });
}

function FollowUp({ id, children }) {
  return <section className="follow-report" id={id} tabIndex={-1}>
    <span className="follow-scan" aria-hidden="true"/><div className="append-frame"><div>{children}</div></div>
  </section>;
}

function PdfDownload({ timeline, date, team, ready }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function download() {
    setBusy(true);
    setError("");
    try {
      const { downloadBriefingPdf } = await import("./briefingPdf");
      await downloadBriefingPdf(timeline.current, date, team);
    } catch {
      setError("PDF를 만들지 못했습니다. 다시 다운로드해 주세요.");
    } finally {
      setBusy(false);
    }
  }
  return <footer className="briefing-download">
    <button className="hub-replay" disabled={!ready || busy} onClick={download}>{busy ? "PDF 생성 중…" : "브리핑 PDF 다운로드"}</button>
    {error && <p role="alert">{error}</p>}
  </footer>;
}

export default function AxHome() {
  const voice = perspectives.safety;
  const day = selectedDay();
  const date = dateLabel(day);
  const team = state.demoUser?.team || "안전보건팀";
  const items = collectedFor(day);
  const demo = !isServerNews();
  const status = monthStatus();
  const [opened, setOpened] = useState([]);
  const pendingReport = useRef(null);
  const timeline = useRef(null);
  useLayoutEffect(() => {
    if (pendingReport.current) scrollToReport(pendingReport.current);
    pendingReport.current = null;
  }, [opened]);
  const [preparing, setPreparing] = useState(null);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);
  function reveal(id) {
    if (opened.includes(id)) return scrollToReport(id);
    if (timer.current !== null) return;
    setPreparing(id);
    timer.current = setTimeout(() => {
      pendingReport.current = id;
      setOpened(previous => [...previous, id]);
      setPreparing(null);
      timer.current = null;
    }, 450);
  }
  const phase = useAnalysisRun(0, status === "ok");
  const selected = items.filter(a => demo ? [6, 2].includes(a.id) : /위험성평가|한파/.test(a.title))
    .sort((a, b) => Number(/한파/.test(b.title)) - Number(/한파/.test(a.title)))
    .slice(0, 2);
  // 종합 브리핑에서 이미 소개한 소식은 마지막에 보여준다.
  const queue = [...items.filter(item => !selected.includes(item)), ...selected];
  const nextArticle = queue.find(item => !opened.includes("article-" + item.id));
  return <article className="agent-layout sirens-stream" data-entry-ready={phase > 0 || status !== "ok"}>
    <header className="stream-hub">
      <div className="stream-hub-intro">
        <span className="hub-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="24" height="24" focusable="false"><path fill="currentColor" d="M12 0Q14.5 9.5 24 12Q14.5 14.5 12 24Q9.5 14.5 0 12Q9.5 9.5 12 0Z"/></svg>
        </span>
        <strong>Sirens Agent 실시간 브리핑</strong>
      </div>
      <div className="hub-status-group">
        <p>{team} · 통신 설비 유지보수 <time dateTime={date.replaceAll(".", "-")}>분석 기준일 {date}</time></p>
      {status === "ok" ? <span className="briefing-status" role="status">{[
        "브리핑 준비 중", `수집 소식 ${items.length}건 분석 중`, "사내 공정과 대조 중", "브리핑 구성 중", `수집 소식 ${items.length}건 분석 완료`
      ][phase]}</span> : <p role="status">{status === "loading" ? "선택한 날짜의 자료를 불러오는 중입니다." : "선택한 날짜의 수집 자료를 불러오지 못했습니다."}</p>}
      </div>
    </header>
    <div className="indexed-briefing">
    <ScrollIndex scroller="window" selector="[data-briefing-index]" className="indexed-body">
    <div ref={timeline} className="briefing-timeline">
    <div id="risk-report" tabIndex={-1}><StepLabel number={1}>사고 패턴 추출</StepLabel>
    <RiskSignal diagnosis={voice.diagnosis} started={phase >= 2 || status !== "ok"}/>
    </div>
    <section className="base-report report-spread"><header><StepLabel number={2}>3년 계절 통계 대조</StepLabel><h2>11월의 추락 위험</h2></header><div>
      <ContextStats showTitle={false} voice={{weather:"세 해 모두 같은 달을 비교했습니다. 사고 증가와 추위의 관계는 이 자료만으로 판단하기 어렵습니다."}}/>
      <div className="analysis-actions"><button disabled={!!preparing} onClick={() => reveal("stats-report")}>{preparing === "stats-report" ? "상세 통계 구성 중…" : opened.includes("stats-report") ? "생성된 상세 통계 보기 ↓" : "사망사고 상세 통계 생성"}</button></div></div>
    </section>
    {opened.includes("stats-report") && <FollowUp id="stats-report"><StepLabel number="2.1">사망사고 상세 통계</StepLabel><StatisticsReport/></FollowUp>}
    <section className="base-report report-spread"><header><StepLabel number={3}>관련 소식 선별</StepLabel><h2>우리 팀이 읽을 소식</h2>{status === "ok" && <p className="stream-meta">전체 {items.length}건 중 {selected.length}건 선별</p>}</header><div>
      {status === "ok" ? <div className="daily-overview">
        <ul className="daily-lines">{selected.map(item => <li key={item.id}>
          {item.url ? <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a> : <strong>{item.title}</strong>}
          <time>{item.date}</time>
        </li>)}</ul></div> : <p>{status === "loading" ? "소식을 불러오는 중입니다." : "수집 자료를 불러오지 못했습니다."}</p>}
      <div className="analysis-actions"><button disabled={!!preparing || status !== "ok" || !items.length} onClick={() => reveal("daily-report")}>{preparing === "daily-report" ? "데일리 분석 구성 중…" : opened.includes("daily-report") ? "생성된 데일리 분석 보기 ↓" : "데일리 상세 분석 생성"}</button>
      <button disabled={!!preparing || status !== "ok" || !nextArticle} onClick={() => reveal("article-" + nextArticle.id)}>{preparing?.startsWith("article-") ? "다음 소식 분석 중…" : !nextArticle && items.length ? "모든 소식 분석 완료" : "다른 소식으로 분석하기"}</button></div></div>
    </section>
    {opened.includes("daily-report") && <FollowUp id="daily-report"><StepLabel number="3.1">데일리 상세 분석</StepLabel><div className="agent-briefing restored-daily"><AxIssueBody mode="daily"/></div></FollowUp>}
    {opened.filter(id => id.startsWith("article-")).map((id, index) => {
      const number = `3.${index + (opened.includes("daily-report") ? 2 : 1)}`;
      const item = items.find(entry => id === "article-" + entry.id);
      if (!item) return null;
      return <FollowUp key={id} id={id}><StepLabel number={number}>{item.title}</StepLabel>
      <small className="stream-meta">{item.kind} · {item.date}</small>
      <h2>{item.title}</h2><Insight>{(item.summary || item.body || "별도 요약이 없습니다.").split("\n")[0]}</Insight>
      <Origin article={item}/>
      <Evidence title="같은 분류의 다른 소식"><ul>{items.filter(other => other.kind === item.kind && other.id !== item.id).map(other => <li key={other.id}>{other.title} <Origin article={other}/></li>)}</ul></Evidence>
    </FollowUp>;
    })}
    </div>
    <PdfDownload timeline={timeline} date={date} team={team} ready={status === "ok"}/>
    </ScrollIndex></div>
  </article>;
}
