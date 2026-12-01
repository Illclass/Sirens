import { useEffect } from "react";
import { ensureList, mailKind, useMailStore } from "../features/inboxReports";
import { state } from "../features/session";
import { render } from "../features/workspace";

// 받은 소식에서 그 메일을 연다(1안 홈의 받은 메일함과 같은 데이터)
function openMessage(id) {
  state.inboxSelected = id;
  state.page = "inbox";
  render();
}

export function AxMailSummary() {
  const { list, unreadCount } = useMailStore();
  useEffect(() => {
    ensureList();
  }, []);
  const unread = (list.items || []).filter((item) => !item.isRead);
  return (
    <>
      <header>
        <h2>받은메일함</h2>
        <span className={unreadCount ? "has-unread" : ""}>안 읽음 {unreadCount}</span>
      </header>
      {unread.length ? (
        <ul>
          {unread.slice(0, 3).map((item) => (
            <li key={item.notificationId}>
              <button className="mail-preview" onClick={() => openMessage(item.notificationId)}>
                <strong>{item.subject}</strong>
                <span className="mail-meta">
                  <span>{mailKind(item) === "daily" ? "일일 브리핑" : "내 담당 분야"}</span>
                  <time>{String(item.reportDate || "").slice(5, 10).replace("-", ".")}</time>
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mail-empty">
          {list.status === "loading" ? "받은 메일을 불러오는 중입니다…" : list.status === "error" ? "받은 메일을 불러오지 못했습니다." : "안 읽은 메일이 없습니다."}
        </p>
      )}
      <button className="home-go" data-content-go="inbox">
        메일함 전체 보기 →
      </button>
    </>
  );
}
