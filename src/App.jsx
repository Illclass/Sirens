import { HeaderInbox } from "./briefing/HeaderInbox";
import { apiClient } from "./api/client";
import News from "./pages/News";
import Report from "./pages/Report";
import DispatchStatus from "./pages/DispatchStatus";
import ReportInbox from "./pages/ReportInbox";
import { defaultTeam } from "./features/mail.js";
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
  loginFromServer,
  loginDemoByEmail,
  refreshSession,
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
import Wordmark, { sparklePath, BrandDefinitions } from "./Wordmark";
import { isAgentMode, setAgentMode } from "./features/mode";
import Home from "./Home";
import AxHome from "./ax/AxHome";
import ProfilePicker from "./pages/ProfilePicker";
import PosterViewer from "./components/PosterViewer";
import { Fragment, useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { featureNodes } from "./FeatureContent";
import { syncHash, takePolicyExit } from "./features/router.js";
import { ensureDomains } from "./features/domains.js";
import { getStats, isServerStats } from "./features/statsApi.js";
const navigation = [
  ["home", "홈"],
  ["news", "수집 소식"],
  ["report", "정보 리포트"],
  ["inbox", "메일함"],
  ["stats", "재해 통계"],
];
// 메뉴 선택과 접근 권한 검사에서 같은 화면 목록을 사용한다.
const renderPage = {
  pick: () => <ProfilePicker />,
  home: () => <Home />,
  ax: () => <AxHome />,
  news: () => <News />,
  report: () => <Report />,
  profile: () => <Profile />,
  inbox: () => [<ReportInbox key="inbox" />],
  dispatch: () => [<DispatchStatus key="dispatch" />],
  stats: () => featureNodes(statisticsPage()),
};

// 개발 중 서버 계정이 없을 때는 .env에 VITE_DEMO_LOGIN=true 를 두면 예전 데모 로그인으로 들어간다.
const DEMO_LOGIN = import.meta.env.VITE_DEMO_LOGIN === "true";

function Login() {
  const [email, setEmail] = useState(DEMO_LOGIN ? "planner@sirens.example" : "");
  const [password, setPassword] = useState(DEMO_LOGIN ? "sirensdemo" : "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    if (DEMO_LOGIN) {
      if (!loginDemoByEmail(email))
        setError("등록된 이메일 주소를 입력해 주세요.");
      return;
    }
    setBusy(true);
    try {
      const { data: login } = await apiClient.post("/auth/login", {
        email: email.trim(),
        password,
      });
      localStorage.setItem("accessToken", login.data.accessToken);
      const profile =
        login.data.user ?? (await apiClient.get("/users/me")).data.data;
      loginFromServer({ ...profile, email: profile.email ?? email.trim() });
    } catch (err) {
      localStorage.removeItem("accessToken");
      setError(err.response?.data?.error?.message || "로그인에 실패했습니다.");
      setBusy(false);
    }
  }

  return (
    <section className="demo-login synced-login login-split">
      <div className="login-intro">
        <Wordmark />
        <p className="login-tagline">
          안전·규제 정보를
          <br />
          담당자에게 정기적으로
        </p>
        <ul className="login-values">
          <li>
            <b>비즈니스 임팩트</b> · 시간 절감, 위험 조기 파악
          </li>
          <li>
            <b>ESG 사회적 가치</b> · 생명 보호·부상 예방
          </li>
          <li>
            <b>안전 거버넌스</b> · 담당자별 정기 점검
          </li>
        </ul>
      </div>
      <div className="login-panel">
        <div className="login-card">
        <h1>login</h1>
        <form id="login-form" onSubmit={onSubmit}>
          <label htmlFor="demo-email">이메일</label>
          <input
            className="input"
            id="demo-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            required
          />
          <label htmlFor="demo-password">비밀번호</label>
          <input
            className="input"
            id="demo-password"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
          {error && (
            <p role="alert" className="muted small">
              {error}
            </p>
          )}
          <button type="submit" className="button w100" disabled={busy}>
            LOGIN
          </button>
        </form>
        </div>
      </div>
    </section>
  );
}
// Trace the same right-to-left front for both halves of the transition.
// The height-dependent delay bends the seam without reversing its travel.
function workspaceWipeFrames(reveal, returning) {
  const anchor = reveal === returning ? 100 : 0;
  return Array.from({ length: 31 }, (_, frame) => {
    const time = frame / 30;
    const edge = Array.from({ length: 33 }, (_, point) => {
      const y = point / 32;
      const delay = .17 * (.5 + .5 * Math.cos(Math.PI * (y * 1.3 + .2)));
      const t = Math.max(0, Math.min(1, (time - delay) / .83));
      const eased = t * t * t * (t * (6 * t - 15) + 10);
      return `${(100 * (returning ? eased : 1 - eased)).toFixed(3)}% ${y * 100}%`;
    });
    return { clipPath: `polygon(${anchor}% 0%, ${edge.join(",")}, ${anchor}% 100%)` };
  });
}
function switchWorkspace(page) {
  const navigate = () => {
    state.page = page;
    render();
    window.scrollTo({ top: 0, behavior: "instant" });
  };
  document.querySelector(".agent-sequence")?.remove();
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    navigate();
    return;
  }
  const returning = page === "home";
  if (returning && state.page !== "ax") return navigate();

  const intro = document.createElement("div");
  intro.className = "agent-sequence";
  if (returning) intro.dataset.returning = "true";
  intro.setAttribute("aria-hidden", "true");
  const lockup = document.createElement("div");
  lockup.className = "agent-lockup";
  const wordmark = document.querySelector(".brand-home .sirens-wordmark").cloneNode(true);
  wordmark.removeAttribute("data-sparkle");
  wordmark.querySelector(".brand-spark")?.remove();
  // The original i dot is centered at (152, 16) in the wordmark viewBox.
  const spark = document.createElementNS(wordmark.namespaceURI, "path");
  spark.setAttribute("class", "agent-spark");
  spark.setAttribute("d", sparklePath);
  const dot = document.createElement("span");
  dot.className = "agent-spark-anchor";
  const star = document.createElementNS(wordmark.namespaceURI, "svg");
  star.setAttribute("viewBox", "113 -40 78 104");
  star.append(spark);
  dot.append(star);
  lockup.append(wordmark, dot);
  const glow = document.createElement("div");
  glow.className = "agent-edge-glow";
  const tint = document.createElement("div");
  glow.append(tint);
  intro.append(glow, lockup);
  document.body.append(intro);
  // Keep the wordmark anchored while the new page changes the scrollbars.
  const bounds = lockup.getBoundingClientRect();
  intro.style.setProperty("--intro-center-x", `${bounds.left + bounds.width / 2}px`);
  intro.style.setProperty("--intro-center-y", `${bounds.top + bounds.height / 2}px`);
  const sweepTiming = { duration: 810, easing: "linear", fill: "both" };
  const cover = intro.animate(workspaceWipeFrames(false, returning), sweepTiming);
  tint.animate(workspaceWipeFrames(true, returning), sweepTiming);
  cover.finished.then(() => {
    if (!intro.isConnected) return;
    navigate();
    const uncover = intro.animate(workspaceWipeFrames(true, returning), {
      duration: 840, delay: 640, easing: "linear", fill: "both",
    });
    uncover.finished.then(() => intro.remove());
  });
}

