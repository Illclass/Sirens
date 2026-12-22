# SafeSiren Frontend

SafeSiren 안전보건 플랫폼의 웹 대시보드 및 에이전트 브리핑 UI입니다.  
담당 업무 분야(`M1`~`M7`)별 안전보건 소식(중대재해 사이렌·법령·뉴스·고용노동부) 통합 조회, 일일 브리핑 및 에이전트 모드(`#ax`) 실시간 스트리밍 분석, 정기 리포트 메일함 열람, 중대재해 사망사고 통계 시각화, 기획담당자(`ADMIN`) 메일 발송 현황 관리를 제공합니다.

---

## 1. 기술 스택

| 구분 | 기술 / 라이브러리 | 비고 |
| :--- | :--- | :--- |
| **Core / UI** | React 19, TypeScript 5.7 | JSX/TSX 하이브리드 구성 |
| **Build / Styling** | Vite 6, Tailwind CSS 4 (`@tailwindcss/vite`) | HMR 개발 서버 및 `/api` 역프록시 |
| **HTTP / Auth** | Axios 1.8 | `Bearer` Access 토큰 자동 첨부, `401` 발생 시 단일 `Promise` 큐잉 기반 `/api/auth/refresh` 회전 재시도 |
| **UX / Document** | Lenis, jsPDF 4.2 | 스무스 스크롤(`prefers-reduced-motion` 존중), 에이전트 브리핑 클라이언트 PDF 내보내기 |
| **Runtime / Web Server** | Nginx (`nginx:stable-alpine`) | 정적 번들 서빙, Gzip/SVG 압축, 캐시 분리 정책, Grafana Loki JSON 액세스 로그 |
| **Quality / Node** | ESLint 10, Node.js 22 (CI 기준) | PR 및 배포 전 `tsc -b` 타입 검사·번들 빌드 검증 |

---

## 2. 로컬 개발 환경 시작하기

### 1) `.env` 파일 생성 및 환경변수 입력

루트 경로의 [.env.example](.env.example)을 복사해 `.env` 파일을 생성하고 값을 채워 넣습니다.

```bash
cp .env.example .env
```

| 환경변수 | 필수 | 기본값 | 설명 |
| :--- | :---: | :---: | :--- |
| `VITE_PORT` | 선택 | `5173` | 로컬 Vite 개발 서버 실행 포트 |
| `VITE_API_BASE_URL` | 선택 | `/api` | Spring Boot API 기본 경로 (K8s Ingress 및 Vite 프록시 기준) |
| `VITE_BACKEND_TARGET` | 선택 | `http://localhost:8080` | `npm run dev` 실행 시 `/api` 요청을 전달할 백엔드 서버 주소 |
| `FRONTEND_PORT` | 선택 | `3000` | 로컬 `docker compose` 실행 시 컨테이너 `:80`을 바인딩할 호스트 포트 |
| `VITE_DEMO_LOGIN` | 선택 | *(미설정)* | `"true"` 설정 시 백엔드 서버 없이 로컬 시연용 데모 계정 모드로 동작 |

> `VITE_*` 변수는 Vite **정적 빌드 시점(`npm run build`)** 에 번들에 주입됩니다.

### 2) 로컬 개발 서버 실행 (권장 — 실시간 HMR + `/api` 프록시)

```bash
npm install
npm run dev
```

### 3) 린트 및 프로덕션 빌드 검증

```bash
npm run lint
npm run build
```

### 4) 로컬 Docker 컨테이너 실행 (Nginx `:80` 정적 서빙 테스트)

`Dockerfile`은 빌드된 `dist/` 폴더를 `nginx:stable-alpine` 이미지로 복사하므로, **반드시 `npm run build`를 먼저 실행**한 뒤 컨테이너를 띄웁니다.

```bash
npm run build
docker compose up -d --build
```

- 컨테이너 단독 실행 시 Nginx는 정적 파일만 서빙하며 `/api` 프록시는 수행하지 않습니다 (운영 환경에서는 Kubernetes Ingress가 `/api`를 `spring-svc`로 직접 라우팅합니다).

---

## 3. 주요 화면 및 해시(`#`) 라우팅 구조

새로고침·뒤로가기·메일 본문 및 리포트 PDF의 딥링크 진입을 지원하기 위해 해시(`location.hash`) 기반 라우팅과 로그인 후 복귀(`pendingInbox`, `pendingContent`)를 처리합니다.

