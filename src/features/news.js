import { suggestedShareReason } from "./mail.js";
import { isAgentMode } from "./mode.js";
import { safe, state } from "./session.js";
import { sourceTexts } from "../data/sources.js";
import { widgetIcon } from "./subscriptions.js";
import { referenceSirens } from "../data/posters.js";
import { orderedArticles } from "./catalog.js";
import { inRange, periodKey, periodRange } from "./period.js";
import {
  getCounts,
  getDetail,
  getList,
  getRange,
  getRelated,
  isServerNews,
  lastKnownPages,
} from "./newsApi.js";
const newsPageSize = 10;
let currentNewsPage = 1;
let newsQuery = "";
let showArticleAnalysis = false;
function articleAnalysis(n) {
  // 분석 박스는 에이전트 모드에서만 보여 준다(기본 모드에서는 원문 중심)
  if (!isAgentMode()) return "";
  const readings = {
    9: "광주 사례에서 작업자는 절단 중인 측면 철판에 기대고 있었습니다. 원문에서 주목할 대목은 절단이 끝난 직후 몸을 받치던 지지점이 달라졌다는 점입니다.",
    51: "한파에 노출되는 작업 조건과 예방 정보가 전달되는 언어를 함께 다룬 기사입니다. 외국인 근로자에게 17개 언어로 자료를 제공한다는 점에서, 보호 대상을 정하는 일과 그 대상에게 정보가 닿는 일의 차이를 볼 수 있습니다.",
    52: "11월 한 달 동안 배포된 사고 알림을 모은 자료입니다. 개별 알림은 사고 경위를 살피는 데 유용하며, 공개된 알림 수만으로 전체 사고 빈도를 판단하기는 어렵습니다.",
    53: "철골 위를 이동하는 과정에서 발생한 추락입니다. 광주 사례와 같은 추락 유형이지만, 이 사례에서는 작업 지점 사이의 이동 경로가 사고를 이해하는 단서입니다.",
  };
  const text = n.server
    ? getDetail(n).data?.analysis
    : readings[n.id] || suggestedShareReason(n);
  if (!text) return "";
  const first = text.split(/(?<=[.!?])\s+|\n/)[0].trim();
  const rest = text.slice(first.length).trim();
  return `<section class="collection-note ai-note" aria-label="AI 분석"><h3><span aria-hidden="true">✦</span> AI가 먼저 읽은 핵심</h3><p>${safe(first)}</p>${
    rest
      ? `<details class="article-analysis" ${showArticleAnalysis ? "open" : ""}><summary id="article-analysis-heading">AI 분석 더 보기</summary>${rest
          .split(/\n+/)
          .map((p) => `<p class="article-body">${safe(p)}</p>`)
          .join("")}</details>`
      : ""
  }</section>`;
}
const LAW_KIND_LABEL = { NOTICE: "입법·행정예고", PUBLICATION: "개정 공포", INSTRUCTION: "훈령·예규·고시" };
// 서버 법령은 상세가 알려 주는 종류(kind)에 따라 표시를 바꾼다. 상세를 받기 전에는 "법령"
const kindLabel = (kind, article) => {
  if (kind === "법령" && article?.server) {
    const d = getDetail(article).data;
    if (d?.kind === "INSTRUCTION") return d.instructionType || LAW_KIND_LABEL.INSTRUCTION;
    return LAW_KIND_LABEL[d?.kind] || "법령";
  }
  return (
    {
      뉴스: "News",
      법령: "입법예고",
      사이렌: "중대재해 사이렌",
      고용노동부: "고용노동부 동향",
    }[kind] || kind
  );
};
const sirenFor = (n) => n.poster;
function originalParagraphs(n) {
  return sourceTexts[n.id].paragraphs
    .map((text) => `<p class="article-body">${safe(text)}</p>`)
    .join("");
}
function ministryNotice(n) {
  const sections = originalParagraphs(n);
  const files = sourceTexts[n.id].files
    .map(([title, url]) => {
      const format = title.split(".").pop().toUpperCase();
      return `<li><a class="notice-file" href="${safe(url)}" target="_blank" rel="noopener noreferrer">
      <span class="notice-file-icon">${widgetIcon("file")}</span>
      <span class="notice-file-copy"><strong>${safe(title)}</strong>${format ? `<span>${safe(format)}</span>` : ""}</span>
      <span class="notice-file-action">파일 열기 ${widgetIcon("external")}</span>
    </a></li>`;
    })
    .join("");
  return `<section class="ministry-notice original-reading-column" id="notice-preview" tabindex="-1"><h3>공지 원문</h3>${sections}
    ${files ? `<div class="notice-attachments"><h3>첨부파일</h3><ul>${files}</ul></div>` : ""}
</section>`;
}
const paragraphs = (text) =>
  String(text || "")
    .split(/\n+/)
    .filter((t) => t.trim())
    .map((t) => `<p class="article-body">${safe(t)}</p>`)
    .join("");
