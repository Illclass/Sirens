import { useEffect } from "react";
import { ensureList, mailKind, useMailStore } from "../features/inboxReports";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 홈 가운데 칸: 받은 메일함. 최근 메일 5통을 보여 주고, 누르면 받은 소식에서 그 메일을 연다.
function openMessage(id) {
  state.inboxSelected = id;
  state.page = "inbox";
  render();
}

export function HomeMailBoard() {
  const { list, unreadCount } = useMailStore();
  useEffect(() => {
    ensureList();
  }, []);
  const items = (list.items || []).slice(0, 5);
  return (
    <section className="home-mail" aria-label="받은 메일함">
      <header className="home-mail-head">
        <h2>받은 메일함</h2>
        <span className={unreadCount ? "has-unread" : ""}>안 읽음 {unreadCount}</span>

      </header>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item.notificationId}>
              <button type="button" className="home-mail-row" data-unread={!item.isRead} onClick={() => openMessage(item.notificationId)}>
                <i className="mail-dot" aria-hidden="true" />
                <b className={"mail-kind" + (mailKind(item) === "mine" ? " is-mine" : "")}>
                  {mailKind(item) === "daily" ? "일일" : "내 담당"}
                </b>
                <strong>{item.subject}</strong>
                <time>{String(item.reportDate || "").slice(0, 10).replaceAll("-", ".")}</time>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mail-empty">
          {list.status === "loading" ? "받은 메일을 불러오는 중입니다…" : list.status === "error" ? "받은 메일을 불러오지 못했습니다." : "받은 메일이 없습니다."}
        </p>
      )}
        <button type="button" className="home-go" data-content-go="inbox">
          메일함 전체 보기 →
        </button>
    </section>
  );
}