| 해시 경로 | 화면 / 모드 | 권한 | 주요 기능 |
| :--- | :--- | :---: | :--- |
| `#home` | **업무 브리핑 홈** | 로그인 | 월별 수집 달력·일자별 수집 도넛 차트, 오늘의 핵심 이슈 및 분야별 요약, 안 읽은 메일·통계 요약 |
| `#ax` | **에이전트 모드** | 로그인 | 타이핑 스트리밍 브리핑(`prefers-reduced-motion` 시 즉시 표시), 신규 사이렌 사고 심층 분석·유사 사례 비교, 분기 통계·전망, 날씨별 현장 대비, 주간 체크리스트, PDF 저장 |
| `#news` | **수집 소식 (아카이빙)** | 로그인 | 전체·4종(`사이렌`·`법령`·`뉴스`·`고용노동부`) 탭 필터, 키워드·기간 검색, 상세 분석 및 연관 법령·판결/관련 뉴스 열람 |
| `#news/{TYPE}/{id}` | **소식 상세 딥링크** | 로그인 | 데일리 리포트·메일 내 소식 링크 클릭 시 해당 분류 탭과 게시글 상세로 즉시 이동 (`NEWS`·`LAW`·`MOEL`·`SIREN`, 비로그인 시 로그인 직후 자동 열람) |
| `#report` | **정보 리포트** | 로그인 | 발행일 캘린더 기반 일일 리포트·근거 사이렌 포스터 및 분석 열람 |
| `#inbox` | **받은 메일함** | 로그인 | 내게 발송된 전사(`DAILY`)·맞춤(`CUSTOM`) 리포트 메일 목록(`ALL`/안 읽음 필터) 및 S3 PDF 열람·다운로드 |
| `#inbox/{notificationId}` | **메일 상세 딥링크** | 로그인 | 수신 이메일의 '리포트 보기' 버튼 클릭 시 해당 메일 상세 화면으로 직행 (비로그인 시 로그인 직후 자동 열람) |
| `#stats` | **재해 통계** | 로그인 | 고용노동부 공식 중대재해 사망사고 연도·누적 분기별 업종·재해유형·규모·지역 통계 및 오늘의 날씨 위험 요약 |
| `#profile` | **마이페이지** | 로그인 | 내 계정·소속 부서·담당 업무 분야(`M1`~`M7`) 및 수신 현황 확인 |
| `#dispatch` | **발송 현황 관리** | `ADMIN` | 날짜별 정기 리포트(`DAILY`·`M1`~`M7`) 메일 발송 요약, 수신자별 상태(`SENT`·`FAILED`·`PENDING`) 조회 및 리포트 원문 확인 |

---

## 4. 디렉터리 구조

```text
front/
├── docker/
│   └── nginx.conf          # SPA 라우팅, 캐시 분리, 보안 헤더, /health, Loki JSON 로그 설정
├── public/
│   ├── illustrations/      # 에이전트 브리핑 사고 유형·장비 일러스트 정적 에셋
│   ├── documents/          # 정적 문서 파일 (없는 파일 요청 시 404 반환)
│   ├── fonts/              # 웹폰트 리소스
│   └── assets/             # 공통 정적 이미지
├── src/
│   ├── api/                # Axios 공통 클라이언트(토큰 인터셉터), 메일·도메인·관리자 API 모듈
│   ├── ax/                 # 에이전트 모드(#ax) 스트리밍 UI, 어댑터, 체크리스트, PDF 생성
│   ├── briefing/           # 업무 홈(#home) 캘린더, 수집 도넛, 브리핑 본문, 메일·통계 요약 위젯
│   ├── pages/              # 주요 페이지 (News, Report, ReportInbox, DispatchStatus, Profile 등)
│   ├── features/           # 세션·해시 라우터·소식/통계 상태·모드 전환·서울 시간대 유틸리티
│   ├── components/         # 사이렌 포스터 뷰어, 스크롤 인덱스 등 공용 컴포넌트
│   └── data/               # 시연·폴백용 참조 데이터 및 코드표
├── Dockerfile              # nginx:stable-alpine 기반 경량 정적 서빙 이미지
└── vite.config.ts          # Vite 플러그인, @ 경로 별칭, 로컬 /api 프록시 설정
```

---

## 5. 주요 접속 주소

- **로컬 개발 서버 (Vite)**: `http://localhost:${VITE_PORT}` (기본 `http://localhost:5173`)
- **로컬 Docker 컨테이너 (Nginx)**: `http://localhost:${FRONTEND_PORT}` (기본 `http://localhost:3000`)
- **Nginx Health Check**: `http://localhost:${FRONTEND_PORT}/health`
- **운영 서비스**: `https://u2-3.skala-us.com`

---

## 6. Nginx 서빙 정책 및 CI/CD 배포

### 1) 캐시 분리 및 보안 설정 ([docker/nginx.conf](docker/nginx.conf))
- **`/index.html` 무캐시 (`no-cache, no-store, must-revalidate`)**: 롤링 배포 직후 브라우저가 구버전 `index.html`로 이전 해시 번들을 요청해 빈 화면이 뜨는 현상을 방지합니다.
- **`/assets/` · `/illustrations/` 장기 캐싱 (`1y, public, immutable`)**: 콘텐츠 해시·버전이 포함된 정적 에셋은 1년 캐싱하며, 없는 파일은 `index.html` 폴백 대신 즉시 `404`를 반환합니다.
- **보안 헤더 일관 유지**: 하위 `location` 블록의 `add_header` 선언 시 상위 헤더 상속이 끊기는 Nginx 특성을 고려해 `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`을 각 블록에 일관 적용합니다.
- **관제 연동**: `/health`는 로그 노이즈 방지를 위해 `access_log off` 처리하고, 일반 요청은 `json_loki` 포맷으로 `stdout`에 출력해 Grafana Loki에서 수집합니다.

### 2) PR 검증 ([.github/workflows/pr-check.yml](.github/workflows/pr-check.yml))
- Pull Request 생성·갱신 시 Node.js 22 환경에서 `npm ci` → `npm run lint` → `npm run build`(`tsc -b && vite build`)를 자동 검증합니다.

### 3) 운영 배포 ([.github/workflows/deploy.yml](.github/workflows/deploy.yml))
`main` 브랜치에 변경이 Push되면(`**.md`, `.github/**` 제외) 2단계 파이프라인이 순차 실행됩니다:

1. **`test` (`ubuntu-latest`)**: 의존성 설치, Lint 검사, TypeScript 컴파일 및 `dist/` 정적 번들 아티팩트 업로드
2. **`build-and-deploy` (`self-hosted`)**: `dist/` 다운로드 → AWS OIDC 인증 → `linux/amd64` Nginx 이미지 빌드 및 AWS ECR(`frontend-<commit-sha>`, 불변 태그) Push → EKS(`u2-3`) `deployment/react-deploy` 무중단 롤링 업데이트 및 `rollout status` 검증
