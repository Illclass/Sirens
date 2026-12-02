import { useEffect, useRef, useState } from "react";
import Wordmark from "../Wordmark";
import { ensureList, mailKind, useMailStore } from "../features/inboxReports";
import { Avatar } from "./Profile";
import { defaultTeam } from "../features/mail.js";
import { state } from "../features/session";
import { setAgentMode } from "../features/mode";
import { render } from "../features/workspace";
import { switchWorkspace } from "../features/workspaceTransition.js";
import "./picker.css";

// 로그인 직후 보는 화면 선택. 1안은 지금 화면, 2안은 AX 위험 브리핑 화면, 3안은 준비 중.
const svg = { viewBox: "0 0 48 48", fill: "none", stroke: "currentColor", strokeWidth: "1.5", strokeLinecap: "square", strokeLinejoin: "miter" };
const icon = {
  // 1안: 점검 보고서(체크리스트 문서)
  work: (
    <svg {...svg}>
      <path d="M12 6h18l8 8v28H12z" />
      <path d="M30 6v8h8M18 23h14M18 29h14M18 35h8" />
    </svg>
  ),
  // 2안: 위험 신호를 읽는 방패와 신호선
  ax: (
    <svg {...svg}>
      <path d="M24 5l16 6v12c0 10-7 17-16 20C15 40 8 33 8 23V11z" />
      <path d="M13 26h6l3-7 4 11 3-6h6" />
    </svg>
  ),
  // 3안: 겹쳐 쌓은 모듈(레이어)
  module: (
    <svg {...svg}>
      <path d="M24 7l17 9-17 9-17-9z" />
      <path d="M7 24l17 9 17-9M7 32l17 9 17-9" />
    </svg>
  ),
};
const choices = [
  { id: "work", no: "1안", title: "현직자의 하루", desc: "안전보건실의 업무 흐름 그대로", icon: icon.work },
  { id: "ax", no: "2안", title: "AI가 먼저 봤습니다", desc: "에이전트가 위험 신호를 읽고 사고를 비교합니다", icon: icon.ax },
  { id: "module", no: "3안", title: "올인원", desc: "두 화면을 모듈로 합친 버전", icon: icon.module, soon: true },
];

// 알림 종: 받은 메일을 팝업으로 보여 준다(화면을 옮기지 않는다).
function BellPopup() {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const { list, unreadCount } = useMailStore();
  useEffect(() => {
    ensureList();
  }, []);
  useEffect(() => {
    if (!open) return;
    const close = (event) => {
      if (event.type === "keydown" && event.key !== "Escape") return;
      if (event.type === "mousedown" && box.current?.contains(event.target)) return;
      setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  const items = (list.items || []).slice(0, 5);
  return (
    <div className="picker-bell-wrap" ref={box}>
      <button type="button" className="picker-bell" onClick={() => setOpen((value) => !value)} aria-label="알림 보기" aria-haspopup="dialog" aria-expanded={open}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M6 17h12l-1.5-2V11a4.5 4.5 0 0 0-9 0v4zM10 20a2 2 0 0 0 4 0" /></svg>
        {unreadCount > 0 && <i aria-hidden="true" />}
        <small>알림</small>
      </button>
      {open && (
        <div className="picker-pop" role="dialog" aria-label="받은 메일 알림">
          <header>
            <strong>새로 온 메일</strong>
            <span>{unreadCount ? `안 읽음 ${unreadCount}` : "모두 읽음"}</span>
          </header>
          {items.length ? (
            <ul>
              {items.map((item) => (
                <li key={item.notificationId} data-unread={!item.isRead}>
                  <i aria-hidden="true" />
                  <div>
                    <b>{mailKind(item) === "daily" ? "일일" : "내 담당"}</b>
                    <strong>{item.subject}</strong>
                    <time>{String(item.reportDate || "").slice(0, 10).replaceAll("-", ".")}</time>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p>{list.status === "loading" ? "받은 메일을 불러오는 중입니다…" : list.status === "error" ? "받은 메일을 불러오지 못했습니다." : "받은 메일이 없습니다."}</p>
          )}
        </div>
      )}
    </div>
  );
}

function choose(choice) {
  if (choice.soon) {
    state.pickerNotice = "올인원은 곧 공개됩니다.";
    return render();
  }
  state.pickerNotice = "";
  setAgentMode(choice.id === "ax");
  switchWorkspace(choice.id === "ax" ? "ax" : "home", { fromPicker: true });
}

export default function ProfilePicker() {
  const user = state.demoUser;
  const name = user?.name;
  return (
    <section className="picker" aria-labelledby="picker-title">
      <div className="picker-backdrop" aria-hidden="true" />
      <div className="picker-shade" aria-hidden="true" />
      <header className="picker-top">
        <div className="picker-brand">
          <Wordmark light />
          <span>AX 안전보건 에이전트</span>
        </div>
        {user && (
          <div className="picker-user">
            <button type="button" className="picker-logout" data-demo-logout>로그아웃</button>
            <span className="picker-chip">
              <Avatar user={user} />
              <span><strong>{user.name}</strong><small>{user.team || defaultTeam}</small></span>
            </span>
            <BellPopup />
          </div>
        )}
      </header>
      <div className="picker-body">
        <h1 id="picker-title">{name ? `${name}님, 오늘은 어떤 화면으로 볼까요?` : "어떤 화면으로 볼까요?"}</h1>
        <ul className="picker-list">
          {choices.map((choice, i) => (
            <li key={choice.id} style={{ "--i": i }}>
              <button type="button" className="picker-card" onClick={() => choose(choice)}>
                <span className="picker-face">
                  <span className="picker-icon">{choice.icon}</span>
                  <em>{choice.no}</em>
                  {choice.soon && <i>준비 중</i>}
                </span>
                <span className="picker-name">{choice.title}</span>
                <small>{choice.desc}</small>
              </button>
            </li>
          ))}
        </ul>
        <p className="picker-notice" role="status">{state.pickerNotice || ""}</p>
      </div>
      <footer className="picker-ax">
        <strong>AX <small>(AI Transformation)</small></strong>
        <p>AX는 AI Transformation의 약자입니다. 에이전트가 위험 신호를 읽고 사고를 비교해, 담당자가 확인할 내용을 먼저 정리해 드립니다.</p>
      </footer>
    </section>
  );
}
