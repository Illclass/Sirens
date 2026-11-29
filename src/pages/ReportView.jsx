import { setMobileNewsDetail, state } from "../features/session";
import { setCurrentNewsPage, setPinnedArticle, setShowArticleAnalysis } from "../features/news";
import { isServerNews } from "../features/newsApi";
import { render } from "../features/workspace";
import "./reportView.css";

// 받은 소식에서 보여주는 리포트 본문. 메일로 가는 PDF 구조를 그대로 따른다.
// daily = 안전보건 일일 브리핑, custom = 안전보건 담당자 맞춤 리포트, basic = 서버 응답을 그대로 펼친 화면

const KIND_BY_TYPE = { NEWS: "뉴스", LAW: "법령", MOEL: "고용노동부", SIREN: "사이렌" };

// 관련 소식을 누르면 수집 소식(아카이빙)에서 그 소식을 연다
function openContent({ contentId, contentType, title }) {
  const kind = KIND_BY_TYPE[contentType];
  if (!kind || contentId == null) return;
  setShowArticleAnalysis(false);
  state.filter = kind;
  state.search = "";
  setCurrentNewsPage(1);
  state.current = contentId;
  // 아카이빙 상세가 쓰는 필드를 모두 채워 둔다(date가 없으면 상세 화면에서 오류가 난다)
  setPinnedArticle({ id: contentId, type: contentType, kind, title: title || "", date: "", body: "", server: isServerNews() });
  setMobileNewsDetail(true);
  state.page = "news";
  render();
}

const paragraphs = (text) => String(text || "").split(/\n{2,}/).filter(Boolean);

function Head({ title, view }) {
  return (
    <header className="rv-head">
      <h2>{title}</h2>
      {view.domain && (
        <p className="rv-domain">
          담당자 {view.domain.code} · {view.domain.name}
        </p>
      )}
      <p className="rv-meta">
        {view.targetDate && <>보고 대상일 {view.targetDate} · </>}
        발행일 {view.publishedDate}
      </p>
    </header>
  );
}

function Block({ title, count, badge, children }) {
  return (
    <section className="rv-block">
      <header>
        <h3>
          {title}
          {badge && <span className="rv-badge">{badge}</span>}
        </h3>
        {count != null && <span className="rv-count">{count}건</span>}
      </header>
      {children}
    </section>
  );
}

