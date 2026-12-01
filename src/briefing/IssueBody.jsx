import { Fragment } from "react";
import { setMobileNewsDetail, state } from "../features/session";
import { sourceColors } from "./issue";
import { HomeMailBoard } from "./HomeMailBoard";
import { setCurrentNewsPage, setPinnedArticle, setShowArticleAnalysis } from "../features/news";
import { render } from "../features/workspace";
import { collectedFor, dateLabel, isToday, kindLabel, kindOrder, monthLabel, monthRetrying, monthStatus, monthTotal, selectedDay, viewMonth } from "./monthData";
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

function Category({ group: { kind, count, articles, color }, scale, day }) {
  const total = monthTotal(kind, count, day);
  // 모든 줄: 제목 + 오른쪽 끝 같은 모양의 ↗. 원문이 없으면 흐리게 표시한다.
  const renderRow = (article) => (
    <div
      key={article.id}
      className="share-source-row"
      id={"origin-" + article.id}
    >
      {(
        <button
          type="button"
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
  return (
    <section className="kind-digest" style={{ "--source-color": color, ...(count ? {} : { opacity: 0.55 }) }}>
      <h4 className="kind-head">
        <span className="kind-name">
          <i aria-hidden="true" style={{ background: color }} />
          {kindLabel[kind] || kind}
        </span>
        <span className="kind-stat">
          <span className="kind-track" role="img" aria-label={`${kind} ${monthLabel()} 누적 ${total}건`}>
            <span style={{ width: count ? (100 * total) / scale + "%" : 0 }} />
          </span>
          <span className="month-total">
            {isToday(day) ? "오늘" : `${day}일`} <em style={count ? undefined : { color: "#222" }}>{count}건</em> · {monthLabel()} 누적 <strong>{total}건</strong>
          </span>
        </span>
      </h4>
      <div className="kind-items">
        {!count && (
          <p className="empty-note" style={{ margin: 0, padding: "10px 0 14px", fontSize: 13, color: "#777" }}>
            {isToday(day) ? "오늘" : `${day}일`} 수집된 {kind === "뉴스" || kind === "고용노동부" ? kindLabel[kind] : kind + " 소식"}{kind === "뉴스" ? "가" : "이"} 없습니다.
          </p>
        )}
        {articles.slice(0, 3).map(renderRow)}
        {articles.length > 3 && (
          <details className="more-items">
            <summary>{articles.length - 3}건 더 보기</summary>
            {articles.slice(3).map(renderRow)}
          </details>
        )}
      </div>
    </section>
  );
}

export function IssueBody() {
  const day = selectedDay();
  const collected = collectedFor(day);
  const status = monthStatus();
  const sectors = kindOrder.map((kind) => {
    const articles = collected.filter((a) => a.kind === kind);
    return { kind, color: sourceColors[kind], articles, count: articles.length };
  });
  const scale = Math.max(...sectors.map((g) => monthTotal(g.kind, g.count, day)), 1);
  return (
    <section className="model-home">
      <section className="rank-collection">
        
        <div className="rank-list">
          <HomeMailBoard />
          <div className="collection-date-row">
            <h3 className="collection-date">
              {dateLabel(day)} 수집 소식 <small>{collected.length}건</small>
            </h3>
            <button type="button" className="collection-all" data-content-go="news">
              전체 아카이빙 →
            </button>
          </div>
          {status === "loading" && <p className="empty-note">이달 소식을 불러오는 중입니다…</p>}
          {status === "error" && (
            <p className="empty-note">
              {monthRetrying() ? "소식을 불러오지 못했습니다. 잠시 뒤 다시 시도합니다." : "소식을 불러오지 못했습니다. 새로고침해 주세요."}
            </p>
          )}
          {(status === "ok" || collected.length ? sectors : []).map((group) => (
            <Fragment key={group.kind}>
              <Category group={group} scale={scale} day={day} />
            </Fragment>
          ))}
        </div>
      </section>
    </section>
  );
}
