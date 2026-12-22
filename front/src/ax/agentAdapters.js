// /api/home/agent 응답을 화면이 쓰는 모양(시안 파일의 모양)으로 바꿉니다.
// 문장은 가공하지 않고 그대로 넘기며, 증감 부호(+18명, -54명)만 ▲/▼로 바꿔 색 화살표로 그리게 합니다.
const KIND = { news: "뉴스", siren: "사이렌", law: "법령", moel: "고용노동부" };
const INDUSTRY = { construction: "건설업", manufacturing: "제조업", other: "기타" };

export function arrows(text) {
  return String(text ?? "").replace(/(?<![\d.])([+\-−])\s?(\d[\d.,]*\s?(?:%p|%|명|건))/g, (_, sign, rest) => (sign === "+" ? "▲" : "▼") + rest);
}
const texts = list => (Array.isArray(list) ? list.map(item => item?.text).filter(Boolean) : []);

// 계절 위험: weather.season에 든 위험만 골라 이름·위험·대응 문장을 그대로 보여 준다.
function toWeatherItems(weather) {
  const byCode = new Map((weather?.hazards || []).map(h => [h.code, h]));
  return (weather?.season || []).map(code => byCode.get(code)).filter(Boolean).map(h => ({
    category: h.name,
    title: (h.risks || []).join(" · "),
    advice: h.advice || [],
  }));
}

// Step 3.1 오늘 소식 요약
export function toTodaySummary(data) {
  const home = data?.home;
  const summary = { title: "오늘 소식 요약", weather: toWeatherItems(data?.weather) };
  if (!home) return summary;
  summary.headline = home.insight?.text || "";
  summary.issues = [...(home.issues || [])].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99)).map(issue => ({
    label: ["오늘의 이슈", issue.highlight].filter(Boolean).join(" · "),
    title: issue.title,
    text: issue.summary,
  }));
  summary.counts = (home.counts || []).filter(c => KIND[c.key]).map(c => ({ kind: KIND[c.key], label: c.label, count: c.count }));
  summary.total = home.total;
  summary.countsKey = /^\d{4}-\d{2}-\d{2}$/.test(home.target_date || "") ? home.target_date : "";
  summary.countsDate = /^\d{4}-\d{2}-\d{2}$/.test(home.target_date || "") ? home.target_date.slice(5).replace("-", ".") : "";
  return summary;
}

// Step 1 사고 분석(cases.groups[].cases[])과 Step 3 점검 문장(report.checklist).
// 사고마다 { report: Step 1 화면용, checklist: Step 3 화면용 }을 만든다. 문장은 가공하지 않고 그대로 넘긴다.
const listText = list => (Array.isArray(list) ? list.map(item => item?.text).filter(Boolean) : []);
// 응답에 강조 구절 필드가 없어서, 제목의 마지막 쉼표(, )나 줄표( — ) 뒤 구절을 빨갛게 강조한다. 구분이 없으면 강조하지 않는다.
// 서버가 report.headline[0].highlight를 내려주면 그 값을 먼저 쓴다.
function headlineHighlight(text) {
  const comma = text.lastIndexOf(", ");
  const dash = text.lastIndexOf(" — ");
  const [at, len] = dash > comma ? [dash, 3] : [comma, 2];
  return at > 0 ? text.slice(at + len).trim() : "";
}
export function toAccidentReports(cases) {
  const out = [];
  for (const group of cases?.groups || []) {
    for (const c of group.cases || []) {
      const r = c.report;
      if (!r) continue;
      // 일러스트 주소의 호스트는 자리표시자라서 경로(/illustrations/…)만 써서 우리 정적 파일을 가리킨다.
      let src;
      try { src = new URL(c.illustration?.url, "http://local").pathname; } catch { src = ""; }
      out.push({
        // 통계 이름과 맞추는 공식 유형(예: "물체에 맞음"). 화면에 보이는 accident_type("맞음")과 다를 수 있다.
        statsType: c.official_type || group.official_type || c.accident_type || group.accident_type || "",
        report: {
          badge: { type: c.accident_type || group.accident_type || "", place: c.region || "", date: c.accident_date ? `${String(c.accident_date).replaceAll("-", ".")} 사고` : "" },
          headline: listText(r.headline)[0] || r.title || "",
          highlight: r.headline?.[0]?.highlight || headlineHighlight(listText(r.headline)[0] || ""),
          overview: listText(r.summary).join(" "),
          findings: listText(r.findings),
          rules: listText(r.prevention),
          figure: src.startsWith("/illustrations/") ? { src, alt: c.illustration?.name || "", caption: r.title || "" } : null,
          casesTitle: "이번 사고와 비슷한 재해조사 사례",
          cases: listText(r.causes).map(text => ({ kind: "재해조사 사례", text })),
          legal: listText(r.legal),
          statsInsight: listText(r.statistics_insight).map(arrows),
          gaps: (Array.isArray(r.gaps) ? r.gaps : []).map(g => (typeof g === "string" ? g : g?.text)).filter(Boolean),
        },
        checklist: { basis: r.title || "", items: listText(r.checklist).map(text => ({ text, evidence: [] })) },
      });
    }
  }
  return out;
}

