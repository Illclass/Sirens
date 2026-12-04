import { CollectionDonut } from "./CollectionDonut";
import { sourceColors } from "./issue";
import { useLayoutEffect, useRef, useState } from "react";
import { HomeCalendar } from "./HomeCalendar";
import { MonthOverview } from "./MonthOverview";
import { setMobileNewsDetail, state } from "../features/session";
import { setCurrentNewsPage, setPinnedArticle, setShowArticleAnalysis } from "../features/news";
import { render } from "../features/workspace";
import { calendarStatus, collectedFor, dateLabel, dayRetrying, dayStatus, daySummary, isCalendarReady, isDayReady, kindLabel, kindOrder, monthCollected, monthLabel, selectedDay, viewMonth } from "./monthData";
import { periodRange, setPeriod } from "../features/period";

// 홈의 소식(뉴스·법령·고용노동부)을 누르면 아카이빙에서 그 소식을 연다.
function openInArchive(article) {
  // 지난 달 소식을 눌러 왔다면 기간이 "이번 달"이어도 그 소식이 목록에 보이도록 전체 기간으로 바꾼다
  const v = viewMonth();
  const viewed = `${v.year}-${String(v.month).padStart(2, "0")}`;
  const range = periodRange();
  if (range && (viewed < range.from.slice(0, 7) || viewed > range.to.slice(0, 7))) setPeriod({ mode: "all" });
  setShowArticleAnalysis(false);
  state.filter = article.kind;
  state.search = "";
  setCurrentNewsPage(1);
  state.current = article.id;
  setPinnedArticle(article);
  setMobileNewsDetail(true);
  state.page = "news";
  render();
}

const previewLimit = 5;

function Category({ group: { kind, articles }, selected }) {
  const [phase, setPhase] = useState("closed");
  const remaining = articles.length - previewLimit;
  const firstExtra = useRef(null);
  useLayoutEffect(() => {
    if (phase === "open") firstExtra.current?.focus({ preventScroll: true });
  }, [phase]);
  const renderRow = (article, index) => (
    <div
      key={article.id}
      className="share-source-row"
      id={"origin-" + article.id}
    >
      {(
        <button
          type="button"
          ref={index === previewLimit ? firstExtra : undefined}
          className="origin-link"
          onClick={() => openInArchive(article)}
          style={{ border: 0, font: "inherit", textAlign: "left", cursor: "pointer" }}
        >
          <span className="row-title">{article.title}</span>
          <span className="source-arrow" aria-hidden="true">→</span>
        </button>
      )}
    </div>
  );
  const label = kindLabel[kind] || kind;
  const noun = /(뉴스|소식)$/.test(label) ? label : label + " 소식";
  const emptyText = `이 날 수집된 ${noun}${noun.endsWith("뉴스") ? "가" : "이"} 없습니다.`;
  return (
    <section className="kind-digest" data-kind={kind} style={{ "--sector-color": sourceColors[kind] }}>
      <h2 className="daily-kind" data-selected={selected} id={"daily-kind-" + kind} tabIndex={-1}>{kindLabel[kind] || kind}</h2>
      <div className="kind-items">
        {articles.length === 0
          ? <p className="daily-empty">{emptyText}</p>
          : <div className="daily-preview-rows">
              {(phase === "open" ? articles : articles.slice(0, previewLimit)).map(renderRow)}
            </div>}
        {remaining > 0 && phase !== "open" && (
          <button type="button" className="daily-more-count" data-fading={phase === "fading"}
            aria-label={`${kindLabel[kind] || kind} ${remaining}건 더 보기`}
            onClick={() => setPhase(window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "open" : "fading")}
            onAnimationEnd={() => setPhase("open")}>
            +{remaining}
          </button>
        )}
        {remaining > 0 && phase === "open" && (
          <button type="button" className="daily-more-count"
            aria-label={`${kindLabel[kind] || kind} 접기`}
            onClick={() => setPhase("closed")}>
            접기 <span aria-hidden="true">⌃</span>
          </button>
        )}
      </div>
    </section>
  );
}

function EditionSkeleton() {
  return <div className="edition-skeleton" aria-hidden="true">
    {kindOrder.map(kind => <div key={kind}><i/><span><i/><i/></span></div>)}
  </div>;
}

