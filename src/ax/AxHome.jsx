import { useEffect, useLayoutEffect, useId, useRef, useState } from "react";
import { Worksites } from "../briefing/Worksites";
import { collectedFor, dateLabel, monthStatus, selectedDay } from "../briefing/monthData";
import { orderedArticles } from "../features/catalog";
import { isServerNews } from "../features/newsApi";
import { AxIssueBody } from "./AxIssueBody";
import { state } from "../features/session";
import { perspectives } from "./briefingPerspectives";
import { quarterContrastSample, outlookReportSample } from "./statsReport";
import ScrollIndex from "@/components/kokonutui/scroll-index";
import "./scroll-index.css";
import "./stream.css";

const scenes = [
  { id: 53, city: "양주", title: "작업대에서 철골로", hazard: "지지점이 바뀌는 이동", detail: "고소작업대에서 철골 상부로 건너가던 중 추락했습니다." },
  { id: 9, city: "광주", title: "절단 직후의 지지점", hazard: "절단 부위에 몸을 기댐", detail: "몸을 기대던 측면 철판이 절단되면서 개구부로 추락했습니다." }
];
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

// 증감 표시(▲/▼ + 숫자)를 색 화살표로 바꿔 그린다. 늘면 빨강, 줄면 파랑이고 나머지 문장은 그대로 둔다.
function ArrowText({ children }) {
  return String(children).split(/([▲▼]\s?[\d.,]+\s?(?:%p|%|명|건))/g).map((part, i) => i % 2
    ? <span key={i} style={{ color: part[0] === "▲" ? "#e5484d" : "#2f6fe4", fontWeight: 700, whiteSpace: "nowrap" }}>{part}</span>
    : part);
}

// Step 2 · 같은 분기 통계 대조
function QuarterContrast({ data = quarterContrastSample }) {
  const latest = data.years.at(-1);
  const peak = Math.max(...data.years.map(row => row.value), 1);
  return <section className="season-report">
    <p className="stream-meta">{data.source}</p>
    <div className="stream-stats"><div><small>{data.latestLabel}</small><p className="stream-kpi">{latest.value}<small>{data.unit}</small></p>
      {data.trend && <span className="trend-alert">{data.trend}</span>}</div>
      <figure className="stream-bars"><figcaption><span>떨어짐 사고사망</span></figcaption>{data.years.map(row => <div key={row.year}><span>{row.year}</span><span className="stream-series" aria-hidden="true"><i style={{ width: row.value / peak * 100 + "%" }}/></span><b>{row.value}{data.unit}</b></div>)}</figure></div>
    {data.insight && <Insight><ArrowText>{data.insight}</ArrowText></Insight>}
    {(data.outlook || data.basis) && <Evidence title="집계 기준">
      {data.outlook && <p>{data.outlook.label} <b>{data.outlook.range}</b> · {data.outlook.basis}</p>}
      {data.basis && <p>{data.basis}</p>}
    </Evidence>}
  </section>;
}

const chartCard = { border: "1px solid var(--report-rule, #e6e3ef)", borderRadius: 12, padding: "18px 20px", margin: "16px 0" };

