import { ListIcon } from "./ListIcon";
import { useCallback, useEffect, useLayoutEffect, useId, useRef, useState } from "react";
import { collectedFor, dateLabel, monthStatus, selectedDay } from "../briefing/monthData";
import { AxIssueBody } from "./AxIssueBody";
import { state } from "../features/session";
import { quarterContrastSample, outlookReportSample } from "./statsReport";
import { weeklyChecklistSample } from "./weeklyChecklist";
import { arrowLinkStyle } from "./arrowLink";
import { isServerNews } from "../features/newsApi";
import { useAgentBriefing } from "./agentApi";
import { toAccidentReports, toStatsReports, toTodaySummary } from "./agentAdapters";
import { todaySummarySample } from "./todaySummary";
import { accidentReportSamples } from "./accidentReport";
import ScrollIndex from "@/components/kokonutui/scroll-index";
import "./scroll-index.css";
import "./stream.css";

function Insight({ children, label = "Agent 인사이트" }) {
  return <div className="stream-insight"><b>{label}</b>{children}</div>;
}

// 글자가 차례로 써지는 효과. delay만큼 기다렸다가 시작하고, 모션 줄이기 설정이면 바로 전부 보여 준다.
const TYPING_MS = 30;
const MAX_PASSAGE_MS = 1700;

function useTypedCount(total, started, delay = 0, onComplete) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!started) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    if (motion.matches) { setCount(total); onComplete?.(); return; }
    let frame, timer;
    function begin() {
      const start = performance.now();
      function tick(now) {
        const next = Math.min(total, Math.floor((now - start) / Math.min(TYPING_MS, MAX_PASSAGE_MS / Math.max(1, total))));
        setCount(next);
        if (next < total) frame = requestAnimationFrame(tick);
        else onComplete?.();
      }
      tick(start);
    }
    timer = setTimeout(begin, delay);
    return () => { clearTimeout(timer); cancelAnimationFrame(frame); };
  }, [started, total, delay, onComplete]);
  return count;
}

function StreamingDiagnosis({ text, started, label = "Agent 긴급 위험 진단", delay = 0, onComplete }) {
  const length = useTypedCount(text.length, started, delay, onComplete);
  return <Insight label={label}><span className="visually-hidden">{text}</span>
    <span aria-hidden="true">{text.slice(0,length)}{started && length > 0 && <i className="typing-cursor" data-done={length === text.length}>▍</i>}</span></Insight>;
}

// 핵심 발견도 사고 개요와 같은 타이핑 효과로, 항목을 위에서부터 차례로 쓴다.
function StreamingFindings({ items, started, delay = 0, label = "Agent 핵심 발견", onComplete }) {
  const total = items.reduce((sum, text) => sum + text.length, 0);
  const length = useTypedCount(total, started, delay, onComplete);
  let left = length;
  const shown = items.map(text => { const part = text.slice(0, Math.max(0, left)); left -= text.length; return part; });
  const last = shown.reduce((index, part, i) => part ? i : index, -1);
  return <section className="risk-findings" hidden={!length}>
    <h3>{label}</h3>
    {items.map((text, i) => (
      <p key={i} hidden={i > last}>
        <span className="visually-hidden">{text}</span>
        <span aria-hidden="true">{shown[i]}{started && i === last && <i className="typing-cursor" data-done={length === total}>▍</i>}</span>
      </p>
    ))}
  </section>;
}

function useAnalysisRun(run) {
  const [phase, setPhase] = useState(0);
  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const timers = [];
    const clear = () => timers.splice(0).forEach(clearTimeout);
    const observer = new MutationObserver(start);
    function start() {
      clear();
      if (document.querySelector(".agent-sequence")) {
        setPhase(0);
        observer.observe(document.body, { childList: true });
        return;
      }
      observer.disconnect();
      if (motion.matches) { setPhase(4); return; }
      setPhase(1);
      [450, 1800, 3400].forEach((delay, index) => {
        timers.push(setTimeout(() => setPhase(index + 2), delay));
      });
    }
    start();
    motion.addEventListener("change", start);
    return () => { clear(); observer.disconnect(); motion.removeEventListener("change", start); };
  }, [run]);
  return phase;
}

