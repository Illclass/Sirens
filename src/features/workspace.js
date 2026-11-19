// 화면 전환, 스크롤과 공통 내비게이션
const motionPreference = matchMedia('(prefers-reduced-motion: reduce)');
let workspaceScroll, articleScroll, scrollFrame;
const scrollFeel = { lerp: 0.085, wheelMultiplier: 0.9, syncTouch: false };
function advanceScroll(time) {
  workspaceScroll.raf(time);
  articleScroll?.raf(time);
  scrollFrame = requestAnimationFrame(advanceScroll);
}
function connectArticleScroll() {
  const wrapper = document.querySelector('.synced-news .news-summary');
  if (articleScroll && articleScroll.options.wrapper === wrapper && workspaceScroll) return;
  articleScroll?.destroy();
  articleScroll =
    wrapper && workspaceScroll
      ? new Lenis({
          ...scrollFeel,
          wrapper,
          content: wrapper.firstElementChild,
          overscroll: false
        })
      : null;
}

function configureWorkspaceScroll() {
  cancelAnimationFrame(scrollFrame);
  workspaceScroll?.destroy();
  workspaceScroll = motionPreference.matches
    ? null
    : new Lenis({
        ...scrollFeel,
        allowNestedScroll: true,
        anchors: true,
        prevent: (node) => node.matches?.('dialog, textarea, select, .synced-news .news-summary')
      });
  const shell = document.querySelector('.shell');
  const shiftBackground = ({ scroll, limit }) => {
    const progress = limit > 0 ? Math.max(0, Math.min(1, scroll / limit)) : 0;
    shell.style.setProperty('--workspace-drift', (18 * progress).toFixed(2) + 'px');
  };
  if (workspaceScroll) {
    shiftBackground(workspaceScroll);
    workspaceScroll.on('scroll', shiftBackground);
  } else shell.style.removeProperty('--workspace-drift');
  connectArticleScroll();
  if (workspaceScroll) scrollFrame = requestAnimationFrame(advanceScroll);
}
motionPreference.addEventListener('change', configureWorkspaceScroll);
let renderedView, renderedDetail;
function revealContent(node) {
  if (node && !motionPreference.matches) node.classList.add('content-reveal');
}
function widgetPositions() {
  return new Map(
    [...document.querySelectorAll('[data-content-card]')].map((card) => [
      card.dataset.contentCard,
      card.getBoundingClientRect()
    ])
  );
}
let readingObserver;
const seenReadingBlocks = new Set();
function watchReadingBlocks(view) {
  readingObserver?.disconnect();
  if (
    !['home', 'report'].includes(view) ||
    motionPreference.matches ||
    !window.IntersectionObserver
  )
    return;
  const blocks =
    view === 'home'
      ? '[data-content-card]'
      : '.report-analysis-items > section,.report-other-news > section,.report-related li';
  const keys = new Map();
  readingObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting || !entry.target.isConnected) continue;
      seenReadingBlocks.add(keys.get(entry.target));
      entry.target.classList.add('reading-block-enter');
      readingObserver.unobserve(entry.target);
    }
  });
  el('app')
    .querySelectorAll(blocks)
    .forEach((node, index) => {
      const key =
        view === 'home' ? 'widget-' + node.dataset.contentCard : activeReportDay + '-' + index;
      if (seenReadingBlocks.has(key)) return;
      if (node.getBoundingClientRect().top < innerHeight) {
        seenReadingBlocks.add(key);
        return;
      }
      keys.set(node, key);
      readingObserver.observe(node);
    });
}

function render() {
  if (state.page !== 'news') showArticleAnalysis = false;
  const positions =
    renderedView === 'home' && state.page === 'home' && !motionPreference.matches
      ? widgetPositions()
      : null;
  window.sirensReact.update();
  const view = state.demoUser ? state.page : 'login';
  if (renderedView && renderedView !== view && !motionPreference.matches) {
    const isSessionChange = view === 'login' || renderedView === 'login';
    const surface = isSessionChange ? document.querySelector('.shell') : el('app');
    for (const animation of surface.getAnimations()) {
      if (animation.id === 'workspace-navigation') animation.cancel();
    }
    surface.animate(
      [
        { opacity: isSessionChange ? 0.45 : 0.35, transform: 'translateY(4px)' },
        { opacity: 1, transform: 'translateY(0)' }
      ],
      {
        id: 'workspace-navigation',
        duration: isSessionChange ? 440 : 340,
        easing: 'cubic-bezier(.22,.61,.36,1)'
      }
    );
  }
  const detail =
    view === 'news'
      ? el('news-story-title')?.textContent
      : view === 'report'
        ? activeReportDay
        : null;
  if (view === renderedView && detail !== renderedDetail) {
    revealContent(el('app').querySelector('.news-reading-pane,.report-digest'));
  } else if (positions) {
    for (const card of el('app').querySelectorAll('[data-content-card]')) {
      const before = positions.get(card.dataset.contentCard);
      if (!before) {
        revealContent(card);
        continue;
      }
      const after = card.getBoundingClientRect();
      const dx = before.left - after.left,
        dy = before.top - after.top;
      if (Math.abs(dx) + Math.abs(dy) > 1)
        card.animate(
          [{ transform: `translate(${dx}px,${dy}px)` }, { transform: 'translate(0,0)' }],
          {
            duration: Math.min(440, 320 + Math.hypot(dx, dy) * 0.18),
            easing: 'cubic-bezier(.35,.08,.22,1)'
          }
        );
    }
  }
  connectArticleScroll();
  watchReadingBlocks(view);
  renderedView = view;
  renderedDetail = detail;
}
