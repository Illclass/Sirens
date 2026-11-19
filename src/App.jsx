import Home from "./Home";
import { Fragment } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { featureNodes } from "./FeatureContent";

const navigation = [
  ["home", "홈"],
  ["news", "전체 최신소식"],
  ["report", "정보 리포트"],
  ["inbox", "소식"],
  ["stats", "재해 통계"],
];
const pages = {
  home: Home,
  news: pageNews,
  report: pageReport,
  inbox: receivedInformation,
  compose: pageCompose,
  manage: pageManage,
  stats: statisticsPage,
  profile: myPage,
};

function Login() {
  return (
    <section className="demo-login synced-login">
      <div className="login-brand">
        <span className="sirens-lockup" role="img" aria-label="SIRENS" />
        <span>안전보건 정보 워크스페이스</span>
      </div>
      <h1>로그인</h1>
      <form id="synced-login-form">
        <label htmlFor="demo-email">이메일</label>
        <input
          className="input"
          id="demo-email"
          type="email"
          defaultValue="planner@sirens.example"
          autoComplete="username"
          required
        />
        <label htmlFor="demo-password">비밀번호</label>
        <input
          className="input"
          id="demo-password"
          type="password"
          defaultValue="sirensdemo"
          autoComplete="current-password"
          required
        />{" "}
        <button type="submit" className="button w100">
          로그인
        </button>
      </form>
    </section>
  );
}
function Sidebar({ user, active }) {
  return (
    <aside className="side">
      <div className="logo">
        <span className="sidebar-symbol" aria-hidden="true" />
        <span className="sidebar-name">sirens</span>
      </div>
      {user && (
        <section className="side-profile">
          <button
            type="button"
            className="side-profile-link"
            aria-label="마이페이지"
            title="마이페이지"
            onClick={() => {
              state.page = "profile";
              render();
              document
                .querySelector(".side-profile-link")
                ?.focus({ preventScroll: true });
            }}
          >
            <span className="side-photo" aria-hidden="true">
              {featureNodes(profileAvatar(user))}
            </span>
            <span className="side-person">
              <strong>{user.name}</strong>
              <small>{user.team || defaultTeam}</small>
            </span>
            <span className="side-chevron" aria-hidden="true" />
          </button>
        </section>
      )}
      <div className="sidetitle">WORKSPACE</div>
      <nav className="menu" id="menu">
        {user &&
          navigation.map(([id, label]) => (
            <button
              key={id}
              className={"nav " + (id === active ? "active" : "")}
              data-page={id}
              aria-current={id === active ? "page" : "false"}
            >
              {label}
            </button>
          ))}
      </nav>
      <div className="sidebottom">
        ● 안전보건 정보 통합 시스템
        <br />
        실제 소식 기반 담당자 자동 라우팅
        <br />
        <b>DEMO · 실시간 동기화 아님</b>
      </div>
    </aside>
  );
}
function MailWorkspace({ view, content }) {
  // The mail section uses a shared heading/tab strip in place of each view's intro.
  const body = content.filter(
    (node) => node?.props?.className !== "page-intro",
  );
  if (!canSend()) return body;
  function activate(id) {
    if (id === "compose" && state.page !== id) startBlankShare();
    else {
      state.page = id;
      render();
    }
    el("mail-tab-" + id)?.focus();
  }
  function handleKey(event) {
    const i = mailViews.findIndex(
      ([id]) => id === event.target.dataset.mailTab,
    );
    const moves = {
      ArrowLeft: i - 1,
      ArrowRight: i + 1,
      Home: 0,
      End: mailViews.length - 1,
    };
    if (i >= 0 && Object.hasOwn(moves, event.key)) {
      event.preventDefault();
      activate(mailViews.at(moves[event.key] % mailViews.length)[0]);
    }
  }
  return (
    <>
      <div
        className="mail-tabs"
        role="tablist"
        aria-label="소식"
        onKeyDown={handleKey}
      >
        {mailViews.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            className="mail-tab"
            id={"mail-tab-" + id}
            data-mail-tab={id}
            aria-selected={id === view}
            aria-controls={"mail-panel-" + id}
            tabIndex={id === view ? 0 : -1}
            onClick={() => {
              if (id !== view) activate(id);
            }}
          >
            {label}
          </button>
        ))}
      </div>
      <section
        id={"mail-panel-" + view}
        role="tabpanel"
        aria-labelledby={"mail-tab-" + view}
        tabIndex={0}
      >
        {body}
      </section>
      {mailViews
        .filter(([id]) => id !== view)
        .map(([id]) => (
          <section
            key={id}
            id={"mail-panel-" + id}
            role="tabpanel"
            aria-labelledby={"mail-tab-" + id}
            hidden
          />
        ))}
    </>
  );
}
function App({ revision }) {
  const user = state.demoUser,
    view = state.page,
    mail = mailViews.some(([id]) => id === view);
  const active = mail ? "inbox" : view;
  const content = !user ? (
    <Login />
  ) : view === "home" ? (
    <Home />
  ) : (
    featureNodes(pages[view]())
  );
  return (
    <div className={"shell" + (user ? "" : " logged-out")}>
      <Sidebar user={user} active={active} />
      <main className="main">
        <header className="top">
          <div className="muted small" hidden id="crumb">
            {user
              ? "워크스페이스 / " +
                (navigation.find(([id]) => id === active)?.[1] || "마이페이지")
              : "SIRENS · 로그인"}
          </div>
          <div className="topright">
            <select
              id="role"
              className="role"
              aria-label="역할 전환"
              defaultValue="planner"
              style={{ display: "none" }}
            >
              <option value="planner">기획담당자</option>
              <option value="worker">협력업체 담당자</option>
            </select>
            <span className="avatar">SK</span>
          </div>
        </header>
        <div className="container" id="app">
          <Fragment key={revision}>
            {user && mail ? (
              <MailWorkspace view={view} content={content} />
            ) : (
              content
            )}
          </Fragment>
        </div>
      </main>
    </div>
  );
}
const root = createRoot(document.getElementById("root"));
let revision = 0;
function update() {
  if (state.demoUser) {
    state.role = "planner";
    if (
      !Object.hasOwn(pages, state.page) ||
      (!canSend() && ["compose", "manage"].includes(state.page))
    )
      state.page = "home";
  }
  flushSync(() => root.render(<App revision={++revision} />));
  if (state.demoUser) {
    if (!canSend())
      document
        .querySelectorAll(
          '[data-share-news],[data-share-report],[data-more-share],[data-flow-action="send"],[data-info-action="new"],[data-info-page="compose"],[data-info-page="manage"]',
        )
        .forEach((n) => n.remove());
    for (const field of document.querySelectorAll(
      "input:not([type=checkbox]),textarea,select",
    )) {
      if (!field.hasAttribute("aria-label"))
        field.setAttribute(
          "aria-label",
          field.closest("label")?.firstChild.textContent ||
            field.placeholder ||
            "정보 입력",
        );
    }
    saveUserWorkspace();
  }
  persist();
}
window.sirensReact = { update };
update();
configureWorkspaceScroll();
