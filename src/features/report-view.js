// 날짜별 정보 리포트와 관련 소식
let activeReportDay = 18;
const areaName = () => shortRoleNames[state.demoUser.person] || state.demoUser.person;
const calendar = () => `<section class="card report-calendar"><h2>2026년 11월</h2>
  <div class="calendar-grid">${['일', '월', '화', '수', '목', '금', '토'].map((d) => `<span class="muted">${d}</span>`).join('')}
  ${Array.from({ length: 30 }, (_, i) => i + 1)
    .map((d) =>
      figmaContent.reports[d]
        ? `<button type="button" data-report-date="${d}" aria-pressed="${d === activeReportDay}" aria-label="11월 ${d}일">${d}</button>`
        : `<span class="muted">${d}</span>`
    )
    .join('')}</div></section>`;

function pageReport() {
  const report = figmaContent.reports[activeReportDay];
  const [headline, summary] = report.summary;
  const analysis = report.analysis;
  const renderPhoto = (item) =>
    item.poster != null
      ? `<figure class="report-evidence"><button type="button" class="poster-button" data-poster="${item.poster}" aria-label="${safe(item.caption)} 확대"><img src="${referenceSirens[item.poster].img}" alt="${safe(item.caption)}"></button><figcaption>${safe(item.caption)}</figcaption></figure>`
      : '';
  const renderItem = (item) => `<section><h4>${safe(item.title)}</h4>
    ${item.body
      .split('\n\n')
      .map((p) => `<p class="article-body">${safe(p)}</p>`)
      .join('')}

  </section>`;
  const links = report.related
    .filter(([, id]) => orderedArticles.some((n) => n.id === Number(id)))
    .map(
      ([row, id, label, description]) => `<li id="report-source-${safe(row)}">
    <div><strong>${safe(label)}</strong><p class="small muted">${safe(description)}</p></div>
    ${navShortcut('보러가기', `data-linked-news="${safe(id)}"`)}
  </li>`
    )
    .join('');
  return (
    '<h1 class="visually-hidden">정보 리포트</h1>' +
    `<div class="report-overview">${calendar()}<section class="card report-digest">
      <p class="report-date"><time datetime="2026-11-${activeReportDay}">2026년 11월 ${activeReportDay}일 ${['월요일', '화요일', '수요일'][activeReportDay - 16]}</time></p><h2>${safe(headline)}</h2><p>${safe(summary)}</p></section></div>
    <article class="card synced-report" aria-labelledby="daily-analysis-title"><header class="report-analysis-heading"><div class="analysis-dateline"><span>안전보건 종합 분석</span></div><button type="button" class="button" data-report-download aria-label="리포트 다운로드" title="리포트 다운로드">${figmaIcon('download')}</button><h2 id="daily-analysis-title" class="report-story-heading">${safe(analysis.title)}</h2></header>
      <div class="report-story">
      <p class="report-lead">${safe(analysis.lead)}</p>
      <div class="report-analysis-items">${analysis.items.map(renderItem).join('')}</div>
      ${analysis.items.map(renderPhoto).join('')}
      ${analysis.other.length ? `<div class="report-other-news">${analysis.other.map((item) => renderItem(item) + renderPhoto(item)).join('')}</div>` : ''}</div>
      <section class="report-related"><h2>함께 볼 최근 소식</h2><ul>${links}</ul></section>
    </article>`
  );
}