function Sidebar({ user, active, policy }) {
  const showModePicker = user && !["news", "inbox", "stats", "report"].includes(active);
  return (
    <aside className="side">
      <div className="brand-group">
        <button
          type="button"
          className="logo brand-home"
          aria-label="홈으로 이동"
          onClick={() => {
            // 정책 페이지에서 나올 때(로그아웃 상태 포함)는 주소를 지운 뒤 화면을 다시 그린다
            const fromPolicy = takePolicyExit();
            const target = isAgentMode() ? "ax" : "home";
            const away = user && state.page !== target;
            if (away) state.page = target;
            if (away || fromPolicy) render();
            window.scrollTo({ top: 0, behavior: "instant" });
          }}
        >
          <Wordmark sparkle={active === "ax"} />
        </button>
        {showModePicker && (
          <div className="header-mode-picker" role="group" aria-label="화면 전환">
            {[["home", "업무홈"], ["ax", "에이전트"]].map(([page, label]) => (
              <button key={page} type="button" aria-pressed={active === page}
                onClick={() => {
                  if (active === page && !policy) return;
                  switchWorkspace(page);
                }}>
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      {user && (
        <section className="side-profile">
          <HeaderInbox />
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
const toTop = () => window.scrollTo({ top: 0, behavior: "instant" });
// 사진(프로필, 사이렌 등)은 끌어 옮길 수 없다. 위젯 순서 바꾸기 핸들은 그대로 둔다.
if (typeof document !== "undefined") {
  document.addEventListener("dragstart", (event) => {
    if (event.target instanceof HTMLImageElement && !event.target.closest("[data-content-grip]")) event.preventDefault();
  });
}
function App({ revision }) {
  const user = state.demoUser,
    view = state.page,
    mail = mailViews.some(([id]) => id === view);
  // 메일함의 하위 탭은 헤더에서 모두 같은 메일함 화면으로 취급한다.
  const active = mail ? "inbox" : view;
  const policy = ["#terms", "#privacy"].includes(location.hash);
  if (view === "home" || view === "ax") setAgentMode(view === "ax");
  let content;
  if (policy) content = featureNodes(policyMarkup());
  else if (!user) content = <Login />;
  else content = renderPage[view]();

  return (
    <div className={"shell" + (user ? "" : " logged-out") + (user && view === "pick" && !policy ? " picking" : "")}>
      <BrandDefinitions />
      <Sidebar user={user} active={active} policy={policy} />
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
          <Fragment key={view === "ax" ? "ax" : revision}>
            {user && mail && !policy ? (
              <MailWorkspace view={view} content={content} />
            ) : (
              content
            )}
          </Fragment>
        </div>
        {user && (
          <footer className="workspace-footer">
            <div className="wf-info">
              <strong>SIRENS</strong>
              <p>중대재해 사이렌과 법령·뉴스를 모아 매일 보내 드리는 안전보건 브리핑</p>
            </div>
            <nav aria-label="서비스 정책">
              <a href="#terms" onClick={toTop}>이용약관</a>
              <a href="#privacy" onClick={toTop}>개인정보처리방침</a>
            </nav>
            <small className="wf-copy">© 2026 SIRENS · SK텔레콤 안전보건실</small>
          </footer>
        )}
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
    ensureDomains(); // 서버 로그인이면 담당 분야 이름을 서버 값으로 맞춘다
    if (isServerStats()) getStats(""); // 통계를 미리 받아 둔다(에이전트 화면 연출 중에 늦게 도착해 화면이 멈춰 보이지 않게)
    if (
      !Object.hasOwn(renderPage, state.page) ||
      (!canSend() && state.page === "dispatch")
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
// 처음 열 때도 주소를 현재 화면에 맞춘다(없으면 #home, 로그아웃 상태면 비움)
syncHash();
configureWorkspaceScroll();
// 새로고침해도 서버 기준으로 로그인 상태를 다시 확인한다. (데모 로그인은 제외)
if (!DEMO_LOGIN) refreshSession();