export function IssueBody() {
  const content = useRef(null);
  const dateTransition = useRef(null);
  function cancelDateFade() {
    dateTransition.current?.skipTransition();
    dateTransition.current = null;
    content.current?.removeAttribute("data-date-changing");
  }
  useLayoutEffect(() => cancelDateFade, []);
  function changeDate(apply, sameDay, targetDay) {
    cancelDateFade();
    if (!apply) return;
    const ready = targetDay !== undefined && isCalendarReady() && isDayReady(targetDay);
    if (sameDay || !ready || !document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) {
      apply();
      return;
    }
    content.current.dataset.dateChanging = "";
    const transition = document.startViewTransition(() => {
      if (dateTransition.current === transition) apply();
    });
    dateTransition.current = transition;
    // A skipped transition rejects ready; the update still settles separately.
    transition.ready.catch(() => {});
    const finish = () => {
      if (dateTransition.current !== transition) return;
      dateTransition.current = null;
      content.current?.removeAttribute("data-date-changing");
    };
    transition.finished.then(finish, finish);
  }
  const [selectedKind, setSelectedKind] = useState(null);
  const day = selectedDay();
  const collected = collectedFor(day);
  const calState = calendarStatus();
  const dayState = dayStatus(day);
  const summary = daySummary(day);
  const editionKey = dateLabel(day);
  const [skeletonDate, setSkeletonDate] = useState(null);
  useLayoutEffect(() => {
    if (dayState === "loading") setSkeletonDate(editionKey);
    else if (dayState === "error" || matchMedia("(prefers-reduced-motion: reduce)").matches) setSkeletonDate(null);
    else setSkeletonDate((prev) => (prev === editionKey ? prev : null));
  }, [editionKey, dayState]);
  const sectors = kindOrder.map((kind) => {
    const articles = collected.filter((a) => a.kind === kind);
    const count = dayState === "ok" ? articles.length : (summary?.byKind[kind] ?? 0);
    return { kind, articles, count };
  });
  const dayTotal = dayState === "ok" ? collected.length : (summary ? summary.total : null);
  const donutTotal = sectors.reduce((sum, g) => sum + g.count, 0);
  function goToKind(kind) {
    const heading = document.getElementById("daily-kind-" + kind);
    if (!heading) return;
    setSelectedKind(kind);
    heading.focus({ preventScroll: true });
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    heading.scrollIntoView({ block: "start", behavior: reduceMotion ? "instant" : "smooth" });
  }
  const { year, month } = viewMonth();
  const date = new Intl.DateTimeFormat("ko-KR", {
    month: "long", day: "numeric", weekday: "long",
  }).format(new Date(year, month - 1, day));
  const monthTotal = calState === "ok" ? monthCollected() : null;
  return (
    <section className="model-home" ref={content}>
      <section className="rank-collection">
        <div className="rank-list">
          <div className="edition-spread">
          <header className="daily-edition">
            <time dateTime={dateLabel(day).replaceAll(".", "-")}>{date}</time>
            <h1 id="daily-heading" tabIndex={-1}>데일리 수집 소식 {dayTotal !== null ? <span>{dayTotal}<small>건</small></span> : <span className="edition-count-placeholder" aria-hidden="true">0<small>건</small></span>}</h1>
            <div className="edition-month-strip edition-header-total" data-error={calState === "error" || undefined}>
              <span>{monthLabel()} 누적</span>
              {monthTotal !== null
                ? <span><b>{monthTotal}</b>건</span>
                : <span className="edition-count-placeholder" aria-hidden="true"><b>0</b>건</span>}
            </div>
            <details className="daily-date-picker">
              <summary>날짜 변경</summary>
              <div className="home-calendar-rail"><HomeCalendar onDateChange={changeDate} onSelect={() => {
                const picker = document.querySelector(".daily-date-picker");
                picker.open = false;
                document.getElementById("daily-heading").focus({ preventScroll: true });
              }} /><MonthOverview showTotal={false} /></div>
            </details>
          </header>
          <CollectionDonut sectors={sectors} total={donutTotal} selectedKind={selectedKind} goToKind={goToKind} headingPrefix="daily-kind-" />
          <aside className="edition-calendar home-calendar-rail" aria-label="데일리 수집 날짜 선택"><HomeCalendar onDateChange={changeDate} /><MonthOverview showTotal={false} /></aside>
          </div>
          <div className="edition-stories" data-revealing={dayState === "ok" && skeletonDate === editionKey || undefined}>
          <header className="edition-list-head">
            <h2><time>{month}월 {day}일</time> 수집 목록</h2>
            <div className="edition-month-strip" data-error={calState === "error" || undefined}>
              <strong>{monthLabel()} 수집 현황</strong>
              {monthTotal !== null
                ? <span>누적 <b>{monthTotal}</b>건</span>
                : <span className="edition-count-placeholder" aria-hidden="true">누적 <b>0</b>건</span>}
            </div>
            <button type="button" className="collection-all" data-content-go="news">
              <svg aria-hidden="true" width="16" height="16" viewBox="0 0 20 20" fill="none">
                <g fill="currentColor">
                  <circle cx="3" cy="5" r="1" />
                  <circle cx="3" cy="10" r="1" />
                  <circle cx="3" cy="15" r="1" />
                </g>
                <path d="M7 5h10M7 10h10M7 15h10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              전체 목록 보기
            </button>
          </header>
          {(dayState === "loading" || (dayState === "ok" && skeletonDate === editionKey)) &&
            <div className="edition-placeholder" key={editionKey} aria-hidden="true"
              onAnimationEnd={event => { if (event.animationName === "edition-placeholder-out") setSkeletonDate(null); }}>
              <EditionSkeleton/>
            </div>}
          {dayState === "loading" && <span role="status" className="sr-only">선택한 날짜의 소식을 불러오는 중입니다.</span>}
          {dayState === "error" && (
            <p className="empty-note">
              {dayRetrying(day) ? "소식을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다." : "소식을 불러오지 못했습니다. 새로고침해 주세요."}
            </p>
          )}
          {dayState === "ok" && sectors.map(group => <Category key={date + group.kind} group={group} selected={selectedKind === group.kind} />)}
          </div>
        </div>
      </section>
    </section>
  );
}
