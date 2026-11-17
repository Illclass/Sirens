# Sirens — 중대재해 사이렌 적재 파이프라인

KOSHA 사이렌 이미지를 수집하고 로컬 한국어 PaddleOCR PP-OCRv5로 읽은 뒤, GPT-4o-mini로 구조화하고 BGE-M3 임베딩과 함께 PostgreSQL에 저장합니다. OCR·임베딩은 로컬 모델을 사용하고 GPT 구조화는 OpenAI API를 호출합니다.

## 폴더 구조

```text
Sirens/
├── app/
│   ├── paths.py                  # 프로젝트·데이터·환경설정 경로
│   ├── collectors/               # KOSHA 수집·중복 조회·수집 상태
│   ├── ocr/                      # 로컬 OCR·영역/날짜 검증·GPT·JSON 저장
│   │   ├── facts.py              # 지역·기인물과 본문 근거 검증
│   │   └── records.py            # 기존 필드를 보존하는 공통 JSON 형식
│   ├── rag/                      # 법령·뉴스·사이렌 검색 초안 보존
│   └── db/                       # 변환·신규 적재·원문/첨부 연결·스키마 검사
│       └── loader.py             # 임베딩 CLI가 사용하는 JSON 로더
├── scripts/
│   ├── laws/                     # 법령 수집·청킹·비교·임베딩 초안
│   ├── evaluation/               # 기존 평가 코드 보존
│   ├── sirens/
│   │   ├── run.py                # 수집 → OCR/GPT → 임베딩 → DB 적재
│   │   ├── collect.py            # 수집만 실행
│   │   ├── embed.py              # 임베딩 함수·신규 JSON 임베딩 CLI
│   │   ├── migrate.py            # 기존 DB를 보존하는 스키마 변경·연결
│   │   ├── enrich.py             # 기존 JSON·DB의 빈 지역·기인물 보충
│   │   └── normalize_json.py     # 기존 JSON 백업·공통 형식 보충
│   └── checks/local_ocr.py        # OCR 모델 준비·단건 OCR 실행
├── sql/
│   ├── schema.sql                # 신규 DB용 전체 ERD
│   └── migrations/               # 기존 DB에 적용할 추가 SQL
├── tests/                        # 현재 사이렌 코드의 오프라인 테스트·표본
├── data/                         # 실행 데이터 (기준 JSON만 Git 포함)
│   ├── models/ocr/                # PP-OCRv5 가중치
│   └── sirens/
│       ├── all_accidents.json    # 기존 890건·UUID·출처 중복 기준
│       ├── collection/           # 수집 상태·잠금
│       ├── downloaded_cards/     # 원본 이미지
│       ├── raw_local/            # 로컬 OCR 캐시
│       └── structured/           # 개별 최종 JSON
├── archive/                      # 로컬 보관 전용, Git 제외
│   ├── tests/
│   │   ├── checks/               # 완료한 DB·JSON 검증 스크립트
│   │   └── legacy/               # 과거 기능의 테스트
│   └── backups/
│       ├── json/                 # 수정 전 JSON·해시 목록
│       └── db/                   # 스키마 변경 전 DB·벡터 백업
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

현재 테스트는 실행기와 표본 경로를 유지하기 위해 `tests/`에 둡니다. 과거 테스트·검증 스크립트는 당시 경로와 기능을 전제로 하는 보관 자료이며 현재 테스트 실행에 포함하지 않습니다. `scripts/checks/local_ocr.py`는 검증 결과 파일이 아니라 모델 준비에 필요한 실행 도구이므로 유지합니다.

메일·제출물·보고서·실험 결과·과거 CLOVA 산출물은 정리했습니다. 법령·뉴스·검색 기능의 초안 코드는 현재 사이렌 실행 경로와 별도로 보존합니다. `.env`, 가상환경, 현재 OCR 모델, 원본 이미지, 기준/개별 JSON, 수집 상태, 로컬 OCR 캐시도 유지합니다. 오래된 원본 이미지도 출처 추적과 JSON 연결에 사용하므로 날짜만으로 삭제하지 않습니다.

법령·뉴스 코드는 삭제 직전 SHA-256과 일치하는 원본으로 복구했고 `archive/backups/code/laws_news_recovered/`에도 보관했습니다. 법령 데이터는 Git에 남은 과거 원문·청크·임베딩을 복구하고, 버전 번호가 붙은 원문 6개는 삭제 전 MST로 재수집해 원래 청킹 코드로 청크를 재생성했습니다. 재수집·재생성한 데이터는 삭제 직전 파일과의 바이트 일치를 확인한 복원본과 구분합니다.

## 설치와 설정

Python 3.11을 사용합니다.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

기존 `.env`가 있다면 덮어쓰지 않습니다. 다음 설정을 사용합니다.

```dotenv
DATABASE_URL=
OCR_MODEL_DIR=data/models/ocr
OPENAI_API_KEY=
```

`OCR_MODEL_DIR`는 프로젝트 루트 기준 상대 경로 또는 절대 경로입니다. 비밀키와 DB 접속 문자열은 커밋하지 않습니다.

### 모델 준비

```bash
# 공식 배포 서버에서 OCR 가중치를 최초 한 번 다운로드
.venv/bin/python -B -m scripts.checks.local_ocr --prepare-models

