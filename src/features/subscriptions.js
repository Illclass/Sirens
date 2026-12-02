const recommendedIds = {
  M1: [11, 1, 3, 13],
  M2: [1, 2, 3, 8],
  M3: [10, 9, 1],
  M4: [2, 12, 3],
  M5: [6, 9, 1, 3],
  M6: [5, 9, 6, 1],
  M7: [13, 1, 11],
};
import {
  assignedNews,
  el,
  news,
  safe,
  setMobileNewsDetail,
  state,
} from "./session.js";
import {
  kindLabel,
  setCurrentNewsPage,
  setShowArticleAnalysis,
  showArticleAnalysis,
} from "./news.js";
import { render } from "./workspace.js";
import { orderedArticles } from "./catalog.js";
const subscriptionKinds = [
  ["law", "입법예고", "법령"],
  ["news", "중대재해 Daily News", "뉴스"],
  ["siren", "중대재해 사이렌", "사이렌"],
  ["moel", "고용노동부 동향", "고용노동부"],
];
let subscriptionLabels;
const shortRoleNames = {
  M1: "경영·KPI",
  M2: "정책·감독",
  M3: "협력업체·보호구",
  M4: "보건·협의체",
  M5: "위험성평가·재해 대응",
  M6: "안전보건 DX",
  M7: "그룹 SHE",
};
const activeSubscriptionKind = {
  key: "news",
};
let subscriptionOpen = false;
const electricalDemo = {
  id: 41,
  kind: "뉴스",
  code: "NEWS-AC",
  date: "2026-11-26",
  title: "배전반 점검 중 감전 위험 사례",
  org: "SIRENS 시연 자료",
  url: "",
  body: "배전반 점검 중 전원 차단 상태를 확인해야 하는 상황을 가정한 시연 사례입니다. 실제 사고 보도는 아닙니다.",
};
const collectionDemo = {
  id: 42,
  kind: "사이렌",
  code: "NEWS-SI",
  date: "2026-11-04",
  title: "영동 시멘트 배합기 청소 중 끼임 사고",
  org: "첨부 사이렌 자료",
  url: "",
  body: "설비 청소 중 가동으로 인한 끼임 사고 사례입니다. 사고사례 공유와 설비 청소 단계의 위험성평가에 참고할 수 있습니다.",
};
function contentHomePrefs() {
  const account = state.demoUser?.id || "sender";
  return (state.contentHomeByAccount[account] ??= {
    teams: {
      news: ["M7"],
      law: ["M2"],
      moel: ["M6"],
      siren: ["M6"],
    },
    layout: [["law", "news"], ["saved", "siren"], ["moel"]],
    pinned: [],
    hidden: [],
  });
}
const supplements = {
  4: {
    recommend: ["M2", "M4"],
    relates: ["M5"],
    reason:
      "안전보건 체계에 관한 개정안의 진행 상태를 기존 위험성평가 안내와 함께 참고할 수 있습니다.",
  },
  13: {
    recommend: ["M1", "M7"],
    relates: ["M5"],
    reason:
      "현장별 작업 조건을 비교하는 우수사례로, 위험성평가의 관점을 넓힐 수 있습니다.",
  },
  41: {
    recommend: ["M6"],
    relates: ["M5"],
    reason:
      "M6가 공유한 감전 예방 사례로, 전원 차단 여부는 M5의 작업별 위험성평가에 참고됩니다.",
  },
  42: {
    recommend: ["M6"],
    relates: ["M5"],
    reason:
      "설비 청소 중 끼임 사례로, 불시 가동 위험을 위험성평가에 반영할 때 참고할 수 있습니다.",
  },
};
function contentHomeStories(kind, person, prefs) {
  if (kind === "saved")
    return news
      .filter((n) => state.savedNews.includes(n.id))
      .sort((a, b) => b.date.localeCompare(a.date));
  const source = subscriptionKinds.find(([key]) => key === kind)?.[2];
  const selected = new Set(
    (prefs.teams[kind] || []).filter((team) => team !== person),
  );
  const reported = new Set(recommendedIds[person] || []);
  return assignedNews()
    .flatMap((n) => {
      if (n.kind !== source || reported.has(n.id)) return [];
      const extra = supplements[n.id];
      const routed = [n.primary, ...n.refs];
      const recommendations = Object.entries(recommendedIds)
        .filter(([, report]) => report.includes(n.id))
        .map(([id]) => id);
      const matched = [
        ...new Set([...recommendations, ...(extra?.recommend || [])]),
      ].filter((team) => selected.has(team));
      if (
        !matched.length ||
        ![...routed, ...(extra?.relates || [])].includes(person)
      )
        return [];
      const reason = extra?.relates.includes(person)
        ? extra.reason
        : `${shortRoleNames[person]} 업무의 참고 자료입니다. ${n.route?.[1] || "안전보건 현장 소식"}과 연결됩니다.`;
      return [
        {
          ...n,
          matched,
          reason,
        },
      ];
    })
    .sort((a, b) => b.date.localeCompare(a.date));
}
const widgetPaths = {
  file: '<path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6"/>',
  external: '<path d="M8 16 17 7M8 7h9v9"/>',
  search: '<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4 4"/>',
  previous: '<path d="m14 5-7 7 7 7"/>',
  next: '<path d="m10 5 7 7-7 7"/>',
  add: '<path d="M5 12h14"/><path class="subscription-icon-stem" d="M12 5v14"/>',
  check: '<path d="m5 12 4 4 10-10"/>',
  star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2-5.5-2.9-5.5 2.9 1-6.2L3 9.6l6.2-.9L12 3Z"/>',
  pin: '<path d="M7.5 3h9l-1.25 2v5l3.5 4v1.5H5.25V14l3.5-4V5L7.5 3ZM12 15.5V21"/>',
  move: '<circle cx="9" cy="5" r="1"/><circle cx="15" cy="5" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="19" r="1"/><circle cx="15" cy="19" r="1"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
};
function widgetIcon(name) {
  return `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${widgetPaths[name]}</svg>`;
}
function widgetIconButton(icon, label, data, active) {
  return `<button class="content-icon" type="button" aria-label="${safe(label)}" title="${safe(label)}" ${typeof active === "boolean" ? 'aria-pressed="' + active + '"' : ""} ${data}>${widgetIcon(icon)}</button>`;
}
function contentStar(n) {
  const isSaved = state.savedNews.includes(n.id);
  return widgetIconButton(
    "star",
    (isSaved ? "저장 해제: " : "저장: ") + n.title,
    `data-content-save="${n.id}"`,
    isSaved,
  );
}
function contentSubscriptionPanel(person, prefs) {
  const key = activeSubscriptionKind.key;
  const on = new Set(prefs.teams[key] || []);
  return `<dialog id="home-subscription-picker" aria-labelledby="picker-title">
    <header class="picker-top"><h2 id="picker-title">구독 편집</h2><button type="button" data-content-picker="close" aria-label="구독 편집 닫기"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button></header>
      <section class="picker-settings" aria-label="소식 구독 설정">
      <div class="content-kind-list" role="group" aria-label="소식 종류">${subscriptionKinds.map(([id, name]) => `<button type="button" class="content-choice" aria-pressed="${id === key}" data-content-kind="${id}">${safe(name)}</button>`).join("")}</div>
      ${
        key !== "saved"
          ? `<h4 id="content-team-label">추천받을 팀</h4>
      <div class="content-team-list" role="group" aria-labelledby="content-team-label">${Object.entries(
        shortRoleNames,
      )
        .filter(([role]) => role !== person)
        .map(
          ([id, name]) =>
            `<button type="button" class="content-choice" aria-pressed="${on.has(id)}" data-content-team="${id}"><span aria-hidden="true" class="team-check">${on.has(id) ? '<svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M2.5 8l3.5 3.5 7.5-7" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>' : ""}</span><strong>${id}</strong> ${safe(name)}</button>`,
        )
        .join("")}</div>`
          : ""
      }
      <button type="button" class="subscription-visibility" role="switch" aria-checked="${!prefs.hidden.includes(key)}" aria-label="${safe(subscriptionLabels[key])} 구독" data-content-visibility="${key}"><span class="subscription-track" aria-hidden="true"></span>${prefs.hidden.includes(key) ? "구독 안 함" : "구독 중"}</button>
      </section>
  </dialog>`;
}
function contentWidget(kind, prefs, person) {
  const name = subscriptionLabels[kind],
    pinned = prefs.pinned.includes(kind);
  const allStories = contentHomeStories(kind, person, prefs);
  const stories = allStories.slice(0, 3);
  const saved = kind === "saved";
  const handle = pinned
    ? ""
    : `draggable="true" tabindex="0" data-content-grip="${kind}" aria-label="${safe(name)} 위젯 이동. 방향키로 위치 변경"`;
  return `<section class="card content-tile${pinned ? " is-pinned" : ""}" data-content-card="${kind}">
    <header class="content-tile-head" ${handle}>
      <h3>${saved ? '<span class="saved-ribbon" aria-hidden="true"></span>' : ""}${safe(name)}${saved ? `<small class="saved-count">${allStories.length}건</small>` : ""}</h3>
      <div class="content-tools">
        ${widgetIconButton("pin", pinned ? "고정 해제: " + name : "위젯 고정: " + name, `data-content-pin="${kind}"`, pinned)}
      </div>
    </header>
    ${
      stories.length
        ? stories
            .map(
              (n) => `<article class="content-story">
      <div class="content-story-meta"><span class="micro muted">${safe(saved ? kindLabel(n.kind) : n.org)} · ${safe(n.date.slice(5).replace("-", "."))}${n.matched?.length ? " · " + safe(n.matched.join(" / ")) + " 추천" : ""}</span>${contentStar(n)}</div>
      <div class="content-story-head"><button type="button" class="content-story-link" data-content-open="${n.id}">${safe(n.title)}</button></div>
      ${n.reason ? `<p class="small">${safe(n.reason)}</p>` : ""}
    </article>`,
            )
            .join("")
        : `<p class="small muted">${kind === "saved" ? "별표를 누른 소식이 여기에 표시됩니다." : "선택한 팀의 자료에서 추가로 추천할 소식이 없습니다."}</p>`
    }
  </section>`;
}
function navShortcut(label, attrs) {
  return `<button type="button" class="button navigation-button" ${attrs}>
    <span class="navigation-button__label">${safe(label)}</span><span aria-hidden="true">→</span>
  </button>`;
}
function contentDragBoard(prefs, person) {
  return `<div class="content-board" aria-label="구독 소식 위젯 보드">${prefs.layout
    .map((lane, i) => {
      const ordered = lane
        .filter((id) => prefs.pinned.includes(id))
        .concat(lane.filter((id) => !prefs.pinned.includes(id)));
      return `<div class="content-lane" data-content-lane="${i}">${ordered
        .filter((id) => id === "saved" || !prefs.hidden.includes(id))
        .map((id) => contentWidget(id, prefs, person))
        .join("")}</div>`;
    })
    .join("")}</div>`;
}
function relocateContentWidget(prefs, id, lane, before = null) {
  if (
    !subscriptionLabels[id] ||
    !prefs.layout[lane] ||
    prefs.pinned.includes(id) ||
    before === id
  )
    return false;
  const next = prefs.layout.map((col) => col.filter((widget) => widget !== id));
  const destination = next[lane];
  const index =
    before && !prefs.pinned.includes(before) ? destination.indexOf(before) : -1;
  destination.splice(index < 0 ? destination.length : index, 0, id);
  prefs.layout = next;
  return true;
}
export function initSubscriptions() {
  subscriptionLabels = {
    ...Object.fromEntries(subscriptionKinds.map(([id, name]) => [id, name])),
    saved: "저장한 소식",
  };
  state.contentHomeByAccount ??= {};
  if (!news.some((n) => n.id === electricalDemo.id)) news.push(electricalDemo);
  if (!news.some((n) => n.id === collectionDemo.id)) news.push(collectionDemo);
  document.addEventListener("DOMContentLoaded", () => {
    const app = el("app");
    let activeDrag = null;
    let preview = null;
    const clearPreview = () => {
      if (preview) delete preview.dataset.dropSpace;
      preview = null;
    };
    const resetDrag = () => {
      clearPreview();
      app
        .querySelector(".content-being-dragged")
        ?.classList.remove("content-being-dragged");
      activeDrag = null;
    };
    const restoreFocus = (id) =>
      app.querySelector(`[data-content-grip="${id}"]`)?.focus();
    const focusWidgetAction = (selector, value) =>
      [...app.querySelectorAll(selector)]
        .find((node) => Object.values(node.dataset).includes(value))
        ?.focus();
    function showPicker(dialog, trigger) {
      subscriptionOpen = true;
      trigger.setAttribute("aria-expanded", "true");
      dialog.onclose = () => {
        subscriptionOpen = false;
        trigger.setAttribute("aria-expanded", "false");
        trigger.focus({
          preventScroll: true,
        });
      };
      dialog.showModal();
    }
    function redrawAt(selector, value) {
      render();
      const dialog = el("home-subscription-picker");
      if (subscriptionOpen && dialog && !dialog.open)
        showPicker(dialog, document.querySelector(".widget-edit"));
      focusWidgetAction(selector, value);
    }
    app.addEventListener("click", (event) => {
      const control = event.target.closest("button");
      if (!control) return;
      const d = control.dataset,
        prefs = contentHomePrefs();
      if (d.contentGo) {
        if (d.contentGo === "report") state.person = state.demoUser.person;
        setShowArticleAnalysis(d.contentGo === "news-analysis");
        if (showArticleAnalysis || d.contentGo === "news") {
          state.filter = d.analysisKind || "전체";
          state.search = "";
          setCurrentNewsPage(1);
          state.current = orderedArticles.find(
            (item) => state.filter === "전체" || item.kind === state.filter,
          )?.id;
          setMobileNewsDetail(showArticleAnalysis);
        }
        state.page = showArticleAnalysis ? "news" : d.contentGo;
        render();
        // 새 화면은 항상 맨 위에서 시작한다(이전 화면에서 내려간 위치가 남지 않게).
        window.scrollTo({ top: 0, behavior: "instant" });
        if (showArticleAnalysis)
          el("article-analysis-heading")?.focus({
            preventScroll: true,
          });
        return;
      }
      if (d.jumpWidget) {
        const card = app.querySelector(`[data-content-card="${d.jumpWidget}"]`);
        if (card) {
          card.tabIndex = -1;
          card.focus({
            preventScroll: true,
          });
          card.scrollIntoView({
            block: "center",
          });
        }
        return;
      }
      if (d.contentPicker) {
        const dialog = el("home-subscription-picker");
        const trigger = document.querySelector(".widget-edit");
        if (dialog.open) {
          dialog.close();
          return;
        }
        showPicker(dialog, trigger);
        return;
      }
      if (d.contentKind) {
        activeSubscriptionKind.key = d.contentKind;
        redrawAt("[data-content-kind]", d.contentKind);
        return;
      }
      if (d.contentTeam) {
        const key = activeSubscriptionKind.key,
          selected = new Set(prefs.teams[key]);
        if (selected.has(d.contentTeam)) selected.delete(d.contentTeam);
        else selected.add(d.contentTeam);
        prefs.teams[key] = [...selected];
        prefs.hidden = prefs.hidden.filter((id) => id !== key);
        redrawAt("[data-content-team]", d.contentTeam);
        return;
      }
      if (d.contentPin) {
        const id = d.contentPin;
        prefs.pinned = prefs.pinned.includes(id)
          ? prefs.pinned.filter((x) => x !== id)
          : [...prefs.pinned, id];
        redrawAt("[data-content-pin]", id);
        return;
      }
      if (d.contentVisibility) {
        const id = d.contentVisibility;
        prefs.hidden = prefs.hidden.includes(id)
          ? prefs.hidden.filter((key) => key !== id)
          : [...prefs.hidden, id];
        redrawAt("[data-content-visibility]", id);
        return;
      }
      if (d.contentSave) {
        const id = Number(d.contentSave);
        state.savedNews = state.savedNews.includes(id)
          ? state.savedNews.filter((x) => x !== id)
          : [...state.savedNews, id];
        redrawAt("[data-content-save]", d.contentSave);
        return;
      }
      if (d.contentOpen) {
        const n = news.find((n) => n.id === Number(d.contentOpen));
        if (!n) return;
        const dialog = document.createElement("dialog");
        dialog.className = "mail-preview-dialog";
        dialog.setAttribute("aria-labelledby", "content-story-dialog-title");
        dialog.innerHTML = `<div class="between"><h2 id="content-story-dialog-title">${safe(n.title)}</h2><form method="dialog"><button class="story-close-plain" aria-label="닫기">×</button></form></div><p class="small muted">${safe(n.org)} · ${safe(n.date)}</p><p class="article-body">${safe(n.body)}</p>${n.url ? `<a class="source" href="${safe(n.url)}" target="_blank" rel="noopener noreferrer">원문 보기</a>` : ""}`;
        dialog.addEventListener(
          "close",
          () => {
            dialog.remove();
            control.focus();
          },
          {
            once: true,
          },
        );
        document.body.appendChild(dialog);
        dialog.showModal();
      }
    });
    let headerControlPressed = false;
    app.addEventListener("pointerdown", (event) => {
      headerControlPressed = Boolean(event.target.closest(".content-tools"));
    });
    app.addEventListener("dragstart", (event) => {
      const handle = event.target.closest("[data-content-grip]");
      if (!handle) return;
      if (headerControlPressed) {
        event.preventDefault();
        return;
      }
      activeDrag = handle.dataset.contentGrip;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", activeDrag);
      handle
        .closest("[data-content-card]")
        .classList.add("content-being-dragged");
    });
    function locateDrop(event) {
      const board = event.target.closest(".content-board");
      if (!board) return null;
      let lane = event.target.closest("[data-content-lane]");
      if (!lane) {
        let nearest = Infinity;
        for (const candidate of board.querySelectorAll("[data-content-lane]")) {
          const r = candidate.getBoundingClientRect();
          const distance = Math.hypot(
            Math.max(r.left - event.clientX, 0, event.clientX - r.right),
            Math.max(r.top - event.clientY, 0, event.clientY - r.bottom),
          );
          if (distance < nearest) {
            nearest = distance;
            lane = candidate;
          }
        }
      }
      const cards = [
        ...lane.querySelectorAll("[data-content-card]:not(.is-pinned)"),
      ].filter((c) => c.dataset.contentCard !== activeDrag);
      const before = cards.find((c) => {
        const b = c.getBoundingClientRect();
        return event.clientY < b.top + b.height / 2;
      });
      return {
        lane,
        cards,
        before,
      };
    }
    app.addEventListener("dragover", (event) => {
      if (!activeDrag) return;
      const hit = locateDrop(event);
      if (!hit) {
        clearPreview();
        return;
      }
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      const { lane, cards, before } = hit;
      const next = before || cards.at(-1) || lane;
      if (preview !== next) clearPreview();
      preview = next;
      next.dataset.dropSpace = before
        ? "before"
        : cards.length
          ? "after"
          : "empty";
    });
    app.addEventListener("drop", (event) => {
      if (!activeDrag) return;
      const hit = locateDrop(event);
      if (!hit) return;
      event.preventDefault();
      const id = activeDrag;
      const moved = relocateContentWidget(
        contentHomePrefs(),
        id,
        Number(hit.lane.dataset.contentLane),
        hit.before?.dataset.contentCard,
      );
      resetDrag();
      if (moved) {
        render();
        restoreFocus(id);
      }
    });
    app.addEventListener("dragend", resetDrag);
    app.addEventListener("keydown", (event) => {
      const handle = event.target.closest("[data-content-grip]");
      if (
        !handle ||
        event.target !== handle ||
        !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)
      )
        return;
      event.preventDefault();
      const prefs = contentHomePrefs(),
        id = handle.dataset.contentGrip,
        column = prefs.layout.findIndex((lane) => lane.includes(id));
      const lane = prefs.layout[column].filter(
        (key) => !prefs.hidden.includes(key) && !prefs.pinned.includes(key),
      );
      const i = lane.indexOf(id);
      let moved = false;
      if (event.key === "ArrowLeft" || event.key === "ArrowRight")
        moved = relocateContentWidget(
          prefs,
          id,
          column + (event.key === "ArrowLeft" ? -1 : 1),
        );
      if (event.key === "ArrowUp" && i > 0)
        moved = relocateContentWidget(prefs, id, column, lane[i - 1]);
      if (event.key === "ArrowDown" && i >= 0 && i < lane.length - 1)
        moved = relocateContentWidget(prefs, id, column, lane[i + 2] || null);
      if (moved) {
        render();
        restoreFocus(id);
      }
    });
  });
}
export {
  contentDragBoard,
  contentHomePrefs,
  contentSubscriptionPanel,
  navShortcut,
  shortRoleNames,
  subscriptionOpen,
  widgetIcon,
};
