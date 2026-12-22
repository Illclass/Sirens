import { cleanIntro, orderedArticles, sampleMail } from "./catalog.js";
import {
  assignedNews,
  canSend,
  el,
  mappings,
  news,
  prepareInformation,
  safe,
  state,
} from "./session.js";
import { kindLabel, mailDraft } from "./news.js";
import { motionPreference, render } from "./workspace.js";
import { navShortcut, shortRoleNames, widgetIcon } from "./subscriptions.js";
import { pendingActionContent } from "./actions.js";
function suggestedShareReason(item) {
  const reasons = {
    41: "교대자가 배전반 앞에서 점검을 멈춘 이유는 작업표에 시간이 빠져서가 아니었습니다. 차단 예정 시각은 있었지만, 어느 구획까지 실제로 확인했는지는 알 수 없었습니다.\n\n이 사례를 공유하는 이유는 같은 작업표를 두고도 앞 근무자는 계획을, 다음 근무자는 완료 기록을 읽을 수 있기 때문입니다. 교대 때 어떤 정보가 빠지면 판단이 달라지는지 보여주는 기사입니다.",
    9: "철판 절단 작업을 하는 현장에 공유합니다. 광주에서는 절단이 끝난 직후 작업자가 기대고 있던 철판이 지지점 역할을 잃었습니다. 작업 자세를 살펴볼 때, 절단 후에도 기대던 곳이 그대로 남는지 함께 이야기해 볼 사례입니다.",
    53: "고소작업대로 작업 위치에 접근하는 현장에 공유합니다. 양주 사고는 용접을 시작하기 전, 작업대에서 철골로 발을 옮기던 중 발생했습니다. 작업 위치까지 사람이 어떻게 이동하는지 이야기할 때 참고할 사례입니다.",
    10: "정기평가표에는 업체 단위의 평가 결과가 남고, 보호구 지급대장에는 사람별 지급 시점이 남습니다. 같은 업체 이름이 있어도 두 기록이 설명하는 범위는 다릅니다. 계약 기간과 지급 시기를 함께 놓고 봐야 평가 결과만으로는 보이지 않던 차이를 읽을 수 있어 공유합니다.",
    11: "분기 점검 이행률이 높아도 미완료 개선조치는 남을 수 있습니다. 하나는 점검을 얼마나 마쳤는지, 다른 하나는 발견한 문제 중 무엇이 남았는지를 보여주기 때문입니다. 경영 보고에서 이 두 수치를 함께 제시한 이유를 설명할 때 참고할 만합니다.",
    12: "같은 시간만큼 쉬도록 편성된 두 작업조도 휴게시설까지의 거리가 다르면 실제로 몸을 녹일 수 있는 시간은 달라집니다. 이 기사는 근무표의 휴식 시간과 현장에서 쓸 수 있는 시간을 구분해 보여줍니다. 옥외작업의 한파 노출을 근무시간만으로 비교하기 어려운 이유입니다.",
    13: "한 현장에서 효과를 낸 방식도 다른 현장에 같은 설비와 공간, 인력이 있어야 비슷한 조건에서 비교할 수 있습니다. 이 사례에서는 성과와 함께 필요한 설비와 예상 비용을 제시했습니다. 우수사례가 우리 현장의 시범 적용 후보가 되기까지 어떤 정보가 더 필요한지 보여줍니다.",
    1: "동절기 점검이라는 제목만 보면 한랭질환 중심의 공지로 읽히지만, 실제 범위에는 중독·질식, 무너짐, 화재·폭발도 포함됩니다. 겨울철 건설현장에서 노동자의 건강과 작업장의 사고 위험을 함께 다룬다는 점이 눈에 띕니다.\n\n이번 안내의 대상은 강남구 일부 건축현장입니다. 다른 현장에서도 참고할 만한 위험 항목과, 공지에 적힌 현장에 한정된 점검 일정을 구분해서 읽을 수 있어 공유합니다.",
    2: "이번 대책에서 눈여겨볼 부분은 새벽 옥외작업의 시간대입니다. 같은 날 같은 시간만큼 일해도 추위에 노출되는 시간대에 따라 작업 여건이 달라집니다. 한파 대책기간 전체와 집중 지도 대상인 작업을 구분해서 읽으면 발표의 초점이 분명해집니다.",
    3: "이번 자료는 시행규칙 개정안에 대한 의견을 받는 단계의 공고입니다. 지금 적용되는 기준과 정부가 바꾸려는 내용을 구분해 읽어야 개정안의 의미가 보입니다. 이후 확정본이 나왔을 때 제안된 문구가 어떻게 달라졌는지 비교할 출발점으로 공유합니다.",
    4: "이번 공고에서 확인할 수 있는 것은 시행령 개정안의 내용과 의견 제출 절차입니다. 의견을 낼 수 있는 기간과 새로운 기준이 시행되는 시점은 서로 다른 정보입니다. 제도 변화의 방향을 먼저 살피는 분께 참고가 될 자료입니다.",
    5: "이번 불시점검에서는 끼임·부딪힘·떨어짐과 동절기 화재·폭발을 함께 다뤘습니다. 겨울철 점검에서도 평소 작업 중 발생하는 사고 유형이 주요 관심사라는 점을 읽을 수 있습니다. 계절별 공지와 취약현장 점검 소식을 함께 볼 때 참고할 만합니다.",
    8: "이번 발표의 주체는 개별 사업장이 아니라 전국 지방관서장이 모인 회의입니다. 발표에서 읽을 수 있는 것은 재발 방지 대응을 강화하려는 행정 방향입니다. 이후 지방관서별 점검 공지가 나올 때 그 배경을 이해하는 자료로 공유합니다.",
    6: "위험성평가 지침 개편에서 노동자 참여와 사업주 책임이 함께 언급됐습니다. 현장에서 위험을 알고 있는 사람의 경험을 평가에 담는 일과, 그 결과에 책임지는 주체를 함께 다룬다는 점이 중요합니다. 위험성평가를 평가표 작성 절차로만 보면 놓치기 쉬운 대목입니다.",
    42: "배합기의 정상 생산 과정이 아니라 청소 중에 끼임 사고가 발생했다는 점에 주목했습니다. 같은 설비라도 사람이 청소하는 위치와 설비가 움직이는 시점이 겹치면 생산 중과는 다른 위험이 생깁니다. 설비별 사고를 작업 단계별로 나누어 볼 때 참고할 만한 사례입니다.",
    7: "이번 보도자료는 안전한일터위원회와 작업중지권 등 여러 제도 변화를 한 번에 소개합니다. 하나의 법률로 공포됐어도 개별 항목의 시행 시점은 다를 수 있습니다. 공포일과 각 조항이 실제로 적용되는 날을 구분해 제도 변화를 읽는 데 참고할 자료입니다.",
  };
  return reasons[item.id] || item.body;
}
function sharedSource(message) {
  return (
    orderedArticles.find((n) => n.id === message.sourceId) ||
    orderedArticles.find((n) => n.title === message.subject)
  );
}
function selectMailSource(id) {
  if (!canSend()) return;
  const previous = mailDraft();
  const blank = previous && !previous.ids.length ? previous : null;
  state.mailQueue
    .filter((q) => q.status === "pending")
    .forEach((q) => {
      q.status = "replaced";
    });
  prepareInformation(id);
  const draft = mailDraft();
  const item = news.find((n) => n.id === id);
  draft.subject = blank?.subject || item.title;
  draft.body = blank?.body || suggestedShareReason(item);
  if (blank?.receiver) draft.receiver = blank.receiver;
  state.page = "compose";
  render();
}
function filterShareSources(picker) {
  const query = el("share-source-search").value.trim().toLowerCase();
  const kind = picker.querySelector("[data-source-kind][aria-pressed=true]")
    .dataset.sourceKind;
  let count = 0;
  for (const row of picker.querySelectorAll("[data-source-item]")) {
    const item = news.find((n) => n.id === Number(row.dataset.sourceItem));
    row.hidden =
      (kind !== "전체" && kind !== item.kind) ||
      ![item.title, item.body, item.org].some((value) =>
        (value || "").toLowerCase().includes(query),
      );
    if (!row.hidden) count++;
  }
  picker.querySelector(".source-empty").textContent = count
    ? ""
    : "검색 결과가 없습니다.";
  picker.querySelector(".source-picker-list").scrollTop = 0;
}
function pageCompose() {
  const q = mailDraft();
  const selected = orderedArticles.find((n) => n.id === q?.ids[0]);
  const match = assignedNews().find((n) => n.id === selected?.id);
  const recommended = [match?.primary, ...(match?.refs || [])].filter(Boolean);
  const recipients = (q?.receiver ?? recommended.join(", "))
    .split(/[,;\n]/)
    .map((v) => v.trim())
    .filter(Boolean);
  const kinds = ["전체", ...new Set(orderedArticles.map((n) => n.kind))];
  const choices = [...new Set([...mappings.map((m) => m.id), ...recipients])];
  return (
    cleanIntro("메일함") +
    `<form id="sync-mail-form" class="card share-sheet">
    <div class="agent-stamp"><strong>Agent</strong><span>${selected?"공유 초안 · 수신자와 내용 검토":"공유 자료 선택 대기"}</span></div><header class="share-source">${selected ? `<span class="share-meta">${safe(kindLabel(selected.kind))} · ${safe(selected.date)}</span>` : ""}<h2>${selected ? safe(selected.title) : "공유할 자료를 선택하세요"}</h2>
    <button type="button" class="sync-source-trigger" data-open-mail-sources data-selected-source="${selected?.id ?? ""}" aria-controls="share-source-picker" aria-expanded="false">자료 선택<span class="source-chevron" aria-hidden="true"></span></button></header>
    <section id="share-source-picker" aria-label="공유할 소식 선택" hidden><div class="news-search source-search">${widgetIcon("search")}<input type="search" id="share-source-search" aria-label="공유할 소식 검색" placeholder="제목·본문·발행기관 검색"></div><div class="source-filters" role="group" aria-label="자료 유형">${kinds.map((kind) => `<button type="button" data-source-kind="${safe(kind)}" aria-pressed="${kind === "전체"}">${safe(kindLabel(kind))}</button>`).join("")}</div>
        <div class="source-picker-list">${orderedArticles
          .map((n) => {
            const current = n.id === selected?.id;
            return `<button type="button" data-source-item="${n.id}" data-kind="${safe(n.kind)}" aria-pressed="${current}">
          <span class="source-picker-meta">${safe(kindLabel(n.kind))} · ${safe(n.date)}${current ? " <b>현재 선택</b>" : ""}</span><strong>${safe(n.title)}</strong></button>`;
          })
          .join("")}</div><p role="status" class="source-empty"></p></section>
    <div class="share-fields"><label for="sync-subject">제목</label>
    <textarea rows="1" id="sync-subject" name="subject" class="input" data-sync-draft="subject" required>${safe(q?.subject ?? selected?.title ?? "")}</textarea>
    <label for="sync-body">공유한 이유</label><textarea rows="3" id="sync-body" name="body" class="input mail-body" data-sync-draft="body" required>${safe(q?.body ?? (selected ? suggestedShareReason(selected) : ""))}</textarea></div>
    <footer class="share-footer"><fieldset class="share-recipients"><legend>받는 사람</legend>
    <div class="recipient-options">${choices.map((id) => `<label><input type="checkbox" data-sync-draft="receiver" name="receiver" value="${safe(id)}" ${recipients.includes(id) ? "checked" : ""}><span>${safe(id)} ${safe(shortRoleNames[id] || "")}</span>${recommended.includes(id) ? "<small>추천</small>" : ""}</label>`).join("")}</div></fieldset>
    <button type="submit" class="button primary pending-action share-send" aria-label="보내기" title="보내기">${pendingActionContent("보내기")}</button><span class="visually-hidden" role="status"></span></footer></form>`
  );
}
function highlightDelivery(id) {
  if (motionPreference.matches) return;
  const row = document.querySelector(
    '[data-sent-id="' + CSS.escape(String(id)) + '"]',
  );
  if (row)
    row.animate(
      [
        {
          backgroundColor: "#dce6f2",
        },
        {
          backgroundColor: getComputedStyle(row).backgroundColor,
        },
      ],
      {
        duration: 800,
        easing: "ease-out",
      },
    );
}
function deliveryLabel(message) {
  const failed = message.deliveryStatus === "failed";
  return `<span class="delivery-label">${failed ? "발송 실패" : "발송 완료"}</span>`;
}
function pageManage() {
  const exampleId = "winter-health-share";
  if (!state.sent.some((m) => m.id === exampleId)) {
    state.sent.unshift({
      id: exampleId,
      informationOnly: true,
      subject: "동절기 옥외작업 보건관리 확인",
      sourceId: 12,
      receiver: "M4",
      time: "2026.11.17",
      deliveryStatus: "failed",
      failureReason: "수신 계정의 주소를 확인할 수 없어 전달되지 않았습니다.",
      shareReason: "옥외작업의 휴식 여건을 비교할 때 참고할 사례입니다.",
    });
  }
  const sent = state.sent.filter((m) => m.informationOnly).reverse();
  const records = [...sent, sampleMail];
  const rows = records
    .map(
      (
        m,
        i,
      ) => `<li><button type="button" class="sync-mail-record inbox-message" data-sent-id="${safe(String(m.id ?? ""))}" data-mail-record="sent-${i}" aria-controls="sent-story-${i}" aria-expanded="false">
    <span class="inbox-copy"><strong>${safe(m.subject)}</strong></span><span class="ledger-to"><span class="visually-hidden">수신자 </span>${safe(m.receiver)}</span><span class="ledger-time">${safe(m.time)}</span>${deliveryLabel(m)}</button></li>`,
    )
    .join("");
  return (
    cleanIntro("메일함") +
    `<section class="card inbox-list sent-list"><header><h2>발송 이력</h2><span>${records.length}건</span>
    <button type="button" class="sent-new" data-info-action="new" aria-label="자료 보내기" title="자료 보내기">+</button></header>
    <div class="inbox-split"><div class="story-index"><div class="ledger-head" aria-hidden="true"><span>공유한 소식</span><span>받는 사람</span><span>발송 시각</span><span>결과</span></div><ul>${rows}</ul></div><div class="story-pane"><p class="story-prompt">확인할 발송 건을 선택하세요.</p>
    ${records.map((m, i) => shareStory(m, i, true)).join("")}</div></div></section>`
  );
}
function inboxPreferences() {
  state.inboxPreferences ??= {};
  return (state.inboxPreferences[state.demoUser.id] ??= {
    read: [],
    deleted: [],
  });
}
function updateInboxControls(list) {
  const boxes = [...list.querySelectorAll("[data-select-mail]")];
  const count = boxes.filter((box) => box.checked).length;
  const all = list.querySelector("[data-select-all-mail]");
  all.checked = count > 0 && count === boxes.length;
  all.indeterminate = count > 0 && count < boxes.length;
  list.querySelector("[data-mail-actions]").hidden = !count;
  list.querySelector("[data-selected-count]").textContent = count + "개 선택";
}
function shareStory(message, index, sent) {
  const sender = message.sender || sampleMail.sender;
  const source = sharedSource(message);
  const summary = source?.body.trim().split(/\n\s*\n/)[0];
  const reason =
    message.shareReason ?? (source?.body === message.body ? "" : message.body);
  const linkLabel =
    source &&
    {
      뉴스: "기사 전문 보기",
      법령: "입법예고 원문 보기",
      사이렌: "사이렌 자료 보기",
      고용노동부: "공지 전문 보기",
    }[source.kind];
  return `<section class="received-story" id="${sent ? "sent" : "received"}-story-${index}" aria-label="${safe(message.subject)}" hidden>
      <header><h3>${safe(message.subject)}</h3><button type="button" data-close-story aria-label="소식 닫기">×</button></header>
      <p class="story-meta"><span>${sent ? "받는 사람 " + safe(message.receiver) : `<span class="visually-hidden">보낸 사람 </span>${safe(sender)}`}</span><time>${safe(message.time || "")}</time></p>
      ${
        sent
          ? `<div class="delivery-detail"><span>${deliveryLabel(message)}${message.deliveryStatus === "failed" ? " · " + safe(message.failureReason || "전달되지 않았습니다.") : ""}</span>
        ${message.deliveryStatus === "failed" ? `<button type="button" class="news-detail-action retry-delivery" data-retry-delivery="${safe(String(message.id))}">다시 보내기</button>` : ""}</div>`
          : ""
      }
      <div class="story-text">${source ? `${sent ? `<h4>공유한 자료</h4><p>${safe(source.title)}</p>` : ""}<h4>${safe(kindLabel(source.kind))} 요약</h4><p>${safe(summary)}</p>` : ""}${reason ? `<h4>${message.shareReason != null ? "공유한 이유" : "전달 내용"}</h4><p>${safe(reason)}</p>` : ""}</div>
      ${source ? navShortcut(linkLabel || "자료 보기", `data-linked-news="${source.id}"`) : ""}</section>`;
}
export function inboxSnapshot() {
  const u = state.demoUser;
  const identity = [u.person, u.email, u.name].map((v) => (v || "").toLowerCase());
  const received = state.sent.filter(
    (m) =>
      m.informationOnly &&
      m.deliveryStatus !== "failed" &&
      m.receiver
        .split(/[,;\n]/)
        .some((x) => identity.includes(x.trim().toLowerCase())),
  );
  const prefs = inboxPreferences();
  const messages = [...received]
    .reverse()
    .concat(sampleMail)
    .filter((m) => !prefs.deleted.includes(String(m.id ?? "sample")));
  return {messages,prefs};
}
function receivedInformation() {
  const {messages,prefs}=inboxSnapshot();
  const rows = messages
    .map((message, index) => {
      const id = String(message.id ?? "sample");
      const unread = !prefs.read.includes(id);
      const source = sharedSource(message);
      return `<li class="inbox-row"><input type="checkbox" data-select-mail="${safe(id)}" aria-label="${safe(message.subject)} 선택">
      <button type="button" data-unread="${unread}" aria-expanded="false" aria-controls="received-story-${index}" class="sync-mail-record inbox-message" data-mail-record="${safe(message.id ?? "sample")}">
      <span class="inbox-copy"><span class="shared-kind">${safe(source ? kindLabel(source.kind) : "공유 소식")}</span><strong><span class="visually-hidden">${unread ? "안 읽음" : "읽음"} · </span>${safe(message.subject)}</strong></span><span class="inbox-time">${safe((message.time || "").split(/오전|오후|T/)[0].trim())}</span>
    </button></li>`;
    })
    .join("");
  const stories = messages.map((m, i) => shareStory(m, i, false)).join("");
  return (
    cleanIntro("메일함") +
    `<section class="card inbox-list">
    <header><h2>받은 소식</h2><span>${messages.length}건</span></header>
    ${
      messages.length
        ? `<div class="inbox-split"><div class="story-index"><div class="inbox-tools"><label><input type="checkbox" data-select-all-mail> 전체 선택</label>
      <div data-mail-actions hidden><span data-selected-count></span><button data-inbox-action="read">읽음</button><button data-inbox-action="unread">안 읽음</button><button data-inbox-action="delete">삭제</button></div></div>
      <ul>${rows}</ul></div><div class="story-pane"><p class="story-prompt">읽을 소식을 선택하세요.</p>${stories}</div></div>`
        : "<p>받은 소식이 없습니다.</p>"
    }</section>`
  );
}
const defaultTeam = "안전보건팀";

export {
  defaultTeam,
  filterShareSources,
  highlightDelivery,
  inboxPreferences,
  pageCompose,
  pageManage,
  receivedInformation,
  selectMailSource,
  suggestedShareReason,
  updateInboxControls,
};
