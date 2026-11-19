// 최신소식 검색, 페이지 나누기, 원문 읽기
const newsPageSize = 10;
let currentNewsPage = 1;
let newsQuery = '';
let showArticleAnalysis = false;

// 공유 초안의 해석을 재사용하고, 원문만 있는 자료에는 별도의 읽기 관점을 제공한다.
function articleAnalysis(n) {
  const readings = {
    51: '한파에 노출되는 작업 조건과 예방 정보가 전달되는 언어를 함께 다룬 기사입니다. 외국인 근로자에게 17개 언어로 자료를 제공한다는 점에서, 보호 대상을 정하는 일과 그 대상에게 정보가 닿는 일의 차이를 볼 수 있습니다.',
    52: '11월 한 달 동안 배포된 사고 알림을 모은 자료입니다. 개별 알림은 사고 경위를 살피는 데 유용하며, 공개된 알림 수만으로 전체 사고 빈도를 판단하기는 어렵습니다.',
    53: '철골 위를 이동하는 과정에서 발생한 추락입니다. 광주 사례와 같은 추락 유형이지만, 이 사례에서는 작업 지점 사이의 이동 경로가 사고를 이해하는 단서입니다.'
  };
  const text = readings[n.id] || suggestedShareReason(n);
  return `<details class="article-analysis" ${showArticleAnalysis ? 'open' : ''}><summary id="article-analysis-heading">소식별 핵심 분석</summary>${text.split(/\n+/).map(p => `<p class="article-body">${safe(p)}</p>`).join('')}</details>`;
}
const kindLabel = (kind) =>
  ({ 뉴스: 'News', 법령: '입법예고', 사이렌: '중대재해 사이렌', 고용노동부: '고용노동부 동향' })[
    kind
  ] || kind;
const displayMeta = (n) => `${n.date.replaceAll('-', '.')} · ${n.org}`;
const sirenFor = (n) => n.poster;
function originalParagraphs(n) {
  return sourceTexts[n.id].paragraphs
    .map((text) => `<p class="article-body">${safe(text)}</p>`)
    .join('');
}
function ministryNotice(n) {
  const sections = originalParagraphs(n);
  const files = sourceTexts[n.id].files
    .map(([title, url]) => {
      const format = title.split('.').pop().toUpperCase();
      return `<li><a class="notice-file" href="${safe(url)}" target="_blank" rel="noopener noreferrer">
      <span class="notice-file-icon">${widgetIcon('file')}</span>
      <span class="notice-file-copy"><strong>${safe(title)}</strong>${format ? `<span>${safe(format)}</span>` : ''}</span>
      <span class="notice-file-action">파일 열기 ${widgetIcon('external')}</span>
    </a></li>`;
    })
    .join('');
  return `<section class="ministry-notice original-reading-column" id="notice-preview" tabindex="-1"><h3>공지 원문</h3>${sections}
    ${files ? `<div class="notice-attachments"><h3>첨부파일</h3><ul>${files}</ul></div>` : ''}
</section>`;
}
function newsDetail(n) {
  if (n.kind === '고용노동부') return ministryNotice(n);
  const siren = sirenFor(n);
  const asset = referenceSirens[siren];
  if (asset)
    return `<div class="synced-siren"><button type="button" class="poster-button" data-poster="${siren}" aria-label="사이렌 원본 이미지 확대"><img src="${asset.img}" alt="${safe(asset.title)}"><span>원본 이미지 크게 보기</span></button>
      <div class="siren-context"><section><h3>사고 개요</h3><strong>${safe(asset.title)}</strong><p class="article-body">${safe(asset.summary)}</p>
        </section><section><h3>관련 뉴스</h3>${asset.news.map((i) => `<details><summary>${safe(i.title)}</summary><p>${safe(i.meta || asset.summary)}</p></details>`).join('')}
        </section><section><h3>법령·기준</h3>${asset.laws.map((i) => `<details><summary>${safe(i.title)}</summary><p>${safe(i.body)}</p></details>`).join('')}
      </section></div></div>`;
  if (n.kind === '뉴스' && sourceTexts[n.id])
    return `<section class="original-reading-column"><h3>기사 원문</h3>${originalParagraphs(n)}<p class="small muted">출처 · 대한민국 정책브리핑 (공공누리 제1유형)</p></section>`;
  if (n.kind === '법령') {
    const comparison =
      n.id === 3
        ? [
            '점검 일지에 점검일과 발견한 위험요인을 기록합니다.',
            '같은 일지에 조치 내용과 조치 완료일도 기록합니다.',
            '위험요인을 발견한 시점부터 조치를 마친 시점까지 같은 일지에서 확인할 수 있습니다.'
          ]
        : [
            '사업장 규모를 기준으로 적용 대상을 구분합니다.',
            '사업장 규모와 해당 작업 수행 여부를 함께 봅니다.',
            '사업장 규모가 같아도 해당 작업을 수행하는지에 따라 판단 결과가 달라질 수 있습니다.'
          ];
    return `<p class="article-body">${safe(n.body)}</p><h3>개정 전후 비교 예시</h3><div class="law-comparison">
      <div><h4>개정 전(현행)</h4><p>${comparison[0]}</p></div><div><h4>개정 후(안)</h4><p>${comparison[1]}</p></div>
      </div><h3>무엇이 달라지나요?</h3><p>${comparison[2]}</p>`;
  }
  return `<h3>${n.kind === '뉴스' ? '기사 본문' : '주요 내용'}</h3><p class="article-body">${safe(n.body)}</p>`;
}

