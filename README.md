# SafeSiren AI

중대재해 사이렌, 산업재해 뉴스, 고용노동부 자료와 안전보건 법령을 수집해 PostgreSQL에 저장합니다. 수집한 근거로 M1~M7 담당 분야별 일일 리포트와 전사 종합 리포트를 만듭니다.

## 시작하기

프로젝트 루트에서 Python 3.11 가상환경을 만들고 [환경 설정 예시](.env.example)를 참고해 `.env`를 설정합니다.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -e .env || cp .env.example .env
```

- 공통 설정은 `DATABASE_URL`(기존 PostgreSQL·pgvector)과 `OPENAI_API_KEY`입니다.
- 뉴스 검색에는 `NAVER_CLIENT_ID`와 `NAVER_CLIENT_SECRET`, 현행 법령 수집에는 `LAW_API_OC`가 필요합니다. 원본을 S3에 보관하는 배치는 버킷·리전·AWS 인증도 설정합니다.
- 새 DB 환경에서 자동 뉴스·법령 연결과 조사통계 적재를 사용하려면 해당 SQL을 먼저 적용합니다. [뉴스 대기열](app/db/news/siren_search.sql) · [법령 대기열](app/db/sirens/law_links.sql) · [조사통계 테이블](app/db/moel/fatal_accident_statistics.sql)

## 일일 리포트

```bash
python -B -m scripts.reports.run_daily --report-date 2026-11-27
```

발행일 전날(KST)의 게시 자료를 조회해 근거 수집 → 사고·법령 심층 분석 → M1~M7 및 전사 종합 리포트 생성을 실행합니다. 배정 규칙은 [routing.json](app/reports/routing.json)에 있습니다. 결과는 `data/reports/daily/<발행일>/`의 `report/index.html`에서 열 수 있고, 근거·분석 JSON과 단계별 실행 기록도 같은 날짜 폴더에 남습니다.

- `--no-analysis`로 심층 분석을 건너뜁니다. 기본 실행을 다시 돌리면 완료된 결과를 재사용하고, 전부 실패했던 분석은 재시도합니다. 분석이 복구되면 저장된 초안으로 HTML을 갱신합니다.
- 영역별 HTML과 PDF는 기본 쪽수 제한 없이 출력합니다. `--pdf`로 PDF를 함께 출력합니다. Chrome 또는 Chromium이 필요하며, 경로는 `REPORT_CHROME_PATH`로 지정할 수 있습니다.
- `--store`로 리포트·인용 근거·분야 배정을 DB에 저장합니다. 전사 DAILY와 분야별 CUSTOM을 저장하며, 같은 날짜를 재실행하면 바뀐 본문과 근거를 갱신합니다. 분석이나 최근 동향 생성에 실패하면 DB 적재를 보류합니다. 저장된 리포트는 다음 분석의 과거 기록과 최근 동향에 쓰입니다.

## 조회 API

```bash
uvicorn app.api.main:app --host 0.0.0.0 --port 8000 --proxy-headers
```

DB에 저장된 리포트를 읽기만 하는 FastAPI 앱입니다. `/ai/docs`에서 경로·응답 예시를 확인하고 호출할 수 있습니다.

- `GET /ai/health`(프로세스 확인), `GET /ai/health/db`(DB 확인, 실패 시 503)
- `GET /ai/reports/daily?date=`: 전사 DAILY 요약·분야별 항목 수·최근 동향. `date`를 생략하면 가장 최근 리포트입니다.
- `GET /ai/reports/daily/{date}/{M1~M7}`: 분야별 CUSTOM 리포트. 분야별 행이 없는 이전 날짜는 DAILY에서 그 분야만 고릅니다.
- 배포는 OCR·torch를 제외한 경량 이미지(`Dockerfile.api`, `requirements-api.txt`)로 빌드해 `u2-3` 네임스페이스의 Deployment `fastapi-deploy`(컨테이너 `fastapi`, Service `fastapi-svc:8000`, livenessProbe `/ai/health`, readinessProbe `/ai/health/db`, `DATABASE_URL` 시크릿)로 띄웁니다. `deploy.yml`은 `deployment/fastapi-deploy`가 있을 때만 이미지를 교체하고 롤아웃 완료까지 확인합니다. 별도 인증이 없으므로 Ingress IP 화이트리스트 또는 클러스터 내부에서만 접근합니다.

## 수집·적재

아래 모듈은 `python -B -m <모듈>`로 실행합니다. 세부 옵션은 각 명령의 `--help`를 참고하세요.

| 대상 | 실행 모듈 |
| --- | --- |
| KOSHA 사이렌 | `scripts.sirens.run` |
| 독립 중대재해 뉴스 | `scripts.news.collect --save --days 3` |
| 송치·기소·판결 뉴스 | `scripts.news.collect --save --verdicts --days 7 --max-pages 2` |
| 고용노동부 보도자료 | `scripts.moel.press.run` |
| 최근 제·개정 법령 / 입법·행정예고 | `scripts.moel.revision.run` / `scripts.moel.lawmaking.run` |
| 훈령·예규·고시 / 재해조사보고서 | `scripts.moel.instruction.run` / `scripts.moel.investigation.run pipeline` |
| 중대재해 조사통계 | `scripts.moel.fatal_accident_statistics.run final 2025 --load` |
| 국가법령정보센터 현행 법령 원문 | `scripts.laws.run` |

사이렌을 처음 수집할 때는 `python -B -m scripts.checks.local_ocr --prepare-models`로 로컬 OCR 모델을 준비합니다. 사이렌 배치는 신규 사고를 적재한 뒤 관련 법령과 검증 기사를 연결하고, 최근 3일의 독립 뉴스를 확인합니다. OCR 구조화·뉴스 처리·리포트는 `gpt-6-luna`, 신규 임베딩은 `text-embedding-3-small`(1,536차원)을 사용합니다.

판결 뉴스는 같은 사건 보도를 한 건만 남기고, 기사에 다시 적힌 원래 사고(날짜·지역·재해유형)로 사이렌과 독립 사고 기사에 `VERDICT_NEWS` 관계로 연결합니다. 리포트에서는 '판결·수사' 섹션에 1심 이상은 M1 주 담당·M2 참조, 송치·기소·구형은 M1 참조로 나오고, 사고 심층 분석은 유사 사고에 연결된 처분을 함께 봅니다.

설계·검증 산출물(데이터 수집·배정 규칙·AI 분석·리포트·API·배포·테스트)은 [산출물 문서](docs/README.md)에 있습니다.

수집 상태와 로컬 산출물은 [데이터 안내](data/README.md), 배정·분석·렌더링은 [리포트 코드](app/reports), 수집 배치 배포는 [GitHub Actions](.github/workflows/deploy.yml)에서 확인할 수 있습니다.

## 테스트

```bash
python -B -m tests
```

테스트는 외부 API와 실제 DB 연결을 차단합니다.
