import { Fragment } from "react";
import { activeReportDay, publishedReportDay } from "../features/report";
import { figmaContent } from "../data/reports";
import { referenceSirens } from "../data/posters";
import { figmaIcon, orderedArticles } from "../features/catalog";
import { navShortcut } from "../features/subscriptions";
import { featureNodes } from "../FeatureContent";
function Calendar() {
  return (
    <section className="card report-calendar">
      <h2>2026년 11월</h2>
      <div className="calendar-grid">
        {["일", "월", "화", "수", "목", "금", "토"].map((d) => (
          <span className="muted" key={d}>
            {d}
          </span>
        ))}
        {Array.from(
          {
            length: 30,
          },
          (_, i) => i + 1,
        ).map((d) =>
          figmaContent.reports[d] ? (
            <button
              type="button"
              key={d}
              data-report-date={d}
              aria-pressed={d === publishedReportDay(activeReportDay)}
              aria-label={`11월 ${d}일 발행 리포트 보기`}
            >
              {d}
              <small className="calendar-mark">발행</small>
            </button>
          ) : (
            <span key={d} className="muted">
              {d}
            </span>
          ),
        )}
      </div>
    </section>
  );
}
function Evidence({ item }) {
  if (item?.poster == null) return null;
  return (
    <figure className="report-evidence">
      <button
        type="button"
        className="poster-button"
        data-poster={item.poster}
        aria-label={item.caption + " 확대"}
      >
        <img src={referenceSirens[item.poster].img} alt={item.caption} />
      </button>
      <figcaption>{item.caption}</figcaption>
    </figure>
  );
}
function AnalysisItem({ item }) {
  return (
    <section>
      <h4>{item.title}</h4>
      {item.body.split("\n\n").map((p, i) => (
        <p className="article-body" key={i}>
          {p}
        </p>
      ))}
    </section>
  );
}
function reportData(day) {
  const {
    summary: [headline, summary],
    analysis,
    related,
  } = figmaContent.reports[day];
  const links = related.filter(([, id]) =>
    orderedArticles.some((a) => a.id === Number(id)),
  );
  const sources = links.map(([, id]) =>
    orderedArticles.find((a) => a.id === Number(id)),
  );
  const source =
    sources.find((a) => referenceSirens[a.poster]?.img) || sources[0];
  const extra =
    source?.poster != null &&
    ![...analysis.items, ...analysis.other].some(
      (i) => i.poster === source.poster,
    )
      ? {
          poster: source.poster,
          caption: source.title,
        }
      : null;
  return { headline, summary, analysis, links, source, extra };
}
// 헤드라인과 요약. 받은 소식의 daily 리포트도 이 부분을 그대로 쓴다.
export function ReportDigest({ day }) {
  const { headline, summary, source } = reportData(day);
  return (
    <section className="card report-digest">
      <div>
        <header className="paper-heading">
          <strong>SIRENS 정보 리포트</strong>
          <p className="report-date">
            <time dateTime={`2026-11-${day}`}>
              2026년 11월 {day}일 {["화요일", "수요일", "목요일"][day - 24]}
            </time>
          </p>
        </header>
        <h2>{headline}</h2>
        <p>{summary}</p>
      </div>
      {source && (
        <div className="report-source-only">
          <small>관련 소식</small>
          <button type="button" data-linked-news={source.id}>
            {source.title} 보기 →
          </button>
        </div>
      )}
    </section>
  );
}
// 안전보건 종합 분석 전체. 받은 소식의 내 담당 리포트도 이 부분을 쓴다.
export function ReportAnalysis({ day }) {
  const { analysis, links, extra } = reportData(day);
  return (
    <article
      className="card synced-report"
      aria-labelledby="daily-analysis-title"
    >
      <header className="report-analysis-heading">
        <div className="analysis-dateline">
          <span>안전보건 종합 분석</span>
        </div>
        <h2 id="daily-analysis-title" className="report-story-heading">
          {analysis.title}
        </h2>
      </header>
      <div className="report-story">
        <p className="report-lead">{analysis.lead}</p>
        <div className="report-analysis-items">
          {analysis.items.map((item) => (
            <AnalysisItem key={item.title} item={item} />
          ))}
        </div>
        {analysis.items.map((item) => (
          <Evidence key={item.title} item={item} />
        ))}
        <Evidence item={extra} />
        {analysis.other.length > 0 && (
          <div className="report-other-news">
            {analysis.other.map((item) => (
              <Fragment key={item.title}>
                <AnalysisItem item={item} />
                <Evidence item={item} />
              </Fragment>
            ))}
          </div>
        )}
      </div>
      <section className="report-related">
        <h2>함께 볼 최근 소식</h2>
        <ul>
          {links.map(([row, id, label, description]) => (
            <li key={row} id={"report-source-" + row}>
              <div>
                <strong>{label}</strong>
                <p className="small muted">{description}</p>
              </div>
              {featureNodes(
                navShortcut("보러가기", `data-linked-news="${id}"`),
              )}
            </li>
          ))}
        </ul>
      </section>
    </article>
  );
}
export default function Report() {
  return (
    <>
      <h1 className="visually-hidden">정보 리포트</h1>
      <div className="report-reader">
        <div className="report-edition-tools">
          <Calendar />
          <button
            type="button"
            className="button"
            data-report-download
            aria-label="리포트 다운로드"
            title="리포트 다운로드"
          >
            {featureNodes(figmaIcon("download"))}
            <span>PDF 다운로드</span>
          </button>
        </div>
        <div className="report-paper">
          <ReportDigest day={publishedReportDay(activeReportDay)} />
          <ReportAnalysis day={publishedReportDay(activeReportDay)} />
        </div>
      </div>
    </>
  );
}
