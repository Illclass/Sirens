# SafeSiren Backend

SafeSiren 메인 API 서버 (Spring Boot 3.3.5 / Java 21 / PostgreSQL + pgvector / Redis)

---

## 1. 로컬 개발 환경 시작하기

### 1) `.env` 파일 생성 및 값 입력
루트 경로의 `.env.example`을 복사해 `.env` 파일을 생성하고 환경변수 값을 채워 넣습니다.

```bash
cp .env.example .env
```

### 2) 실행 방법
```bash
# [권장] DB(PostgreSQL) + Redis만 도커로 띄우고 백엔드는 로컬(IDE 또는 Gradle)에서 실행
docker compose up -d postgres redis
./gradlew bootRun

# 백엔드까지 Docker 컨테이너로 전체 실행할 경우 (사전에 JAR 빌드 필요)
./gradlew bootJar -x test
docker compose up -d --build
```

---

## 2. API 경로 작성 규칙 (필독 ⚠️)

* `WebConfig`를 통해 `com.safesiren.backend` 패키지 하위 모든 `@RestController`에 **`/api` 프리픽스가 자동으로 붙습니다.**
* 따라서 컨트롤러 작성 시 **`/api`를 붙이지 않고** 작성해야 합니다.
  * ✅ 올바른 예시: `@RequestMapping("/users")` → 실제 호출 경로: `/api/users`
  * ❌ 잘못된 예시: `@RequestMapping("/api/users")` → `/api/api/users`로 중복됨

---

## 3. 주요 접속 주소

* **Swagger UI (로컬)**: `http://localhost:${SERVER_PORT}/api/swagger-ui.html`
* **Swagger UI (운영)**: `https://u2-3.skala-us.com/api/swagger-ui.html`
* **Health Check (Actuator)**: `http://localhost:${SERVER_PORT}/actuator/health`
* **Prometheus Metrics**: `http://localhost:${SERVER_PORT}/actuator/prometheus`

---

## 4. CI/CD 배포 파이프라인 (`main` 브랜치)

`main` 브랜치에 코드가 Push(또는 Merge)되면 GitHub Actions가 3단계로 자동 실행됩니다:
1. **`test`**: JUnit 테스트 검증 및 실행용 `bootJar` 아티팩트 생성
2. **`build-and-push`**: 생성된 JAR를 JRE 이미지에 복사 후 Harbor(`harbor.skala-us.com/u2-3/backend`) Push
3. **`deploy`**: ArgoCD 동기화 · `spring-deploy` 롤링 재시작 · 클러스터 `Healthy` 상태 확인