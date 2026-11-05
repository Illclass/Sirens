# Sirens — 중대재해 사이렌 적재 파이프라인

KOSHA 중대재해 사이렌 이미지를 수집하고, CLOVA OCR과 GPT-4o-mini로 사고 정보를 구조화한 뒤 BGE-M3 임베딩과 함께 PostgreSQL + pgvector에 저장합니다.

이 저장소의 공개 범위는 **사이렌 수집·처리·적재 코드**입니다. 재설계 예정인 법령·뉴스 기능, 사고 검색기, 과거 실험·평가 자료는 포함하지 않습니다. 기존 로컬 파일을 삭제한 것이 아니라 Git 포함 범위를 제한한 것입니다.

## 1. 실행 전 준비

실행 코드는 현재 구현을 그대로 유지합니다. 따라서 새 PC에서 `.env`만 복사하는 것 외에 다음 준비가 필요합니다.

1. Python 3.11과 `requirements.txt`의 패키지 설치.
2. 최초 한 번 BGE-M3 모델을 로컬 캐시에 다운로드.
3. `vector` 확장과 `sirens`, `accident_types` 테이블이 준비된 PostgreSQL 접속 정보.
4. CLOVA OCR·OpenAI 인증정보.

현재 코드는 빈 DB를 자동으로 생성하거나 모델을 자동 다운로드하지 않습니다. `.env`의 `DATABASE_URL`을 이미 준비된 DB에 연결하면 기존 테이블을 그대로 사용합니다. DB 초기화 DDL·기존 DB 덤프·모델 가중치는 이 커밋에 포함하지 않습니다.

### 설치

프로젝트를 클론한 뒤 프로젝트 루트에서 실행합니다.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
```

`.env`에 다음 실제 값을 입력합니다. 인증정보는 커밋하지 않습니다.

```dotenv
DATABASE_URL=
CLOVA_OCR_URL=
CLOVA_OCR_SECRET=
OPENAI_API_KEY=
```

`DATABASE_URL`은 PostgreSQL 연결 문자열, `CLOVA_OCR_URL`은 HTTPS OCR 호출 URL입니다. KOSHA 포털 수집에는 별도 KOSHA API 키를 사용하지 않습니다.

### BGE-M3 최초 다운로드

```sh
.venv/bin/python -c 'from sentence_transformers import SentenceTransformer; SentenceTransformer("BAAI/bge-m3")'
```

이 명령은 모델 파일을 내려받아 로컬 캐시를 준비합니다. 사고 데이터 임베딩을 생성하거나 DB에 저장하지 않습니다. 이후 실제 코드에서는 `local_files_only=True`로 모델을 읽으므로 같은 실행 계정의 캐시가 필요합니다.

### PostgreSQL 준비 조건

| 대상 | 필요한 구조 |
| --- | --- |
| `accident_types` | `id` SMALLINT PK, `name` 유형명. 구조화 결과에 나오는 사고 유형이 등록되어 있어야 함 |
| `sirens` | UUID `id`, `title`, `industry`, `accident_type_id`, 사고/배포 날짜·시간, `description`, JSONB `prevention_measures`, `source_image_url`, `image_url`, VECTOR(1024) `embedding` |

수집기는 `public.sirens`를 읽기 전용으로 중복 확인하고, 적재기는 `sirens`와 `accident_types`를 조회·사용합니다. 연결 계정의 기본 스키마에서 해당 테이블을 찾을 수 있어야 하며 읽기·신규 INSERT 권한이 필요합니다. 기존 데이터는 별도 DB/백업으로 보존합니다.

## 2. 저장소 구조

```text
Sirens/
├── README.md
├── requirements.txt                  # 사이렌 처리에 필요한 직접 의존성
├── .env.example                      # 빈 설정 항목만 제공
├── .gitignore                        # 비밀 설정·데이터·재설계 영역 제외
├── app/
│   ├── __init__.py
│   ├── paths.py                      # 프로젝트 기준 데이터·설정 경로
│   ├── collectors/
│   │   ├── __init__.py
│   │   ├── kosha.py                  # 수집 흐름·중복·파일명·저장 복구
│   │   ├── kosha_client.py           # 확인된 KOSHA API·타임아웃·재시도
│   │   ├── kosha_existing.py         # JSON/읽기 전용 DB 중복 기준
│   │   └── kosha_state.py            # 저널·단일 실행 잠금·원자적 갱신
│   ├── ocr/
│   │   ├── __init__.py
│   │   ├── clova.py                  # CLOVA OCR 호출
│   │   ├── structure.py              # GPT-4o-mini 구조화·Pydantic 검증
│   │   └── pipeline.py               # 수집 완료 이미지의 미처리 건 구조화
│   ├── db/
│   │   ├── __init__.py
│   │   ├── transform.py              # 사고 JSON → DB 컬럼 dict
│   │   └── insert.py                 # 신규 사고 선별·임베딩·DB 저장
│   └── rag/
│       ├── __init__.py
│       └── sirens/
│           ├── __init__.py
│           └── loader.py             # 임베딩 배치가 import하는 기준 JSON 로더
├── scripts/
│   ├── __init__.py
│   ├── sirens/
│   │   ├── __init__.py
│   │   ├── collect.py                # 이미지 수집 CLI
│   │   ├── embed.py                  # 신규 사고 임베딩 함수·별도 파일 출력 CLI
│   │   └── run.py                    # 수집 → OCR/구조화 → 임베딩/DB 적재
│   └── checks/
│       ├── __init__.py
│       └── clova_ocr.py              # 단건 OCR 수동 점검
├── data/
│   └── sirens/
│       └── all_accidents.json        # 기존 890건의 UUID/원본 URL 중복 기준
└── tests/
    ├── __init__.py
    ├── __main__.py                   # 실제 네트워크를 차단하는 실행기
    ├── unit/
    │   ├── __init__.py
    │   └── test_kosha_collection.py   # 수집기 오프라인 테스트
    └── fixtures/kosha/
        ├── list.json
        └── new-files.json
