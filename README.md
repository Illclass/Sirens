# SafeSiren Backend

SafeSiren 안전보건 플랫폼의 메인 API 및 정기 리포트 메일 발송 서버입니다.  
AI 파이프라인이 수집·구조화한 안전보건 데이터(중대재해 사이렌, 법령·행정규칙, 산재·판결 뉴스, 고용노동부 소식, 중대재해 공식 통계, 일일·분야별 리포트)를 조회 API로 제공하며, 담당 업무 분야(`M1`~`M7`) 맞춤형 정기 리포트 메일 발송과 발송 이력 관리를 담당합니다.

---

## 1. 기술 스택

| 구분 | 기술 / 라이브러리 | 비고 |
| :--- | :--- | :--- |
| **Language / Runtime** | Java 21 (Eclipse Temurin) | 컨테이너 런타임 `eclipse-temurin:21-jre-alpine` |
| **Framework** | Spring Boot 3.3.5 | Spring Web, Validation, AOP |
| **Security / Auth** | Spring Security 6, JJWT 0.12.5, BCrypt | Access 토큰(`Bearer`) + `HttpOnly` Refresh 쿠키 회전, Redis 해시 저장 |
| **Database / Cache** | Spring Data JPA, PostgreSQL (`pgvector`), Redis 7 (Lettuce) | HikariCP 풀 제한, Lettuce 3초 타임아웃 및 선택적 비밀번호 인증 |
| **Storage / Mail** | AWS SDK v2 (`S3Client`, `S3Presigner`, `STS`), Spring Mail | 비공개 S3 10분 유효 Presigned URL 발급, Gmail SMTP 발송 |
| **Batch / Lock** | Spring Scheduling, ShedLock 5.16 (`RedisLockProvider`) | 다중 파드 환경에서 정기 리포트 메일 생성·발송 단일 실행 보장 |
| **Docs / Monitoring** | SpringDoc OpenAPI 2.5, Actuator, Micrometer Prometheus, Logstash Logback | Swagger UI, K8s Liveness/Readiness Probe, 배포 환경 JSON 로그 |
| **Test** | JUnit 5, Spring Security Test, H2 (`MODE=PostgreSQL`) | 외부 DB·인프라 의존 없는 격리 테스트 |

---

## 2. 로컬 개발 환경 시작하기

### 1) `.env` 파일 생성 및 환경변수 입력

루트 경로의 [.env.example](.env.example)을 복사해 `.env` 파일을 생성하고 값을 채워 넣습니다 (`application.yml`이 `optional:file:.env[.properties]`로 자동 로드합니다).

```bash
cp .env.example .env
```

| 분류 | 환경변수 | 필수 | 설명 |
| :--- | :--- | :---: | :--- |
| **Server** | `SPRING_PROFILES_ACTIVE` | O | 실행 프로필 (`local`, `prod` 등 — `local`은 컬러 콘솔 로그, `prod`는 JSON 로그 출력) |
| | `SERVER_PORT` | O | 애플리케이션 포트 (예: `8080`) |
| **PostgreSQL** | `POSTGRES_PORT` | 선택 | 로컬 Docker PostgreSQL 호스트 포트 (기본 `5432`) |
| | `SPRING_DATASOURCE_URL` | O | JDBC URL (예: `jdbc:postgresql://localhost:5432/safesiren`) |
| | `SPRING_DATASOURCE_USERNAME` / `PASSWORD` | O | DB 접속 계정 및 비밀번호 |
| | `JPA_DDL_AUTO` / `JPA_FORMAT_SQL` | O | Hibernate DDL 전략(`none` / `validate`) 및 SQL 포맷 출력 여부(`true` / `false`) |
| **Redis** | `REDIS_HOST` / `REDIS_PORT` | O | Redis 호스트 및 포트 (예: `localhost` / `6379`) |
| | `REDIS_PASSWORD` | 선택 | 비워 두면 무인증 연결, 값 설정 시 Docker `--requirepass` 및 Lettuce 인증 자동 적용 |
| **JWT** | `JWT_SECRET` | O | HMAC 서명용 시크릿 키 (**최소 32자 이상**) |
| | `JWT_ACCESS_EXPIRATION_MS` / `JWT_REFRESH_EXPIRATION_MS` | O | Access / Refresh 토큰 만료 시간 (밀리초) |
| **SMTP** | `MAIL_HOST` / `MAIL_PORT` | 선택 | SMTP 호스트·포트 (기본 `smtp.gmail.com` / `587`) |
| | `MAIL_USERNAME` / `MAIL_PASSWORD` | 선택 | 발신 계정 및 앱 비밀번호 (메일 발송 사용 시 설정) |
| **AWS S3** | `AWS_REGION` / `S3_BUCKET` | O | 리전(예: `ap-northeast-2`) 및 원본·리포트 PDF 보관용 S3 버킷명 |
| **CORS** | `CORS_ALLOWED_ORIGINS` | 선택 | 허용 프론트엔드 출처 목록 (쉼표 구분, 기본 `http://localhost:5173,http://localhost:3000`) |
| **Mail Batch** | `MAIL_BATCH_ENABLED` | 선택 | 정기 리포트 메일 스케줄러 활성화 여부 (로컬 기본 `false`, 운영 `true`) |
| | `MAIL_BATCH_REPORT_CRON` / `MAIL_BATCH_REPORT_LINK` | 선택 | 메일 생성 Cron 시각 및 메일 본문 버튼에 연결할 프론트엔드 기본 주소 |

