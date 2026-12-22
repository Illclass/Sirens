import { useEffect, useRef } from "react";
import {sourceColors} from "../briefing/issue";
import {
  getNewsSelection,
  newsDetail,
  articleUrl,
  articleHeading,
  newsCount,
  kindLabel,
  currentNewsPage,
} from "../features/news";
import { state, canSend, mobileNewsDetail } from "../features/session";
import { figmaIcon } from "../features/catalog";
import { widgetIcon } from "../features/subscriptions";
import { featureNodes } from "../FeatureContent";
import { periodLabel } from "../features/period";
import PeriodFilter from "./PeriodFilter";
const categories = ["전체", "고용노동부", "뉴스", "법령", "사이렌"];
function ArticleDetail({ article }) {
  const { id, kind, poster } = article;
  const { title, date } = articleHeading(article);
  const url = articleUrl(article);
  // 사이렌은 날짜를 분류 옆에 두고, 버튼이 없으면 날짜 줄을 없애 본문을 위로 올린다
  const siren = kind === "사이렌";
  const dateText = date.replaceAll("-", ".");
  const hasActions = poster != null || Boolean(url) || (canSend() && !article.server);
  return (
    <article className={"news-reading-pane" + (siren ? " is-siren" : "")} aria-labelledby="news-story-title">
      <button type="button" className="button news-list-back" data-news-back>
        ← 소식 목록
      </button>
      <p className="news-category">
        {kindLabel(kind, article)}
        {siren && dateText && (
          <>
            {" · "}
            <time>{dateText}</time>
          </>
        )}
      </p>
      <h2 id="news-story-title" tabIndex={-1}>
        {title}
      </h2>
      {(!siren || hasActions) && (
      <div className="news-byline">
        {!siren && <p className="news-meta">{dateText}</p>}
        <div className="news-story-actions">
          {poster != null ? (
            <button
              type="button"
              className="news-detail-action"
              data-poster={poster}
            >
              원문 보기
            </button>
          ) : (
            url && (
              <a
                className={"news-detail-action" + (kind === "뉴스" ? " origin-arrow" : "")}
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                aria-label="원문 보기 (새 탭)"
              >
                {kind === "뉴스" ? "원문 보기 ↗" : "원문 보기"}
              </a>
            )
          )}
          {canSend() && !article.server && (
            <button
              type="button"
              className="news-detail-action"
              aria-label="선택한 소식 보내기"
              data-sync-compose={id}
            >
              {featureNodes(figmaIcon("send"))}
              <span>보내기</span>
            </button>
          )}
        </div>
      </div>
      )}
      <div className="news-summary" tabIndex={0} aria-label="소식 본문">
        <div>
          {featureNodes(newsDetail(article))}
        </div>
      </div>
    </article>
  );
}
// 1 … 현재±2 … 마지막 형태로 보여 줄 페이지 번호 목록
function pageWindow(current, total) {
  const set = new Set([1, total]);
  for (let p = current - 2; p <= current + 2; p++) if (p >= 1 && p <= total) set.add(p);
  const list = [...set].sort((a, b) => a - b);
  const out = [];
  list.forEach((p, i) => {
    if (i && p - list[i - 1] > 1) out.push("…" + p);
    out.push(p);
  });
  return out;
}
export default function News() {
  const searchRef = useRef(null);
  useEffect(() => {
    const input = searchRef.current;
    if (input && document.activeElement !== input && input.value !== state.search) {
      input.value = state.search;
    }
  });
  const { rows, article, pages, total, status, truncated } = getNewsSelection();
  const filtered = state.filter !== "전체" || Boolean(state.search.trim());
  return (
    <section
      className={
        "card news-workspace synced-news" +
        (mobileNewsDetail ? " news-reading" : "")
      }
    >
      <h1 className="visually-hidden">수집 소식</h1>
      <div className="news-workspace-bar">
        <div
          className="news-source-filter"
          role="group"
          aria-label="정보원 필터"
        >
          {categories.map((kind) => (
            <button
              key={kind}
              type="button"
              data-filter={kind}
              style={{"--source-color":sourceColors[kind]||"transparent"}}
              aria-pressed={state.filter === kind}
            >
              {kind}{" "}
              <span
                className="collection-filter-count"
                title={periodLabel().title + " 수집 누적"}
              >
                {newsCount(kind)}
              </span>
            </button>
          ))}
        </div>
        <div className="news-bar-tools">
          <PeriodFilter />
          <div className="news-search">
            <label htmlFor="newsSearch" className="visually-hidden">
              소식 검색
            </label>
            {featureNodes(widgetIcon("search"))}
            <input
              ref={searchRef}
              id="newsSearch"
              type="search"
              placeholder="소식 검색"
              defaultValue={state.search}
            />
          </div>
        </div>
      </div>
      <div className="news-workspace-body">
        <section className="news-results" aria-label="소식 목록">
          <div className="news-results-head">
            <div className="collection-scope">
              <strong>수집한 소식 {newsCount("전체") === "" ? "…" : newsCount("전체") + "건"}</strong>
              {filtered && (
                <span>
                  {state.filter}
                  {state.search.trim() ? " 검색 결과" : ""} · {total}건
                </span>
              )}
            </div>
            <span>게시일 최신순</span>
          </div>
          <ul
            className="news-rows"
            aria-busy={status === "loading" || undefined}
            style={status === "loading" && rows.length ? { opacity: 0.6, transition: "opacity 120ms ease" } : undefined}
          >
            {rows.map((item) => (
              <li key={item.id}>
                <button
                  type="button"
                  data-article={item.id}
                  data-kind={item.kind}
                  aria-current={item === article ? "true" : undefined}
                >
                  <span className="feed-kind">{item.kind}</span>
                  <strong className="feed-title">{item.title}</strong>
                  <time className="feed-date">
                    {item.date.replaceAll("-", ".")}
                  </time>
                </button>
              </li>
            ))}
            {!rows.length && (
              <li className="news-empty">
                {status === "loading"
                  ? "불러오는 중…"
                  : status === "error"
                    ? "소식을 불러오지 못했어요."
                    : "해당하는 소식이 없어요."}
              </li>
            )}
            {truncated && (
              <li className="news-empty">
                최근 3,000건까지만 집계했어요. 더 오래된 소식은 포함되지 않았을 수 있어요.
              </li>
            )}
          </ul>
          {pages > 1 && (
            <nav className="news-pages" aria-label="최신소식 페이지">
              <button
                type="button"
                data-news-page={currentNewsPage - 1}
                aria-label="이전 페이지"
                disabled={currentNewsPage === 1}
              >
                {featureNodes(widgetIcon("previous"))}
              </button>
              {pageWindow(currentNewsPage, pages).map((page) =>
                typeof page === "string" ? (
                  <span key={page} className="news-page-gap" aria-hidden="true">
                    …
                  </span>
                ) : (
                  <button
                    type="button"
                    key={page}
                    data-news-page={page}
                    aria-current={page === currentNewsPage ? "page" : undefined}
                  >
                    {page}
                  </button>
                ),
              )}
              <button
                type="button"
                data-news-page={currentNewsPage + 1}
                aria-label="다음 페이지"
                disabled={currentNewsPage === pages}
              >
                {featureNodes(widgetIcon("next"))}
              </button>
            </nav>
          )}
        </section>
        {article && <ArticleDetail key={article.id} article={article} />}
      </div>
    </section>
  );
}