// 분기별 꺾은선(작은 크기): 같은 분기끼리 전년과 겹쳐 보고, 아직 오지 않은 분기는 점선과 전망 범위 띠로 보여 준다.
function QuarterlyTrendChart({ data }) {
  const { labels, previous, current, forecast } = data;
  const W = 520, H = 170, L = 34, R = 14, T = 22, B = 30, step = 20;
  const all = [...previous.values, ...current.values, forecast?.low, forecast?.high].filter(Number.isFinite);
  const min = Math.floor((Math.min(...all) - 5) / step) * step;
  const max = Math.ceil((Math.max(...all) + 5) / step) * step;
  const x = i => L + (i + 0.5) * (W - L - R) / labels.length;
  const y = v => T + (max - v) / (max - min) * (H - T - B);
  const ticks = [];
  for (let v = max; v >= min; v -= step * 2) ticks.push(v);
  const line = values => values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  const last = current.values.length - 1;
  const next = current.values.length;
  const showForecast = forecast && next < labels.length;
  const mid = showForecast ? (forecast.low + forecast.high) / 2 : 0;
  const summary = `${current.label} ${current.values.map((v, i) => `${labels[i]} ${v}${data.unit}`).join(", ")}` +
    (showForecast ? `, ${labels[next]} 전망 ${forecast.low}~${forecast.high}${data.unit}` : "") + `. ${previous.label} ${previous.values.map((v, i) => `${labels[i]} ${v}${data.unit}`).join(", ")}.`;
  return <figure style={{ margin: 0 }}>
    <h3 style={{ margin: "0 0 2px", fontSize: 15 }}>{data.title}</h3>
    {data.subtitle && <p className="stream-meta" style={{ margin: "0 0 8px" }}>{data.subtitle}</p>}
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} style={{ display: "block", width: "100%", maxWidth: W, height: "auto" }}>
      {ticks.map(v => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#eceaf3"/><text x={L - 6} y={y(v) + 4} fontSize="10" fill="#9a93ad" textAnchor="end">{v}</text></g>)}
      {showForecast && <rect x={x(next) - 14} y={y(forecast.high)} width="28" height={y(forecast.low) - y(forecast.high)} rx="4" fill="#d9d1fb"/>}
      <polyline fill="none" stroke="#c0b8d6" strokeWidth="2" points={line(previous.values)}/>
      <polyline fill="none" stroke="#5e42f5" strokeWidth="2.5" points={line(current.values)}/>
      {showForecast && <line x1={x(last)} y1={y(current.values[last])} x2={x(next)} y2={y(mid)} stroke="#5e42f5" strokeWidth="2.5" strokeDasharray="4 4"/>}
      {previous.values.map((v, i) => <g key={i}><circle cx={x(i)} cy={y(v)} r="2.5" fill="#c0b8d6"/><text x={x(i)} y={y(v) - 7} fontSize="10" fill="#8a849c" textAnchor="middle">{v}</text></g>)}
      {current.values.map((v, i) => <g key={i}><circle cx={x(i)} cy={y(v)} r="3.5" fill="#5e42f5"/><text x={x(i)} y={y(v) + 16} fontSize="11" fontWeight="700" fill="#3617ce" textAnchor="middle">{v}</text></g>)}
      {showForecast && <text x={x(next)} y={y(forecast.low) + 14} fontSize="11" fontWeight="700" fill="#3617ce" textAnchor="middle">{forecast.low}~{forecast.high}</text>}
      {labels.map((label, i) => <text key={label} x={x(i)} y={H - 8} fontSize="11" fill="#555" textAnchor="middle">{label}</text>)}
    </svg>
    <p className="stream-meta" style={{ margin: "6px 0 0" }}><b style={{ color: "#5e42f5" }}>━</b> {current.label} · <b style={{ color: "#c0b8d6" }}>━</b> {previous.label}{showForecast && ` · ${labels[next]} 띠는 전망 범위`}</p>
  </figure>;
}

// 올해 흐름 그래프: 가운데 선을 기준으로 줄어든 쪽은 파랑 ▼, 늘어난 쪽은 빨강 ▲로 그린다.
function DeltaBars({ data, bare = false }) {
  const peak = Math.max(...data.items.map(item => Math.abs(item.value)), 1);
  return <figure style={bare ? { margin: 0 } : { ...chartCard, marginInline: 0 }}>
    {!bare && <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>{data.title}</h3>}
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "2px 12px", margin: "0 0 10px" }}>
      {data.subtitle && <p className="stream-meta" style={{ margin: 0 }}>{data.subtitle}</p>}
      <span className="stream-meta" style={{ margin: 0 }}><span style={{ color: "#2f6fe4", fontWeight: 700 }}>▼ 감소</span> · <span style={{ color: "#e5484d", fontWeight: 700 }}>▲ 증가</span></span>
    </div>
    {data.items.map(item => {
      const up = item.value > 0;
      const color = up ? "#e5484d" : "#2f6fe4";
      const width = Math.abs(item.value) / peak * 40;
      const side = up ? "left" : "right";
      const text = `${up ? "▲" : "▼"}${Math.abs(item.value)}${data.unit}`;
      return <div key={item.label} style={{ display: "grid", gridTemplateColumns: "minmax(96px, 150px) minmax(0, 1fr)", alignItems: "center", margin: "9px 0", fontSize: 14 }}>
        <span>{item.label}</span>
        <span style={{ position: "relative", height: 22 }} role="img" aria-label={`${item.label} ${up ? "증가" : "감소"} ${Math.abs(item.value)}${data.unit}`}>
          <i style={{ position: "absolute", left: "50%", top: -4, bottom: -4, width: 1, background: "#bbb" }}/>
          <b style={{ position: "absolute", top: 3, height: 16, borderRadius: 3, background: color, width: width + "%", [side]: "50%" }}/>
          <span style={{ position: "absolute", top: 0, lineHeight: "22px", fontSize: 13, fontWeight: 700, color, whiteSpace: "nowrap", [side]: `calc(50% + ${width}% + 6px)` }}>{text}</span>
        </span>
      </div>;
    })}
  </figure>;
}

