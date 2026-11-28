# 배포·운영 가이드

AI 배치(수집·적재·리포트)와 조회 API를 서버(AWS EKS)에 배포하고 운영하는 방법, 인프라에 요청할 항목을 정리합니다.

## 1. 배포 구조

```
GitHub(main 푸시) ─▶ GitHub Actions
                      ├─ test: 외부 연결 차단 단위 테스트 (GitHub 러너)
                      └─ build-and-deploy (Self-hosted 러너, test 통과 후)
                           ├─ Docker 이미지 빌드 → ECR  teams/u2-3/app:ai-<커밋>
                           └─ EKS 네임스페이스 u2-3
                                ├─ cronjob/sirens-batch-cron   (사이렌 배치)
                                ├─ cronjob/moel-batch-cron     (고용노동부 배치)
                                └─ deployment/ai-api           (조회 API, 있을 때만 교체)
```

- **이미지 하나로 모두 실행:** 배치와 API가 같은 이미지(`Dockerfile`)를 쓰고 실행 명령만 다릅니다. 이미지 기본 명령은 사이렌 배치(`python -B -m scripts.sirens.run --upload-images`)입니다.
- **워크플로:** `.github/workflows/deploy.yml`은 `main` 푸시 또는 수동 실행 때 돕니다(`.md`·`.github` 변경만 있으면 건너뜀). `pr-check.yml`은 PR마다 단위 테스트를 돌립니다.
- **배포 안전장치:**
  - 연속 머지 때 빌드·배포가 겹치지 않도록 순차 실행합니다(`concurrency: deploy-ai`).
  - 러너는 임시 kubeconfig를 쓰고 끝나면 지웁니다.
  - `deployment/ai-api`가 아직 없으면 그 교체만 건너뜁니다.
- **이미지 구성:** Python 3.11 slim, CPU 전용 torch, PP-OCRv5 모델을 미리 받아 둔 레이어, 비루트 사용자(`appuser`), 시간대 `Asia/Seoul`입니다.

## 2. 실행 단위

| 이름 | 종류 | 실행 명령 | 하는 일 |
|---|---|---|---|
| `sirens-batch-cron` | CronJob | (기본 명령) `python -B -m scripts.sirens.run --upload-images` | 사이렌 수집·OCR·적재 → 법령 연결 → 관련 뉴스 → 독립 사고 뉴스(3일) → 판결 뉴스(7일) |
| `moel-batch-cron` | CronJob | 인프라 설정 | 고용노동부 보도자료·제개정·입법예고·훈령·재해조사보고서 수집·적재 |
| (요청) 일일 리포트 | CronJob | `python -B -m scripts.reports.run_daily --report-date <오늘> --store` | 근거 수집·분석·리포트 생성·DB 적재 |
| (요청) `ai-api` | Deployment | `uvicorn app.api.main:app --host 0.0.0.0 --port 8000` | 리포트 조회 API |

- **동시 실행 방지:** 크론잡은 `concurrencyPolicy: Forbid`를 씁니다. 같은 배치가 겹치지 않도록 파일 잠금과 PostgreSQL 세션 잠금도 함께 씁니다.
- **실행 순서:** 일일 리포트는 사이렌·MOEL 배치가 끝난 뒤 실행해야 전날 자료가 모두 들어갑니다.

## 3. 환경 변수

| 이름 | 쓰는 곳 | 필수 |
|---|---|---|
| `DATABASE_URL` | 전체(PostgreSQL·pgvector) | 예 |
| `OPENAI_API_KEY` | OCR 구조화, 뉴스 판정, 리포트·분석, 임베딩 | 배치·리포트 |
| `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` | 뉴스 검색 | 사이렌 배치 |
| `LAW_API_OC` | 현행 법령 원문 수집 | 법령 수집 |
| `S3_BUCKET`, `AWS_REGION`(+ AWS 인증) | 원본 S3 보관·서명 URL | 업로드 모드 |
| `OCR_MODEL_DIR` | OCR 모델 경로(이미지에 설정됨) | 이미지 기본값 |
| `REPORT_CHROME_PATH` | PDF 인쇄용 크롬 경로 | PDF 출력 시 |
| `REPORT_SIREN_URL_TEMPLATE` | 리포트의 사이렌 상세 링크 규칙(`{siren_id}` 포함) | 선택 |

로컬은 프로젝트 `.env`([예시](../.env.example))를, 서버는 쿠버네티스 시크릿을 씁니다. API는 `DATABASE_URL`만 있으면 됩니다.

## 4. 인프라 요청 항목

| 항목 | 내용 |
|---|---|
| 조회 API Deployment | 네임스페이스 `u2-3`, 이름·컨테이너 `ai-api`, 위 실행 명령, 포트 8000 |
| 조회 API Service | 클러스터 내부 전용(인증 없음, 외부 공개 금지) |
| 헬스체크 | livenessProbe `GET /health`, readinessProbe `GET /health/db` |
| 일일 리포트 CronJob | 매일 사이렌·MOEL 배치 이후, `run_daily --report-date <오늘> --store`, `DATABASE_URL`·`OPENAI_API_KEY` |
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
4. API로 서버 DB를 확인합니다.
   ```bash
   curl http://ai-api.u2-3:8000/health/db
   curl http://ai-api.u2-3:8000/reports/daily
   ```

## 7. 장애 대응

| 증상 | 확인할 것 |
|---|---|
| 배치가 `partial`로 끝남 | 실행 요약의 단계별 `errors`. 성공한 사고는 이미 적재됐고 실패분은 다음 실행에서 재시도 |
| 리포트 DB 적재가 보류됨 | `run.json`의 분석·최근 동향 오류. 같은 날짜로 다시 실행하면 실패한 분석만 재시도 |
| `/health/db`가 503 | `DATABASE_URL` 시크릿과 DB 네트워크 |
| `/reports/daily`가 404 | 해당 날짜 `run_daily --store` 실행 여부 |
| 배포 단계 실패 | 러너의 AWS 역할(OIDC)과 크론잡·Deployment 이름 |
