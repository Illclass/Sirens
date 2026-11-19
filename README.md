# SafeSiren — 담당자별 산업안전 정보 분석·전파 플랫폼

수집한 산업안전 정보를 담당자의 업무 역할·사업장·관심 키워드와 연결해, 필요한 정보와 예상 업무 영향·확인 사항을 개인별 보고서로 제공하는 프로젝트입니다. 보고서를 게시하고 메일로 알리는 흐름을 목표로 합니다. RAG는 관련 사고·법령 근거를 검색하는 도구로 사용합니다.

현재 자동화된 범위는 KOSHA 사이렌 수집 → 로컬 한국어 PaddleOCR PP-OCRv5 → GPT-4o-mini 구조화 → BGE-M3 임베딩 → PostgreSQL 적재입니다. OCR·임베딩은 로컬 모델을 사용하고 GPT 구조화는 OpenAI API를 호출합니다.

고용노동부 보도자료는 수집 → PDF 구조화 → 청킹 → OpenAI 임베딩 → PostgreSQL 적재까지 구현했습니다. 실행 코드는 `scripts/moel/press/`, 데이터는 `data/moel/press/`에 둡니다. 다른 고용노동부 게시판과 법령·뉴스 코드는 후속 구현 대상이며, 보고서 생성·게시·메일 발송은 아직 구현하지 않았습니다.

## 폴더 구조

```text
app/
├── collectors/
│   ├── moel/                    # 기관 공통 client·state, 게시판별 수집기
│   └── kosha/                   # 사이렌 수집
├── documents/
│   ├── pdf.py                   # PDF 텍스트·표 추출
│   ├── tables.py
│   ├── layout.py
│   ├── normalize.py
│   └── chunkers/press.py        # 보도자료 청킹
├── db/
│   ├── moel/press.py            # 보도자료 DB 적재
│   └── ...                      # 기존 사이렌 적재 코드
├── ocr/                         # 사이렌에서 사용하는 OCR·구조화
└── rag/                         # 검색 코드 및 법령·뉴스 초안
scripts/
├── moel/
│   ├── press/                   # 보도자료 실제 실행 코드
│   │   ├── collect.py
│   │   ├── structure.py
│   │   ├── chunk.py
│   │   ├── embed.py
│   │   ├── load.py
│   │   └── run.py
│   └── *.py                     # 예전 실행 명령을 위한 호환 진입점
├── sirens/                      # 기존 사이렌 실행 코드
├── laws/                        # 기존 법령 처리 초안
└── db/migrate_v2.py             # 기존 테이블을 보존하는 v2 전환 도구
sql/
├── schema_v2.sql                # 현재 기준 DDL, vector(1536)
├── schema.sql                   # 이전 사이렌 구성 DDL
└── migrations/                  # 이전 마이그레이션

data/                           # 로컬 자료, 대부분 Git 제외
├── moel/press/
│   ├── raw/                     # 게시물 원문 JSON·HTML
│   ├── attachments/             # 원본 PDF·HWP/HWPX
│   ├── structured/              # 구조화 JSON
│   ├── chunks/                  # 청크 JSON
│   ├── embeddings/              # 벡터 JSON
│   ├── collection/              # 수집 상태·잠금
│   ├── pipeline/                # 처리 상태·잠금
│   └── reports/YYYYMMDD/        # 적재·검색·복구 검증 결과
├── sirens/                      # 원본 이미지·OCR·구조화·수집 상태
├── models/ocr/                  # 사이렌에서 사용하는 로컬 모델
├── laws/                        # 기존 법령 XML
├── chunked_laws/                # 기존 법령 청크
├── embeddings/                 # 기존 법령 벡터
└── db/migrations/               # DB 전환 백업·검증 기록
archive/backups/moel/            # 과거 검증 자료·정리 전 복구 백업
```

현재 사용하는 보도자료 데이터는 `data/moel/press/`에 모읍니다. 새 소스는
`data/moel/legislation/`처럼 기관 아래 소스별로 추가합니다.
수집 ID·청크 UUID·본문·벡터는 경로 정리 과정에서 유지합니다.

