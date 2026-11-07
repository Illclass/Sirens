# SafeSiren Backend

SafeSiren 메인 API 서버 (Spring Boot 3 / Java 21 / PostgreSQL + pgvector / Redis)

---

## 1. 로컬 개발 환경 시작하기

### 1) `.env` 파일 생성 및 값 입력
루트 경로의 `.env.example`을 복사해 `.env` 파일을 생성하고 환경변수 값을 채워 넣습니다.

```bash
cp .env.example .env
```

### 2) Docker Compose 실행
PostgreSQL(`pgvector`), Redis, Spring Boot 백엔드 컨테이너를 실행합니다.

```bash
# 전체 실행 (DB + Redis + Backend)
docker compose up -d --build

# 로컬 IDE에서 백엔드를 직접 띄울 경우 (DB + Redis만 도커로 실행)
docker compose up -d postgres redis
./gradlew bootRun
```

---

## 2. 주요 접속 주소

- **Swagger UI**: `http://localhost:${SERVER_PORT}/swagger-ui/index.html`
- **Health Check (Actuator)**: `http://localhost:${SERVER_PORT}/actuator/health`
- **Prometheus Metrics**: `http://localhost:${SERVER_PORT}/actuator/prometheus`
