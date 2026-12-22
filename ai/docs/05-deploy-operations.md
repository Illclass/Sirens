# 배포·운영 가이드

AI 배치(수집·적재·리포트)를 서버(AWS EKS)에 배포하고 운영하는 방법, 인프라에 요청할 항목을 정리합니다. 리포트 조회는 백엔드(Spring)가 DB에서 직접 읽습니다.

## 1. 배포 구조

```
GitHub(main 푸시) ─▶ GitHub Actions
                      ├─ test: 외부 연결 차단 단위 테스트 (GitHub 러너)
                      └─ build-and-deploy (Self-hosted 러너, test 통과 후)
                           ├─ Docker 이미지 빌드 → ECR  teams/u2-3/app:ai-<커밋>
                           └─ EKS 네임스페이스 u2-3
                                ├─ cronjob/sirens-batch-cron   (사이렌 배치)
                                ├─ cronjob/moel-batch-cron     (고용노동부 배치)
                                └─ cronjob/daily-report-cron   (일일 리포트, 있을 때만 교체)
```

- **이미지 하나로 모두 실행:** 모든 배치가 같은 이미지(`Dockerfile`)를 쓰고 실행 명령만 다릅니다. 이미지 기본 명령은 사이렌 배치(`python -B -m scripts.sirens.run --upload-images`)입니다.
- **워크플로:** `.github/workflows/deploy.yml`은 `main` 푸시 또는 수동 실행 때 돕니다(`.md`·`.github` 변경만 있으면 건너뜀). `pr-check.yml`은 PR마다 단위 테스트를 돌립니다.
- **배포 안전장치:**
  - 연속 머지 때 빌드·배포가 겹치지 않도록 순차 실행합니다(`concurrency: deploy-ai`).
  - 러너는 임시 kubeconfig를 쓰고 끝나면 지웁니다.
  - `daily-report-cron`이 아직 없으면 그 교체만 건너뜁니다.
- **이미지 구성:** Python 3.11 slim, CPU 전용 torch, PP-OCRv5 모델을 미리 받아 둔 레이어, 비루트 사용자(`appuser`), 시간대 `Asia/Seoul`입니다.

## 2. 실행 단위

| 이름 | 종류 | 실행 명령 | 하는 일 |
|---|---|---|---|
| `sirens-batch-cron` | CronJob | (기본 명령) `python -B -m scripts.sirens.run --upload-images` | 사이렌 수집·OCR·적재 → 법령 연결 → 관련 뉴스 → 독립 사고 뉴스(3일) → 판결 뉴스(7일) |
| `moel-batch-cron` | CronJob | 인프라 설정 | 고용노동부 보도자료·제개정·입법예고·훈령·재해조사보고서 수집·적재 |
| (요청) 일일 리포트 | CronJob | `python -B -m scripts.reports.run_daily --report-date <오늘> --store` | 근거 수집·분석·리포트 생성·DB 적재 |

- **동시 실행 방지:** 크론잡은 `concurrencyPolicy: Forbid`를 씁니다. 같은 배치가 겹치지 않도록 파일 잠금과 PostgreSQL 세션 잠금도 함께 씁니다.
- **실행 순서:** 일일 리포트는 사이렌·MOEL 배치가 끝난 뒤 실행해야 전날 자료가 모두 들어갑니다.

## 3. 환경 변수

