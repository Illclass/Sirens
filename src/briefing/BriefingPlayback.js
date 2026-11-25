import { state } from "../features/session";

// Reset on reload. A return visit in this document opens the finished briefing.
const playedBriefings = new Set();
export class BriefingPlayback {
  constructor(root) {
    this.root = root;
    this.stage = this.root.querySelector(".arrival-stage");
    this.entry = this.root.querySelector(".delivery-entry");
    this.status = this.root.querySelector(".delivery-status");
    this.paper = this.root.querySelector(".delivery-paper");
    this.restores = [];
    const account = state.demoUser.email;
    if (playedBriefings.has(account)) {
      this.entry.hidden = true;
      this.paper.hidden = false;
      return;
    }
    this.briefAccount = account;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.finish();
      return;
    }
    this.visitEvents = new AbortController();
    document.addEventListener(
      "visibilitychange",
      () => {
        if (document.hidden) this.finish();
      },
      { signal: this.visitEvents.signal },
    );
    if (document.hidden) {
      this.finish();
      return;
    }
    const fitGreeting = () => {
      this.stage.style.width = window.innerWidth + "px";
    };
    fitGreeting();
    window.addEventListener("resize", fitGreeting, {
      signal: this.visitEvents.signal,
    });
    this.stage.showModal();
    this.stage.oncancel = (e) => {
      e.preventDefault();
      this.finish(true);
    };
    this.greet();
  }
  greet() {
    this.status.hidden = false;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.finish();
      return;
    }
    const copy = this.entry.querySelector(".arrival-copy");

    const date = new Intl.DateTimeFormat("ko-KR", {
      timeZone: "Asia/Seoul",
      month: "long",
      day: "numeric",
    }).format(new Date());
    const greeting = "안녕하세요, " + this.entry.dataset.name + "님!";
    const reportMessage =
      "오늘은 " + date + "입니다. 새 리포트를 가져오겠습니다.";
    for (const message of [greeting, reportMessage]) {
      const measure = document.createElement("p");
      measure.className = "arrival-copy caption-measure";
      measure.setAttribute("aria-hidden", "true");
      measure.textContent = message;
      copy.parentElement.append(measure);
    }
    this.wait(() => {
      copy.classList.add("spoken");
      copy.textContent = greeting;
      this.wait(() => {
        copy.classList.add("leaving");
        this.wait(() => {
          copy.textContent = "";
          copy.classList.remove("leaving", "spoken");
          this.wait(() => {
            copy.textContent = reportMessage;
            copy.classList.add("spoken");
            this.wait(() => {
              this.dockAgent();
            }, 2400);
          }, 280);
        }, 480);
      }, 2050);
    }, 1100);
  }
  dockAgent() {
    const brand = this.entry.querySelector(".arrival-brand");
    const dock = this.status.querySelector(".agent-dock");
    this.status.querySelector("[role=status]").textContent =
      "수집한 소식을 모으고 있습니다";
    this.stage.classList.add("docking");
    const rect = dock.getBoundingClientRect();
    if (rect.bottom > innerHeight - 40 || rect.top < 0)
      dock.scrollIntoView({ block: "center", behavior: "instant" });
    const from = brand.querySelector("svg").getBoundingClientRect();
    const to = dock.getBoundingClientRect();
    // The dialog keeps the moving mark above the home until the handoff is complete.
    Object.assign(brand.style, {
      position: "fixed",
      left: from.left + "px",
      top: from.top + "px",
      width: from.width + "px",
      height: from.height + "px",
      transformOrigin: "0 0",
    });
    brand.querySelector("svg").style.width = "100%";
    const motion = brand.animate(
      [
        { transform: "none" },
        {
          transform: `translate(${to.left - from.left}px,${to.top - from.top}px) scale(${to.width / from.width})`,
        },
      ],
      {
        duration: 1050,
        easing: "cubic-bezier(.46,.015,.13,1)",
        fill: "forwards",
      },
    );
    this.wait(() => {
      dock.append(brand);
      motion.cancel();
      brand.removeAttribute("style");
      this.stage.close();
      this.entry.hidden = true;
      this.receive();
    }, 1050);
  }
  dispose() {
    if (this.briefAccount) playedBriefings.add(this.briefAccount);
    clearTimeout(this.timer);
    this.followEvents?.abort();
    this.visitEvents?.abort();
  }
  wait(fn, ms) {
    this.timer = setTimeout(fn, ms);
  }
  finish(skipped = false) {
    playedBriefings.add(this.briefAccount);
    this.followEvents?.abort();
    clearTimeout(this.timer);
    if (this.stage.open) this.stage.close();
    this.restores.forEach((restore) => restore());
    this.paper.querySelectorAll("[data-pending]").forEach((el) => {
      el.hidden = false;
      delete el.dataset.pending;
    });
    this.entry.hidden = true;
    this.status.hidden = true;
    this.paper.hidden = false;
    this.visitEvents?.abort();
    const title = this.paper.querySelector("h2");
    if (skipped) {
      title.tabIndex = -1;
      title.focus({ preventScroll: true });
    }
  }
  receive() {
    this.entry.hidden = true;
    this.status.hidden = false;

    if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
      this.finish();
      return;
    }
    this.following = true;
    this.followEvents = new AbortController();
    const stop = () => {
      this.following = false;
    };
    for (const type of ["wheel", "touchmove", "pointerdown"]) {
      window.addEventListener(type, stop, {
        passive: true,
        signal: this.followEvents.signal,
      });
    }
    window.addEventListener(
      "keydown",
      (event) => {
        if (
          [
            "ArrowDown",
            "ArrowUp",
            "PageDown",
            "PageUp",
            "Home",
            "End",
            " ",
            "Tab",
          ].includes(event.key)
        )
          stop();
      },
      { signal: this.followEvents.signal },
    );
    this.parts = [
      ...this.paper.querySelectorAll(
        ".unified-analysis > :not(.gather), .collection-nav,.rank-heading,.collection-abstract,.kind-digest",
      ),
    ];
    this.parts.forEach((el) => {
      el.hidden = true;
      el.dataset.pending = "";
    });
    this.paper.hidden = false;
    const gather = this.paper.querySelector(".gather");
    const items = [...gather.querySelectorAll("li")];
    const summary = gather.querySelector(".gather-summary");
    const meter = gather.querySelector(".source-meter");
    const lanes = new Map();
    const cells = new Map();
    const titles = gather.querySelector("ul");
    meter.hidden = false;
    titles.hidden = true;
    const finalLabel = summary.textContent;
    const reason = gather.querySelector(".delivery-reason");
    const rows = [...reason.querySelectorAll("tbody tr")];
    const notes = [...reason.querySelectorAll(":scope > p,:scope > small")];
    const headers = [...reason.querySelectorAll("[data-case-key]")];
    reason.hidden = true;
    [...rows, ...notes].forEach((el) => (el.hidden = true));
    this.restores.push(() => {
      meter.hidden = true;
      reason.hidden = false;
      summary.textContent = finalLabel;
      [...rows, ...notes].forEach((el) => (el.hidden = false));
    });
    items.forEach((el) => (el.hidden = true));
    this.status.querySelector("[role=status]").textContent =
      "수집한 소식을 모으고 있습니다";
    const collect = (i) => {
      if (i === items.length) {
        this.wait(select, 3000);
        return;
      }
      const el = items[i],
        kind = el.dataset.kind;
      let lane = lanes.get(kind);
      if (!lane) {
        lane = document.createElement("div");
        lane.className = "source-lane";
        lane.innerHTML =
          '<strong></strong><div class="source-cells"></div><span></span>';
        lane.firstElementChild.textContent = kind;
        meter.querySelector(".source-lanes").append(lane);
        lanes.set(kind, lane);
      }
      const cell = document.createElement("i");
      cell.className = "received";
      cell.title = el.querySelector("span").textContent;
      cell.dataset.articleId = el.dataset.articleId;
      const header = headers.find(
        (h) => h.dataset.caseKey === el.dataset.articleId,
      );
      if (header) {
        cell.dataset.city = header.textContent;
        cell.classList.add("case-token");
      }
      lane.children[1].append(cell);
      cell.animate(
        [
          { opacity: 0, transform: "translateX(-5px) scale(.75)" },
          { opacity: 1, transform: "none" },
        ],
        { duration: 300 },
      );
      cells.set(el.dataset.articleId, cell);
      lane.lastElementChild.textContent =
        lane.children[1].childElementCount + "건";
      meter.querySelector(".incoming-title").textContent =
        el.querySelector("span").textContent;
      summary.textContent = "발행일까지 수집한 소식 · " + (i + 1) + "건";
      this.wait(() => collect(i + 1), 360);
    };
    const select = () => {
      this.status.querySelector("[role=status]").textContent =
        "추락 직전의 동작이 기록된 원문을 대조합니다";
      items.forEach((el) => {
        const cell = cells.get(el.dataset.articleId);
        cell?.classList.add(
          el.dataset.chosen === "true" ? "matched" : "muted-source",
        );
      });
      meter.querySelector(".incoming-title").textContent =
        "추락 직전 동작이 기록된 두 사례를 선택했습니다";
      this.wait(() => {
        // Move the original source elements; measure both layouts before painting.
        const moves = headers
          .filter((header) => cells.has(header.dataset.caseKey))
          .map((header) => {
            const token = cells.get(header.dataset.caseKey);
            return { header, token, from: token.getBoundingClientRect() };
          });
        meter.hidden = true;
        reason.hidden = false;
        summary.textContent = finalLabel;
        moves.forEach(({ header, token }) => {
          header.setAttribute("aria-label", token.dataset.city);
          const label = document.createElement("span");
          label.textContent = token.dataset.city;
          token.append(label);
          header.replaceChildren(token);
          label.animate([{ opacity: 0 }, { opacity: 1 }], {
            delay: 920,
            duration: 220,
            fill: "backwards",
          });
        });
        moves.forEach(({ token, from }) => {
          const to = token.getBoundingClientRect();
          token.animate(
            [
              {
                transform:
                  "translate(" +
                  (from.left - to.left) +
                  "px," +
                  (from.top - to.top) +
                  "px)",
              },
              { transform: "translate(0,0)" },
            ],
            { duration: 950, easing: "cubic-bezier(.22,.8,.25,1)" },
          );
        });
        const addRow = (index) => {
          if (index === rows.length) {
            notes.forEach((el) => (el.hidden = false));
            this.wait(() => this.write(), 1400);
            return;
          }
          rows[index].hidden = false;
          this.follow(rows[index].getBoundingClientRect());
          rows[index].animate([{ opacity: 0 }, { opacity: 1 }], {
            duration: 450,
          });
          this.wait(() => addRow(index + 1), 1150);
        };
        this.wait(() => addRow(0), 1100);
      }, 1350);
    };
    collect(0);
  }
  follow(rect) {
    if (
      !this.following ||
      !rect.height ||
      performance.now() < (this.nextFollow || 0)
    )
      return;
    if (rect.bottom > innerHeight * 0.78 || rect.bottom < 0) {
      this.nextFollow = performance.now() + 480;
      window.scrollBy({
        top: rect.bottom - innerHeight * 0.58,
        behavior: "smooth",
      });
    }
  }
  write() {
    const parts = this.parts;
    this.status.querySelector("[role=status]").textContent =
      "두 원문의 공통점을 정리하고 있습니다";
    const reveal = (i) => {
      if (i === parts.length) {
        this.finish();
        return;
      }
      const el = parts[i];
      el.hidden = false;
      delete el.dataset.pending;
      if (
        el.matches(".trace-figure,.case-path,.collection-nav,.delivery-reason")
      )
        el.classList.add("brief-arrives");
      const digest = el.matches(".collection-abstract,.kind-digest");
      if (!el.matches("h2,.analysis-lead,.reading-notes") && !digest) {
        this.follow(
          (el.querySelector("h2,h3,figcaption") || el).getBoundingClientRect(),
        );
        this.wait(() => reveal(i + 1), 400);
        return;
      }
      const roots = digest
        ? [...el.querySelectorAll(":scope > p,:scope > .digest-copy > p")]
        : [el];
      const sources = digest
        ? el.querySelector("details,.digest-source-footer")
        : null;
      if (sources) sources.hidden = true;
      const nodes = [];
      for (const root of roots) {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        while (walker.nextNode())
          nodes.push([walker.currentNode, walker.currentNode.data]);
      }
      const length = nodes.reduce((sum, [, v]) => sum + v.length, 0);
      const dots = document.createElement("span");
      dots.className = "line-dots";
      dots.setAttribute("aria-hidden", "true");
      dots.innerHTML = "<i></i><i></i><i></i>";
      const progress = el.querySelector(".digest-progress");
      const writingMark = progress ? null : document.createElement("span");
      if (writingMark) {
        writingMark.className = "active-writer";
        writingMark.setAttribute("aria-hidden", "true");
        writingMark.append(
          this.root.querySelector(".signal-mark").cloneNode(true),
        );
        if (digest) el.querySelector("h4").before(writingMark);
        else el.before(writingMark);
      }
      const done = () => {
        writingMark?.remove();
        if (progress) progress.textContent = roots.length + "개 주제 요약 완료";
        dots.remove();
        el.classList.remove("writing-summary");
        if (sources) sources.hidden = false;
      };
      this.restores.push(() => {
        nodes.forEach(([n, v]) => (n.data = v));
        done();
      });
      if (digest) el.classList.add("writing-summary");
      if (progress)
        el.querySelector(".digest-distribution")?.classList.add("drawing");
      let visible = 0;
      const tick = () => {
        visible += 2;
        let left = visible,
          last = null;
        nodes.forEach(([n, v]) => {
          const text = v.slice(0, Math.max(0, left));
          if (n.data !== text) n.data = text;
          if (text.length) last = n;
          left -= v.length;
        });
        if (last) {
          const parent = last.parentElement;
          if (progress) {
            const index = roots.indexOf(parent.closest("p")) + 1;
            const message = "주제 요약 중 · " + index + " / " + roots.length;
            if (progress.textContent !== message)
              progress.textContent = message;
          }
          if (last.nextSibling !== dots) last.after(dots);
          if (writingMark && el.matches(".reading-notes")) {
            const paragraph = parent.closest("p");
            if (paragraph && paragraph.previousElementSibling !== writingMark)
              paragraph.before(writingMark);
          }
          if (this.following && performance.now() >= (this.nextFollow || 0)) {
            const range = document.createRange();
            range.setStart(last, last.length - 1);
            range.setEnd(last, last.length);
            this.follow(range.getBoundingClientRect());
          }
        }
        if (visible < length) this.wait(tick, 34);
        else {
          done();
          this.wait(() => reveal(i + 1), 850);
        }
      };
      tick();
    };
    reveal(0);
  }
}