```

`app/rag/sirens/loader.py`는 검색 기능을 포함하려고 남긴 것이 아닙니다. `scripts/sirens/embed.py`가 import하므로 부모 패키지와 함께 필요합니다.

### 실행 중 생성하는 로컬 파일

다음 경로는 Git에서 제외하며 새 클론에서는 비어 있어도 됩니다. 필요한 폴더는 현재 수집기와 OCR 코드가 `mkdir(parents=True, exist_ok=True)`로 생성합니다.

```text
.env
.venv/
data/sirens/
├── collection/
│   ├── state.json                    # 게시물·첨부 ID·원본 URL·최신 처리 상태
│   └── state.lock                    # 수집기 동시 실행 잠금
├── downloaded_cards/                 # KOSHA 원본 이미지
├── raw/                              # CLOVA 원본 응답
└── structured/                       # 구조화 JSON + 원본 URL + 신규 UUID
```

`state.json`은 현재 수집 상태를 관리합니다. 이전 실패가 성공으로 바뀌면 과거 실패의 전체 이력이 별도로 남는 구조는 아닙니다. 또한 OCR/DB 처리 완료 여부를 기록하는 파일도 아닙니다.

기존 이미지·JSON·벡터·수집 상태를 로컬에서 삭제하지 않습니다. Git에서 제외하는 것과 데이터를 폐기하는 것은 다릅니다. 기존 890건의 `all_accidents.json`은 수집 코드가 직접 읽는 필수 기준 파일이므로 내용·UUID·순서를 변경하지 않고 포함합니다.

## 3. 실제 처리 흐름

```text
KOSHA 신규 게시물·첨부 조회
    ↓
이미지 다운로드 + 수집 저널 저장
    ↓
수집 완료 이미지 중 구조화 결과가 없는 항목 선택
    ↓
기존 raw JSON이 있으면 재사용, 없으면 CLOVA OCR
    ↓
GPT-4o-mini 사고 정보 구조화
    ↓
KOSHA 원본 URL 연결 + URL 기반 UUID5 생성
    ↓
DB에 없는 사고만 선택
    ↓
BGE-M3 신규 사고 임베딩
    ↓
PostgreSQL + pgvector INSERT
```

### 수집

- 실제 포털 목록·첨부 API에서 `post_id`, 첨부 ID와 원본 다운로드 URL을 확보합니다.
- 원본 첨부 파일명을 그대로 사용합니다. 업종 번호·날짜별 순번을 새로 계산하지 않습니다.
- 기존 기준 JSON, 읽기 전용 DB 조회, 로컬 파일, 저널로 중복과 충돌을 확인합니다.
- DB 확인이 불가능하면 새 이미지 다운로드를 보류합니다.
- 기본 수집 예산은 이미지 10장, 목록 3페이지입니다. 실패·대기는 다음 실행에서 다시 처리합니다.

### OCR·구조화

- 현재 코드는 수집 저널의 완료 이미지를 읽고, 같은 이름의 구조화 결과가 없는 항목을 처리합니다.
- 현재 구현에는 OCR 처리 건수 제한이 없습니다. 코드에 남은 ‘최대 5장’ 주석과 실제 동작은 다릅니다.
- 기존 OCR 원본 응답을 재사용하며 원본 URL을 `이미지링크`에 기록합니다.
- 신규 JSON에는 원본 URL 기반 UUID5를 넣습니다. 기존 890건의 UUID는 변경하지 않습니다.

### DB 저장

- 구조화 JSON에 `id`와 `이미지링크`가 있는 항목을 대상으로 합니다.
- DB의 UUID·원본 URL·제목 중 하나라도 일치하면 이미 존재한다고 판단해 건너뜁니다.
- 신규 항목만 BGE-M3로 임베딩하고 사고 유형을 DB ID로 매핑해 INSERT합니다.
- `image_url`은 현재 `None`이며 S3 업로드는 구현하지 않았습니다.

## 4. 실행 명령

항상 프로젝트 루트에서 실행합니다. 전체 실행은 유료 API를 호출하고 DB에 데이터를 추가합니다.

```sh
# 전체 적재 파이프라인: 수집 → OCR/LLM → 임베딩 → DB 저장
.venv/bin/python -B -m scripts.sirens.run