| 이름 | 쓰는 곳 | 필수 |
|---|---|---|
| `DATABASE_URL` | 전체(PostgreSQL·pgvector) | 예 |
| `OPENAI_API_KEY` | OCR 구조화, 뉴스 판정, 리포트·분석, 임베딩 | 배치·리포트 |
| `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | 뉴스 검색 | 사이렌 배치 |
| `LAW_API_OC` | 현행 법령 원문 수집 | 법령 수집 |
| `KMA_SERVICE_KEY` | 기상청 단기예보(홈·에이전트 화면 오늘 날씨). 없으면 그 칸만 비움 | 일일 리포트 |
| `ILLUSTRATION_BASE_URL` | 에이전트 사고 그림 기본 주소(S3/CloudFront `illustrations/`). 없으면 그림 없이 동작 | 일일 리포트 |
| `LOG_FORMAT` | `json`이면 배치 로그를 한 줄 JSON 요약으로(원문·ID 없이) | 선택 |
| `S3_BUCKET`, `AWS_REGION`(+ AWS 인증) | 원본 S3 보관·서명 URL | 업로드 모드 |
| `OCR_MODEL_DIR` | OCR 모델 경로(이미지에 설정됨) | 이미지 기본값 |
| `REPORT_CHROME_PATH` | PDF 인쇄용 크롬 경로 | PDF 출력 시 |
| `REPORT_SIREN_URL_TEMPLATE` | 리포트의 사이렌 상세 링크 규칙(`{siren_id}` 포함) | 선택 |

로컬은 프로젝트 `.env`([예시](../.env.example))를, 서버는 쿠버네티스 시크릿을 씁니다.

## 4. 인프라 요청 항목

| 항목 | 내용 |
|---|---|
| 일일 리포트 CronJob | 매일 사이렌·MOEL 배치 이후(05:15 이후 권장, 기상청 05시 예보 반영), `run_daily --report-date <오늘> --store`(끝나면 7일 넘게 지난 적재 완료 날짜 폴더 삭제, `--keep-days`로 조정), `DATABASE_URL`·`OPENAI_API_KEY`·`KMA_SERVICE_KEY`·`ILLUSTRATION_BASE_URL` |
| 지난 날짜 재실행 | 같은 명령을 `--report-date`만 바꿔 날짜 순서대로 한 번씩(같은 날짜는 갱신). 반복문 한 번으로 여러 날을 이어 돌릴 수 있음. 지난 날짜는 오늘 예보 없이 계절 카드만 |
| PDF 출력(선택) | 이미지에 chromium 설치 또는 `REPORT_CHROME_PATH` 지정. 없으면 PDF 단계만 건너뜀 |
| 비용·시간 | 사이렌 배치에 판결 뉴스 수집이 추가돼 네이버 검색 약 10회와 판결 기사당 모델 호출 1회가 늘어남 |

## 5. 처음 설정 (새 DB)
새 DB에서 자동 뉴스·법령 연결과 조사통계를 쓰려면 아래 SQL을 먼저 적용합니다.
- 뉴스 검색 대기열: `app/db/news/siren_search.sql`
- 사이렌 법령 연결 대기열: `app/db/sirens/law_links.sql`
- 조사통계 테이블: `app/db/moel/fatal_accident_statistics.sql`

## 6. 배포 후 확인 순서
1. GitHub Actions의 test·build-and-deploy 성공과 새 이미지 태그(`ai-<커밋>`)를 확인합니다.
2. 사이렌 배치 실행 요약에서 `status`, `news`, `standalone_news`, `verdict_news` 상태를 확인합니다.
3. 일일 리포트 실행 폴더의 `run.json`에서 단계별 상태와 `store` 결과(`stored`·`updated`)를 확인합니다.
4. 백엔드 화면(또는 DB `report` 테이블)에서 그날 `DAILY` 1건과 리포트가 있는 분야의 `CUSTOM` 행을 확인합니다. 분야 행이 없는 날은 '오늘 리포트 없음'이 정상입니다.
5. Loki의 일일 리포트 완료 로그(`job=daily-report`)에서 새 기능 필드를 확인합니다.

### 일일 리포트 완료 로그의 새 기능 필드
완료 메시지는 `일일 리포트 배치 완료 (date=…, status=…, store=…, agent=…, pdf=…, publish=…, …s)`이고, `steps`에 단계별 필드가 붙습니다. 원문 오류·사이렌 ID·기사 제목은 남기지 않고, 정해진 값과 건수만 남깁니다.

| 단계 | 필드 | 값 |
|---|---|---|
| `agent_briefing` | `status` | `done`·`reused`·`failed`·`skipped`(DB 없음) |
| | `new_cases`, `cases` | 그날 새 사이렌 수, 블록에 실린 사고 보고서 수 |
| | `sources` | `cases`·`overview`·`weather`마다 `new`(새로 씀)·`same_day`·`previous`(직전 재사용)·`expired`(7일 지나 안 실음)·`none` |
| | `errors`, `error_types` | 실패 건수와 예외 유형(예: `APITimeoutError`). 대상별 원문은 run.json `error_details`에만 |
| | `archive_notes` | 아카이빙 핵심 분석용 세 줄 요약을 만든 사고 수 |
| | `weather_today` | `ok`(기상청 예보 받음)·`failed`(17개 시도 모두 실패)·`skipped`(키 없음·과거 날짜)·`previous`(날씨 블록을 못 만들어 직전 블록을 다시 실음)·`none` |
| | `weather_checked`, `weather_flagged`, `weather_hazards` | 예보를 받은 시도 수, 대비 항목이 있는 시도 수, 걸린 항목 코드(`heavy_snow`·`cold` 등) |
| | `weather_error_type` | 기상청 조회 실패 유형(예: `JSONDecodeError`는 대개 인코딩 키 입력) |
| `home_summary` | `insight` | 오늘의 인사이트 종류: `weekly_rise`·`cluster`·`link`·`penalty`·`season`·`none` |
| `store` | `archive_notes` | 실제로 채운 사이렌 `content.analysis` 수(이미 있으면 채우지 않음) |

경고 로그: `경고: 에이전트 브리핑 일부를 만들지 못했습니다.`(+`error_type`), `경고: 오늘 기상청 예보를 받지 못했습니다.`(+`error_type`).

보도자료 과거 수집(`scripts.moel.press.run --since 날짜`)은 MOEL 로그의 `press` 요약에 `since`가 붙습니다.

## 7. 장애 대응

| 증상 | 확인할 것 |
|---|---|
| 배치가 `partial`로 끝남 | 실행 요약의 단계별 `errors`. 성공한 사고는 이미 적재됐고 실패분은 다음 실행에서 재시도 |
| 리포트 DB 적재가 보류됨 | `run.json`의 분석·최근 동향 오류. 같은 날짜로 다시 실행하면 실패한 분석만 재시도 |
| 리포트가 화면에 없음 | 해당 날짜 `run_daily --store` 실행 여부와 `run.json`의 `store` 결과 |
| 모델 호출이 429 `insufficient_quota` | OpenAI 조직의 선불 잔액. 사내 잔액 사이트와 다를 수 있어 조직·프로젝트·요청 ID로 관리자에게 확인 |
| 배포 단계 실패 | 러너의 AWS 역할(OIDC)과 크론잡 이름 |
| 에이전트 날씨 `weather_today=failed` | `KMA_SERVICE_KEY`가 디코딩 키인지(인코딩 키면 `JSONDecodeError`), 공공데이터포털 활용신청 승인 여부 |
| 에이전트 `sources.cases=expired`가 며칠째 | 사이렌 수집 배치가 멈췄는지(새 사이렌이 7일 넘게 없음) |