과거 검증용 복사본과 미사용 파일은 `archive/backups/moel/press_cleanup_20261119/`에
압축 보관했습니다. 현재 원본과 동일한 과거 첨부파일은 중복 저장하지 않고
`deduplicated_originals.json`에 현재 파일과 SHA-256을 기록합니다.
사이렌 원본·OCR 모델·법령 데이터는 사용처가 있어 유지합니다.
`data/README.md`에서 로컬 폴더별 역할을 확인할 수 있습니다.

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

현재 기준은 `sql/schema_v2.sql`의 32개 테이블과 `vector(1536)`입니다.
신규 DB에 DDL을 적용하고, 기존 DB는 전체 DDL 재실행 대신 별도 마이그레이션을 사용합니다.
`python -m scripts.db.migrate_v2`는 백업과 롤백 사전 검증을 수행하고,
`--apply`를 지정했을 때만 전환하며 이미 v2인 DB의 중복 전환은 거부합니다.

이전 `sql/schema.sql`과 `scripts/sirens/migrate.py`는 1024차원 사이렌 구성의 이력입니다.
기존 사이렌 실행 코드는 1024차원을 전제로 하므로 현행 v2 DB와의 연결은 별도 조정 대상입니다.
보도자료는 `text-embedding-3-small`, 1536차원을 사용합니다.

## 실행

프로젝트 루트에서 실행합니다.

### 고용노동부 보도자료

```bash
# 최초 10페이지, 이후 최소 2페이지부터 기존 수집 구간까지 확인
.venv/bin/python -B -m scripts.moel.press.run --max-embeddings 5

# 기존 자료만 처리하며 새 임베딩은 만들지 않음
.venv/bin/python -B -m scripts.moel.press.run --skip-collection --max-embeddings 0
```

`--max-embeddings`는 한 실행에서 신규 임베딩을 처리할 PDF 개수 제한입니다.
큰 PDF는 API 한도에 맞춰 나눠 요청합니다. HWP/HWPX는 보관하고 `skipped`로 처리합니다.
기존 `python -m scripts.moel.run` 등 호환 명령도 유지합니다.

### 기존 사이렌 실행 명령


```bash
# 기본: 목록 최대 3페이지 조회, 신규 이미지 개수 제한 없이 수집 후 구조화·적재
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

기존 JSON의 일괄 형식 변경은 완료했습니다. 해당 도구는 `archive/maintenance/scripts/sirens/normalize_json.py`에 보관하며 신규 파이프라인에서는 호출하지 않습니다. 원본 백업은 `archive/backups/json/`에 유지합니다.

### 지역·기인물 보충

신규 GPT 구조화는 사고 내용에 직접 관여한 기계·설비·구조물·도구·물질과 발생 지역을 추출합니다. 값과 역할을 확인할 수 있는 본문 근거를 같은 요청에서 받고, 값과 근거가 실제 최종 내용의 연속된 문자열인지 검사합니다. 근거는 검증에만 쓰고 최종 JSON에는 기존 지역·기인물 필드만 저장합니다. 원문에 없는 행정구역이나 물체는 확장·생성하지 않습니다.

기존 JSON·DB의 빈 필드를 일괄 보충하는 작업은 완료했습니다. 전용 도구 `enrich.py`, 예전 일괄 적재 도구 `load_existing.py`, 완료한 검증 스크립트는 `archive/maintenance/`에 보관합니다. 신규 데이터의 지역·기인물 추출과 근거 검증은 `app/ocr/structure.py`와 `app/ocr/validation.py`에서 계속 수행합니다.

## 테스트와 커밋 범위

```bash
.venv/bin/python -B -m tests
```

현재 테스트는 외부 네트워크를 차단합니다. 수집·OCR·JSON 보존·날짜 검증·중복 적재·트랜잭션 롤백을 확인하며 실제 API 호출이나 DB 적재는 하지 않습니다.

Git에는 실행 코드·SQL·현재 테스트·설정 예시·기준 JSON을 포함합니다. `.env`, `.venv`, 모델, 원본 이미지, 개별 결과, 수집 상태, `archive/`는 제외합니다.
