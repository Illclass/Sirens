import { useEffect } from "react";
export function useRailMotion() {
  useEffect(() => {
    const enabled = matchMedia(
      "(min-width: 951px) and (prefers-reduced-motion: no-preference)",
    );
    let previousY = window.scrollY;
    let offset = 0,
      frame = 0,
      lastTime = 0;
    let rails = [];

    function settle(time) {
      offset *= Math.exp(-Math.min(time - lastTime, 100) / 175);
      lastTime = time;
      if (Math.abs(offset) < 0.15) offset = 0;
      for (const rail of rails)
        rail.style.translate = offset ? "0 " + offset.toFixed(2) + "px" : "";
      frame = offset ? requestAnimationFrame(settle) : 0;
    }

    function followScroll() {
      const change = window.scrollY - previousY;
      previousY = window.scrollY;
      if (!change) return;
      if (!frame) {
        rails = document.querySelectorAll(
          ".workspace-home > :is(.mail-rail,.stats-rail)",
        );
        if (!rails.length) return;
        lastTime = performance.now();
        frame = requestAnimationFrame(settle);
      }
      offset = Math.max(-10, Math.min(10, offset - change * 0.16));
    }

    function syncMotion() {
      window.removeEventListener("scroll", followScroll);
      cancelAnimationFrame(frame);
      frame = offset = 0;
      for (const rail of rails) rail.style.translate = "";
      rails = [];
      previousY = window.scrollY;
      if (enabled.matches)
        window.addEventListener("scroll", followScroll, { passive: true });
    }
    enabled.addEventListener("change", syncMotion);
    syncMotion();
    return () => {
      enabled.removeEventListener("change", syncMotion);
      window.removeEventListener("scroll", followScroll);
      cancelAnimationFrame(frame);
    };
  }, []);
}
