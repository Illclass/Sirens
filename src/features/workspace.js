let updateView;
export function setWorkspaceRenderer(update) {
  updateView = update;
}
import Lenis from "lenis";
import { el, state } from "./session.js";
import { setShowArticleAnalysis } from "./news.js";
import { activeReportDay } from "./report.js";
import { isFollowingHash, syncHash } from "./router.js";
let motionPreference;
const narrowQuery = window.matchMedia("(max-width: 820px)");
let workspaceScroll;
let articleScroll;
let scrollFrame;
const scrollFeel = {
  lerp: 0.085,
  wheelMultiplier: 0.9,
  syncTouch: false,
};
function advanceScroll(time) {
  workspaceScroll.raf(time);
  articleScroll?.raf(time);
  scrollFrame = requestAnimationFrame(advanceScroll);
}
function connectArticleScroll() {
  // 모바일 폭에서는 본문 영역 안쪽 스크롤 없이 페이지 전체가 스크롤된다
  const wrapper = narrowQuery.matches ? null : document.querySelector(".synced-news .news-summary");
  if (
    articleScroll &&
    articleScroll.options.wrapper === wrapper &&
    workspaceScroll
  )
    return;
  articleScroll?.destroy();
  articleScroll =
    wrapper && workspaceScroll
      ? new Lenis({
          ...scrollFeel,
          wrapper,
          content: wrapper.firstElementChild,
          overscroll: false,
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
        // 화면 이동이 #news 같은 해시 주소라서, 켜 두면 없는 요소를 찾다가 경고만 남긴다
        prevent: (node) =>
          node.matches?.(
            narrowQuery.matches
              ? "dialog, textarea, select"
              : "dialog, textarea, select, .synced-news .news-summary",
          ),
      });
  connectArticleScroll();
  if (workspaceScroll) scrollFrame = requestAnimationFrame(advanceScroll);
}
let renderedView;
let renderedDetail;
function revealContent(node) {
  if (node && !motionPreference.matches) node.classList.add("content-reveal");
}
function widgetPositions() {
  const board = document.querySelector(".content-board");
  if (!board) return null;
  const cards = new Map();
  for (const card of board.querySelectorAll(
    ".content-lane > [data-content-card]",
  )) {
    cards.set(card.dataset.contentCard, {
      rect: card.getBoundingClientRect(),
      copy: card.cloneNode(true),
    });
  }
  return {
    height: board.getBoundingClientRect().height,
    cards,
  };
}
let readingObserver;
let seenReadingBlocks;
function watchReadingBlocks(view) {
  readingObserver?.disconnect();
  if (
    view !== "home" ||
    motionPreference.matches ||
    !window.IntersectionObserver
  )
    return;
  const blocks = "[data-content-card]";
  const keys = new Map();
  readingObserver = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting || !entry.target.isConnected) continue;
      seenReadingBlocks.add(keys.get(entry.target));
      entry.target.classList.add("reading-block-enter");
      readingObserver.unobserve(entry.target);
    }
  });
  el("app")
    .querySelectorAll(blocks)
    .forEach((node) => {
      const key = "widget-" + node.dataset.contentCard;
      if (seenReadingBlocks.has(key)) return;
      if (node.getBoundingClientRect().top < innerHeight) {
        seenReadingBlocks.add(key);
        return;
      }
      keys.set(node, key);
      readingObserver.observe(node);
    });
}
const detailTrail = [];
let returningToDetail = false;
let returnAlignment;
function mountDetailReturn(view) {
  const app = el("app");
  if (!app || !["news","report","stats","inbox","dispatch"].includes(view) || ["#privacy","#terms"].includes(location.hash)) return;
  const button = document.createElement("button");
  button.type = "button";
  button.className = "detail-return";
  if (view === "news") button.classList.add("news-return");
  else if (view !== "stats" && view !== "report") button.classList.add("detail-return-sticky");
  button.textContent = "← 뒤로가기";
  button.onclick = () => {
    const previous = detailTrail.pop() || {page:"home", y:0};
    returningToDetail = true;
    state.page = previous.page;
    try { render(); } finally { returningToDetail = false; }
    const main = el("app");
    main.tabIndex = -1;
    main.focus({preventScroll:true});
    window.scrollTo({top:previous.y,behavior:"instant"});
  };
  const topPaper = view === "inbox" && app.querySelector(".report-paper");
  if (topPaper) {
    button.classList.add("detail-return-top");
    button.classList.remove("detail-return-sticky");
    topPaper.prepend(button);
    return;
  }
  app.append(button);
  const edge = app.querySelector(".report-paper, .news-workspace-body, .share-sheet, .inbox-list, .official-stats") || app.querySelector(".mail-tabs") || app;
  const align = () => {
    button.style.marginRight = Math.max(0, app.getBoundingClientRect().right -
      parseFloat(getComputedStyle(app).paddingRight) - edge.getBoundingClientRect().right) + "px";
  };
  align();
  returnAlignment = new ResizeObserver(align);
  returnAlignment.observe(app);
  if (edge !== app) returnAlignment.observe(edge);
}
function render() {
  if (state.page !== "news") setShowArticleAnalysis(false);
  const positions =
    renderedView === "home" &&
    state.page === "home" &&
    !motionPreference.matches
      ? widgetPositions()
      : null;
  returnAlignment?.disconnect();
  el("app")?.querySelector(".detail-return")?.remove();
  if (!state.demoUser || ["home", "pick"].includes(state.page)) detailTrail.length = 0;
  // 브라우저 뒤로가기·앞으로가기로 화면이 바뀔 때는 화면 안 이동 기록을 쌓지 않는다
  else if (!returningToDetail && !isFollowingHash() && renderedView !== state.page && renderedView !== "login") {
    detailTrail.push({page:renderedView || "home", y:window.scrollY});
  }
  updateView();
  syncHash();
  const view = state.demoUser ? state.page : "login";
  if (renderedView && renderedView !== view && !motionPreference.matches) {
    const isSessionChange = view === "login" || renderedView === "login";
    const surface = isSessionChange
      ? document.querySelector(".shell")
      : el("app");
    for (const animation of surface.getAnimations()) {
      if (animation.id === "workspace-navigation") animation.cancel();
    }
    surface.animate(
      [
        {
          opacity: isSessionChange ? 0.45 : 0.35,
          transform: "translateY(4px)",
        },
        {
          opacity: 1,
          transform: "translateY(0)",
        },
      ],
      {
        id: "workspace-navigation",
        duration: isSessionChange ? 440 : 340,
        easing: "cubic-bezier(.22,.61,.36,1)",
      },
    );
  }
  const detail =
    view === "news"
      ? el("news-story-title")?.textContent
      : view === "report"
        ? activeReportDay
        : null;
  if (view === renderedView && detail !== renderedDetail) {
    if (view === "report" && !motionPreference.matches) {
      el("app")
        .querySelector(".report-paper")
        ?.animate(
          [
            {
              opacity: 0.65,
            },
            {
              opacity: 1,
            },
          ],
          {
            duration: 180,
            easing: "ease-out",
          },
        );
    } else if (view === "news") {
      revealContent(el("app").querySelector(".news-reading-pane"));
    }
  } else if (positions) {
    const board = el("app").querySelector(".content-board");
    if (board) {
      const timing = {
        duration: 320,
        easing: "cubic-bezier(.25,.7,.3,1)",
      };
      const endHeight = board.getBoundingClientRect().height;
      for (const card of board.querySelectorAll(
        ".content-lane > [data-content-card]",
      )) {
        const key = card.dataset.contentCard,
          old = positions.cards.get(key);
        if (!old) {
          card.animate(
            [
              {
                opacity: 0,
                transform: "translateY(5px)",
              },
              {
                opacity: 1,
                transform: "none",
              },
            ],
            timing,
          );
          continue;
        }
        positions.cards.delete(key);
        const next = card.getBoundingClientRect();
        const dx = old.rect.left - next.left,
          dy = old.rect.top - next.top;
        if (
          Math.abs(dx) + Math.abs(dy) > 1 ||
          Math.abs(old.rect.height - next.height) > 1
        ) {
          card.animate(
            [
              {
                transform: `translate(${dx}px,${dy}px)`,
                height: old.rect.height + "px",
                overflow: "clip",
              },
              {
                transform: "none",
                height: next.height + "px",
                overflow: "clip",
              },
            ],
            timing,
          );
        }
      }
      const origin = board.getBoundingClientRect();
      for (const { copy, rect } of positions.cards.values()) {
        copy.removeAttribute("data-content-card");
        copy.inert = true;
        copy.setAttribute("aria-hidden", "true");
        Object.assign(copy.style, {
          position: "absolute",
          margin: "0",
          pointerEvents: "none",
          top: rect.top - origin.top + "px",
          left: rect.left - origin.left + "px",
          width: rect.width + "px",
          height: rect.height + "px",
        });
        board.append(copy);
        const exit = copy.animate(
          [
            {
              opacity: 1,
            },
            {
              opacity: 0,
              transform: "translateY(-4px)",
            },
          ],
          {
            duration: 200,
            fill: "forwards",
          },
        );
        exit.finished.then(
          () => copy.remove(),
          () => copy.remove(),
        );
      }
      if (Math.abs(positions.height - endHeight) > 1) {
        board.animate(
          [
            {
              height: positions.height + "px",
            },
            {
              height: endHeight + "px",
            },
          ],
          timing,
        );
      }
    }
  }
  connectArticleScroll();
  watchReadingBlocks(view);
  mountDetailReturn(view);
  renderedView = view;
  renderedDetail = detail;
}
export function initWorkspace() {
  motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
  motionPreference.addEventListener("change", configureWorkspaceScroll);
  // 창 폭이 820px을 넘나들면 본문 영역용 스크롤을 다시 맞춘다
  narrowQuery.addEventListener("change", connectArticleScroll);
  seenReadingBlocks = new Set();
}
export { configureWorkspaceScroll, motionPreference, render, revealContent };