const section = (title, inner) => (inner ? `<section><h3>${title}</h3>${inner}</section>` : "");
const fact = (label, value) => (String(value ?? "").trim() ? `<li><strong>${label}</strong> ${safe(value)}</li>` : "");
const httpUrl = (url) => (/^https?:\/\//i.test(url || "") ? url : "");
function attachmentList(files) {
  const items = (files || [])
    .filter((f) => httpUrl(f.url))
    .map((f) => {
      const title = f.filename || "첨부파일";
      return `<li><a class="notice-file" href="${safe(f.url)}" target="_blank" rel="noopener noreferrer">
      <span class="notice-file-icon">${widgetIcon("file")}</span>
      <span class="notice-file-copy"><strong>${safe(title)}</strong>${f.format ? `<span>${safe(f.format)}</span>` : ""}</span>
      <span class="notice-file-action">파일 열기 ${widgetIcon("external")}</span>
    </a></li>`;
    })
    .join("");
  return items ? `<div class="notice-attachments"><h3>첨부파일</h3><ul>${items}</ul></div>` : "";
}
const originLink = (url, label) =>
  httpUrl(url) ? `<a class="related-link" href="${safe(url)}" target="_blank" rel="noopener noreferrer">${label} ↗</a>` : "";
// 사이렌 상세의 관련 뉴스(오른쪽 열)와 관련 법령(사진 아래). 없으면 "없습니다", 실패하면 짧게 안내합니다
function relatedState(part, empty) {
  if (part.status === "loading") return '<p class="small muted related-empty loading-delayed">불러오는 중…</p>';
  if (part.status === "error") return '<p class="small muted related-empty">불러오지 못했어요.</p>';
  return part.items.length ? "" : `<p class="small muted related-empty">${empty}</p>`;
}
const VERDICT = "VERDICT_NEWS";

// 판결 기사 제목 맨 앞의 "[2심 판결문]" 같은 표기에서 심급만 읽는다. 서버가 심급을 따로 주지 않아서, 표기가 없으면 배지를 달지 않는다.
const trialOf = (title) => /^\s*\[\s*(\d)\s*심/.exec(String(title || ""))?.[1];
const withoutTrialPrefix = (title) => String(title).replace(/^\s*\[[^\]]*\]\s*/, "");

// 관련 뉴스·판결 보도 한 줄 (제목 + 날짜 · 원문 링크). 판결 보도는 제목 앞에 심급 배지를 붙인다.
function relatedNewsItem(i, { trial = false } = {}) {
  const date = String(i.contentDate || "").slice(0, 10).replaceAll("-", ".");
  const meta = [date ? `<time>${safe(date)}</time>` : "", originLink(i.sourceUrl, "원문 링크")].filter(Boolean).join(" · ");
  const level = trial ? trialOf(i.title) : "";
  const badge = level ? `<b class="trial-badge">${level}심</b> ` : "";
  // 배지가 심급을 보여 주므로 제목 맨 앞의 "[2심 판결문]" 표기는 걷어 중복을 피한다.
  const title = level ? withoutTrialPrefix(i.title) : i.title;
  return `<li><span class="related-title">${badge}${safe(title)}</span>${meta ? `<span class="related-meta">${meta}</span>` : ""}</li>`;
}

function verdictTitleItem({ title, sourceUrl }) {
  const label = safe(title); // 배지가 없는 자리라 "[1심 판결문]" 표기를 남겨 심급을 구분한다
  const url = httpUrl(sourceUrl);
  const text = url
    ? `<a href="${safe(url)}" target="_blank" rel="noopener noreferrer" style="text-decoration: underline">${label}</a>`
    : label;
  return `<p class="article-body">${text}</p>`;
}

// 사이렌 상세: 관련 뉴스 + 판결 보도(있을 때만)
function sirenNews(n) {
  const part = getRelated(n).news;
  const news = part.items.filter((i) => i.relationType !== VERDICT); // relationType이 없던 옛 응답도 여기로
  const newsList = news.map((i) => relatedNewsItem(i)).join("");
  const newsSection = `<section class="siren-related siren-related-news"><h3>관련 뉴스</h3>${
    newsList ? `<ul>${newsList}</ul>` : relatedState({ ...part, items: news }, "관련 뉴스가 없습니다.")
  }</section>`;
  return newsSection + verdictNews(part.items);
}
function verdictNews(items, { titlesOnly = false } = {}) {
  const verdicts = items.filter((i) => i.relationType === VERDICT);
  // 1심 → 2심 순서로 보이도록 보도일이 이른 것부터 놓는다(날짜가 같으면 서버가 준 순서 그대로, 날짜가 없는 것은 맨 아래).
  const dated = verdicts.filter((i) => i.contentDate).sort((a, b) => String(a.contentDate).localeCompare(String(b.contentDate)));
  const ordered = [...dated, ...verdicts.filter((i) => !i.contentDate)];
  if (titlesOnly) return section("판결 보도", ordered.map(verdictTitleItem).join(""));
  const verdictList = ordered.map((item) => relatedNewsItem(item, { trial: true })).join("");
  return verdictList
    ? `<section class="siren-related siren-related-verdict"><h3>판결 보도</h3><ul>${verdictList}</ul></section>`
    : "";
}
function sirenLaws(n) {
  const part = getRelated(n).laws;
  const list = part.items
    .map((i) => {
      const link = originLink(i.sourceUrl, "법령 원문");
      return `<li><div class="law-row"><span class="related-title">${safe(i.articleTitle)}</span>${link}</div>${
        i.content ? `<details class="law-text"><summary>조문 보기</summary><div class="law-text-body" data-lenis-prevent>${safe(i.content)}</div></details>` : ""
      }</li>`;
    })
    .join("");
  return `<section class="siren-related siren-related-laws"><h3>관련 법령</h3>${list ? `<ul>${list}</ul>` : relatedState(part, "관련 법령이 없습니다.")}</section>`;
}
function serverDetail(n) {
  const { status, data: d } = getDetail(n);
  if (status === "loading") return '<p class="small muted loading-delayed">불러오는 중…</p>';
  if (status === "error" || !d) return '<p class="small muted">상세 내용을 불러오지 못했어요. 잠시 후 다시 시도해 주세요.</p>';
  if (n.type === "NEWS") {
    const summary = d.summary || n.body;
    const body = d.bodyText
      ? `<section class="original-reading-column"><h3>기사 원문</h3>${paragraphs(d.bodyText)}<p class="small muted">${safe(d.licenseNote || "")}</p></section>`
      : "";
    // 원문 링크는 화면 위쪽 버튼(원문 링크 가기 ↗)이 맡는다
    const hasLink = /^https?:\/\//i.test(d.sourceUrl || "");
    const relatedVerdicts = verdictNews(getRelated(n).news.items, { titlesOnly: true });
    if (!summary && !d.bodyText)
      return `<p class="small muted">요약 정보가 아직 없습니다.${hasLink ? " 위쪽 원문 링크에서 내용을 확인해 주세요." : ""}</p>` + relatedVerdicts;
    return section("기사 요약", paragraphs(summary)) + relatedVerdicts + body;
  }
  if (n.type === "MOEL") {
    const body = d.bodyText || d.summary || n.body;
    return `<section class="ministry-notice original-reading-column" id="notice-preview" tabindex="-1"><h3>공지 원문</h3>${paragraphs(body)}${attachmentList(d.attachments)}</section>`;
  }
  if (n.type === "SIREN") {
    const facts = [
      fact("발생", [d.accidentDate, d.accidentTime && String(d.accidentTime).slice(0, 5)].filter(Boolean).join(" ")),
      fact("지역", d.region),
      fact("업종", d.industry),
      fact("재해유형", d.accidentType),
      fact("원인물", d.causeObject),
    ].join("");
    const prevention = (d.preventionMeasures || []).map((m) => `<li>${safe(m)}</li>`).join("");
    const image = d.imageUrl || d.sourceImageUrl;
    return `<div class="synced-siren"><div class="siren-poster-col">${image ? `<button type="button" class="poster-button" data-poster="server" data-poster-src="${safe(image)}" data-poster-title="${safe(d.title || n.title)}" aria-label="사이렌 원본 이미지 확대"><img src="${safe(image)}" alt="${safe(d.title || n.title)}" loading="lazy"><span>원본 이미지 크게 보기</span></button>` : ""}${sirenLaws(n)}</div>
      <div class="siren-context">${section("사고 개요", paragraphs(d.description || n.body) + (facts ? `<ul class="plain-list">${facts}</ul>` : ""))}${section("예방 대책", prevention ? `<ul>${prevention}</ul>` : "")}${sirenNews(n)}</div></div>`;
  }
  if (d.kind === "PUBLICATION") {
    const items = d.items || [];
    const list = items
      .map((i, idx) => {
        const facts = [fact("공포일", i.promulgationDate), fact("시행일", i.effectiveDate), fact("소관", i.issuingOrganization)].join("");
        // 개정 전이 없으면 신설 조항이다
        // 공백만 있는 값은 paragraphs()가 걸러 주므로, 결과 문자열로 있는지 판단한다
        const before = paragraphs(i.beforeText);
        const after = paragraphs(i.afterText);
        const compare =
          before || after
            ? `<div class="law-comparison"><div><h4>개정 전</h4>${before || '<p class="small muted">없음 (신설)</p>'}</div><div><h4>개정 후</h4>${after || '<p class="small muted">-</p>'}</div></div>`
            : "";
        const heading = [i.targetName, i.amendmentType].map((t) => String(t || "").trim()).filter(Boolean).join(" · ") || `항목 ${idx + 1}`;
        return `<details${items.length === 1 ? " open" : ""}><summary>${safe(heading)}</summary>${facts ? `<ul class="plain-list">${facts}</ul>` : ""}${paragraphs(i.majorChanges)}${compare}</details>`;
      })
      .join("");
    return section("제·개정 항목", list) || paragraphs(n.body);
  }
  if (d.kind === "INSTRUCTION") {
    const facts = [fact("종류", d.instructionType), fact("번호", d.ruleNumber), fact("담당 부서", d.departmentName)].join("");
    const body = paragraphs(d.bodyText);
    const files = attachmentList(d.attachments);
    // 훈령·예규·고시는 본문이 짧고 실제 내용이 첨부파일에 있는 경우가 많다
    const hint = !body && files ? '<p class="small muted">상세 내용은 아래 첨부파일에서 확인할 수 있어요.</p>' : "";
    const content = section("본문", body) + hint + files || paragraphs(n.body);
    return (facts ? `<ul class="plain-list">${facts}</ul>` : "") + content;
  }
  const dates = [
    fact("공고일", d.announcedOn),
    fact("의견 제출", [d.opinionStartDate, d.opinionEndDate].filter(Boolean).join(" ~ ")),
  ].join("");
  return (dates ? `<ul class="plain-list">${dates}</ul>` : "") + section("개정 이유", paragraphs(d.purpose)) + section("주요 내용", paragraphs(d.majorChanges)) || paragraphs(n.body);
}
function articleUrl(n) {
  return n.server ? httpUrl(getDetail(n).data?.sourceUrl) : n.url;
}
// 상세 제목·날짜. 목록에 없는 소식(메일 링크 등으로 바로 연 경우)은 제목·날짜가 비어 있으므로 상세 응답 값으로 채운다
function articleHeading(n) {
  const d = n.server ? getDetail(n).data : null;
  return {
    title: n.title || d?.title || "",
    date: n.date || String(d?.contentDate || "").slice(0, 10),
  };
}
// 선택한 기간(이번 달·지난 7일·전체·직접 선택)에 수집된 소식 수. 서버에서 아직 못 받았으면 ""
function newsCount(kind) {
  const range = periodRange();
  const countKind = (list) => (kind === "전체" ? list.length : list.filter((a) => a.kind === kind).length);
  if (!isServerNews()) return countKind(orderedArticles.filter((a) => inRange(a.date, range)));
  if (range) {
    const entry = getRange(range);
    return entry.status === "ok" ? countKind(entry.items) : "";
  }
  const c = getCounts();
  if (!c) return "";
  const type = { 뉴스: "NEWS", 법령: "LAW", 고용노동부: "MOEL", 사이렌: "SIREN" }[kind];
  return type ? (c[type] ?? 0) : Object.values(c).reduce((a, b) => a + b, 0);
}
function newsDetail(n) {
  if (n.server) return serverDetail(n);
  if (n.kind === "고용노동부") return ministryNotice(n);
  const siren = sirenFor(n);
  const asset = referenceSirens[siren];
  if (asset)
    return `<div class="synced-siren"><button type="button" class="poster-button" data-poster="${siren}" aria-label="사이렌 원본 이미지 확대"><img src="${asset.img}" alt="${safe(asset.title)}"><span>원본 이미지 크게 보기</span></button>
      <div class="siren-context"><section><h3>사고 개요</h3><strong>${safe(asset.title)}</strong><p class="article-body">${safe(asset.summary)}</p>
        </section><section><h3>관련 뉴스</h3>${asset.news.map((i) => `<details><summary>${safe(i.title)}</summary><p>${safe(i.meta || asset.summary)}</p></details>`).join("")}
        </section><section><h3>법령·기준</h3>${asset.laws.map((i) => `<details><summary>${safe(i.title)}</summary><p>${safe(i.body)}</p></details>`).join("")}
      </section></div></div>`;
  if (n.kind === "뉴스" && sourceTexts[n.id])
    return `<section class="original-reading-column"><h3>기사 원문</h3>${originalParagraphs(n)}<p class="small muted">출처 · 대한민국 정책브리핑 (공공누리 제1유형)</p></section>`;
  if (n.kind === "법령") {
    const comparison =
      n.id === 3
        ? [
            "점검 일지에 점검일과 발견한 위험요인을 기록합니다.",
            "같은 일지에 조치 내용과 조치 완료일도 기록합니다.",
            "위험요인을 발견한 시점부터 조치를 마친 시점까지 같은 일지에서 확인할 수 있습니다.",
          ]
        : [
            "사업장 규모를 기준으로 적용 대상을 구분합니다.",
            "사업장 규모와 해당 작업 수행 여부를 함께 봅니다.",
            "사업장 규모가 같아도 해당 작업을 수행하는지에 따라 판단 결과가 달라질 수 있습니다.",
          ];
    return `<p class="article-body">${safe(n.body)}</p><h3>개정 전후 비교 예시</h3><div class="law-comparison">
      <div><h4>개정 전(현행)</h4><p>${comparison[0]}</p></div><div><h4>개정 후(안)</h4><p>${comparison[1]}</p></div>
      </div><h3>무엇이 달라지나요?</h3><p>${comparison[2]}</p>`;
  }
  return `<h3>${n.kind === "뉴스" ? "기사 본문" : "주요 내용"}</h3><p class="article-body">${safe(n.body)}</p>`;
}
// 홈에서 누른 소식이 현재 페이지 목록(최신 10건)에 없어도 그 소식을 그대로 열기 위해 기억해 둔다.
// 다른 소식을 고르거나 검색·분류를 바꾸면 쓰지 않는다.
let pinnedArticle = null;
export function setPinnedArticle(article) {
  pinnedArticle = article || null;
}
function pinnedFallback() {
  const a = pinnedArticle;
  if (!a || a.id !== state.current || state.search.trim()) return null;
  return state.filter === "전체" || state.filter === a.kind ? a : null;
}
const matchesSearch = (n, terms) => terms.every((term) => [n.title, n.org, n.body].join(" ").toLowerCase().includes(term));
// 탭·페이지·기간을 바꿀 때 새 목록이 올 때까지 직전 목록·상세를 유지해 화면이 비는 깜빡임을 막는다.
let lastServerSelection = null;
let lastServerOwner = "";
if (typeof window !== "undefined") {
  window.addEventListener("auth-expired", () => {
    lastServerSelection = null;
    lastServerOwner = "";
  });
}
// 기간을 고른 경우: 기간 안의 소식을 모두 받아 종류·검색어로 거르고 10건씩 나눈다
function getRangeSelection(range) {
  const entry = getRange(range);
  if (entry.status === "loading" && !entry.items.length && lastServerSelection) {
    return {
      ...lastServerSelection,
      article: pinnedFallback() || lastServerSelection.article,
      status: "loading",
    };
  }
  const terms = state.search.trim().toLowerCase().split(/\s+/);
  const matches = entry.items.filter((n) => (state.filter === "전체" || state.filter === n.kind) && matchesSearch(n, terms));
  const pages = Math.max(1, Math.ceil(matches.length / newsPageSize));
  currentNewsPage = Math.min(currentNewsPage, pages);
  const rows = matches.slice((currentNewsPage - 1) * newsPageSize, currentNewsPage * newsPageSize);
  const n = rows.find((item) => item.id === state.current) || pinnedFallback() || rows[0];
  if (n) state.current = n.id;
  const result = { rows, article: n, pages, total: matches.length, status: entry.status, truncated: entry.truncated };
  if (entry.status === "ok") lastServerSelection = rows.length ? result : null;
  return result;
}
function getServerSelection() {
  const owner = String(state.demoUser?.id ?? "");
  if (owner !== lastServerOwner) {
    lastServerOwner = owner;
    lastServerSelection = null;
  }
  const range = periodRange();
  if (range) return getRangeSelection(range);
  let entry = getList(state.filter, state.search, currentNewsPage);
  if (entry.status === "ok" && currentNewsPage > entry.pages) {
    currentNewsPage = entry.pages;
    entry = getList(state.filter, state.search, currentNewsPage);
  }
  if (entry.status === "loading" && lastServerSelection) {
    return {
      ...lastServerSelection,
      article: pinnedFallback() || lastServerSelection.article,
      pages: lastKnownPages(),
      status: "loading",
    };
  }
  const rows = entry.status === "ok" ? entry.items : [];
  const n = rows.find((item) => item.id === state.current) || pinnedFallback() || rows[0];
  if (n) state.current = n.id;
  const result = {
    rows,
    article: n,
    pages: entry.status === "ok" ? entry.pages : lastKnownPages(),
    total: entry.total,
    status: entry.status,
  };
  if (entry.status === "ok") lastServerSelection = rows.length ? result : null;
  return result;
}
function getNewsSelection() {
  const queryKey = state.filter + "\0" + state.search + "\0" + periodKey();
  if (newsQuery !== queryKey) {
    currentNewsPage = 1;
    newsQuery = queryKey;
  }
  if (isServerNews()) return getServerSelection();
  const terms = state.search.trim().toLowerCase().split(/\s+/);
  const range = periodRange();
  const matches = orderedArticles.filter(
    (n) => (state.filter === "전체" || state.filter === n.kind) && inRange(n.date, range) && matchesSearch(n, terms),
  );
  const pages = Math.max(1, Math.ceil(matches.length / newsPageSize));
  currentNewsPage = Math.min(currentNewsPage, pages);
  const rows = matches.slice(
    (currentNewsPage - 1) * newsPageSize,
    currentNewsPage * newsPageSize,
  );
  const n = rows.find((item) => item.id === state.current) || pinnedFallback() || rows[0];
  if (n) state.current = n.id;
  return {
    rows,
    article: n,
    pages,
    total: matches.length,
    status: "ok",
  };
}
const mailDraft = () => state.mailQueue.find((q) => q.status === "pending");

function setShowArticleAnalysis(value) {
  showArticleAnalysis = value;
}
function setCurrentNewsPage(value) {
  currentNewsPage = value;
}
export {
  kindLabel,
  mailDraft,
  getNewsSelection,
  articleAnalysis,
  articleUrl,
  articleHeading,
  newsCount,
  newsDetail,
  currentNewsPage,
  setCurrentNewsPage,
  setShowArticleAnalysis,
  showArticleAnalysis,
};
