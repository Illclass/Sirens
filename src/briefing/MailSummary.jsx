import { unreadReports } from "../features/inboxReports";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 안 읽은 리포트를 누르면 받은 소식 화면에서 그 리포트를 열고, 열린 리포트는 읽음으로 바뀐다.
function openMessage(id) {
  state.inboxSelected = id;
  state.page = "inbox";
  render();
}

export function MailSummary({ profile = false }) {
  const unread = unreadReports();
  if (!profile && !unread.length) {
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
          안 읽은 메일 <small>{unread.length}통</small>
        </h2>
      ) : (
        <header>
          <h2>받은메일함</h2>
          <span className={unread.length ? "has-unread" : ""}>
            안 읽음 {unread.length}
          </span>
        </header>
      )}
      {unread.length ? (
        <ul>
          {unread.slice(0, 3).map((item) => (
            <li key={item.id}>
              <button
                className="mail-preview"
                onClick={() => openMessage(item.id)}
              >
                <span className="mail-line">
                  <i className="mail-dot" aria-hidden="true" />
                  <span>2026.11.{String(item.day).padStart(2, "0")}</span>
                  <b className={"mail-kind" + (item.kind === "mine" ? " is-mine" : "")}>
                    {item.kind === "daily" ? "daily" : "내 담당"}
                  </b>
                </span>
                <strong>{item.title}</strong>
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