const firstFatalities = (list, year, quarter) => list.find(q => q.year === year && q.quarter === quarter)?.fatalities;

// Step 2(같은 분기 통계 대조)와 Step 2.1(재해 통계와 전망). overview가 없으면 둘 다 null.
// accidentType: Step 1에 보이는 사고의 유형. 주면 Step 2도 그 유형의 통계로 맞춘다(없거나 통계에 없는 유형이면 목표 유형, 그것도 없으면 전체).
export function toStatsReports(overview, accidentType) {
  const d = overview?.data;
  const none = { contrast: null, outlook: null };
  if (!d?.overall) return none;
  const [year, quarter] = String(overview.quarter || "").split("-Q").map(Number);
  if (!year || !quarter) return none;
  const basis = d.basis || {};
  const months = p => `${Number(p.start.slice(5, 7))}~${Number(p.end.slice(5, 7))}월`;
  const period = basis.period?.start && basis.period?.end ? `${basis.period.start.slice(0, 4)}년 ${months(basis.period)} ${basis.kind === "provisional" ? "잠정" : "확정"}` : "";
  const evidence = overview.evidence || {};
  const analysis = overview.analysis || {};

  // Step 2: 목표 유형(없으면 전체)의 같은 분기 사고사망을 최근 3년 비교
  const target = (overview.targets || []).find(t => t.kind === "type");
  const types = d.accident_types?.all || [];
  const byCase = accidentType ? types.find(t => t.name === accidentType) : null;
  const entity = byCase || (target ? types.find(t => t.name === target.label) : null);
  const subjectName = byCase ? accidentType : target?.label;
  const years = (entity || d.overall).quarterly?.filter(q => q.quarter === quarter && q.year < year && Number.isFinite(q.fatalities))
    .sort((a, b) => a.year - b.year).slice(-3).map(q => ({ year: q.year, value: q.fatalities })) || [];
  let contrast = null;
  if (years.length) {
    const subject = entity ? `${subjectName} ` : "";
    const last = years.at(-1);
    let trend = "";
    if (years.length >= 2) {
      const prev = years.at(-2).value;
      if (prev > 0 && last.value !== prev) {
        trend = `${last.value < prev ? "▼" : "▲"} ${Math.round(Math.abs(last.value - prev) / prev * 100)}%`;
        if (years.length >= 3 && last.value < prev && last.value === Math.min(...years.map(y => y.value))) trend += " · 최근 3년 중 최저";
      }
    }
    contrast = {
      title: `${quarter}분기의 ${subject}사고사망`,
      source: [basis.source, `${years[0].year}–${last.year}년 ${quarter}분기(${(quarter - 1) * 3 + 1}~${quarter * 3}월)`].filter(Boolean).join(" · "),
      latestLabel: `${last.year}년 ${quarter}분기 ${subject}사고사망`,
      legend: `${subject}사고사망`,
      unit: "명",
      years,
      trend,
      basis: byCase && byCase.name !== target?.label ? undefined : String(evidence.outlook?.text || "").split("\n").filter(line => line && !line.startsWith("초안")).join(" ") || undefined,
    };
  }

  // Step 2.1: 분기별 꺾은선, 올해 흐름 막대, 흐름·눈에 띄는 변화·대비·전망 문장
  const all = d.overall.quarterly || [];
  // 통계 기준 연도(basis.year)가 발행 연도와 다르면(연초 발행) 기준 연도를 쓴다.
  const statsYear = Number(basis.year) || year;
  // 분기가 중간에 비면 값이 앞으로 당겨져 X축이 밀리므로, 올해와 같은 방식으로 1분기부터 이어지는 값만 쓴다.
  const previous = [];
  for (let q = 1; q <= 4; q++) {
    const v = firstFatalities(all, statsYear - 1, q);
    if (!Number.isFinite(v)) break;
    previous.push(v);
  }
  const current = [];
  for (let q = 1; q <= 4; q++) {
    const v = firstFatalities(all, statsYear, q);
    if (!Number.isFinite(v)) break;
    current.push(v);
  }
  const f = d.overall.forecast?.this_year;
  // 연간 전망에서 누적을 뺀 값은 남은 분기 합계라, 4분기만 남은 3분기 실적 시점에서만 4분기 전망으로 쓴다.
  let forecast = current.length === 3 && f && Number.isFinite(f.low) && Number.isFinite(f.high) && Number.isFinite(f.year_to_date) ? { low: f.low - f.year_to_date, high: f.high - f.year_to_date } : null;
  // 남은 분기 전망이 뒤집히거나 음수면(low > high) 차트가 깨지므로 그리지 않는다
  if (forecast && !(forecast.low >= 0 && forecast.high >= forecast.low)) forecast = null;
  const items = Object.entries(INDUSTRY).filter(([key]) => key !== "other").flatMap(([key, industry]) => (d.accident_types?.[key] || []).map(t => ({ label: `${industry} ${t.name}`, value: t.year_to_date?.change })))
    .filter(item => Number.isFinite(item.value) && item.value !== 0)
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value)).slice(0, 4);
  const outlook = {
    source: [basis.source, period].filter(Boolean).join(" · "),
    trend: previous.length && current.length ? {
      title: "분기별 사고사망자",
      subtitle: `${statsYear - 1}년과 ${statsYear}년 분기별 비교${forecast ? " · 점선은 전망 구간" : ""}`,
      unit: "명",
      labels: ["1분기", "2분기", "3분기", "4분기"],
      previous: { label: `${statsYear - 1}년`, values: previous },
      current: { label: `${statsYear}년`, values: current },
      forecast,
    } : null,
    changes: items.length ? {
      title: "올해 흐름",
      subtitle: `${period.replace(/ (잠정|확정)$/, "")} · 전년 같은 기간 대비 사고사망 증감`,
      unit: "명",
      items,
    } : null,
    flow: arrows(texts(analysis.flow).join(" ")),
    notable: (analysis.notable || []).map(n => ({ category: String(n.category || "").replace(/^target:\d+\s*/, ""), text: arrows(n.text) })),
    prepare: arrows(texts(analysis.prepare).join(" ")),
    outlook: arrows(texts(analysis.outlook).join(" ")),
  };
  const empty = !outlook.trend && !outlook.changes && !outlook.flow && !outlook.notable.length && !outlook.prepare && !outlook.outlook;
  return { contrast, outlook: empty ? null : outlook };
}