# BGE-M3를 최초 한 번 로컬 캐시에 준비
.venv/bin/python -c 'from sentence_transformers import SentenceTransformer; SentenceTransformer("BAAI/bge-m3")'
```

실제 처리에서는 준비된 로컬 모델만 읽습니다. OCR 모델은 `PP-OCRv5_server_det`와 `korean_PP-OCRv5_mobile_rec`이며, 각 모델 폴더에 `inference.json`, `inference.pdiparams`, `inference.yml`이 필요합니다. BGE-M3는 실행 계정의 로컬 캐시에 있어야 합니다.

### DB 준비

신규 DB는 `sql/schema.sql`을 적용하고 재해유형 마스터를 준비합니다. 기존 DB에는 전체 DDL 대신 아래 명령을 사용합니다.

```bash
# 기본은 기존 값·벡터를 대조한 뒤 롤백
.venv/bin/python -B -m scripts.sirens.migrate --verify-repeat

# 백업 후 스키마 변경과 기존 사고 연결을 커밋
.venv/bin/python -B -m scripts.sirens.migrate --apply
```

마이그레이션 실행 시 새 백업은 `data/sirens/migrations/<실행시각>/`에 생성됩니다. 완료된 과거 백업은 현재 `archive/backups/db/`에 보관합니다.

`sirens.content_id`로 공통 콘텐츠를 연결하고 원문·첨부·재해유형·검색 조각을 함께 저장합니다. `sirens.embedding`, `document_chunks.embedding`은 모두 `vector(1024)`이며 기존 벡터는 재생성하지 않고 복사합니다. 전체 파이프라인은 처리 전에 필요한 DB 스키마를 확인합니다.

## 실행

프로젝트 루트에서 실행합니다.

```bash
# 기본: 신규 다운로드 10장, 목록 3페이지, 수집된 미처리 건 구조화·적재
.venv/bin/python -B -m scripts.sirens.run

# 처리량 제한
.venv/bin/python -B -m scripts.sirens.run --max-downloads 1 --max-ocr 1 --max-pages 3

