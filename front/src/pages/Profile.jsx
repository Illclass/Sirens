import { useState } from "react";
import { state, canSend, refreshSession } from "../features/session";
import { defaultTeam } from "../features/mail";
import { areaName } from "../features/report";
import { MailSummary } from "../briefing/MailSummary";

const imageSrc = /^(?:data:image\/(?:png|jpeg|webp);base64,|https:\/\/)/;
let lastRetry = 0;
// 사진 주소는 10분 뒤 만료된다. 불러오지 못하면 /users/me를 다시 불러 새 주소를 받는다. (1분에 한 번만)
function retryAvatar(src) {
  if (!src.startsWith("https://")) return; // 데모 사진(base64)은 서버에 다시 묻지 않는다
  if (Date.now() - lastRetry < 60000) return;
  lastRetry = Date.now();
  refreshSession();
}
function AvatarImage({ src, name }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <span aria-label="기본 프로필 사진">{name.slice(0, 1)}</span>;
  return (
    <img
      src={src}
      alt="프로필 사진"
      onError={() => {
        setFailed(true);
        retryAvatar(src);
      }}
    />
  );
}
export function Avatar({ user }) {
  return imageSrc.test(user.avatar || "") ? (
    <AvatarImage key={user.avatar} src={user.avatar} name={user.name} />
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
