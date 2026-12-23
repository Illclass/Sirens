# Sirens AI

중대재해 사이렌, 산업재해 뉴스, 고용노동부 자료와 안전보건 법령을 수집해 PostgreSQL(`pgvector`)에 저장하고, **데일리 리포트**·**담당자별 리포트(M1~M7)**·홈 AI 요약·**사고 분석 보고서**와 재해 통계 분석을 생성하는 AI·데이터 배치 서비스입니다.

## 핵심 설계 & 품질 결과

- **역할 분리**: 통계 증감·반복 패턴·전망 범위·담당 분야 배정은 코드가 계산하고, LLM은 수집된 원문과 계산 결과를 근거로 문장만 작성합니다.
- **근거 검증 작성기**: 모든 항목에 실제 조사 기록의 근거 ID(1~4개)와 원문 숫자를 코드로 대조하고, 실패 시 1회 재작성 후 재실패 항목은 제외합니다. (**429개 항목 중 근거 없는 문장·수치 0건**, 사고 분석 보고서 20건 2인 평가 **사실 정확성 5.00/5**)
- **LangGraph 조사 루프**: `plan → act → write` 구조에 계획 4단계·도구 호출 12회 한도와 동일 인자 중복 호출 차단을 적용해 비용과 실행 시간을 통제합니다. (**단위·통합 테스트 956개**)

## 주요 개선 (Before → After)

| 문제 | 개선 방법 | 결과 |
| --- | --- | --- |
| 로컬 OCR 메모리가 7.2GB까지 올라 4Gi 환경에서 OOM 발생 | `PP-OCRv5` 모바일 모델·단일 스레드로 경량화, 날짜 오류 영역만 확대 재인식 | **7.2GB → 1.4GB** (분류 100% 유지) |
| 법령 벡터 검색 상위에 정의·벌칙·서식 조문이 섞여 나옴 | 날짜·지역을 제거한 뒤 의무 문장 2~4개로 재검색, 벌칙·절차 조문 제외 | **15.3% → 86.9%** (100건 중 93건 정답 포함) |
| `'명예산업안전감독관'`이 `'예산'`으로 잘못 배정, 설비만 같은 다른 사고가 연결됨 | 더 긴 단어 안의 키워드 제외(규칙 v21), 재해유형·설비가 모두 일치할 때만 연결 | 담당 배정 **60.0% → 94.3%**, 유사 사고 **72.7% → 87.0%** |

## 시작하기