function Evidence({ title, children, className = "", defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return <div className={"stream-evidence " + className}>
    <button type="button" className="stream-disclosure" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
      <span>{title}</span>
      <svg className="stream-chevron" aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none">
        <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </button>
    <div id={id} className="stream-fold" inert={!open} aria-hidden={!open}><div>{children}</div></div>
  </div>;
}

function StepLabel({ number, children }) {
  const step = `Step ${number}`;
  return <p className="briefing-step-label" data-step={number} data-briefing-index={`${step} · ${children}`}><b>{step}</b> · {children}</p>;
}

// 제목 안에서 강조할 구절(highlight)만 빨간 형광펜으로 그린다. 구절이 제목에 없으면 제목을 그대로 보여 준다.
function headlineParts(headline = "", highlight = "") {
  const at = highlight ? headline.indexOf(highlight) : -1;
  if (at < 0) return headline;
  return [headline.slice(0, at), <mark key="m">{highlight}</mark>, headline.slice(at + highlight.length)];
}

// Step 1 · 사고 패턴 추출. 제목·개요·핵심 발견·현장 수칙은 받은 문장 그대로 보여 주고, 사례 표는 기본으로 펼친다.
function RiskSignal({ started, onComplete, showStats, showEvidence, report = accidentReportSamples[0] }) {
  const { badge, figure } = report;
  const [completedOverview, setCompletedOverview] = useState(null);
  const finishOverview = useCallback(() => setCompletedOverview(report.overview), [report.overview]);
  const cases = report.cases || [];
  // 개요 → 핵심 발견 순서로 타이핑하고, 그 뒤에 나머지 블록이 차례로 나타난다.
  return <section className="stream-signal">
    <div className="risk-lead">
      {badge && <div className="signal-alert"><i aria-hidden="true"/>{[badge.type, badge.place].filter(Boolean).join(" · ")}{badge.date && <small>{badge.date}</small>}</div>}
      <h1>{headlineParts(report.headline, report.highlight)}</h1>
      <div className="risk-analysis-flow">
        {report.overview && <StreamingDiagnosis started={started} text={report.overview} onComplete={report.findings?.length ? finishOverview : onComplete} delay={400} label="Agent 사고 개요"/>}
        {report.findings?.length > 0 && <StreamingFindings started={started && (!report.overview || completedOverview === report.overview)} items={report.findings} onComplete={onComplete} delay={report.overview ? 200 : 0}/>}
        {report.statsInsight?.length > 0 && <aside hidden={!showStats} className="risk-stats-note">
          <h3>사고 통계</h3>
          <div className="risk-stats-copy">{report.statsInsight.map((sentence, index) => (
              <p key={index}>{sentence.split(/((?:[▲▼]\s*)?[\d,]+(?:\.\d+)?\s*(?:%p|%|명|건|배))/g).map((part, i) =>
                i % 2 ? <strong key={i} className={part.startsWith("▲") ? "stat-increase" : part.startsWith("▼") ? "stat-decrease" : undefined}>{part}</strong> : part
              )}</p>
            ))}</div>
        </aside>}

      </div>

    </div>
    <div className="risk-exhibit">
    {figure && <figure><div className="stream-illustration"><img src={figure.src} alt={figure.alt || ""} style={{ display: "block", width: "100%", height: "auto", borderRadius: 12 }}/></div>
      {figure.caption && <figcaption style={{ display: "block" }}><b>{figure.caption}</b></figcaption>}</figure>}

    </div>
    <div hidden={!showEvidence} className="risk-evidence-row">
      <div className="risk-evidence-group">
        {report.rules?.length > 0 && <Evidence title={`현장 수칙 ${report.rules.length}가지`}><ol>{report.rules.map((text, i) => <li key={i}>{text}</li>)}</ol></Evidence>}
        {report.legal?.length > 0 && <Evidence title={`관련 법령 ${report.legal.length}건`}><ol>{report.legal.map((text, i) => <li key={i}>{text}</li>)}</ol></Evidence>}
        </div>
      <div className="risk-evidence-group">
      {cases.length > 0 && <Evidence title={report.casesTitle || "이번 사고와 비슷한 재해조사 사례"}>
        <dl className="risk-cases">
          {cases.map((item, index) => (
            <div key={index}>
              <dt>{item.kind}</dt>
              <dd>{item.text}</dd>
            </div>
          ))}
        </dl>
        {report.caseSummary && <p>{report.caseSummary}</p>}
      </Evidence>}
      {report.gaps?.length > 0 && <Evidence title="확인되지 않은 정보"><ul>{report.gaps.map((text, i) => <li key={i}>{text}</li>)}</ul></Evidence>}
      </div>
    </div>
  </section>;
}

// Step 3 · 관련 소식 선별. 점검 문장은 받은 그대로 보여 준다.
function WeeklyChecklist({ checklist = weeklyChecklistSample, total, wait, children }) {
  const items = checklist.items || [];
  if (wait) {
    return (
      <section className="base-report report-spread">
        <header><StepLabel number={3}>관련 소식 선별</StepLabel></header>
        <div><p className="stream-meta">{wait}</p></div>
      </section>
    );
  }
  if (!items.length && !children) return null;
  return <section data-gen="wait" className="base-report report-spread team-checklist">
    <header>
      <StepLabel number={3}>관련 소식 선별</StepLabel>
      <h2>우리 팀이 확인할 소식</h2>
      {(total > 0 || checklist.basis) && <p className="stream-meta">
        {total > 0 && `전체 ${total}건 중 우리 팀과 관련된 소식 1건을 골랐습니다.`}
        {checklist.basis && <span className="team-checklist-source">선정한 소식 · {checklist.basis}</span>}
      </p>}
    </header>
    <ol className="daily-lines">{items.map((item, i) => <li key={i}>
      <span aria-hidden="true">{i + 1}.</span><strong>{item.text}</strong>
    </li>)}</ol>
    {children}
  </section>;
}

// 전체 통계 화면으로 이어지는 화살표. 줄 오른쪽 끝에 둔다.
function GenerationButton({ busy, disabled, label, busyLabel, onClick }) {
  return <button type="button" className="generation-button" disabled={busy || disabled} onClick={onClick}>
    <span aria-hidden="true">✦</span>
    <span>{busy ? busyLabel : label}</span>
  </button>;
}

function StatsGo() {
  return <button type="button" data-content-go="stats" style={{ ...arrowLinkStyle, marginLeft: "auto", paddingInlineEnd: 0, display: "inline-flex", alignItems: "center", gap: 6 }}>
    <ListIcon/>
    전체 통계 보기
  </button>;
}

// 증감 표시(▲/▼ + 숫자)를 색 화살표로 바꿔 그린다. 늘면 빨강, 줄면 파랑이고 나머지 문장은 그대로 둔다.
function ArrowText({ children }) {
  return String(children).split(/([▲▼]\s?[\d.,]+\s?(?:%p|%|명|건))/g).map((part, i) => i % 2
    ? <span key={i} style={{ color: part[0] === "▲" ? "var(--flow-increase, #e5484d)" : "var(--flow-decrease, #2f6fe4)", fontWeight: 700, whiteSpace: "nowrap" }}>{part}</span>
    : part);
}

// Step 2 · 같은 분기 통계 대조
function QuarterContrast({ data = quarterContrastSample }) {
  if (!data.years?.length) return null;
  const latest = data.years.at(-1);
  const peak = Math.max(...data.years.map(row => row.value), 1);
  return <section className="season-report">
    <div className="stream-stats"><div><small>{data.latestLabel}</small><p className="stream-kpi">{latest.value}<small>{data.unit}</small></p>
      {data.trend && <span className="trend-alert" style={/^\s*▼/.test(data.trend) ? { background: "#eaf1fd", color: "#2f6fe4" } : undefined}>{data.trend}</span>}</div>
      <div>
      <figure className="stream-bars" aria-label={data.title}>
        {data.source && <figcaption className="quarter-source">{data.source}</figcaption>}
        {data.years.map(row => (
        <div key={row.year} className={row.year === latest.year ? "quarter-row latest" : "quarter-row"}>
          <span>{row.year}</span>
          <span className="quarter-measure">
            <i aria-hidden="true" style={{ width: row.value / peak * 100 + "%" }}/>
            <b>{row.value}{data.unit}</b>
          </span>
        </div>
      ))}
      </figure></div></div>
    {data.insight && <Insight><ArrowText>{data.insight}</ArrowText></Insight>}
    {(data.outlook || data.basis) && <Evidence title="집계 기준">
      {data.outlook && <p>{data.outlook.label} <b>{data.outlook.range}</b> · {data.outlook.basis}</p>}
      {data.basis && <p>{data.basis}</p>}
    </Evidence>}
  </section>;
}

const chartCard = { border: "1px solid var(--report-rule, #e6e3ef)", borderRadius: 12, padding: "18px 20px", margin: "16px 0" };

// 분기별 꺾은선(작은 크기): 같은 분기끼리 전년과 겹쳐 보고, 아직 오지 않은 분기는 점선과 예상 범위로 보여 준다.
function QuarterlyTrendChart({ data }) {
  const { labels, previous, current, forecast } = data;
  if (!labels?.length || !previous?.values?.length || !current?.values?.length) return null;
  const W = 440, H = 174, L = 32, R = 4, T = 23, B = 39, step = 20;
  const all = [...previous.values, ...current.values, forecast?.low, forecast?.high].filter(Number.isFinite);
  const min = Math.floor((Math.min(...all) - 5) / step) * step;
  const max = Math.ceil((Math.max(...all) + 5) / step) * step;
  const x = i => L + (i + 0.5) * (W - L - R) / labels.length;
  const y = v => T + (max - v) / (max - min) * (H - T - B);
  const ticks = [];
  for (let v = max; v >= min; v -= step * 2) ticks.push(v);
  const line = values => values.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  const next = current.values.length;
  const showForecast = forecast && next < labels.length;
  const forecastY = showForecast ? y((forecast.low + forecast.high) / 2) : null;
  const summary = `${current.label} ${current.values.map((v, i) => `${labels[i]} ${v}${data.unit}`).join(", ")}` +
    (showForecast ? `, ${labels[next]} 전망 ${forecast.low}~${forecast.high}${data.unit}` : "") + `. ${previous.label} ${previous.values.map((v, i) => `${labels[i]} ${v}${data.unit}`).join(", ")}.`;
  return <figure className="quarter-trend-figure" style={{ margin: 0 }}>
    <figcaption className="quarter-trend-caption">
      <h3 style={{ margin: 0, fontSize: 16 }}>{data.title}</h3>
      <div className="quarter-trend-key">
        <span>{current.label}</span><span>{previous.label}</span>
        {showForecast && <span>{labels[next]} 전망</span>}
      </div>
      {data.subtitle && <p className="stream-meta" style={{ margin: 0 }}>{data.subtitle}</p>}
    </figcaption>
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={summary} style={{ display: "block", width: "100%", maxWidth: W, height: "auto" }}>
      {ticks.map(v => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="#eceaf3"/><text x={L - 6} y={y(v) + 4} fontSize="12" fill="#696473" textAnchor="end">{v}</text></g>)}
      {showForecast && <g stroke="#3617ce" strokeWidth="1.6" strokeLinecap="round">
        <line x1={x(next - 1)} y1={y(current.values[next - 1])}
          x2={x(next)} y2={forecastY} strokeDasharray="3 4"/>
        <circle cx={x(next)} cy={forecastY} r="4.5" fill="white" strokeWidth="2.5"/>
      </g>}
      <polyline fill="none" stroke="#968fa4" strokeWidth="2" points={line(previous.values)}/>
      <polyline fill="none" stroke="#3617ce" strokeWidth="3" points={line(current.values)}/>
      {previous.values.map((v, i) => <g key={i}><circle cx={x(i)} cy={y(v)} r="2.5" fill="#968fa4"/><text x={x(i)} y={y(v) - 8} fontSize="12" fill="#645e71" textAnchor="middle" stroke="#fff" strokeWidth="3" paintOrder="stroke" strokeLinejoin="round">{v}</text></g>)}
      {current.values.map((v, i) => <g key={i}><circle cx={x(i)} cy={y(v)} r="4.5" fill="white" stroke="#3617ce" strokeWidth="2.5"/><text x={x(i)} y={y(v) + 18} fontSize="13" fontWeight="700" fill="#3617ce" textAnchor="middle" stroke="#fff" strokeWidth="3" paintOrder="stroke" strokeLinejoin="round">{v}</text></g>)}
      {showForecast && <text x={x(next)} y={forecastY + 18} fontSize="13" fontWeight="700" fill="#3617ce" textAnchor="middle" stroke="#fff" strokeWidth="3" paintOrder="stroke" strokeLinejoin="round">{forecast.low}~{forecast.high}</text>}
      {labels.map((label, i) => <text key={label} x={x(i)} y={H - 8} fontSize="13" fill="#555" textAnchor="middle">{label}</text>)}
    </svg>
  </figure>;
}

// 올해 흐름 그래프: 가운데 선을 기준으로 줄어든 쪽은 파랑 ▼, 늘어난 쪽은 빨강 ▲로 그린다.
function DeltaBars({ data, bare = false }) {
  if (!data.items?.length) return null;
  const peak = Math.max(...data.items.map(item => Math.abs(item.value)), 1);
  return <figure style={bare ? { margin: 0 } : { ...chartCard, marginInline: 0 }}>
    {!bare && <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>{data.title}</h3>}
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "2px 12px", margin: "0 0 10px" }}>
      {data.subtitle && <p className="stream-meta" style={{ margin: 0 }}>{data.subtitle}</p>}
      <span className="stream-meta" style={{ margin: 0 }}><span style={{ color: "var(--flow-decrease, #2f6fe4)", fontWeight: 700 }}>▼ 감소</span> · <span style={{ color: "var(--flow-increase, #e5484d)", fontWeight: 700 }}>▲ 증가</span></span>
    </div>
    {data.items.map(item => {
      const up = item.value > 0;
      const flat = !item.value;
      const color = flat ? "#8a849c" : up ? "var(--flow-increase, #e5484d)" : "var(--flow-decrease, #2f6fe4)";
      const width = Math.abs(item.value) / peak * 28;
      const side = up ? "left" : "right";
      const text = flat ? "변화 없음" : `${up ? "▲" : "▼"}${Math.abs(item.value)}${data.unit}`;
      return <div key={item.label} style={{ display: "grid", gridTemplateColumns: "minmax(96px, 150px) minmax(0, 1fr)", alignItems: "center", margin: "9px 0", fontSize: 14 }}>
        <span className="delta-label">{item.label}</span>
        <span style={{ position: "relative", height: 22 }} role="img" aria-label={flat ? `${item.label} 변화 없음` : `${item.label} ${up ? "증가" : "감소"} ${Math.abs(item.value)}${data.unit}`}>
          <i style={{ position: "absolute", left: "50%", top: -4, bottom: -4, width: 1, background: "#bbb" }}/>
          <b style={{ position: "absolute", top: 3, height: 16, borderRadius: 3, background: color, width: width + "%", [side]: "50%" }}/>
          <span style={{ position: "absolute", top: 0, lineHeight: "22px", fontSize: 13, fontWeight: 700, color, whiteSpace: "nowrap", [side]: `calc(50% + ${width}% + 6px)` }}>{text}</span>
        </span>
      </div>;
    })}
  </figure>;
}