# 신규 다운로드·OCR 없이 기존 JSON의 DB 적재 단계까지 실행
.venv/bin/python -B -m scripts.sirens.run --max-downloads 0 --max-ocr 0
```

원본 URL 기반 UUID5를 사용하며 DB의 UUID·원본 URL·제목으로 중복을 확인합니다. 신규 사고만 임베딩하고, 사고와 연결 테이블을 같은 트랜잭션으로 저장합니다. 실패한 건은 기존 수집 상태·OCR 캐시·JSON을 이용해 다음 실행에서 이어갑니다. 전체 실행은 파일 잠금으로 동시 실행을 막습니다.

사고·배포 날짜와 시각은 필수이며 날짜 영역을 다시 읽어 검증합니다. 원본 요일이 달력과 다르면 경고를 남기고 인쇄된 날짜·요일을 보존합니다. `image_url`은 현재 null이며 S3 업로드는 구현하지 않았습니다.

### JSON 형식

기존 필드와 값을 보존하고 `지역`, `기인물`, `수집정보`, `게시판링크`, `원본이미지`, `사고이미지`를 유지합니다. 수집 기록과 같은 사고의 기존 JSON·실제 파일로 확인되는 값만 보충하고, 모르는 값은 null 또는 빈 객체로 둡니다. 기존 경로 값은 파일이 현재 없어도 덮어쓰지 않습니다.

```bash
# 변경 예정만 확인
.venv/bin/python -B -m scripts.sirens.normalize_json

# 원본 전체를 백업하고 새 형식으로 보충
.venv/bin/python -B -m scripts.sirens.normalize_json --apply
```

새 JSON 백업은 `data/sirens/json_backups/<실행시각>/`에 생성됩니다. 완료된 과거 백업은 `archive/backups/json/`에 보관합니다. 형식 보충은 OCR·GPT·임베딩을 재실행하지 않습니다.

### 지역·기인물 보충

신규 GPT 구조화는 사고 내용에 직접 관여한 기계·설비·구조물·도구·물질과 발생 지역을 추출합니다. 값과 역할을 확인할 수 있는 본문 근거를 같은 요청에서 받고, 값과 근거가 실제 최종 내용의 연속된 문자열인지 검사합니다. 근거는 검증에만 쓰고 최종 JSON에는 기존 지역·기인물 필드만 저장합니다. 원문에 없는 행정구역이나 물체는 확장·생성하지 않습니다.

```bash
# 빈 필드 수와 캐시된 결과의 반영 예정만 확인 (API 호출 없음)
.venv/bin/python -B -m scripts.sirens.enrich

# 본문 추출 결과를 캐시에 준비, 기존 JSON·DB는 유지
.venv/bin/python -B -m scripts.sirens.enrich --extract-only

# 빈 결과만 한 번 더 본문 근거로 검토
.venv/bin/python -B -m scripts.sirens.enrich --extract-only --retry-missing

# 본문에서 확인된 값으로 빈 지역·기인물만 보충
.venv/bin/python -B -m scripts.sirens.enrich --apply
```

추출 캐시는 `data/sirens/collection/facts_cache.json`에 보관하며 같은 본문은 다시 요청하지 않습니다. 적용 전 원본 JSON은 `archive/backups/json/facts_<실행시각>/`, 기존 사고·검색 조각·벡터는 `archive/backups/db/facts_<실행시각>.json.gz`에 백업합니다. DB는 기존 UUID의 두 컬럼만 조건부 UPDATE하고, 행 수·기존 필드·검색 조각·벡터 보존을 확인합니다. 기존의 채워진 값은 유지하며, 근거가 없거나 대상을 판단할 수 없는 빈 값은 그대로 둡니다. OCR·사고 본문 구조화·임베딩·신규 INSERT는 실행하지 않습니다.

## 테스트와 커밋 범위

```bash
.venv/bin/python -B -m tests
```

현재 테스트는 외부 네트워크를 차단합니다. 수집·OCR·JSON 보존·날짜 검증·중복 적재·트랜잭션 롤백을 확인하며 실제 API 호출이나 DB 적재는 하지 않습니다.

Git에는 실행 코드·SQL·현재 테스트·설정 예시·기준 JSON을 포함합니다. `.env`, `.venv`, 모델, 원본 이미지, 개별 결과, 수집 상태, `archive/`는 제외합니다.