`ai/` 디렉터리에서 Python 3.11 가상환경을 만들고 [환경 설정 예시](.env.example)를 참고해 `.env`를 설정합니다.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -e .env || cp .env.example .env
```

- `DATABASE_URL`은 기존 PostgreSQL·pgvector DB를 가리킵니다. AI 처리와 임베딩에는 `OPENAI_API_KEY`가 필요합니다.
- 뉴스 검색에는 `NAVER_CLIENT_ID`와 `NAVER_CLIENT_SECRET`, 현행 법령 수집에는 `LAW_API_OC`가 필요합니다. 원본 보관이나 리포트 PDF 발행에 S3를 사용하면 `S3_BUCKET`, `AWS_REGION`, AWS 인증을 설정합니다.
- 17개 시도 기상 위험 안내에는 `KMA_SERVICE_KEY`(기상청 단기예보), 사고 그림에는 `ILLUSTRATION_BASE_URL`(그림 파일 기본 주소)을 씁니다. 비우면 그 칸만 비워 두고 나머지는 그대로 만듭니다.
- 새 DB 환경에서 자동 뉴스·법령 연결과 조사통계 적재를 사용하려면 해당 SQL을 먼저 적용합니다. [뉴스 대기열](app/db/news/siren_search.sql) · [법령 대기열](app/db/sirens/law_links.sql) · [조사통계 테이블](app/db/moel/fatal_accident_statistics.sql)

## 데일리 리포트 · 담당자별 리포트

```bash
python -B -m scripts.reports.run_daily --report-date 2026-11-27
```

발행일 전날(KST)에 게시된 자료를 사용하므로 사이렌·고용노동부 수집 배치가 끝난 뒤 실행합니다. 배정된 사이렌과 독립 사고 기사, 법령·고시 개정 문서를 심층 분석합니다. 관련 법령을 조회할 때는 리포트 발행일 기준으로 시행 중인 버전과 조문을 사용합니다. 분야 배정은 아래 설정 파일의 규칙을 따릅니다. [routing.json](app/reports/routing.json)

기본 출력 경로는 `data/reports/daily/<발행일>/`입니다. 실행이 끝나면 발행일보다 `--keep-days`일(기본 7일) 넘게 지난 날짜 폴더 중 DB 적재가 끝난 폴더를 지웁니다. 적재 전·보류·실패 폴더와 실행 중인 폴더는 남깁니다.

| 파일 | 내용 |
| --- | --- |
| `report/index.html` | **데일리 리포트**. 보고 대상일 게시물을 중대재해 뉴스(판결 포함)·사이렌·법령·고용노동부 소식 네 칸에 보여줍니다. 고용노동부 보도자료는 안전보건 소식만 싣습니다. |
| `report/M*.html` | **담당자별 리포트**. 법령·정책 변화를 '바뀐 내용 → 마감일 → 개정 영향' 순서로 보여줍니다. 주요·참고 항목이 있는 분야만 만듭니다. |
| `evidence.json`, `analyses.json`, `report/reports.json`, `home_summary.json`, `run.json` | 수집 근거, 심층 분석 결과, 리포트 데이터, 홈 AI 요약, 단계별 실행 기록입니다. |
| `pdf/index.pdf`, `pdf/M*.pdf` | PDF 생성 옵션을 사용하면 출력되는 데일리 리포트와 담당자별 리포트입니다. |

- `--no-analysis`로 심층 분석과 최근 동향 생성을 건너뜁니다. 같은 날짜로 재실행하면 완료된 결과를 재사용하고 미완료 분석을 재시도합니다. 분석이 복구되면 저장된 초안으로 HTML을 갱신합니다.
- `--pdf`는 로컬 PDF를 생성합니다. Chrome 또는 Chromium이 필요하며, `REPORT_CHROME_PATH`로 실행 파일을 지정할 수 있습니다. 배치 이미지에는 Chromium과 한글 폰트가 포함됩니다. 담당자별 리포트는 기본 쪽수 제한 없이 출력합니다.
- `--store`는 데일리 리포트(`DAILY`)와 리포트가 있는 분야의 담당자별 리포트(`CUSTOM`), 인용 근거와 분야 배정을 DB에 저장합니다. 분야 행이 없는 날은 화면에서 '오늘 리포트 없음'으로 처리합니다. 요청한 분석이나 최근 동향이 미완료면 적재를 보류합니다. 같은 날짜의 본문과 근거가 바뀌면 DB를 갱신합니다. 적재 결과는 다음 리포트의 최근 동향 생성에 쓰입니다.
- `--store --publish-pdf`는 PDF를 생성해 S3에 올리고 `report.pdf_key`에 객체 키를 저장합니다. `REPORT_PUBLISH_PDF=1`이면 `--store` 실행 시 발행하고, `--no-publish-pdf`로 해당 실행의 발행을 끌 수 있습니다. PDF 발행이 실패하면 본문은 적재하고 실행은 종료 코드 `1`을 반환합니다.

## 수집·적재

아래 모듈은 `python -B -m <모듈>`로 실행합니다. 세부 옵션은 각 명령의 `--help`를 참고하세요.

| 대상 | 실행 모듈 |
| --- | --- |
| KOSHA 사이렌 | `scripts.sirens.run` |
| 기존 사이렌의 법령 연결 보완 | `scripts.sirens.link_laws --backfill` |
| 기존 사이렌 조문 연결을 현재 방식으로 다시 만들기 | `scripts.sirens.link_laws --relink --limit 20`(시험, DB 변경 없음) / `--relink --apply` |
| 독립 중대재해 뉴스 | `scripts.news.collect --save --days 3` |
| 송치·기소·판결 뉴스 | `scripts.news.collect --save --verdicts --days 7 --max-pages 2` |
| 고용노동부 수집 배치 전체 | `scripts.moel.run` |
| 고용노동부 보도자료 | `scripts.moel.press.run` |
| 최근 제·개정 법령 / 입법·행정예고 | `scripts.moel.revision.run` / `scripts.moel.lawmaking.run` |
| 훈령·예규·고시 / 재해조사보고서 | `scripts.moel.instruction.run` / `scripts.moel.investigation.run pipeline` |
| 중대재해 조사통계 | `scripts.moel.fatal_accident_statistics.run final 2025 --load` |
| 국가법령정보센터 현행 법령 원문 | `scripts.laws.run` |

사이렌을 처음 수집할 때는 `python -B -m scripts.checks.local_ocr --prepare-models`로 로컬 OCR 모델을 준비합니다. 사이렌 배치는 신규 사고를 적재한 뒤 관련 법령과 검증 기사를 연결하고, 최근 3일의 독립 뉴스와 최근 7일의 판결·수사 뉴스를 확인합니다. OCR 구조화·뉴스 처리·리포트는 `gpt-6-luna`, 신규 임베딩은 `text-embedding-3-small`(1,536차원)을 사용합니다.

최근 제·개정 법령, 입법·행정예고, 훈령·예규·고시 게시판은 기본 100건을 최초 수집 기준선으로 기록합니다. 이후 증분 수집에서는 기준선보다 오래된 글을 건너뜁니다. 훈령·예규·고시 첨부에서 PDF·HWPX·HWP 본문과 XLSX 셀 내용을 추출해 청킹·임베딩하고 DB에 적재합니다.

판결 뉴스는 같은 사건 보도를 한 건만 남기고, 기사에 다시 적힌 원래 사고(날짜·지역·재해유형)로 사이렌과 독립 사고 기사에 `VERDICT_NEWS` 관계로 연결합니다. 1심 이상 판결은 M1 담당자별 리포트의 '판결' 섹션에, 송치·기소·구형은 데일리 리포트에만 나오고, 사고 분석 보고서는 유사 사고에 연결된 처분을 함께 봅니다. 사고·중대재해 대응 소식은 모든 담당자의 공통 업무라 담당자별 리포트가 아니라 데일리 리포트에 싣습니다. [배정 규칙](docs/02-routing-rules.md)

## 홈 AI 요약

리포트 생성 단계에서 데일리 리포트 네 칸의 건수, 오늘의 인사이트와 에이전트 화면용 큰 문장(`digest`), 오늘의 이슈 1건(사고·처벌이 모두 A등급이면 2건, 없으면 의견 마감 3일 이내 예고), 분야별 소식 요약(`section_summaries`)을 만들어 `DAILY` 본문에 `HOME_SUMMARY` 블록으로 저장합니다. 날씨는 백엔드가 특보를 따로 받지 않고, 배치가 새벽 기상청 단기예보로 만든 `AGENT_WEATHER` 블록 하나를 홈·에이전트 화면이 함께 씁니다.

## 사고 분석 보고서 · 재해 통계 분석 (에이전트 모드)

홈의 에이전트 모드에서 보여 줄 **사고 분석 보고서**와 재해 통계 분석입니다. 배치가 미리 만들고 화면은 작성되는 것처럼 재생합니다. 숫자와 판정은 코드가 계산하고, 모델은 근거로만 문장을 쓰며 문장마다 근거·수치 검사를 받습니다. 일일 배치(`run_daily` 3-2단계)가 그날 신규 사이렌 사고마다 사고 분석 보고서를 만들어 `DAILY` 본문의 `AGENT_CASES`·`AGENT_OVERVIEW`·`AGENT_WEATHER` 블록으로 저장합니다. 새 사고가 없는 날은 직전 묶음을, 통계 값과 분기가 그대로면 직전 통계 분석을 다시 싣습니다. [에이전트 브리핑 설계서](docs/07-agent-briefing.md) · [백엔드 명세](docs/08-agent-briefing-backend.md)

| 내용 | 모듈 |
| --- | --- |
| 공식 사고사망 통계 계산(분기 값·증감·계절성·전망·사고당 사망) | `app/reports/agent/statistics.py` |
| 신규 사이렌 사고를 유형별로 묶은 보고서 대상, 사이렌↔공식 유형 매핑 | `app/reports/agent/cases.py` |
| 공개 사이렌·재해조사보고서 패턴과 코드 판정 | `app/reports/agent/patterns.py` |
| 사고 분석 보고서(핵심 발견, 비슷한 사고의 경위, 예방, 적용 법령, 챙길 일, 통계) | `app/reports/agent/generation.py` |
| 재해 통계와 전망(그래프용 숫자 + 올해 흐름·눈에 띄는 변화·다가오는 분기·전망 분석) | `app/reports/agent/overview.py` |
| 일일 배치용 묶음 만들기·재사용, `DAILY` 본문 블록, 큰 제목 강조 구절 | `app/reports/agent/briefing.py` |
| 날씨별 대비(오늘 예보 판정·묶음·계절·다가오는 항목) | `app/reports/agent/weather.py` |
| 사고 그림 고르기(44장) | `app/reports/agent/illustrations.py` |
| 홈 분야별 소식 요약 | `app/reports/home/sections.py` |
| 담당자별 리포트 보도자료·판결 업무 영향 에이전트 | `app/agents/document_impact.py` |

조사 에이전트 한 건만 따로 돌려 보려면 `python -B -m scripts.agents.run {incident,news,law,press,verdict} ... --output <새 JSON 경로>`를 씁니다. DB는 읽기 전용으로 엽니다.

## 코드 구조

| 폴더 | 역할 |
| --- | --- |
| `app/collectors/` | 원문 수집(KOSHA 사이렌, 고용노동부 게시판, 네이버 뉴스, 기상청 예보) |
| `app/documents/` | 첨부 문서 본문 추출(PDF·HWPX·HWP·XLSX)과 청킹 |
| `app/ocr/`, `app/sirens/` | 사이렌 카드 OCR, 모델 구조화, 분류·이미지 보관 |
| `app/news/` | 뉴스 기사 판별·검증·요약, 판결 기사 처리 |
| `app/db/` | 출처별 DB 읽기·쓰기(`sirens`, `moel`, `news`) |
| `app/storage/` | S3 원본 보관(사이렌 이미지, 고용노동부 첨부, 법령 원문) |
| `app/agents/` | LangGraph 조사 에이전트(사고·법령·보도자료·판결 분석)와 조사 기록 |
| `app/reports/daily/` | 데일리 리포트·담당자별 리포트 본체: 근거 수집 → 초안 → 심층 분석 붙이기 → DB 적재 |
| `app/reports/render/` | 데일리 리포트·담당자별 리포트 HTML과 CSS·로고·폰트 |
| `app/reports/home/` | 홈 AI 요약(`HOME_SUMMARY` 블록) |
| `app/reports/agent/` | 사고 분석 보고서·재해 통계 분석(`AGENT_CASES`·`AGENT_OVERVIEW`·`AGENT_WEATHER` 블록) |
| `app/reports/routing.json` | 분야 배정 규칙 |
| `scripts/` | 실행 명령(수집·리포트·에이전트 단독 실행·NFR-01 품질 평가) |
| `app/*.py` | 공통: 프로젝트 경로(`paths`), 배치 로그(`logging_config`), OpenAI 모델·임베딩(`openai_models`, `embeddings`), 법령 색인 검증(`law_index`) |

`evidence.py`가 두 곳에 있습니다. `app/reports/daily/evidence.py`는 리포트에 쓸 전날 자료를 모으고, `app/agents/evidence.py`는 에이전트가 도구로 찾은 근거와 호출 기록을 담습니다.

## 배포

`main`에 배포 대상 변경을 푸시하면 GitHub Actions가 테스트를 실행한 뒤 변경된 이미지를 ECR에 푸시하고 EKS `u2-3` 네임스페이스에 반영합니다. 워크플로를 수동 실행하면 배치를 빌드합니다. [배포 워크플로](.github/workflows/deploy.yml)

- 배치 이미지(`Dockerfile`)는 `sirens-batch-cron`, `moel-batch-cron`, `daily-report-cron`에 배포합니다(`daily-report-cron`이 없는 클러스터에서는 건너뜁니다).
- CronJob이 부르는 실행 명령(`scripts.sirens.run`, `scripts.moel.run`, `scripts.reports.run_daily`)과 데이터 경로(`data/sirens/*`, `data/moel`)는 `../infra` 설정과 맞물려 있어, 바꾸려면 인프라 설정도 함께 고쳐야 합니다.

설계·검증 산출물은 [산출물 문서](docs/README.md), 수집 상태와 로컬 산출물은 [데이터 안내](data/README.md)에 있습니다.

## 테스트

```bash
python -m pip install -r requirements.txt
python -B -m tests
```

테스트는 외부 API와 실제 DB 연결을 차단합니다. 실제 DB에 임시 스키마를 만들어 적재를 확인하는 격리 DB 테스트는 따로 실행합니다. [테스트 보고서](docs/06-test-report.md)

```bash
RUN_ISOLATED_DB_TESTS=1 python -B -m unittest tests.integration.test_source_storage -v
```

AI 결과 품질(NFR-01)은 평가 스크립트로 확인합니다. `prepare`가 DB를 읽기만 해서 정답 세트 양식과 시스템 출력을 만들고, 정답 세트를 채운 뒤 `score`로 채점합니다.

```bash
python -B -m scripts.eval.nfr01 prepare --out data/eval/nfr01
python -B -m scripts.eval.nfr01 score --dir data/eval/nfr01
```