function Related({ label, rows }) {
  if (!rows?.length) return null;
  return (
    <div className="rv-related">
      <strong>{label}</strong>
      <ul>
        {rows.map((row, i) => (
          <li key={i}>
            {row.contentId != null ? (
              <button type="button" onClick={() => openContent(row)}>
                {row.title}
              </button>
            ) : (
              <span>{row.title}</span>
            )}
            {row.note && <small> · {row.note}</small>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Siren({ item }) {
  return (
    <article className="rv-siren">
      <h4>{item.title}</h4>
      <p className="rv-date">사고일 {item.at}</p>
      <p>{item.summary}</p>
      {item.image && <img src={item.image} alt={item.title + " 사이렌 포스터"} loading="lazy" />}
      <Related label="관련 뉴스" rows={item.news} />
      <Related label="관련 법령" rows={item.laws} />
    </article>
  );
}

export function DailyReport({ view }) {
  return (
    <article className="rv rv-daily">
      <Head title={view.title} view={view} />
      {view.sections.map((sec) => (
        <Block key={sec.title} title={sec.title} count={sec.items.length}>
          {!sec.items.length && <p className="rv-empty">새 소식 없음</p>}
          {sec.type === "siren" ? (
            <div className="rv-siren-grid">
              {sec.items.map((item) => (
                <Siren key={item.title} item={item} />
              ))}
            </div>
          ) : (
            sec.items.map((item) => (
              <div className="rv-text-item" key={item.title}>
                {item.tag && <small className="rv-tag">{item.tag}</small>}
                <h4>{item.title}</h4>
                <p>{item.summary}</p>
                {(item.beforeText || item.afterText) && (
                  <div className="rv-compare">
                    <div>
                      <h5>개정 전(현행)</h5>
                      <p>{item.beforeText || "-"}</p>
                    </div>
                    <div>
                      <h5>개정 후(안)</h5>
                      <p>{item.afterText || "-"}</p>
                    </div>
                  </div>
                )}
              </div>
            ))
          )}
        </Block>
      ))}
    </article>
  );
}

function Row({ label, badge, children }) {
  return (
    <div className="rv-row">
      <dt>
        {label}
        {badge && <span className="rv-badge">{badge}</span>}
      </dt>
      <dd>{children}</dd>
    </div>
  );
}

function Incident({ item }) {
  const hasAssessment = item.review || item.measures;
  const hasDeep = item.causes.length + item.laws.length + item.similar.length + item.recent.length > 0;
  return (
    <article className="rv-incident">
      <h4>{item.title}</h4>
      <p className="rv-date">사고일 {item.date}</p>
      <dl>
        <Row label="핵심 내용">{item.core}</Row>
        {hasAssessment && (
          <Row label="평가·대책" badge="AI 제안">
            {item.review && (
              <div className="rv-sub">
                <strong>위험성평가 재검토</strong>
                <p>{item.review}</p>
              </div>
            )}
            {item.measures && (
              <div className="rv-sub">
                <strong>감소대책</strong>
                <p>{item.measures}</p>
              </div>
            )}
          </Row>
        )}
        {hasDeep && (
          <>
            <div className="rv-deep">
              심층 분석<span className="rv-badge">AI 조사</span>
            </div>
            {item.causes.length > 0 && (
              <Row label="원인 추정">
                {item.causes.map((c, i) => (
                  <p key={i}>{c}</p>
                ))}
              </Row>
            )}
            {item.laws.length > 0 && (
              <Row label="적용 법령">
                <ul className="rv-list">
                  {item.laws.map((law) => (
                    <li key={law.title}>
                      <strong>{law.title}</strong>
                      <p>{law.body}</p>
                    </li>
                  ))}
                </ul>
              </Row>
            )}
            {(item.similar.length > 0 || item.recent.length > 0) && (
              <Row label="유사 사례">
                <ul className="rv-list">
                  {item.similar.map((s) => (
                    <li key={s.title}>
                      <strong>{s.title}</strong>
                      <span className="rv-kv">
                        <b>공통점</b>
                        <p>{s.common}</p>
                      </span>
                      <span className="rv-kv">
                        <b>차이점</b>
                        <p>{s.diff}</p>
                      </span>
                    </li>
                  ))}
                  {item.recent.length > 0 && (
                    <li>
                      <strong>최근 비슷한 사고</strong>
                      {item.recent.map((r) => (
                        <p key={r}>{r}</p>
                      ))}
                    </li>
                  )}
                </ul>
              </Row>
            )}
          </>
        )}
        {item.stats.length > 0 && (
          <Row label="통계·추세">
            {item.stats.map((group) => (
              <div className="rv-sub" key={group.label}>
                <strong>{group.label}</strong>
                {group.lines.map((line) => (
                  <p key={line}>{line}</p>
                ))}
              </div>
            ))}
          </Row>
        )}
        {item.news.length > 0 && (
          <Row label="관련 보도">
            <ul className="rv-list">
              {item.news.map((n) => (
                <li key={n.title}>
                  {n.title}
                  {n.note && <small> · {n.note}</small>}
                </li>
              ))}
            </ul>
          </Row>
        )}
        {item.evidence.length > 0 && (
          <Row label="근거">
            <ul className="rv-list rv-evidence">
              {item.evidence.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          </Row>
        )}
      </dl>
    </article>
  );
}

export function CustomReport({ view }) {
  return (
    <article className="rv rv-custom">
      <Head title={view.title} view={view} />
      <Block title="먼저 확인" count={view.checks.length}>
        <ul className="rv-checks">
          {view.checks.map((c) => (
            <li key={c.title}>
              <strong>{c.title}</strong>
              <span> — {c.action}</span>
            </li>
          ))}
        </ul>
      </Block>
      <Block title="최근 동향" badge="AI 분석">
        {view.trend.map((p, i) => (
          <p className="rv-trend" key={i}>
            {p}
          </p>
        ))}
      </Block>
      <Block title="현장 사고" count={view.incidents.length}>
        {view.incidents.map((item) => (
          <Incident key={item.title} item={item} />
        ))}
      </Block>
    </article>
  );
}

// 서버의 image는 { contentId, url, caption } 객체이고, 문자열(주소)로 오는 경우도 함께 받는다
function sectionImage(image) {
  if (!image) return null;
  const img = typeof image === "string" ? { url: image } : image;
  return img.url ? { url: img.url, caption: img.caption || "" } : null;
}

function BasicSection({ section }) {
  const image = sectionImage(section.image);
  return (
    <div className="rv-text-item">
      <h4>{section.title}</h4>
      {paragraphs(section.body).map((p, i) => (
        <p key={i}>{p}</p>
      ))}
      {image && (
        <>
          <img src={image.url} alt={image.caption} loading="lazy" />
          {image.caption && <small className="rv-caption">{image.caption}</small>}
        </>
      )}
    </div>
  );
}

// 서버 응답(headline·lead·sections·otherSections·items)을 그대로 펼쳐 보여준다
export function BasicReport({ view }) {
  const head = view.reportType === "DAILY" ? "안전보건 일일 브리핑" : "안전보건 담당자 맞춤 리포트";
  return (
    <article className="rv rv-basic">
      <Head title={head} view={view} />
      <Block title={view.title}>
        {paragraphs(view.summary).map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </Block>
      {(view.headline || view.lead || view.sections.length > 0) && (
        <Block title={view.headline || "분석"}>
          {paragraphs(view.lead).map((p, i) => (
            <p className="rv-lead" key={i}>
              {p}
            </p>
          ))}
          {view.sections.map((s, i) => (
            <BasicSection key={i} section={s} />
          ))}
        </Block>
      )}
      {view.otherSections.length > 0 && (
        <Block title="그 밖의 소식">
          {view.otherSections.map((s, i) => (
            <BasicSection key={i} section={s} />
          ))}
        </Block>
      )}
      {view.items.length > 0 && (
        <Block title="관련 소식" count={view.items.length}>
          <Related
            label=""
            rows={[...view.items].sort((a, b) => a.sortOrder - b.sortOrder)}
          />
        </Block>
      )}
    </article>
  );
}

export default function ReportView({ view }) {
  if (view.kind === "daily") return <DailyReport view={view} />;
  if (view.kind === "custom") return <CustomReport view={view} />;
  return <BasicReport view={view} />;
}
