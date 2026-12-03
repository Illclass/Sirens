import { useEffect } from "react";
import { ensurePreview, mailKind, useMailStore } from "../features/inboxReports";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 안 읽은 메일을 누르면 받은 소식 화면에서 그 메일을 열고, 열린 메일은 서버에서 읽음으로 바뀐다.
// 목록은 안 읽은 3건(MAIL-01 unread=true&size=3), 개수는 unreadCount
function openMessage(id) {
  state.inboxSelected = id;
  state.page = "inbox";
  render();
}

export function MailSummary({ profile = false }) {
  const { preview, unreadCount } = useMailStore();
  useEffect(() => {
    ensurePreview();
  }, []);
  const unread = preview.items;
  if (!profile && !unreadCount) {
    return (
      <button className="mail-compact" data-content-go="inbox">
        <span>받은메일함</span>
        <span>안 읽음 0 →</span>
      </button>
    );
  }
  return (
    <>
      {profile ? (
        <h2>
          안 읽은 메일 <small>{unreadCount}건</small>
        </h2>
      ) : (
        <header>
          <h2>받은메일함</h2>
          <span className={unreadCount ? "has-unread" : ""}>안 읽음 {unreadCount}</span>
        </header>
      )}
      {unread.length ? (
        <ul>
          {unread.slice(0, 3).map((item) => (
            <li key={item.notificationId}>
              <button className="mail-preview" onClick={() => openMessage(item.notificationId)}>
                <span className="mail-line">
                  <i className="mail-dot" aria-hidden="true" />
                  <span>{String(item.reportDate || "").slice(0, 10).replaceAll("-", ".")}</span>
                  <b className={"mail-kind" + (mailKind(item) === "mine" ? " is-mine" : "")}>
                    {mailKind(item) === "daily" ? "daily" : "내 담당"}
                  </b>
                </span>
                <strong>{item.subject}</strong>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mail-empty">안 읽은 메일이 없습니다.</p>
      )}
      <button className="home-go mail-link" data-content-go="inbox">
        {profile ? "메일함 보기" : "메일함 전체 보기"} →
      </button>
    </>
  );
}