// Step 2.1 · 재해 통계와 전망. 분기별 꺾은선, 다가오는 분기 대비·전망, 올해 흐름 그래프를 보여 주고,
// 올해 흐름 설명과 눈에 띄는 변화 문장은 접어 둔다(#stats AI 요약과 같은 문장이라서).
function OutlookReport({ data = outlookReportSample }) {
  return <section className="fatal-report">
    <header className="fatal-report-heading"><h2>재해 통계와 전망</h2></header>
    {data.source && <p className="stream-meta">{data.source}</p>}
    {(data.trend || data.prepare || data.outlook) && <div style={{ ...chartCard, display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: "8px 32px", alignItems: "center" }}>
      {data.trend && <QuarterlyTrendChart data={data.trend}/>}
      <div>
        {data.prepare && <Insight label="다가오는 분기 대비"><ArrowText>{data.prepare}</ArrowText></Insight>}
        {data.outlook && <Insight label="전망이 뜻하는 것"><ArrowText>{data.outlook}</ArrowText></Insight>}
      </div>
    </div>}
    {(data.flow || data.changes?.items?.length > 0) && <Evidence title="올해 흐름">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: "16px 32px", alignItems: "center", paddingBottom: 20 }}>
        {data.changes?.items?.length > 0 && <div style={{ border: "1px solid var(--report-rule, #d9d5e6)", borderRadius: 12, padding: "16px 20px" }}><DeltaBars data={data.changes} bare/></div>}
        {data.flow && <p style={{ margin: 0, lineHeight: 1.75 }}><ArrowText>{data.flow}</ArrowText></p>}
      </div>
    </Evidence>}
    {data.notable?.length > 0 && <Evidence title="눈에 띄는 변화">
      <ul>{data.notable.map((item, i) => <li key={i}><b>{item.category}</b> <ArrowText>{item.text}</ArrowText></li>)}</ul>
    </Evidence>}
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
    <section className="base-report report-spread"><header><StepLabel number={2}>같은 분기 통계 대조</StepLabel><h2>{quarterContrastSample.title}</h2></header><div>
      <QuarterContrast/>
      <div className="analysis-actions"><button disabled={!!preparing} onClick={() => reveal("stats-report")}>{preparing === "stats-report" ? "재해 통계 구성 중…" : opened.includes("stats-report") ? "전체 재해 통계 보기 ↓" : "재해 통계와 전망 보기"}</button></div></div>
    </section>
    {opened.includes("stats-report") && <FollowUp id="stats-report"><StepLabel number="2.1">재해 통계와 전망</StepLabel><OutlookReport/></FollowUp>}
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
