import { sparklePath } from "../Wordmark";
import { state } from "./session.js";
import { render } from "./workspace.js";

// Trace the same right-to-left front for both halves of the transition.
// The height-dependent delay bends the seam without reversing its travel.
function workspaceWipeFrames(reveal, returning) {
  const anchor = reveal === returning ? 100 : 0;
  return Array.from({ length: 31 }, (_, frame) => {
    const time = frame / 30;
    const edge = Array.from({ length: 33 }, (_, point) => {
      const y = point / 32;
      const delay = .17 * (.5 + .5 * Math.cos(Math.PI * (y * 1.3 + .2)));
      const t = Math.max(0, Math.min(1, (time - delay) / .83));
      const eased = t * t * t * (t * (6 * t - 15) + 10);
      return `${(100 * (returning ? eased : 1 - eased)).toFixed(3)}% ${y * 100}%`;
    });
    return { clipPath: `polygon(${anchor}% 0%, ${edge.join(",")}, ${anchor}% 100%)` };
  });
}
// fromPicker: 계정 선택 화면에서 들어갈 때. 선택 화면에는 사이드바 로고가 없어서 화면 위쪽의 로고를 따라가고,
// 업무홈으로 갈 때도 돌아오는 연출(별이 다시 점으로)을 보여 준다.
export function switchWorkspace(page, { fromPicker = false } = {}) {
  const navigate = () => {
    state.page = page;
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
  };
  document.querySelector(".agent-sequence")?.remove();
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    navigate();
    return;
  }
  const returning = page === "home";
  if (returning && state.page !== "ax" && !fromPicker) return navigate();

  const source = document.querySelector(fromPicker ? ".picker-brand .sirens-wordmark" : ".brand-home .sirens-wordmark");
  if (!source) return navigate();
  const intro = document.createElement("div");
  intro.className = "agent-sequence";
  if (returning) intro.dataset.returning = "true";
  intro.setAttribute("aria-hidden", "true");
  const lockup = document.createElement("div");
  lockup.className = "agent-lockup";
  const wordmark = source.cloneNode(true);
  wordmark.removeAttribute("data-sparkle");
  wordmark.querySelector(".brand-spark")?.remove();
  // The original i dot is centered at (152, 16) in the wordmark viewBox.
  const spark = document.createElementNS(wordmark.namespaceURI, "path");
  spark.setAttribute("class", "agent-spark");
  spark.setAttribute("d", sparklePath);
  const dot = document.createElement("span");
  dot.className = "agent-spark-anchor";
  const star = document.createElementNS(wordmark.namespaceURI, "svg");
  star.setAttribute("viewBox", "113 -40 78 104");
  star.append(spark);
  dot.append(star);
  lockup.append(wordmark, dot);
  const glow = document.createElement("div");
  glow.className = "agent-edge-glow";
  const tint = document.createElement("div");
  glow.append(tint);
  intro.append(glow, lockup);
  document.body.append(intro);
  // Keep the wordmark anchored while the new page changes the scrollbars.
  const bounds = lockup.getBoundingClientRect();
  intro.style.setProperty("--intro-center-x", `${bounds.left + bounds.width / 2}px`);
  intro.style.setProperty("--intro-center-y", `${bounds.top + bounds.height / 2}px`);
  const sweepTiming = { duration: 810, easing: "linear", fill: "both" };
  const cover = intro.animate(workspaceWipeFrames(false, returning), sweepTiming);
  tint.animate(workspaceWipeFrames(true, returning), sweepTiming);
  cover.finished.then(() => {
    if (!intro.isConnected) return;
    navigate();
    const uncover = intro.animate(workspaceWipeFrames(true, returning), {
      duration: 840, delay: 640, easing: "linear", fill: "both",
    });
    uncover.finished.then(() => intro.remove());
  });
}
