import { useEffect, useRef } from "react";
import { ensurePreview, useMailStore } from "../features/inboxReports";
import { state } from "../features/session";
import { render } from "../features/workspace";

const previewMessages = {
  loading: "메일을 불러오는 중이에요.",
  error: "메일을 불러오지 못했어요.",
};

export function HeaderInbox() {
  const { preview, unreadCount } = useMailStore();
  const panel = useRef(null);
  const trigger = useRef(null);
  useEffect(() => {
    ensurePreview();
    const reposition = () => {
      if (panel.current?.matches(":popover-open")) positionPanel();
    };
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, []);

  function positionPanel() {
    const box = trigger.current.getBoundingClientRect();
    const viewportWidth = document.documentElement.clientWidth;
    const gutter = 12;
    const width = Math.min(336, viewportWidth - 2 * gutter);
    const center = box.left + box.width / 2;
    // 화면 가장자리에서는 말풍선만 안으로 옮기고, 꼬리는 메일 아이콘 중앙에 맞춘다.
    const left = Math.max(gutter, Math.min(center - width / 2, viewportWidth - width - gutter));
    panel.current.style.setProperty("--tip-x", (center - left) + "px");
    Object.assign(panel.current.style, { left: left + "px", top: box.bottom + 8 + "px", width: width + "px" });
  }

  function openInbox(id) {
    panel.current.hidePopover();
    state.inboxSelected = id;
    state.page = "inbox";
    render();
  }

  return <>
    <button type="button" className="header-inbox-trigger" ref={trigger} popoverTarget="header-inbox"
      aria-label={`받은 메일함, 안 읽은 메일 ${unreadCount}건`} onClick={() => { positionPanel(); ensurePreview(); }}>
      <svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
        <rect x="2" y="4.5" width="20" height="15" rx="3" /><path d="m3.5 6 8.5 7 8.5-7" />
      </svg>
      {unreadCount > 0 && <b aria-hidden="true">{unreadCount}</b>}
    </button>
    <section id="header-inbox" ref={panel} popover="auto" aria-label="안 읽은 메일">
      <div className="header-inbox-body">
        <div className="header-inbox-heading">
          <h2>안 읽은 메일 <small>{unreadCount}건</small></h2>
          <button type="button" className="header-inbox-all" aria-label="메일함 전체 보기" onClick={() => openInbox(null)}>전체 보기 ›</button>
        </div>
        {preview.items.map(item => {
          const date = String(item.reportDate || "").slice(0, 10);
          // 원본 제목의 첫 구분자만 줄바꿈으로 표시하고 이후 구분자는 요약에 보존한다.
          const [title, ...details] = item.subject.split(" · ");
          return <button type="button" className="header-inbox-row" key={item.notificationId}
            onClick={() => openInbox(item.notificationId)}>
            <time dateTime={date} aria-label={date}>{date.slice(5).replace("-", ".")}</time>
            <span><strong>{title}</strong>{details.length > 0 && <small>{details.join(" · ")}</small>}</span>
          </button>;
        })}
        {!preview.items.length && <p>{previewMessages[preview.status] ?? "안 읽은 메일이 없어요."}</p>}
      </div>
    </section>
  </>;
}