function OutlookReport({ data = outlookReportSample }) {
  const flowSentences = data.flow?.trim().split(/(?<=[.!?。])\s+/) ?? [];
  return <section className="fatal-report">
    <header className="fatal-report-heading"><h2>재해 통계와 전망</h2></header>
    {(data.trend || data.prepare || data.outlook) && <div className="quarter-outlook-layout" style={chartCard}>
      {data.trend && <QuarterlyTrendChart data={data.trend}/>}
      {(data.prepare || data.outlook) && <div className="quarter-outlook-notes">
        {data.prepare && <Insight label="다가오는 분기 대비"><ArrowText>{data.prepare}</ArrowText></Insight>}
        {data.outlook && <Insight label="전망이 뜻하는 것"><ArrowText>{data.outlook}</ArrowText></Insight>}
      </div>}
    </div>}
    {(data.flow || data.changes?.items?.length > 0) && <section className="outlook-detail">
      <h3>올해 흐름</h3>
      <div className="outlook-flow">
        {data.changes?.items?.length > 0 && <div className="outlook-flow-chart"><DeltaBars data={data.changes} bare/></div>}
        {flowSentences[0] && <div className="outlook-flow-copy">
          <p className="outlook-flow-lead"><ArrowText>{flowSentences[0]}</ArrowText></p>
          {flowSentences.length > 1 && <p><ArrowText>{flowSentences.slice(1).join(" ")}</ArrowText></p>}
        </div>}
      </div>
    </section>}
    {data.notable?.length > 0 && <section className="outlook-detail">
      <h3>눈에 띄는 변화</h3>
      <ul>{data.notable.map((item, i) => <li key={i}><b>{item.category}</b> <ArrowText>{item.text}</ArrowText></li>)}</ul>
    </section>}
    {data.source && <details className="stream-meta"><summary>통계 기준</summary><p>{data.source}</p></details>}
  </section>;
}

