import { inboxSnapshot } from "../features/mail";
import { state } from "../features/session";
import { render } from "../features/workspace";

function openMessage(id) {
  state.page = "inbox";
  render();
  const row = Array.from(document.querySelectorAll("[data-mail-record]")).find(
    (button) => button.dataset.mailRecord === id,
  );
  row?.click();
  row?.focus();
}

export function MailSummary({ profile = false }) {
  const { messages, prefs } = inboxSnapshot();
  const unread = messages.filter(
    (message) => !prefs.read.includes(String(message.id ?? "sample")),
  );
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
          {unread.slice(0, 3).map((message) => {
            const id = String(message.id ?? "sample");
            return (
              <li key={id}>
                <button
                  className="mail-preview"
                  onClick={() => openMessage(id)}
                >
                  <strong>{message.subject}</strong>
                  <span className="mail-meta">
                    <span>
                      {message.sender?.replace(/\s*<[^>]+>$/, "") ||
                        "발신자 미상"}
                    </span>
                    <time>{compactArrival(message.time)}</time>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="mail-empty">안 읽은 메일이 없습니다.</p>
      )}
      <button className="home-go" data-content-go="inbox">
        {profile ? "메일함 보기" : "메일함 전체 보기"} →
      </button>
    </>
  );
}

function compactArrival(value) {
  const raw = String(value || "").trim();
  const local = raw.match(
    /^(\d{4})[.\-]\s*(\d{1,2})[.\-]\s*(\d{1,2})\.?(?:\s+(?:(오전|오후)\s*)?(\d{1,2}):(\d{2})(?::\d{2})?)?$/,
  );
  if (!local) return raw;
  const [, year, month, day, period, hour, minute] = local;
  const hours = period
    ? (Number(hour) % 12) + (period === "오후" ? 12 : 0)
    : Number(hour);
  return (
    month.padStart(2, "0") +
    "." +
    day.padStart(2, "0") +
    (hour ? " " + String(hours).padStart(2, "0") + ":" + minute : "")
  );
}
