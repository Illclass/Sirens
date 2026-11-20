import {
  accounts,
  canSend,
  el,
  loginDemo,
  persist,
  safe,
  setMobileNewsDetail,
  state,
  toast,
} from "./session.js";
import { render, revealContent } from "./workspace.js";
import {
  articleById,
  figmaIcon,
  orderedArticles,
  sampleMail,
} from "./catalog.js";
import {
  filterShareSources,
  highlightDelivery,
  inboxPreferences,
  selectMailSource,
  updateInboxControls,
} from "./mail.js";
import { activeReportDay, setActiveReportDay } from "./report.js";
import {
  mailDraft,
  setCurrentNewsPage,
  setShowArticleAnalysis,
} from "./news.js";
function showSyncDialog(title, content) {
  const dialog = document.createElement("dialog");
  dialog.className = "mail-preview-dialog";
  dialog.setAttribute("aria-label", title);
  dialog.innerHTML = `<div class="between"><h2>${safe(title)}</h2><form method="dialog"><button class="button sm">닫기</button></form></div>${content}`;
  const opener = document.activeElement;
  dialog.addEventListener(
    "close",
    () => {
      dialog.remove();
      opener?.focus();
    },
    {
      once: true,
    },
  );
  document.body.append(dialog);
  dialog.showModal();
  revealContent(dialog);
  return dialog;
}
function pendingActionContent(label, icon) {
  return `<span class="pending-action-label">${icon ? figmaIcon(icon) : safe(label)}</span>
    <span class="pending-action-dots" aria-hidden="true"><span></span><span></span><span></span></span>`;
}
function waitForActionFeedback() {
  return new Promise((resolve) => setTimeout(resolve, 640));
}
function downloadPdf(label, prefix) {
  if (!window.confirm(`${label}를 PDF로 다운로드하시겠습니까?`)) return;
  const filename = `${prefix}.pdf`;
  const link = document.createElement("a");
  link.href = "/documents/" + encodeURIComponent(filename);
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
}
export function initActions() {
  document.addEventListener("DOMContentLoaded", () => {
    const app = el("app");
    app.addEventListener("change", (event) => {
      const input = event.target;
      const list = input.closest(".inbox-list");
      if (!list || !input.matches("[data-select-mail], [data-select-all-mail]"))
        return;
      if (input.hasAttribute("data-select-all-mail")) {
        list.querySelectorAll("[data-select-mail]").forEach((box) => {
          box.checked = input.checked;
        });
      }
      updateInboxControls(list);
    });
    app.addEventListener("click", async (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      const d = button.dataset;
      if ("openMailSources" in d) {
        const picker = el("share-source-picker");
        picker.hidden = !picker.hidden;
        if (!picker.hidden) revealContent(picker);
        button.setAttribute("aria-expanded", String(!picker.hidden));
        return;
      }
      if (d.sourceKind) {
        const picker = el("share-source-picker");
        for (const tab of picker.querySelectorAll("[data-source-kind]"))
          tab.setAttribute("aria-pressed", String(tab === button));
        filterShareSources(picker);
        return;
      }
      if (d.sourceItem && canSend()) {
        const trigger = app.querySelector("[data-open-mail-sources]");
        if (trigger.dataset.selectedSource !== d.sourceItem)
          selectMailSource(Number(d.sourceItem));
        else {
          el("share-source-picker").hidden = true;
          trigger.setAttribute("aria-expanded", "false");
        }
        el("sync-subject")?.focus({
          preventScroll: true,
        });
        return;
      }
      if (d.inboxAction) {
        const prefs = inboxPreferences();
        const ids = [
          ...button
            .closest(".inbox-list")
            .querySelectorAll("[data-select-mail]:checked"),
        ].map((box) => box.dataset.selectMail);
        if (d.inboxAction === "delete")
          prefs.deleted = [...new Set([...prefs.deleted, ...ids])];
        if (d.inboxAction === "read")
          prefs.read = [...new Set([...prefs.read, ...ids])];
        if (d.inboxAction === "unread")
          prefs.read = prefs.read.filter((id) => !ids.includes(id));
        render();
        persist();
        app.querySelector("[data-select-all-mail]")?.focus();
        return;
      }
      if (d.retryDelivery && canSend()) {
        const record = state.sent.find(
          (m) => String(m.id) === d.retryDelivery && m.informationOnly,
        );
        if (!record || record.deliveryStatus !== "failed" || button.disabled)
          return;
        button.disabled = true;
        button.setAttribute("aria-busy", "true");
        button.textContent = "보내는 중…";
        const owner = state.demoUser.id;
        await waitForActionFeedback();
        if (
          state.demoUser?.id !== owner ||
          !state.sent.includes(record) ||
          record.deliveryStatus !== "failed"
        )
          return;
        record.deliveryStatus = "sent";
        record.time = new Date().toLocaleString("ko-KR");
        delete record.failureReason;
        persist();
        if (state.page !== "manage") return;
        const detailOpen =
          button.isConnected && !button.closest(".received-story").hidden;
        render();
        if (detailOpen)
          app
            .querySelector(`[data-sent-id="${CSS.escape(d.retryDelivery)}"]`)
            ?.click();
        highlightDelivery(record.id);
        toast("다시 보냈습니다.");
        return;
      }
      if ("closeStory" in d) {
        const list = button.closest(".inbox-list");
        const trigger = list.querySelector(
          '.inbox-message[aria-expanded="true"]',
        );
        list.classList.remove("reading");
        button.closest(".received-story").hidden = true;
        trigger.setAttribute("aria-expanded", "false");
        trigger.focus({
          preventScroll: true,
        });
        if (matchMedia("(max-width:760px)").matches)
          window.scrollTo(0, Number(list.dataset.returnY));
        return;
      }
      if (d.mailRecord) {
        if (button.closest(".inbox-list") && button.dataset.unread === "true") {
          inboxPreferences().read.push(d.mailRecord);
          button.dataset.unread = "false";
          button.querySelector(".visually-hidden").textContent = "읽음 · ";
          persist();
        }
        if (button.matches(".inbox-message")) {
          const panel = document.getElementById(
            button.getAttribute("aria-controls"),
          );
          const list = button.closest(".inbox-list");
          list.dataset.returnY = window.scrollY;
          list.classList.add("reading");
          for (const other of app.querySelectorAll(
            '.inbox-message[aria-expanded="true"]',
          )) {
            document.getElementById(
              other.getAttribute("aria-controls"),
            ).hidden = true;
            other.setAttribute("aria-expanded", "false");
          }
          panel.hidden = false;
          revealContent(panel);
          panel.parentElement.scrollTop = 0;
          button.setAttribute("aria-expanded", "true");
          panel.querySelector("[data-close-story]").focus({
            preventScroll: true,
          });
          if (matchMedia("(max-width:760px)").matches)
            panel.scrollIntoView({
              block: "start",
            });
          return;
        }
        const message =
          d.mailRecord === "sample"
            ? sampleMail
            : state.sent.find((m) => String(m.id) === d.mailRecord);
        if (message)
          showSyncDialog(
            message.subject,
            `<p class="small muted">보낸 사람 ${safe(message.sender || sampleMail.sender)}<br>받는 사람 ${safe(message.receiver)} · ${safe(message.time || "")}</p>
        <p class="article-body">${safe(message.body)}</p>`,
          );
      }
      if (d.reportDate) {
        setActiveReportDay(Number(d.reportDate));
        render();
        app.querySelector(`[data-report-date="${activeReportDay}"]`)?.focus({
          preventScroll: true,
        });
      }
      if (d.newsPage) {
        setCurrentNewsPage(Number(d.newsPage));
        setMobileNewsDetail(false);
        render();
        app.querySelector('[data-news-page][aria-current="page"]')?.focus({
          preventScroll: true,
        });
      }
      if (d.linkedNews) {
        setCurrentNewsPage(1);
        setShowArticleAnalysis(false);
        const selected = orderedArticles.find(
          (n) => n.id === Number(d.linkedNews),
        );
        if (selected) {
          state.page = "news";
          state.filter = selected.kind;
          state.search = "";
          state.current = selected.id;
          setMobileNewsDetail(true);
          render();
          el("news-story-title")?.focus();
        }
      }
      if (d.syncCompose) selectMailSource(Number(d.syncCompose));
      if (d.readOriginal) {
        const article = articleById.get(Number(d.readOriginal));
        showSyncDialog(
          article.title,
          `<p class="small muted">${safe(article.meta)}</p><p class="article-body">${safe(article.body)}</p>`,
        );
      }
      if ("reportDownload" in d)
        downloadPdf("정보 리포트", `SIRENS-report-2026-11-${activeReportDay}`);
    });
    app.addEventListener("keydown", (e) => {
      if (e.target.id === "share-source-search" && e.key === "Enter")
        e.preventDefault();
    });
    app.addEventListener("input", (e) => {
      if (e.target.id === "share-source-search") {
        filterShareSources(el("share-source-picker"));
        return;
      }
      const key = e.target.dataset.syncDraft;
      if (!key || !canSend()) return;
      if (!mailDraft())
        state.mailQueue.push({
          id: "info-" + Date.now(),
          ids: [],
          status: "pending",
          subject: "",
          body: "",
          receiver: "",
        });
      const q = mailDraft();
      q.subject = el("sync-subject").value;
      q.body = el("sync-body").value;
      q.receiver = new FormData(e.target.form).getAll("receiver").join(", ");
      persist();
    });
    app.addEventListener("submit", async (e) => {
      const form = e.target;
      if (form.id === "synced-login-form") {
        e.preventDefault();
        const email = form.querySelector("#demo-email");
        const address = email.value.trim().toLowerCase();
        const account = Object.values(accounts).find(
          ({ id, email: initialEmail }) =>
            (state.profiles?.[id]?.email || initialEmail)
              .trim()
              .toLowerCase() === address,
        );
        if (account) loginDemo(account.id);
        else {
          email.setCustomValidity("등록된 이메일 주소를 입력해 주세요.");
          email.reportValidity();
          email.addEventListener("input", () => email.setCustomValidity(""), {
            once: true,
          });
        }
        return;
      }
      if (form.id === "sync-mail-form") {
        e.preventDefault();
        const send = form.querySelector('button[type="submit"]');
        if (!send || !canSend() || send.getAttribute("aria-busy") === "true")
          return;
        const source = form.querySelector("[data-selected-source]");
        if (!source.dataset.selectedSource) {
          if (source.getAttribute("aria-expanded") === "false") source.click();
          el("share-source-search").focus();
          return;
        }
        const data = new FormData(form);
        const [subject, body, receiver] = [
          String(data.get("subject")).trim(),
          String(data.get("body")).trim(),
          data.getAll("receiver").join(", "),
        ];
        const empty = [subject, body, receiver].indexOf("");
        if (empty >= 0) {
          (empty === 2
            ? form.querySelector("[name=receiver]")
            : form.elements[["subject", "body"][empty]]
          ).focus();
          toast(
            empty === 2
              ? "받는 사람을 한 명 이상 선택해 주세요."
              : "제목과 공유한 이유를 입력해 주세요.",
          );
          return;
        }
        send.setAttribute("aria-busy", "true");
        send.setAttribute("aria-disabled", "true");
        form.querySelector('[role="status"]').textContent =
          "소식을 보내는 중입니다.";
        form.querySelectorAll("input, textarea").forEach((field) => {
          if (field.type === "checkbox") field.disabled = true;
          else field.readOnly = true;
        });
        await waitForActionFeedback();
        if (!form.isConnected || !canSend()) return;
        if (mailDraft()) mailDraft().status = "sent";
        const now = new Date();
        const latestSentId = state.counter++;
        state.sent.push({
          id: latestSentId,
          deliveryStatus: "sent",
          sourceId: Number(
            app.querySelector("[data-selected-source]").dataset.selectedSource,
          ),
          shareReason: body,
          subject,
          body,
          receiver,
          sender: `${state.demoUser.name} <${state.demoUser.email}>`,
          time: now.toLocaleString("ko-KR"),
          informationOnly: true,
        });
        state.page = "manage";
        render();
        highlightDelivery(latestSentId);
        toast("정보를 전달했습니다.");
      }
    });
  });
}
export { downloadPdf, pendingActionContent };
