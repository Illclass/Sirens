import { useEffect, useLayoutEffect, useId, useRef, useState } from "react";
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
const TYPING_MS = 18;
// 아래 블록이 나타나기까지 기다리는 시간의 상한. 글이 길어도 이보다 오래 비어 보이지 않게 한다.
const GEN_MAX_MS = 4000;
function useTypedCount(total, started, delay = 0) {
  const [count, setCount] = useState(0);
  useEffect(() => {
    if (!started) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    if (motion.matches) { setCount(total); return; }
    let frame, timer;
    function begin() {
      const start = performance.now();
      function tick(now) {
        const next = Math.min(total, Math.floor((now - start) / TYPING_MS));
        setCount(next);
        if (next < total) frame = requestAnimationFrame(tick);
      }
      tick(start);
    }
    timer = setTimeout(begin, delay);
    return () => { clearTimeout(timer); cancelAnimationFrame(frame); };
  }, [started, total, delay]);
  return count;
}

function StreamingDiagnosis({ text, started, label = "Agent 긴급 위험 진단", delay = 0 }) {
  const length = useTypedCount(text.length, started, delay);
  return <Insight label={label}><span className="visually-hidden">{text}</span>
    <span aria-hidden="true">{text.slice(0,length)}{started && length > 0 && <i className="typing-cursor" data-done={length === text.length}>▍</i>}</span></Insight>;
}

