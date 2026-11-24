import { state } from "./features/session.js";
import {
  contentDragBoard,
  contentHomePrefs,
  contentSubscriptionPanel,
  subscriptionOpen,
} from "./features/subscriptions.js";
import { orderedArticles } from "./features/catalog.js";
import { figmaContent } from "./data/reports.js";
import { editorialPhotos, setActiveReportDay } from "./features/report.js";
import { useState, useEffect, useRef } from "react";
import { featureNodes } from "./FeatureContent";
const sources = [
  ["뉴스", "뉴스"],
  ["법령", "입법"],
  ["고용노동부", "고용노동부"],
  ["사이렌", "사이렌"],
];
function ActivityLink({ to, kind, children }) {
  return (
    <button
      type="button"
      className="activity-result"
      data-content-go={to}
      data-analysis-kind={kind}
    >
      {children}
      <span aria-hidden="true" className="result-arrow">
        →
      </span>
    </button>
  );
}
export default function Home() {
  const person = state.demoUser?.person || "M5";
  const prefs = contentHomePrefs();
  const breakdown = sources
    .map(
      ([kind, label]) =>
        `${label} ${orderedArticles.filter((article) => article.kind === kind).length}건`,
    )
    .join(" | ");
  return (
    <>
      <header className="workspace-home-heading service-intro">
        <img
          className="intro-field-photo"
          src="/assets/4c43af0532639fca.webp"
          alt=""
        />
        <HomeBanner />
      </header>
      <div className="portal-news-layout">
        <section
          className="home-subscriptions content-home"
          aria-labelledby="portal-widget-title"
        >
          <div className="subscription-controls">
            <header className="widget-heading">
              <h2 id="portal-widget-title">구독 소식</h2>
              <button
                type="button"
                className="widget-edit"
                aria-label="구독 편집"
                title="구독 편집"
                aria-expanded={subscriptionOpen}
                aria-controls="home-subscription-picker"
                data-content-picker="toggle"
              >
                <svg
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.7"
                  aria-hidden="true"
                >
                  <path d="M4 20l4.3-1 12-12a2 2 0 0 0-3-3l-12 12L4 20zm11.8-14.3 3 3" />
                </svg>
              </button>
            </header>
            {featureNodes(contentSubscriptionPanel(person, prefs))}
          </div>
          {featureNodes(contentDragBoard(prefs, person))}
        </section>
        <aside
          className="agent-activity"
          aria-labelledby="source-summary-title"
        >
          <div className="brief-records source-summary">
            <h2 id="source-summary-title">오늘 확인할 사항</h2>
            <div className="delivery-row">
              <h3>수집한 소식 {orderedArticles.length}건</h3>
              <p>{breakdown}</p>
              <ActivityLink to="news">전체 소식 보기</ActivityLink>
            </div>
            <div className="delivery-row">
              <h3>
                11월 18일 발행 리포트 {figmaContent.reports[18] ? 1 : 0}건
              </h3>
              <p>{figmaContent.reports[18]?.summary[0]}</p>
              {figmaContent.reports[18] && (
                <button
                  className="activity-result briefing-report-link"
                  type="button"
                  data-content-go="report"
                  onClick={() => {
                    setActiveReportDay(18);
                  }}
                >
                  브리핑 열기 →
                </button>
              )}
            </div>
          </div>
        </aside>
      </div>
    </>
  );
}
function HomeBanner() {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(
    () => matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const [hovered, setHovered] = useState(false);
  const slides = [
    {
      label: "서비스 소개",
      content: (
        <div className="hero-introduction">
          <h1>
            <span>현장의 위험 신호를 모아,</span>{" "}
            <span>필요한 사람에게 전합니다.</span>
          </h1>
          <p>
            SIRENS는 사고 사례와 법령 변화를 분석해 현장 담당자에게 안전
            브리핑을 전달합니다.
          </p>
        </div>
      ),
    },
  ];
  for (const kind of ["고용노동부", "뉴스", "법령", "사이렌"]) {
    const article = orderedArticles.find((item) => item.kind === kind);
    if (!article) continue;
    slides.push({
      label: kind,
      image: editorialPhotos[kind],
      caption: kind + " · " + article.date.replaceAll("-", "."),
      title: article.title.replace(/^\(참고\)\s*/, ""),
      action: (
        <button
          type="button"
          className="activity-result"
          data-linked-news={article.id}
        >
          수집 소식에서 읽기 →
        </button>
      ),
    });
  }
  const current = index < slides.length ? index : 0;
  useEffect(() => {
    if (paused || hovered || slides.length < 2) return;
    const timer = setTimeout(
      () => setIndex((index + 1) % slides.length),
      index === 0 && !started.current ? 3000 : 4000,
    );
    return () => clearTimeout(timer);
  }, [index, paused, hovered, slides.length]);
  const started = useRef(false);
  if (index > 0) started.current = true;
  return (
    <div
      className="cycle-home"
      onPointerEnter={(e) => {
        if (e.pointerType === "mouse") setHovered(true);
      }}
      onPointerLeave={() => setHovered(false)}
      data-started={started.current ? "yes" : undefined}
    >
      {slides.map((slide, i) => (
        <div
          key={slide.label}
          className="cycle-photo"
          aria-hidden="true"
          style={{
            backgroundImage: slide.image
              ? "url(" + slide.image + ")"
              : undefined,
            opacity: i === current ? 1 : 0,
          }}
        />
      ))}
      <div className="scene-stack">
        {slides.map((slide, i) => (
          <div
            key={slide.label}
            className="cycle-scene"
            data-current={i === current}
            inert={i !== current}
            onFocus={() => setPaused(true)}
          >
            {slide.content || (
              <div>
                <p>{slide.caption}</p>
                <h2>{slide.title}</h2>
                {slide.action}
              </div>
            )}
          </div>
        ))}
      </div>
      {slides.length > 1 && (
        <div
          className="cycle-controls"
          role="group"
          aria-label="상단 장면 선택"
        >
          {slides.map((slide, i) => (
            <button
              type="button"
              key={slide.label}
              aria-label={slide.label}
              aria-pressed={current === i}
              onClick={() => {
                setIndex(i);
                setPaused(true);
              }}
            >
              <span />
            </button>
          ))}
          <button
            type="button"
            className="cycle-play"
            aria-label={paused ? "자동 전환 재생" : "자동 전환 일시정지"}
            onClick={() => setPaused((v) => !v)}
          >
            {paused ? "▶" : "Ⅱ"}
          </button>
        </div>
      )}
    </div>
  );
}