### 2) 실행 방법

```bash
# [권장] PostgreSQL + Redis만 Docker로 띄우고 백엔드는 로컬에서 실행
docker compose up -d postgres redis
./gradlew bootRun

# 백엔드까지 Docker 컨테이너로 전체 실행할 경우 (사전에 bootJar 빌드 필요)
./gradlew bootJar --no-daemon -x test
docker compose up -d --build
```

- 로컬 PostgreSQL 컨테이너 최초 기동 시 [docker/init-db.sql](docker/init-db.sql)이 자동 실행되어 `pgvector` 확장, 28개 테이블·인덱스·트리거, 업무 분야 마스터(`M1`~`M7`), 테스트 계정 8개를 초기화합니다.
  - 기획담당자 `sirens+admin@example.com`(담당 분야 없음), 실무담당자 `sirens+m1@example.com` ~ `sirens+m7@example.com`(M1~M7)
  - 팀 메일함 `sirens@example.com`의 `+` 별칭이라 정기 리포트 메일이 실제로 이 메일함 하나로 도착합니다. 비밀번호는 test 입니다.
  - `init-db.sql`은 DB를 처음 만들 때만 실행되므로, 이미 있는 DB에는 계정을 별도 SQL로 추가해야 합니다.
- 기존에 떠 있던 로컬 Redis 컨테이너에 `REDIS_PASSWORD`를 새로 설정하거나 변경한 경우 `docker compose up -d --force-recreate redis`로 컨테이너를 재생성하세요.

### 3) 테스트 실행

```bash
SPRING_PROFILES_ACTIVE=test ./gradlew test --no-daemon
```

- `test` 프로필([application-test.yml](src/test/resources/application-test.yml))은 H2 인메모리 DB(`MODE=PostgreSQL`)로 동작합니다.

---

## 3. 패키지 구조

`com.safesiren.backend` 하위는 도메인 중심으로 구성되어 있습니다.

| 패키지 | 역할 |
| :--- | :--- |
| `auth` | 로그인·토큰 재발급·로그아웃 API 및 Redis 기반 Refresh 토큰 회전·폐기(`RefreshTokenStore`) |
| `user`, `team`, `workdomain` | 내 정보 조회(`users/me`), 소속 부서(`team`), 담당 업무 분야 마스터(`M1`~`M7`) 조회 |
| `agent` | 홈 에이전트 모드 브리핑 조회 (`DAILY` 리포트 내 `AGENT_CASES`·`AGENT_OVERVIEW`·`AGENT_WEATHER` 블록 파싱) |
| `content` | 통합 소식 목록·검색·기간 필터, 월별 수집 달력 집계, 게시글별 연관 법령·연관 뉴스 조회, 첨부파일 Presigned URL 변환 |
| `siren` | 중대재해 사이렌 상세 조회 (원본 카드 이미지 S3 Presigned URL 포함) |
| `law` | 입법·행정예고 및 최근 제·개정 법령·행정규칙 공포 상세(현행·개정 조문 비교 포함) 조회 |
| `news` | 독립 중대재해 뉴스 및 수사·기소·판결 뉴스 상세 조회 |
| `moel` | 고용노동부 보도자료·훈령·예규·고시·재해조사보고서 상세 조회 |
| `source` | 수집 원문(`source_document`), 첨부파일(`document_attachment`) 및 출처 메타데이터 매핑 |
| `report` | 전사(`DAILY`)·분야별(`CUSTOM`) 리포트 본문·근거 소식 조회 및 S3 PDF 보기/다운로드 Presigned URL 생성 |
| `notification` | 사용자 받은 메일함 조회, 기획담당자(`ADMIN`) 발송 현황·리포트 열람 API, ShedLock 기반 정기 메일 배치(`batch/`) |
| `stats` | 고용노동부 공식 중대재해 사망사고 분기·연간 통계 및 AI 날씨 대비 요약 조회 |
| `global` | 공통 응답(`ApiResponse`, `PageResponse`), 예외 처리(`GlobalExceptionHandler`), Security·JWT 필터, Redis·S3·Swagger·ShedLock 설정, 요청 로깅 필터, 기동 워밍업(`WarmupRunner`) |