function pageNews() {
  const queryKey = state.filter + '\0' + state.search;
  if (newsQuery !== queryKey) {
    currentNewsPage = 1;
    newsQuery = queryKey;
  }
  const terms = state.search.trim().toLowerCase().split(/\s+/);
  const matches = orderedArticles.filter(
    (n) =>
      (state.filter === '전체' || state.filter === n.kind) &&
      terms.every((term) => [n.title, n.org, n.body].join(' ').toLowerCase().includes(term))
  );
  const pages = Math.max(1, Math.ceil(matches.length / newsPageSize));
  currentNewsPage = Math.min(currentNewsPage, pages);
  const rows = matches.slice((currentNewsPage - 1) * newsPageSize, currentNewsPage * newsPageSize);
  const n = rows.find((item) => item.id === state.current) || rows[0];
  if (n) state.current = n.id;
  const categories = ['전체', '뉴스', '법령', '사이렌', '고용노동부'];
  const list = rows
    .map(
      (
        item
      ) => `<li><button type="button" data-article="${item.id}" data-kind="${safe(item.kind)}" ${item === n ? 'aria-current="true"' : ''}>
    <span class="news-source-marker" aria-hidden="true"></span><span class="news-row-copy"><strong>${safe(item.title)}</strong>
    <span class="news-meta"><span class="news-list-source">${safe(kindLabel(item.kind))}</span><span>${safe(displayMeta(item))}</span></span></span></button></li>`
    )
    .join('');
  const source =
    n?.poster != null
      ? `<button type="button" class="news-detail-action" data-poster="${n.poster}">원문 보기</button>`
      : n
        ? `<a class="news-detail-action" href="${safe(n.url)}" target="_blank" rel="noopener noreferrer" aria-label="원문 보기 (새 탭)">원문 보기</a>`
        : '';
  return (
    '<h1 class="visually-hidden">전체 최신소식</h1>' +
    `<section class="card news-workspace synced-news${mobileNewsDetail ? ' news-reading' : ''}">
    <div class="news-workspace-bar"><div class="news-source-filter" role="group" aria-label="정보원 필터">
    ${categories.map((k) => `<button type="button" data-filter="${k}" aria-pressed="${state.filter === k}">${kindLabel(k)}</button>`).join('')}</div>
    <div class="news-search"><label for="newsSearch" class="visually-hidden">소식 검색</label>${widgetIcon('search')}<input id="newsSearch" type="search" placeholder="소식 검색" value="${safe(state.search)}"></div></div>
    <div class="news-workspace-body"><section class="news-results" aria-label="소식 목록"><div class="news-results-head"><span><strong>${matches.length}</strong>건</span><span>최신순</span></div>
    <ul class="news-rows">${list || '<li class="news-empty">해당하는 소식이 없어요.</li>'}</ul>
    ${
      pages > 1
        ? `<nav class="news-pages" aria-label="최신소식 페이지">
      <button type="button" data-news-page="${currentNewsPage - 1}" aria-label="이전 페이지" ${currentNewsPage === 1 ? 'disabled' : ''}>${widgetIcon('previous')}</button>
      ${Array.from({ length: pages }, (_, i) => i + 1)
        .map(
          (k) =>
            `<button type="button" data-news-page="${k}" ${k === currentNewsPage ? 'aria-current="page"' : ''}>${k}</button>`
        )
        .join('')}
      <button type="button" data-news-page="${currentNewsPage + 1}" aria-label="다음 페이지" ${currentNewsPage === pages ? 'disabled' : ''}>${widgetIcon('next')}</button>
    </nav>`
        : ''
    }
    </section>
    ${
      n
        ? `<article class="news-reading-pane" aria-labelledby="news-story-title"><button type="button" class="button news-list-back" data-news-back>← 소식 목록</button>
    <p class="news-category">${kindLabel(n.kind)}</p><h2 id="news-story-title" tabindex="-1">${safe(n.title)}</h2><p class="news-meta">${safe(displayMeta(n))}</p>
    <div class="news-story-actions">${source}${canSend() ? `<button type="button" class="news-detail-action" aria-label="선택한 소식 보내기" data-sync-compose="${n.id}">${figmaIcon('send')}<span>보내기</span></button>` : ''}</div>
    <div class="news-summary" tabindex="0" aria-label="소식 본문"><div>${articleAnalysis(n)}${newsDetail(n)}</div></div></article>`
        : ''
    }</div></section>`
  );
}

const mailDraft = () => state.mailQueue.find((q) => q.status === 'pending');
