// 계정 프로필과 이용 정보
function profileAvatar(u) {
  return /^data:image\/(?:png|jpeg|webp);base64,/.test(u.avatar || '')
    ? `<img src="${safe(u.avatar)}" alt="프로필 사진">`
    : `<span aria-label="기본 프로필 사진">${safe(u.name.slice(0, 1))}</span>`;
}
function myPage() {
  const u = state.demoUser;
  const avatar = profileAvatar(u);
  const prefs = contentHomePrefs();
  const widgetCount = new Set(prefs.layout.flat().filter((k) => !prefs.hidden.includes(k))).size;
  return (
    cleanIntro('마이페이지') +
    `<section class="card synced-profile account-sheet">
    <header class="profile-identity"><div class="profile-photo">${avatar}</div>
    <div><h2>${safe(u.name)}</h2><p>${safe(u.team || defaultTeam)} · ${canSend() ? '기획담당자' : '담당자'}</p></div><button class="button sm logout-link" type="button" data-demo-logout>로그아웃</button></header>
    <dl class="profile-fields"><div><dt>메일 주소</dt><dd>${safe(u.email)}</dd></div>
    <div><dt>담당 분야</dt><dd>${safe(areaName())}</dd></div>
    <div><dt>정기 소식 수신</dt><dd>${u.mailing !== false ? '수신' : '미수신'}</dd></div></dl>
    <section class="account-usage"><header><h2>소식 이용 현황</h2>${navShortcut('홈 위젯 관리', 'data-content-go="home"')}</header>
    <dl class="profile-metrics"><div><dt>구독 위젯</dt><dd>${widgetCount}개</dd></div><div><dt>저장한 소식</dt><dd>${state.savedNews.length}건</dd></div></dl>
    </section></section>`
  );
}