---

## 4. 주요 API 및 개발 규칙

### 1) API 경로 작성 규칙 (필독)

- `WebConfig`를 통해 `com.safesiren.backend` 패키지 하위 모든 `@RestController`에 **`/api` 프리픽스가 자동으로 부여**됩니다.
- 컨트롤러 작성 시 `@RequestMapping`에 **`/api`를 중복해서 붙이지 마세요.**
  - 올바른 예시: `@RequestMapping("/users")` → 실제 호출 경로 `/api/users`
  - 잘못된 예시: `@RequestMapping("/api/users")` → `/api/api/users`로 중복 매핑됨

### 2) 인증 및 권한 정책

- **무인증 허용**: `/api/auth/login`, `/api/auth/refresh`, `/api/auth/logout`, Swagger 문서(`/api/swagger-ui/**`, `/api/v3/api-docs/**`), Actuator(`/actuator/health/**`, `/actuator/prometheus`)
- **기획담당자 전용 (`ROLE_ADMIN`)**: `/api/admin/**`
- **일반 인증 필수**: 그 외 모든 `/api/**` 요청 (`Authorization: Bearer <accessToken>`)
- Refresh 토큰은 SHA-256 해시만 Redis에 저장하며, `HttpOnly; Secure; SameSite=Strict; Path=/api/auth` 쿠키로 전달됩니다. 한 계정당 단일 기기 세션을 유지하며 재발급 시 원자적 Lua 스크립트로 토큰을 회전합니다.
- `JwtAuthenticationFilter`가 요청마다 현재 로그인된 기기(Redis `sid`)와 계정 상태·권한(DB)을 확인합니다. 다른 기기 로그인·로그아웃·정지·탈퇴 시 기존 Access 토큰이 즉시 401이 되고, 권한은 토큰이 아닌 DB 값을 사용합니다.

### 3) 엔드포인트 요약

| 도메인 | 메서드 / 경로 | 권한 | 설명 |
| :--- | :--- | :---: | :--- |
| **인증** | `POST /api/auth/login` | 공개 | 이메일·비밀번호 로그인 (Access 토큰 반환 + Refresh 쿠키 설정) |
| | `POST /api/auth/refresh` | 쿠키 | Refresh 쿠키 기반 Access·Refresh 토큰 회전 재발급 |
| | `POST /api/auth/logout` | 쿠키 | Redis 세션 폐기 및 Refresh 쿠키 즉시 만료 (`204 No Content`) |
| **사용자 / 분야** | `GET /api/users/me` | 로그인 | 내 계정·소속 부서·담당 업무 분야(`M1`~`M7`)·프로필 이미지 조회 |
| | `GET /api/domains` | 로그인 | 담당 업무 분야(`M1`~`M7`) 목록 및 담당 직무 설명 조회 |
| **홈 / 통계** | `GET /api/home/agent` | 로그인 | 날짜별 에이전트 브리핑(사고 분석·통계 전망·날씨 대비) 조회 |
| | `GET /api/stats/fatal-accidents` | 로그인 | 연도·누적 분기별 중대재해 사망사고 통계 조회 |
| **통합 소식** | `GET /api/contents` | 로그인 | 유형(`SIREN`·`LAW`·`NEWS`·`MOEL`)·키워드·날짜/기간별 소식 목록 조회 |
| | `GET /api/contents/calendar` | 로그인 | 월별(`YYYY-MM`) 일자당 수집 건수 달력 조회 |
| | `GET /api/contents/{contentId}/related-laws` | 로그인 | 게시글에 연결된 관련 법령·조문 목록 조회 |
| | `GET /api/contents/{contentId}/related-contents` | 로그인 | 게시글에 연결된 관련·판결 뉴스 목록 조회 |
| **소식 상세** | `GET /api/sirens/{contentId}` | 로그인 | 중대재해 사이렌 상세 조회 |
| | `GET /api/laws/{contentId}` | 로그인 | 법령 제·개정 및 입법·행정예고 상세 조회 |
| | `GET /api/news/{contentId}` | 로그인 | 산재·수사·판결 뉴스 상세 조회 |
| | `GET /api/moel-notices/{contentId}` | 로그인 | 고용노동부 보도자료·훈령·예규·고시·재해조사보고서 상세 조회 |
| **메일함** | `GET /api/users/me/mails` | 로그인 | 내 받은 리포트 메일 목록 조회 (`ALL`/`DAILY`/`CUSTOM`, 안 읽음 필터) |
| | `GET /api/users/me/mails/{notificationId}` | 로그인 | 받은 메일 상세 및 연결 리포트(S3 PDF Presigned URL 포함) 조회 |
| **관리자** | `GET /api/admin/report-mails` | `ADMIN` | 날짜별 정기 리포트 메일 발송 현황 요약 조회 |
| | `GET /api/admin/report-mails/{reportId}` | `ADMIN` | 리포트별 수신자 발송 상태(`ALL`/`SENT`/`FAILED`/`PENDING`) 내역 조회 |
| | `GET /api/admin/report-mails/{reportId}/report` | `ADMIN` | 발송 대상 리포트 상세 및 PDF 링크 열람 |

