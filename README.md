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