function scrollToReport(id) {
  const target = document.getElementById(id);
  const focusTarget = target?.querySelector(".digest-section-title") ?? target;
  focusTarget?.focus({ preventScroll: true });
  target?.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth", block: "start" });
}

function FollowUp({ id, children, className = "" }) {
  return <section className={`follow-report ${className}`.trim()} id={id} tabIndex={-1}>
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
  const day = selectedDay();
  const date = dateLabel(day);
  const team = state.demoUser?.team || "안전보건팀";
  const items = collectedFor(day);
  const monthState = monthStatus();
  const [opened, setOpened] = useState([]);
  const [caseIndex, setCaseIndex] = useState(0);
  useEffect(() => setCaseIndex(0), [date]);
  // 서버 모드는 /api/home/agent 응답을, 데모 모드는 시안 값을 쓴다. 사고 분석(cases)은 사고가 있는 날에만 채워지고, 없는 날은 null이다.
  const live = isServerNews();
  const agent = useAgentBriefing(date.replaceAll(".", "-"), live);
  const brief = agent.data;
  // 서버 모드는 /api/home/agent 응답이 준비되면 소식 목록 조회가 실패해도 브리핑을 보여 준다(그 목록은 건수 표시에만 쓰인다)
  const status = monthState === "error" && live && agent.status === "ok" && brief?.status === "ready" ? "ok" : monthState;
  const wait = !live ? "" : agent.status === "loading" ? "분석 결과를 불러오는 중입니다." : agent.status === "error" ? "분석 결과를 불러오지 못했습니다." : brief && brief.status !== "ready" ? "분석을 준비 중입니다." : "";
  // 응답이 준비됐는데 사고 분석(cases)이 null이면 그날 새 사고가 없다는 뜻이다. 이 경우 Step 1은 한 줄, Step 2는 재해 통계와 전망, Step 3은 오늘 소식으로 바꿔 보여 준다.
  const accidents = live ? toAccidentReports(brief?.cases) : [];
  const reports = live ? accidents.map(a => a.report) : accidentReportSamples;
  const noAccident = live && brief?.status === "ready" && !accidents.length;
  const stats = live ? toStatsReports(brief?.overview, accidents.length ? accidents[caseIndex % accidents.length]?.statsType : undefined) : { contrast: quarterContrastSample, outlook: outlookReportSample };
  const summary = live ? toTodaySummary(brief) : todaySummarySample;
  // 상단 상태바 건수는 아래 Step 3.1 도넛과 같은 값(에이전트 HOME_SUMMARY.total, 대상일 기준)을 쓴다. 값이 없으면 선택한 날짜의 /contents 건수로 대신한다.
  const collected = live ? summary.total ?? items.length : items.length;
  const pendingReport = useRef(null);
  const timeline = useRef(null);
  useLayoutEffect(() => {
    if (pendingReport.current) scrollToReport(pendingReport.current);
    pendingReport.current = null;
  }, [opened]);
  const [preparing, setPreparing] = useState([]);
  const timers = useRef(new Map());
  useEffect(() => {
    const active = timers.current;
    return () => active.forEach(clearTimeout);
  }, []);
  function reveal(id) {
    if (opened.includes(id)) return scrollToReport(id);
    if (timers.current.has(id)) return;
    setPreparing(previous => [...previous, id]);
    const timer = setTimeout(() => {
      if (id === "daily-report") pendingReport.current = id;
      setOpened(previous => [...previous, id]);
      setPreparing(previous => previous.filter(report => report !== id));
      timers.current.delete(id);
    }, id === "stats-report" ? (matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 1200) : 450);
    timers.current.set(id, timer);
  }
  const phase = useAnalysisRun(date);
  // 2·3단계 블록은 화면에 들어올 때 에이전트가 생성하듯 나타난다.
  // 수동 탐색은 타이핑과 독립적으로 허용하고, 자동 스크롤만 앞 단계 완료를 기다린다.
  const lead = reports.length ? reports[caseIndex % reports.length] : null;
  const runKey = JSON.stringify([date, caseIndex, lead?.overview, lead?.findings]);
  const [finished, setFinished] = useState(null);
  const complete = useCallback(() => setFinished(runKey), [runKey]);
  const typing = phase >= 2;
  const hasText = Boolean(lead?.overview || lead?.findings?.length);
  const genReady = typing && (!hasText || finished === runKey);
  const [tail, setTail] = useState({ key: null, stage: 0 });
  const hasStats = Boolean(lead?.statsInsight?.length);
  useEffect(() => {
    if (!genReady) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setTail({ key: runKey, stage: 2 });
      return;
    }
    const evidenceDelay = hasStats ? 450 : 0;
    const evidence = setTimeout(() => setTail({ key: runKey, stage: 1 }), evidenceDelay);
    const action = setTimeout(() => setTail({ key: runKey, stage: 2 }), evidenceDelay + 1000);
    return () => { clearTimeout(evidence); clearTimeout(action); };
  }, [genReady, runKey, hasStats]);
  const tailStage = genReady && tail.key === runKey ? tail.stage : 0;
  const manuallyNavigated = useRef(false);
  useEffect(() => {
    manuallyNavigated.current = false;
    const cancel = () => { manuallyNavigated.current = true; };
    const controller = new AbortController();
    for (const event of ["wheel", "touchstart", "pointerdown", "keydown"]) {
      window.addEventListener(event, cancel, { passive: true, signal: controller.signal });
    }
    return () => controller.abort();
  }, [date]);
  const firstReady = tailStage === 2 && Boolean(lead) && !wait;
  const secondReady = Boolean(noAccident ? stats.outlook : stats.contrast);
  const [arrived, setArrived] = useState(null);
  useEffect(() => {
    if (!firstReady || !timeline.current) return;
    const step = arrived === runKey ? 2 : 1;
    if (step === 2 && !secondReady) return;
    const blocks = Array.from(timeline.current.children);
    const findStep = n => blocks.find(block => block.querySelector(`[data-step="${n}"]`));
    const source = findStep(step);
    const target = findStep(step + 1);
    if (!source || !target) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let frame, pause;
    let active = true;
    function draw(now, start, from, to) {
      if (!active) return;
      const t = Math.min(1, (now - start) / 1650);
      const progress = t * t * t * (10 + t * (-15 + 6 * t));
      const skip = motion.matches || manuallyNavigated.current;
      source.style.setProperty("--line-progress", String(skip ? 1 : progress));
      if (!skip) window.scrollTo({ top: from + (to - from) * progress, behavior: "instant" });
      if (!skip && t < 1) {
        frame = requestAnimationFrame(time => draw(time, start, from, to));
        return;
      }
      if (target.dataset.gen === "wait") target.dataset.gen = "in";
      if (step === 1) setArrived(runKey);
    }
    async function start() {
      if (source.dataset.gen === "wait") source.dataset.gen = "in";
      source.getBoundingClientRect(); // Apply entry styles before reading their animations.
      const animations = source.getAnimations({ subtree: true }).filter(a =>
        a.effect?.getTiming().iterations !== Infinity && a.playState === "running"
      );
      await Promise.allSettled(animations.map(a => a.finished));
      if (!active) return;
      pause = setTimeout(() => {
        const from = window.scrollY;
        const to = Math.max(from, from + target.querySelector("[data-step]").getBoundingClientRect().top - innerHeight * .24);
        frame = requestAnimationFrame(time => draw(time, time, from, to));
      }, motion.matches ? 0 : 400);
    }
    start();
    return () => { active = false; clearTimeout(pause); cancelAnimationFrame(frame); };
  }, [firstReady, secondReady, arrived, runKey, status]);
  // 의존성 배열을 일부러 두지 않는다: 단계(Step 2.1, 3.1 등)가 펼쳐질 때마다 새로 생기는 [data-gen="wait"] 요소를
  // 다시 찾아 관찰해야 해서 매 렌더 뒤에 실행한다. 배열을 넣으면 요소를 만드는 상태를 모두 나열해야 하고,
  // 하나라도 빠지면 그 단계가 "wait" 상태로 남아 화면에 나타나지 않는다.
  useEffect(() => {
    if (!typing) return;
    const targets = [...document.querySelectorAll('.briefing-timeline [data-gen="wait"]')];
    if (!targets.length) return;
    if (typeof IntersectionObserver === "undefined") { targets.forEach(el => { el.dataset.gen = "in"; }); return; }
    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      entry.target.dataset.gen = "in";
      observer.unobserve(entry.target);
    }), { threshold: 0, rootMargin: "0px" });
    targets.forEach(el => observer.observe(el));
    return () => observer.disconnect();
  });
  return <article className="agent-layout sirens-stream" data-entry-ready={typing}>
    <header className="stream-hub">
      <div className="stream-hub-intro">
        <span className="hub-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="24" height="24" focusable="false"><path fill="currentColor" d="M12 0Q14.5 9.5 24 12Q14.5 14.5 12 24Q9.5 14.5 0 12Q9.5 9.5 12 0Z"/></svg>
        </span>
        <strong>Sirens Agent 실시간 브리핑</strong>
      </div>
      <div className="hub-status-group">
        <p>{live ? team : `${team} · 통신 설비 유지보수`} <time dateTime={date.replaceAll(".", "-")}>분석 기준일 {date}</time></p>
      {!typing ? <span className="briefing-status" role="status">브리핑 자료 분석 중…</span> : status === "ok" ? <span className="briefing-status" role="status">{[
        "브리핑 준비 중", `수집 소식 ${collected}건 분석 중`, "사내 공정과 대조 중", "브리핑 구성 중", `수집 소식 ${collected}건 분석 완료`
      ][phase]}</span> : <p role="status">{status === "loading" ? "선택한 날짜의 자료를 불러오는 중입니다." : "선택한 날짜의 수집 자료를 불러오지 못했습니다."}</p>}
      </div>
    </header>
    {typing && <div className="indexed-briefing">
    <ScrollIndex scroller="window" selector="[data-briefing-index]" className="indexed-body">
    <div ref={timeline} className="briefing-timeline">
    <div id="risk-report" tabIndex={-1}><StepLabel number={1}>사고 패턴 추출</StepLabel>
    {reports.length ? <RiskSignal key={runKey} started={typing} showStats={genReady} showEvidence={tailStage >= 1} onComplete={complete} report={reports[caseIndex % reports.length]}/> : <p className="stream-meta" style={{ margin: "16px 0" }}>{noAccident ? "오늘은 새로 확인된 중대재해가 없습니다." : wait || "표시할 사고 분석이 아직 없습니다."}</p>}
    {tailStage === 2 && reports.length > 1 && <div className="other-news-action">
      <button type="button" onClick={() => { setCaseIndex(i => (i + 1) % reports.length); scrollToReport("risk-report"); }}>다른 사고 분석하기</button>
    </div>}
    </div>
    {noAccident ? (stats.outlook
      ? <FollowUp id="stats-report" className="after-step-one"><StepLabel number={2}>재해 통계와 전망</StepLabel><OutlookReport data={stats.outlook}/></FollowUp>
      : <section data-gen="wait" className="base-report report-spread"><header><StepLabel number={2}>재해 통계와 전망</StepLabel></header><div><p className="stream-meta">{wait || "이 날짜의 통계 분석이 아직 없습니다."}</p><div className="analysis-actions"><StatsGo/></div></div></section>
    ) : <>
    <section data-gen="wait" className="base-report report-spread quarter-comparison"><header><StepLabel number={2}>같은 분기 통계 대조</StepLabel>{stats.contrast && <div className="quarter-heading"><h2>{stats.contrast.title}</h2><StatsGo/></div>}</header><div>
      {stats.contrast ? <QuarterContrast data={stats.contrast}/> : <p className="stream-meta">{wait || "이 날짜의 통계 분석이 아직 없습니다."}</p>}
      <div className="analysis-actions generation-actions">{stats.outlook && (
        <GenerationButton label={opened.includes("stats-report") ? "전망으로 이동" : "전망 생성"} busyLabel="생성 중…" busy={preparing.includes("stats-report")}
          onClick={() => reveal("stats-report")}/>
      )}{!stats.contrast && <StatsGo/>}</div>
      {preparing.includes("stats-report") && <p className="outlook-progress" role="status">분기별 수치와 주요 변화를 정리하고 있어요…</p>}</div>
    </section>
    {stats.outlook && opened.includes("stats-report") && <FollowUp id="stats-report" className="generated-outlook"><StepLabel number="2.1">재해 통계와 전망</StepLabel><OutlookReport data={stats.outlook}/></FollowUp>}
    <WeeklyChecklist wait={wait} total={collected} checklist={live ? accidents[caseIndex % (accidents.length || 1)]?.checklist || { items: [] } : weeklyChecklistSample}>
      {status === "ok" && !opened.includes("daily-report") && <div className="analysis-actions generation-actions">
        <GenerationButton label="데일리 분석하기" busyLabel="분석 중…" busy={preparing.includes("daily-report")}
          disabled={Boolean(wait)} onClick={() => reveal("daily-report")}/>
      </div>}
    </WeeklyChecklist>
    </>}
    {status === "ok" && (noAccident || opened.includes("daily-report")) && <FollowUp id="daily-report" className={noAccident ? "" : "generated-daily"}><StepLabel number={noAccident ? 3 : "3.1"}>{noAccident ? "오늘 소식" : "데일리 상세 분석"}</StepLabel><div className="agent-briefing restored-daily">{wait ? <p className="stream-meta" style={{ margin: "16px 0" }}>{wait}</p> : <AxIssueBody mode="daily" summary={summary}/>}</div></FollowUp>}
    </div>
    <PdfDownload timeline={timeline} date={date} team={team} ready={status === "ok" && !wait && typing}/>
    </ScrollIndex></div>}
  </article>;
}