### 4) 주요 접속 주소

- **Swagger UI (로컬)**: `http://localhost:${SERVER_PORT}/api/swagger-ui.html`
- **Swagger UI (운영)**: `https://u2-3.skala-us.com/api/swagger-ui.html`
- **Health Check (Actuator)**: `http://localhost:${SERVER_PORT}/actuator/health` (`/liveness`, `/readiness`)
- **Prometheus Metrics**: `http://localhost:${SERVER_PORT}/actuator/prometheus`

---

## 5. 정기 리포트 메일 배치

실수로 로컬 개발 중 실제 메일이 발송되지 않도록 기본값은 비활성화(`MAIL_BATCH_ENABLED=false`)되어 있으며, 운영 환경(`true`)에서만 동작합니다. 다중 파드 환경에서도 Redis `ShedLock`을 통해 한 시점에 하나의 파드만 배치를 실행합니다.

1. **배치 A — 발송 대상 생성 (`ReportMailScheduler`)**
   - 매일 지정 시각(`MAIL_BATCH_REPORT_CRON`, `Asia/Seoul`)에 당일 발행된 전사(`DAILY`) 및 분야별(`CUSTOM`) 리포트를 기준으로 활성 사용자별 `notification(PENDING)` 행을 생성합니다 (`(user_id, report_id)` 유니크 인덱스로 중복 생성 방지).
2. **배치 B — 순차 발송 및 재시도 (`MailSendScheduler`)**
   - 1분 간격으로 대기(`PENDING`)·재시도(`RETRY`) 대상을 최대 50건씩 조회해 S3 PDF 준비 여부를 확인(최대 60분 대기)한 뒤 Gmail SMTP로 발송합니다.
   - 발송 실패 시 백오프 간격(`5분 → 15분 → 60분`, 최대 4회 시도)에 따라 자동 재시도하며, 파드 재시작 등으로 15분 이상 `SENDING` 상태에 머문 건은 자동으로 복구합니다.
   - 보내기 직전에 한 통씩 상태·시도 횟수와 수신자 상태를 다시 확인해, 다른 파드가 복구해 간 메일은 건너뛰고(중복 발송 방지) 그사이 정지·탈퇴한 수신자는 발송하지 않습니다(`NONE`). 발송 결과는 행 잠금 후 기록합니다.

---

## 6. CI/CD 및 배포 운영

### 1) PR 검증 ([.github/workflows/pr-check.yml](.github/workflows/pr-check.yml))
- Pull Request 생성·갱신 시 `ubuntu-latest`에서 JDK 21 환경으로 `./gradlew test bootJar --no-daemon`을 실행해 테스트 통과 및 실행 JAR 빌드 가능 여부를 검증합니다.

### 2) 운영 배포 ([.github/workflows/deploy.yml](.github/workflows/deploy.yml))
`main` 브랜치에 코드 변경이 Push되면(`**.md`, `.github/**` 변경 제외) GitHub Actions 2단계 파이프라인이 순차 실행됩니다:

1. **`test` (`ubuntu-latest`)**: JUnit 테스트 검증 후 단일 실행 `bootJar` 아티팩트 생성 (`-plain.jar` 비활성화)
2. **`build-and-deploy` (`self-hosted`)**: 아티팩트 다운로드 → AWS OIDC 인증 → `linux/amd64` Docker 이미지 빌드 및 AWS ECR(`backend-<commit-sha>`, 불변 태그) Push → EKS(`u2-3`) `deployment/spring-deploy` 이미지 교체 및 무중단 롤링 배포(`rollout status`) 검증

### 3) 컨테이너 및 런타임 설정 ([Dockerfile](Dockerfile), [logback-spring.xml](src/main/resources/logback-spring.xml))
- 비루트 전용 계정(`spring:spring`) 실행, 컨테이너 메모리 상한 대비 JVM 힙 비율(`-XX:MaxRAMPercentage=65.0`), `Asia/Seoul` 타임존 고정, Graceful Shutdown(`20s`)을 적용합니다.
- `local`·`test` 프로필에서는 가독성 좋은 콘솔 로그를, `prod` 등 서버 프로필에서는 Grafana Loki 수집용 단일 라인 JSON 로그(`LogstashEncoder`)를 출력합니다.
