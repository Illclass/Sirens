import News from "./pages/News";
import Report from "./pages/Report";
import {
  defaultTeam,
  pageCompose,
  pageManage,
  receivedInformation,
} from "./features/mail.js";
import { statisticsPage, initStatistics } from "./features/statistics.js";
import Profile, { Avatar } from "./pages/Profile";
import {
  canSend,
  policyMarkup,
  el,
  mailViews,
  persist,
  saveUserWorkspace,
  startBlankShare,
  state,
  initSession,
} from "./features/session.js";
import {
  configureWorkspaceScroll,
  setWorkspaceRenderer,
  render,
  initWorkspace,
} from "./features/workspace.js";
import { initSubscriptions } from "./features/subscriptions.js";
import { initCatalog } from "./features/catalog.js";
import { initActions } from "./features/actions.js";
import "./styles.css";
import Wordmark, { BrandDefinitions } from "./Wordmark";
import Home from "./Home";
import PosterViewer from "./components/PosterViewer";
import { Fragment } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { featureNodes } from "./FeatureContent";
const navigation = [
  ["home", "홈"],
  ["news", "수집 소식"],
  ["report", "정보 리포트"],
  ["inbox", "메일함"],
  ["stats", "재해 통계"],
];
// 메뉴 선택과 접근 권한 검사에서 같은 화면 목록을 사용한다.
const renderPage = {
  home: () => <Home />,
  news: () => <News />,
  report: () => <Report />,
  profile: () => <Profile />,
  inbox: () => featureNodes(receivedInformation()),
  compose: () => featureNodes(pageCompose()),
  manage: () => featureNodes(pageManage()),
  stats: () => featureNodes(statisticsPage()),
};

function Login() {
  return (
    <section className="demo-login synced-login">
      <div className="login-brand">
        <Wordmark light />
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
      <button
        type="button"
        className="logo brand-home"
        aria-label="홈으로 이동"
        disabled={!user}
        onClick={() => {
          if (state.page !== "home") {
            state.page = "home";
            render();
          }
          window.scrollTo({ top: 0, behavior: "instant" });
        }}
      >
        <Wordmark />
      </button>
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
              document.querySelector(".side-profile-link")?.focus({
                preventScroll: true,
              });
            }}
          >
            <span className="side-photo" aria-hidden="true">
              <Avatar user={user} />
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
      <nav className="menu" id="menu" hidden>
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
        aria-label="메일함"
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
  const policy = ["#terms", "#privacy"].includes(location.hash);
  let content;
  if (policy) content = featureNodes(policyMarkup());
  else if (!user) content = <Login />;
  else content = renderPage[view]();

  return (
    <div className={"shell" + (user ? "" : " logged-out")}>
      <BrandDefinitions />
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
              style={{
                display: "none",
              }}
            >
              <option value="planner">기획담당자</option>
              <option value="worker">협력업체 담당자</option>
            </select>
            <span className="avatar">SK</span>
          </div>
        </header>
        <div className="container" id="app">
          <Fragment key={revision}>
            {user && mail && !policy ? (
              <MailWorkspace view={view} content={content} />
            ) : (
              content
            )}
          </Fragment>
        </div>
        {user && <footer className="workspace-footer"><strong>SIRENS</strong><nav aria-label="서비스 정책"><a href="#terms">이용약관</a><a href="#privacy">개인정보처리방침</a></nav></footer>}
      </main>
      {user && <PosterViewer />}
    </div>
  );
}
initSession();
initStatistics();
initSubscriptions();
initCatalog();
initWorkspace();
initActions();
const root = createRoot(document.getElementById("root"));
let revision = 0;
function update() {
  if (state.demoUser) {
    state.role = "planner";
    if (
      !Object.hasOwn(renderPage, state.page) ||
      (!canSend() && ["compose", "manage"].includes(state.page))
    )
      state.page = "home";
  }
  // 전환 직후의 포커스 이동과 위젯 위치 측정에 새 DOM이 필요하다.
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
setWorkspaceRenderer(update);
update();
configureWorkspaceScroll();
