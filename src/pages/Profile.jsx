import { state, canSend } from "../features/session";
import { defaultTeam } from "../features/mail";
import { areaName } from "../features/report";
import { MailSummary } from "../briefing/MailSummary";

export function Avatar({ user }) {
  return /^data:image\/(?:png|jpeg|webp);base64,/.test(user.avatar || "") ? (
    <img src={user.avatar} alt="프로필 사진" />
  ) : (
    <span aria-label="기본 프로필 사진">{user.name.slice(0, 1)}</span>
  );
}
export default function Profile() {
  const user = state.demoUser;
  const fields = [
    ["메일 주소", user.email],
    // 담당 분야가 없는 계정(기획담당자)은 분야 줄을 숨긴다
    ...(areaName() ? [["담당 분야", areaName()]] : []),
  ];
  return (
    <article className="my-workspace">
      <header className="my-title">
        <h1>마이페이지</h1>
        <button className="home-go" data-demo-logout>
          로그아웃
        </button>
      </header>
      <div className="my-columns">
        <section className="my-account">
          <h2>내 계정</h2>
          <div className="my-identity">
            <div className="profile-photo">
              <Avatar user={user} />
            </div>
            <div>
              <strong>{user.name}</strong>
              <p>
                {user.team || defaultTeam} ·{" "}
                {canSend() ? "기획담당자" : "담당자"}
              </p>
            </div>
          </div>
          <dl>
            {fields.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        </section>
        <div className="my-activity">
          <section>
            <MailSummary profile />
          </section>
        </div>
      </div>
    </article>
  );
}
