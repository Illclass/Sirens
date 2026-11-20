import { state, canSend } from "../features/session";
import { contentHomePrefs, navShortcut } from "../features/subscriptions";
import { defaultTeam } from "../features/mail";
import { areaName } from "../features/report";
import { featureNodes } from "../FeatureContent";
export function Avatar({ user }) {
  return /^data:image\/(?:png|jpeg|webp);base64,/.test(user.avatar || "") ? (
    <img src={user.avatar} alt="프로필 사진" />
  ) : (
    <span aria-label="기본 프로필 사진">{user.name.slice(0, 1)}</span>
  );
}
export default function Profile() {
  const user = state.demoUser,
    prefs = contentHomePrefs();
  const count = new Set(
    prefs.layout
      .flat()
      .filter((k) => k !== "saved" && !prefs.hidden.includes(k)),
  ).size;
  return (
    <>
      <div className="page-intro">
        <div>
          <h1>마이페이지</h1>
        </div>
      </div>
      <section className="card synced-profile account-sheet">
        <header className="profile-identity">
          <div className="profile-photo">
            <Avatar user={user} />
          </div>
          <div>
            <h2>{user.name}</h2>
            <p>
              {user.team || defaultTeam} · {canSend() ? "기획담당자" : "담당자"}
            </p>
          </div>
          <button
            className="button sm logout-link"
            type="button"
            data-demo-logout
          >
            로그아웃
          </button>
        </header>
        <dl className="profile-fields">
          <div>
            <dt>메일 주소</dt>
            <dd>{user.email}</dd>
          </div>
          <div>
            <dt>담당 분야</dt>
            <dd>{areaName()}</dd>
          </div>
          <div>
            <dt>정기 소식 수신</dt>
            <dd>{user.mailing !== false ? "수신" : "미수신"}</dd>
          </div>
        </dl>
        <section className="account-usage">
          <header>
            <h2>소식 이용 현황</h2>
            {featureNodes(
              navShortcut("홈 위젯 관리", 'data-content-go="home"'),
            )}
          </header>
          <dl className="profile-metrics">
            <div>
              <dt>구독 위젯</dt>
              <dd>{count}개</dd>
            </div>
            <div>
              <dt>저장한 소식</dt>
              <dd>{state.savedNews.length}건</dd>
            </div>
          </dl>
        </section>
      </section>
    </>
  );
}
