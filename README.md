# SafeSiren Frontend

SafeSiren 웹 대시보드 UI (React 19 / TypeScript / Vite / Tailwind CSS / Nginx)

---

## 1. 로컬 개발 환경 시작하기

### 1) `.env` 파일 생성 및 값 입력
루트 경로의 `.env.example`을 복사해 `.env` 파일을 생성하고 환경변수 값을 채워 넣습니다.

```bash
cp .env.example .env
```

### 2) 로컬 개발 서버 실행 (권장 - 실시간 HMR 반영)
개발 중에는 Vite 개발 서버로 실행합니다. `/api` 요청은 Spring Boot(`:8080`), `/ai` 요청은 FastAPI(`:8000`)로 프록시됩니다.

```bash
npm install
npm run dev
```

### 3) Docker Compose 실행 (Nginx `:80` 컨테이너 빌드 테스트)
추후 EKS/서버 배포와 동일한 정적 빌드 + Nginx(`:80`) 내장 컨테이너 환경을 로컬에서 테스트할 때 사용합니다.

```bash
docker compose up -d --build
```

---

## 2. 주요 접속 주소

- **로컬 개발 서버 (Vite)**: `http://localhost:${VITE_PORT}` (기본: `http://localhost:5173`)
- **로컬 Docker 컨테이너 (Nginx)**: `http://localhost:${FRONTEND_PORT}` (기본: `http://localhost:3000`)
- **Nginx Health Check**: `http://localhost:${FRONTEND_PORT}/health`

## 3. 브리핑 화면 인수인계

홈의 2026년 11월 18일 발행본은 시연용입니다. 수집 건수는 기존 소식 목록에서 계산하며, 사고 비교 문구와 유형별 요약은 이 발행본에 맞춰 작성한 내용입니다.

| 바꿀 내용 | 시작할 파일 |
|---|---|
| 홈 배치와 로그인 후 인사 | `src/Home.jsx`, `src/briefing/BriefingPlayback.js` |
| 발행본 문구, 출처 연결, 유형별 요약 | `src/briefing/issue.js`, `src/briefing/IssueBody.jsx` |
| 홈·마이페이지의 안 읽은 메일 | `src/briefing/MailSummary.jsx`, `inboxSnapshot()` in `src/features/mail.js` |
| 홈 통계 | `src/briefing/StatsSummary.jsx`, 기존 분기별 통계 데이터 |
| 로고, 사고 비교 모형 | `src/Wordmark.jsx`, `src/briefing/Worksites.jsx`, `public/assets/briefing-worksites.webp` |
| 마이페이지 | `src/pages/Profile.jsx` |

홈 페이지 이동은 기존 `data-content-go`, 소식 공유는 `data-sync-compose`를 사용합니다. 공유는 선택한 소식을 메일 초안으로 엽니다. 수신자에게 실제로 발송하는 동작은 기존 메일 화면에서 이어집니다.

로컬 확인은 로그인 → 브리핑 재생 → 두 사례 비교 → 소식 공유 순서로 진행합니다. 같은 계정에서 다른 탭을 다녀오면 완성본이 보이고 새로고침하면 다시 재생됩니다. 시스템의 동작 줄이기를 켠 경우에는 바로 완성본이 보입니다.
