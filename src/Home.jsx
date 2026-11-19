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
  const steps = [
    {
      time: "07:30",
      title: `오늘의 최신 소식 ${orderedArticles.length}건`,
      description: breakdown,
      action: <ActivityLink to="news">수집 소식 보기</ActivityLink>,
    },
    {
      time: "07:50",
      title: "소식별 핵심 분석",
      action: (
        <div className="activity-analysis-links">
          <ActivityLink to="news-analysis" kind="법령">
            입법예고
          </ActivityLink>
          <ActivityLink to="news-analysis" kind="사이렌">
            사이렌
          </ActivityLink>
        </div>
      ),
    },
    {
      time: "08:10",
      title: "정보 리포트",
      description: "업무와 관련된 오늘의 리포트 발행",
      action: <ActivityLink to="report">리포트 보기</ActivityLink>,
    },
  ];
  return (
    <>
      <h1 className="visually-hidden">홈</h1>
      <section
        className="agent-activity"
        aria-labelledby="home-processing-title"
      >
        <header className="activity-heading">
          <h2 id="home-processing-title">에이전트 처리 기록</h2>
          <time dateTime="2026-11-18">11월 18일 수요일</time>
        </header>
        <div className="card content-processing">
          <canvas className="fluted-glass" aria-hidden="true" />
          <ol className="activity-flow" style={{ "--stages": steps.length }}>
            {steps.map(({ time, title, description, action }, i) => (
              <li key={time} style={{ "--step": i }}>
                <time>{time}</time>
                <span className="processing-status">
                  {featureNodes(widgetIcon("check"))}
                  <span className="visually-hidden">완료</span>
                </span>
                <div className="run-copy">
                  <strong>{title}</strong>
                  {description && <p>{description}</p>}
                </div>
                {action}
              </li>
            ))}
          </ol>
        </div>
      </section>
      <section
        className="home-subscriptions content-home"
        aria-label="구독 소식"
      >
        <header className="home-subscriptions-header">
          <button
            type="button"
            className="button subscription-trigger"
            data-content-picker="toggle"
            aria-expanded={subscriptionOpen}
            aria-controls="home-subscription-picker"
          >
            {featureNodes(widgetIcon("add"))}
            <span>소식 구독</span>
          </button>
        </header>
        {featureNodes(contentSubscriptionPanel(person, prefs))}
        {featureNodes(contentDragBoard(prefs, person))}
      </section>
    </>
  );
}