# 이미지 수집만, 최대 1장
.venv/bin/python -B -m scripts.sirens.collect --max-downloads 1

# 새 이미지 전송 없이 게시판/DB 조회 및 저널 갱신
.venv/bin/python -B -m scripts.sirens.collect --max-downloads 0

# 이미 수집된 미처리 이미지의 OCR/구조화만
.venv/bin/python -B -m app.ocr.pipeline

# 이미 구조화된 신규 사고의 임베딩·DB 저장만
.venv/bin/python -B -m app.db.insert

# 단건 CLOVA OCR 점검: 실제 API 호출
.venv/bin/python -B -m scripts.checks.clova_ocr --live --image /absolute/path/card.png
```

`--max-downloads 0`도 상태 파일을 갱신하므로 완전한 무변경 dry-run은 아닙니다. `scripts.sirens.run`에는 `--live` 확인이나 다운로드 수 조정 인자가 없습니다.

수집 결과가 `failed`이면 전체 실행은 중단합니다. `partial`·`deferred`이면 기존에 남은 미처리 이미지도 계속 처리할 수 있습니다. OCR은 이미지별 예외를 출력하고 계속 진행하므로 마지막 ‘전체 파이프라인 실행 완료’ 메시지만으로 모든 항목 성공을 판단하면 안 됩니다. 단계별 실패 수와 DB 결과를 확인해야 합니다.

### 별도 신규 임베딩 파일 출력

```sh
.venv/bin/python -B -m scripts.sirens.embed \
  --input /absolute/path/new-accidents.json \
  --output-dir /absolute/path/new-siren-embeddings
```

이 CLI는 UUID가 확정된 신규 JSON 목록을 받아 벡터·메타데이터를 새 폴더에 씁니다. 기존 UUID·기존 출력 파일은 거부합니다. 전체 적재 파이프라인은 이 파일 출력 CLI 대신 같은 모듈의 `embed_new_accidents()`를 호출합니다.

## 5. 테스트와 검증 범위

```sh
# 게시된 수집기 테스트: 모의 HTTP/DB 응답, 실제 API·모델·DB 변경 없음
.venv/bin/python -B -m tests

# 수집기 테스트만 직접 지정
.venv/bin/python -B -m unittest tests.unit.test_kosha_collection -v
```

이 커밋에 포함한 테스트는 수집기 중복 확인·파일명·실패 재시도·다중 첨부 관계·충돌·원자적 저장·중단 복구를 검증합니다. 기존 로컬 작업 폴더에는 법령·뉴스·실제 데이터 경로를 참조하는 다른 테스트도 있지만 이번 Git 범위에서는 제외합니다.

이번 포함 파일만 복사한 새 클론 상당 환경에서 수집기 테스트 24개가 통과했습니다. 이어 수집→OCR→구조화→임베딩→INSERT 전체 흐름을 모의 응답으로 두 번 실행해 중복 다운로드·중복 INSERT 없이 한 건만 처리하는 것도 확인했습니다. 실제 API·모델·DB는 호출하지 않았습니다. 실제 유료 API, 최초 패키지 설치, 모델 다운로드와 전체 DB 적재까지 검증했다는 의미는 아닙니다. 이 문서·커밋 준비 중 실제 파이프라인을 실행하지 않습니다.

## 6. 이번 Git 포함 범위

**포함:** 사이렌 수집·OCR·구조화·신규 적재 코드, 직접 의존성, 빈 환경변수 예시, 필수 기준 JSON, 수집기 테스트/표본, 이 README.

**로컬에 보존하고 제외:** 법령·뉴스·검색 코드, 과거 적재 도구 `load_existing.py`, 그 기능을 참조하는 테스트, 대용량 원본/크롭 이미지, 기존 NPY, OCR/구조화 산출물, 실행 저널·잠금, 모델 캐시, 개인 검증 문서·평가 자료, 실제 `.env`와 가상환경.

`.gitignore`는 이번 배포 범위를 나타냅니다. 법령·뉴스를 새로 구현할 때 필요한 경로의 제외 규칙과 의존성 명세를 함께 조정해야 합니다.