// 핵심 발견도 사고 개요와 같은 타이핑 효과로, 항목을 위에서부터 차례로 쓴다.
function StreamingFindings({ items, started, delay = 0, label = "Agent 핵심 발견" }) {
  const total = items.reduce((sum, text) => sum + text.length, 0);
  const length = useTypedCount(total, started, delay);
  let left = length;
  const shown = items.map(text => { const part = text.slice(0, Math.max(0, left)); left -= text.length; return part; });
  const last = shown.reduce((index, part, i) => part ? i : index, -1);
  return <Insight label={label}><span className="visually-hidden">{items.join("\n")}</span>
    <ol aria-hidden="true" style={{ margin: "4px 0 0", paddingLeft: 20 }}>{items.map((text, i) => shown[i] ? <li key={i}>{shown[i]}{started && i === last && <i className="typing-cursor" data-done={length === total}>▍</i>}</li> : null)}</ol></Insight>;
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

function Evidence({ title, children, className = "", defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen);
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

// 제목 안에서 강조할 구절(highlight)만 빨간 형광펜으로 그린다. 구절이 제목에 없으면 제목을 그대로 보여 준다.
function headlineParts(headline = "", highlight = "") {
  const at = highlight ? headline.indexOf(highlight) : -1;
  if (at < 0) return headline;
  return [headline.slice(0, at), <mark key="m">{highlight}</mark>, headline.slice(at + highlight.length)];
}

// Step 1 · 사고 패턴 추출. 제목·개요·핵심 발견·현장 수칙은 받은 문장 그대로 보여 주고, 사례 표는 기본으로 펼친다.
function RiskSignal({ started, report = accidentReportSamples[0] }) {
  const { badge, figure } = report;
  const cases = report.cases || [];
  // 개요 → 핵심 발견 순서로 타이핑하고, 그 뒤에 나머지 블록이 차례로 나타난다.
  const overviewMs = (report.overview?.length || 0) * TYPING_MS;
  const findingsDelay = report.overview ? overviewMs + 250 : 0;
  const findingsMs = (report.findings || []).reduce((sum, text) => sum + text.length, 0) * TYPING_MS;
  const tail = `${Math.min(findingsDelay + findingsMs + 200, GEN_MAX_MS)}ms`;
  return <section className="stream-signal" style={{ "--gen-delay": tail }}>
    <div className="risk-lead"><div>
      {badge && <div className="signal-alert"><i aria-hidden="true"/>{[badge.type, badge.place].filter(Boolean).join(" · ")}{badge.date && <small>{badge.date}</small>}</div>}
      <h1>{headlineParts(report.headline, report.highlight)}</h1>
      {report.overview && <StreamingDiagnosis started={started} text={report.overview} label="Agent 사고 개요"/>}
      {report.findings?.length > 0 && <StreamingFindings started={started} items={report.findings} delay={findingsDelay}/>}
    </div>
      <div>
      {report.rules?.length > 0 && <Evidence title={`현장 수칙 ${report.rules.length}가지`}><ol>{report.rules.map((text, i) => <li key={i}>{text}</li>)}</ol></Evidence>}
      {report.legal?.length > 0 && <Evidence title={`관련 법령 ${report.legal.length}건`}><ol>{report.legal.map((text, i) => <li key={i}>{text}</li>)}</ol></Evidence>}
      </div>
    </div><div className="risk-exhibit">
    {figure ? <figure><div className="stream-illustration"><img src={figure.src} alt={figure.alt || ""} style={{ display: "block", width: "100%", height: "auto", borderRadius: 12 }}/></div>
      {figure.caption && <figcaption style={{ display: "block" }}><b>{figure.caption}</b></figcaption>}</figure> : <div/>}
    <div>
    {cases.length > 0 && <Evidence title={report.casesTitle || "이번 사고와 비슷한 재해조사 사례"}>
      <table><thead><tr><th>사례</th><th>무엇이 빠져 사고로 이어졌나</th></tr></thead><tbody>{cases.map((c, i) => <tr key={i}><th>{c.kind}</th><td>{c.text}</td></tr>)}</tbody></table>
      {report.caseSummary && <p>{report.caseSummary}</p>}
    </Evidence>}
    {report.statsInsight?.length > 0 && <Insight label="통계로 보면"><ArrowText>{report.statsInsight.join(" ")}</ArrowText></Insight>}
    {report.gaps?.length > 0 && <Evidence title="확인되지 않은 정보"><ul>{report.gaps.map((text, i) => <li key={i}>{text}</li>)}</ul></Evidence>}
    </div>
    </div>
  </section>;
}

// Step 3 · 관련 소식 선별. 점검 문장은 받은 그대로 보여 준다.
function WeeklyChecklist({ checklist = weeklyChecklistSample, total }) {
  const items = checklist.items || [];
  if (!items.length) return null;
  return <section data-gen="wait" className="base-report report-spread"><header><StepLabel number={3}>관련 소식 선별</StepLabel><h2>우리 팀이 확인할 소식</h2><p className="stream-meta">{[total > 0 && `전체 ${total}건 중 1건 선별`, checklist.basis && `${checklist.basis} 기준`].filter(Boolean).join(" · ")}</p></header><div>
    <ol className="daily-lines" style={{ listStyle: "none", padding: 0, display: "grid", gap: 14, margin: "0 0 18px" }}>{items.map((item, i) => <li key={i}>
      <strong>{i + 1}. {item.text}</strong>
    </li>)}</ol>
  </div></section>;
}

// 전체 통계 화면으로 이어지는 화살표. 줄 오른쪽 끝에 둔다.
function StatsGo() {
  return <button type="button" data-content-go="stats" style={{ marginLeft: "auto", ...arrowLinkStyle }}>전체 통계 보기 →</button>;
}

// 증감 표시(▲/▼ + 숫자)를 색 화살표로 바꿔 그린다. 늘면 빨강, 줄면 파랑이고 나머지 문장은 그대로 둔다.
function ArrowText({ children }) {
  return String(children).split(/([▲▼]\s?[\d.,]+\s?(?:%p|%|명|건))/g).map((part, i) => i % 2
    ? <span key={i} style={{ color: part[0] === "▲" ? "#e5484d" : "#2f6fe4", fontWeight: 700, whiteSpace: "nowrap" }}>{part}</span>
    : part);
}

// Step 2 · 같은 분기 통계 대조
function QuarterContrast({ data = quarterContrastSample }) {
  if (!data.years?.length) return null;
  const latest = data.years.at(-1);
  const peak = Math.max(...data.years.map(row => row.value), 1);
  return <section className="season-report">
    <p className="stream-meta">{data.source}</p>
    <div className="stream-stats"><div><small>{data.latestLabel}</small><p className="stream-kpi">{latest.value}<small>{data.unit}</small></p>
      {data.trend && <span className="trend-alert" style={/^\s*▼/.test(data.trend) ? { background: "#eaf1fd", color: "#2f6fe4" } : undefined}>{data.trend}</span>}</div>
      <figure className="stream-bars"><figcaption><span>{data.legend || "떨어짐 사고사망"}</span></figcaption>{data.years.map(row => <div key={row.year}><span>{row.year}</span><span className="stream-series" aria-hidden="true"><i style={{ width: row.value / peak * 100 + "%" }}/></span><b>{row.value}{data.unit}</b></div>)}</figure></div>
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
  if (!labels?.length || !previous?.values?.length || !current?.values?.length) return null;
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
  if (!data.items?.length) return null;
  const peak = Math.max(...data.items.map(item => Math.abs(item.value)), 1);
  return <figure style={bare ? { margin: 0 } : { ...chartCard, marginInline: 0 }}>
    {!bare && <h3 style={{ margin: "0 0 4px", fontSize: 16 }}>{data.title}</h3>}
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: "2px 12px", margin: "0 0 10px" }}>
      {data.subtitle && <p className="stream-meta" style={{ margin: 0 }}>{data.subtitle}</p>}
      <span className="stream-meta" style={{ margin: 0 }}><span style={{ color: "#2f6fe4", fontWeight: 700 }}>▼ 감소</span> · <span style={{ color: "#e5484d", fontWeight: 700 }}>▲ 증가</span></span>
    </div>
    {data.items.map(item => {
      const up = item.value > 0;
      const flat = !item.value;
      const color = flat ? "#8a849c" : up ? "#e5484d" : "#2f6fe4";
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
    <div className="stats-go-row" style={{ display: "flex", justifyContent: "flex-end", marginTop: 16 }}><StatsGo/></div>
  </section>;
}

function scrollToReport(id) {
  const target = document.getElementById(id);
  target?.focus({ preventScroll: true });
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
  const status = monthStatus();
  const [opened, setOpened] = useState([]);
  const [caseIndex, setCaseIndex] = useState(0);
  useEffect(() => setCaseIndex(0), [date]);
  // 서버 모드는 /api/home/agent 응답을, 데모 모드는 시안 값을 쓴다. 사고 분석(cases)은 사고가 있는 날에만 채워지고, 없는 날은 null이다.
  const live = isServerNews();
  const agent = useAgentBriefing(date.replaceAll(".", "-"), live);
  const brief = agent.data;
  const wait = !live ? "" : agent.status === "loading" ? "분석 결과를 불러오는 중입니다." : agent.status === "error" ? "분석 결과를 불러오지 못했습니다." : brief && brief.status !== "ready" ? "분석을 준비 중입니다." : "";
  // 응답이 준비됐는데 사고 분석(cases)이 null이면 그날 새 사고가 없다는 뜻이다. 이 경우 Step 1은 한 줄, Step 2는 재해 통계와 전망, Step 3은 오늘 소식으로 바꿔 보여 준다.
  const accidents = live ? toAccidentReports(brief?.cases) : [];
  const reports = live ? accidents.map(a => a.report) : accidentReportSamples;
  const noAccident = live && brief?.status === "ready" && !accidents.length;
  const stats = live ? toStatsReports(brief?.overview, accidents.length ? accidents[caseIndex % accidents.length]?.statsType : undefined) : { contrast: quarterContrastSample, outlook: outlookReportSample };
  const summary = live ? toTodaySummary(brief) : todaySummarySample;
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
  // 2·3단계 블록은 화면에 들어올 때 에이전트가 생성하듯 나타난다.
  // 1단계 글자가 다 써지기 전에는 본문 높이가 계속 변하므로, 그동안 2단계가 화면 안에 있다고 잘못 판단해
  // 눈에 띄기 전에 먼저 생성되어 버린다. 타이핑이 끝난 뒤부터 화면 진입을 감시한다.
  const lead = reports.length ? reports[caseIndex % reports.length] : null;
  const typingMs = lead ? ((lead.overview?.length || 0) + (lead.findings || []).reduce((n, t) => n + t.length, 0)) * TYPING_MS + 500 : 0;
  const [genReady, setGenReady] = useState(false);
  const typing = phase >= 2 || status !== "ok"; // 불러오기 실패·지연이면 애니메이션 단계를 기다리지 않고 바로 보여 준다
  useEffect(() => {
    setGenReady(false);
    if (!typing) return;
    const id = setTimeout(() => setGenReady(true), Math.min(typingMs, GEN_MAX_MS));
    return () => clearTimeout(id);
  }, [typing, caseIndex, date, typingMs]);
  useEffect(() => {
    if (!genReady) return;
    const targets = [...document.querySelectorAll('.briefing-timeline [data-gen="wait"]')];
    if (!targets.length) return;
    if (typeof IntersectionObserver === "undefined") { targets.forEach(el => { el.dataset.gen = "in"; }); return; }
    const observer = new IntersectionObserver(entries => entries.forEach(entry => {
      if (!entry.isIntersecting) return;
      entry.target.dataset.gen = "in";
      observer.unobserve(entry.target);
    }), { threshold: 0.12, rootMargin: "0px 0px -6% 0px" });
    targets.forEach(el => observer.observe(el));
    return () => observer.disconnect();
  });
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
    {reports.length ? <RiskSignal key={caseIndex % reports.length} started={phase >= 2 || status !== "ok"} report={reports[caseIndex % reports.length]}/> : <p className="stream-meta" style={{ margin: "16px 0" }}>{noAccident ? "오늘은 새로 확인된 중대재해가 없습니다." : wait || "표시할 사고 분석이 아직 없습니다."}</p>}
    {reports.length > 1 && <div className="other-news-action" style={{ display: "flex", justifyContent: "center", margin: "28px 0 8px", "--gen-delay": `${Math.min(Math.max(typingMs - 300, 0), GEN_MAX_MS - 300)}ms` }}>
      <button type="button" onClick={() => { setCaseIndex(i => (i + 1) % reports.length); scrollToReport("risk-report"); }} style={{ padding: "13px 24px", border: "1px solid #aa9bd6", borderRadius: 12, background: "#fff", color: "#3b2a9e", fontWeight: 700, fontSize: 15, cursor: "pointer" }}>다른 소식으로 분석하기</button>
    </div>}
    </div>
    {noAccident ? (stats.outlook
      ? <FollowUp id="stats-report" className="after-step-one"><StepLabel number={2}>재해 통계와 전망</StepLabel><OutlookReport data={stats.outlook}/></FollowUp>
      : <section data-gen="wait" className="base-report report-spread"><header><StepLabel number={2}>재해 통계와 전망</StepLabel></header><div><p className="stream-meta">{wait || "이 날짜의 통계 분석이 아직 없습니다."}</p><div className="analysis-actions"><StatsGo/></div></div></section>
    ) : <>
    <section data-gen="wait" className="base-report report-spread"><header><StepLabel number={2}>같은 분기 통계 대조</StepLabel>{stats.contrast && <h2>{stats.contrast.title}</h2>}</header><div>
      {stats.contrast ? <QuarterContrast data={stats.contrast}/> : <p className="stream-meta">{wait || "이 날짜의 통계 분석이 아직 없습니다."}</p>}
      <div className="analysis-actions">{stats.outlook && <button disabled={!!preparing} onClick={() => reveal("stats-report")}>{preparing === "stats-report" ? "재해 통계 구성 중…" : "재해 통계 전망 보기"}</button>}<StatsGo/></div></div>
    </section>
    {stats.outlook && opened.includes("stats-report") && <FollowUp id="stats-report"><StepLabel number="2.1">재해 통계와 전망</StepLabel><OutlookReport data={stats.outlook}/></FollowUp>}
    <WeeklyChecklist total={live ? summary.total ?? items.length : items.length} checklist={live ? accidents[caseIndex % (accidents.length || 1)]?.checklist || { items: [] } : weeklyChecklistSample}/>
    </>}
    {status === "ok" && !noAccident && !opened.includes("daily-report") && <section data-gen="wait" className="base-report report-spread"><header><StepLabel number="3.1">데일리 상세 분석</StepLabel></header><div><div className="analysis-actions"><button disabled={!!preparing || !!wait} onClick={() => reveal("daily-report")}>{preparing === "daily-report" ? "오늘 소식 요약 구성 중…" : "오늘 소식 요약 보기"}</button></div></div></section>}
    {status === "ok" && (noAccident || opened.includes("daily-report")) && <FollowUp id="daily-report"><StepLabel number={noAccident ? 3 : "3.1"}>{noAccident ? "오늘 소식" : "데일리 상세 분석"}</StepLabel><div className="agent-briefing restored-daily">{wait ? <p className="stream-meta" style={{ margin: "16px 0" }}>{wait}</p> : <AxIssueBody mode="daily" summary={summary}/>}</div></FollowUp>}
    </div>
    <PdfDownload timeline={timeline} date={date} team={team} ready={status === "ok"}/>
    </ScrollIndex></div>
  </article>;
}
