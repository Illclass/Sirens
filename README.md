# SafeSiren

산업안전 소식을 수집하고 담당자의 업무와 연결해 분석·보고서를 제공하는 프로젝트입니다. 현재 구현된 수집·적재 경로와 향후 분석 기능을 구분합니다.

| 소스 | 현재 구현 범위 | 실행 위치 |
|---|---|---|
| KOSHA 사이렌 | 수집 → 로컬 OCR → GPT 구조화 → 선택적 S3 보관 → 임베딩 → DB 적재 | `scripts/sirens/` |
| MOEL 보도자료 | 수집 → PDF 구조화 → 청킹 → 임베딩 → S3 원본 보관 → DB 적재 | `scripts/moel/press/` |
| MOEL 최근 제·개정 법령 | 최초 100건 및 이후 신규 게시물·첨부 수집 → PDF·HWPX 구조화 → 청킹 → 임베딩 → S3 보관·DB 적재 | `scripts/moel/revision/` |
| MOEL 입법·행정예고 | 최초 100건 및 이후 신규 게시물·첨부 수집 | `scripts/moel/lawmaking/` |
| 구형 법령·검색 평가 | 기존 XML·청크·BGE 벡터와 실행 코드 유지, 현재 수집 파이프라인과 미연결 | `scripts/laws/`, `scripts/evaluation/` |

입법·행정예고의 구조화 이후 단계, 훈령·예규·고시, 재해조사보고서 전용 파이프라인과 담당 분야 분류, 보고서 생성·게시·메일 발송은 미구현입니다. 빈 구현 예정 파일은 만들지 않습니다.

## 폴더 구조

```text
app/
├── paths.py                   # 프로젝트·데이터·환경설정 경로
├── collectors/
│   ├── kosha/                 # 사이렌 수집·다운로드·중복 확인·상태
│   └── moel/
│       ├── client.py          # 보도자료·법령 웹 요청과 첨부 다운로드
│       ├── state.py           # 원자적 상태 저장·파일 잠금
│       ├── storage.py         # 보도자료 원본 S3 저장·키 검증
│       ├── press.py           # 보도자료 목록·상세 파싱
│       └── revision.py        # 최근 제·개정 법령 수집
├── documents/
│   ├── pdf/                   # 자료 종류와 무관한 PDF 처리
│   │   ├── __init__.py
│   │   ├── extract.py         # PDF 텍스트·글꼴·좌표 추출
│   │   ├── tables.py          # 표 경계·셀·글자 순서 추출
│   │   ├── layout.py          # 글꼴·좌표 기반 제목 후보 분석
│   │   └── normalize.py       # 페이지를 제목 후보·문단·표 요소로 정규화
│   ├── hwpx.py                # HWPX XML 본문·표·병합 셀 추출
│   └── chunkers/press.py      # 보도자료 전용 제목·붙임·본문·표 청킹
├── db/
│   ├── sirens/                # 사이렌 적재·중복 조회·출처·이미지 키 동기화
│   └── moel/press.py          # 보도자료 게시물 단위 트랜잭션 적재
├── ocr/                       # 사이렌 로컬 OCR·구조화·검증
├── sirens/
│   ├── accident_types.py      # 재해유형 후보 매칭
│   ├── image_keys.py          # 원본 이미지 S3 키 검증
│   ├── images.py              # S3 보관·JSON·DB 이미지 키 동기화
│   └── processing.py          # 원자적 JSON 저장·실패 이력·재시도 제한
└── rag/                       # 기존 검색 초안·현재 사용 중인 사이렌 임베딩 모듈
scripts/
├── sirens/                    # collect, run, upload_images, check_schema
├── moel/
│   ├── press/                 # collect, structure, chunk, embed, load, run
│   ├── revision/              # 최근 제·개정 법령 collect, structure, chunk, embed, load, run
│   └── lawmaking/             # 입법·행정예고 collect
├── checks/local_ocr.py        # OCR 모델 준비·단일 이미지 진단
├── laws/                      # 구형 법령 수집·청킹·비교·BGE 임베딩
└── evaluation/evaluate.py     # 기존 CSV 기반 검색 평가
tests/
├── unit/                      # 외부 연결을 차단하는 단위 테스트
└── integration/               # 명시적으로 실행하는 격리 DB 테스트
data/                         # 원본·처리 결과·상태, 자세한 내용은 data/README.md
archive/                      # 복구용 백업·과거 유지보수 코드, Git 제외
```

`__init__.py`는 Python 패키지 파일이므로 유지합니다. 실행은 소스별 경로로 통일했습니다. 예전 `scripts.moel.run`, `scripts.moel.collect` 등의 호환 진입점은 삭제했으므로 아래 명령을 사용합니다.

## 문서 처리 모듈의 범위

`documents/pdf/`의 `extract.py`, `tables.py`, `layout.py`, `normalize.py`는 기관명·게시판명이 없는 공통 PDF 처리 계층입니다. 호출 경로는 `app.documents.pdf.extract`·`app.documents.pdf.layout`·`app.documents.pdf.normalize`이며, 기존 `scripts.moel.press.*` 실행 명령과 데이터 경로는 유지합니다. 현재 보도자료 PDF로 검증했으며, 고용노동부의 모든 자료 형식에 검증된 것은 아닙니다. 스캔 PDF의 OCR과 구형 HWP 텍스트 추출은 수행하지 않습니다.

다른 게시판에서도 PDF의 텍스트·표 추출은 우선 재사용할 수 있습니다. 제목 후보·문단 병합 규칙은 해당 소스로 검증한 뒤 적용하고, 조문·별표·개정문 같은 의미 해석과 청킹은 소스별 모듈로 구현합니다. 보도자료 전용 규칙은 `chunkers/press.py`에 있으며 이를 다른 자료에 그대로 적용하지 않습니다. 최근 제·개정 법령 PDF는 같은 PDF 처리 계층을 사용하며 청킹 규칙은 `chunkers/revision.py`에 따로 둡니다.

`hwpx.py`는 추가 의존성이나 OCR 없이 HWPX XML의 본문·표를 `sections[].elements` 구조로 직접 추출합니다. 문서 순서는 패키지의 spine을 따르고, 표는 `rows[].cells[]`에 셀 위치와 `row_span`·`col_span`을 보존합니다. 병합된 영역의 나머지 칸은 `text: null`, `covered_by: <기준 cell_id>`로 표시해 내용을 중복하지 않습니다. 중첩 표는 해당 셀의 `elements`에 유지합니다. 제목·표 헤더의 의미는 임의로 확정하지 않습니다.

본문과 표 셀의 문단에는 `spans`로 구간별 텍스트·`char_style_id`·`font_size`(pt)·`bold`를 보존합니다. `Contents/header.xml`의 문자 서식을 run의 `charPrIDRef`로 연결하며, `font_size`는 `charPr.height / 100`인 기본 글자 크기입니다. 문단의 공백 아닌 구간이 모두 같은 서식일 때만 문단에도 해당 `font_size`·`bold`를 제공합니다. 서식 참조를 확인할 수 없으면 크기·볼드 값을 추측하지 않고 생략합니다. 실제 4개 표본의 부제목은 15pt 볼드, 본문은 주로 14pt 일반체이며, ‘부칙’은 14pt 볼드이므로 크기만으로 제목을 확정할 수 없습니다. 제목 분류·청킹은 아직 적용하지 않습니다.

HWPX에는 PDF 전용 페이지·좌표·블록 연결용 빈 필드를 넣지 않습니다. `sections`의 각 항목은 `section_index`·`source_section`으로 구분하고 요소·셀 ID로 출처를 연결합니다. DB 연결에 사용할 `source_file`, 원본 전체 파일의 `source_sha256`, `mime_type`, `extraction_version`은 보존합니다. 게시물·첨부 ID와 원본 URL은 수집 JSON에서 결합하고, S3 키는 업로드 후 정합니다. 페이지 값이 필요한 DB 적재 단계에서만 해당 값을 `NULL`로 전달하며 섹션 번호를 실제 페이지 번호로 사용하지 않습니다. 이번 출력 형식은 `hwpx-v3`이며 DB 로더 자체는 변경하지 않았습니다.

```python
from app.documents.hwpx import extract_hwpx

document = extract_hwpx("tests/fixtures/moel/hwpx/revision_20261100199.hwpx")
```

실제 제·개정 법령 HWPX 4건과 출처·SHA-256을 `tests/fixtures/moel/hwpx/`에 보관해 오프라인 테스트에 사용합니다. 실제 4열 병합 셀은 표본으로, 세로 병합·중첩 표는 별도 XML 사례로 검증합니다. 최근 제·개정 법령 구조화 단계에서 이 추출기를 사용합니다. 보도자료 파이프라인의 HWP/HWPX는 `skipped`로 처리합니다.

## 설치와 설정

Python 3.11을 사용합니다.

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
# 기존 .env가 없을 때만 복사
cp .env.example .env
```

환경설정은 `.env.example`을 참고합니다. `.env`, 인증정보, 접속 문자열은 커밋하거나 출력하지 않습니다.

| 설정 | 용도 |
|---|---|
| `DATABASE_URL` | 준비된 PostgreSQL·pgvector DB |
| `OPENAI_API_KEY` | 사이렌 GPT 구조화·사이렌 및 보도자료 임베딩 |
| `OCR_MODEL_DIR` | 프로젝트 기준 상대 경로 또는 절대 경로의 OCR 모델 폴더 |
| `S3_BUCKET`, `AWS_REGION` | 보도자료 원본 및 사이렌 이미지 보관 |
| AWS 인증 설정 | 환경변수 또는 SDK 프로필·역할 인증 |
| `S3_PREFIX` | 사이렌만 사용, 기본 `sirens/originals` |
| `S3_PUBLIC_BASE_URL` | 사이렌 접근 URL 조합용 선택 설정 |

사이렌·보도자료의 현재 임베딩은 `text-embedding-3-small`, 1536차원입니다. MOEL 로더도 같은 모델만 허용합니다. 구형 법령의 BGE-M3·1024차원 파일은 별도 자료이며 이 DB 적재 경로에 섞지 않습니다.

DB 스키마를 실행 중에 생성·변경하지 않습니다. MOEL 파이프라인은 사용하는 필수 테이블·컬럼 및 `vector(1536)` 정의를 수집 전에 검사합니다. 담당 분야 M1~M7과 `route_code` 자동 분류는 아직 적재하지 않습니다.

## 실행

프로젝트 루트에서 실행합니다.

### MOEL 보도자료

```bash
# 최초 10페이지, 이후 최소 2페이지부터 기존 수집 구간까지 확인
.venv/bin/python -B -m scripts.moel.press.run --max-embeddings 5

# 수집·신규 임베딩 없이 기존 산출물로 적재 단계 실행
.venv/bin/python -B -m scripts.moel.press.run --skip-collection --max-embeddings 0

# 특정 게시물만 확인
.venv/bin/python -B -m scripts.moel.press.run 20266 --skip-collection --max-embeddings 0

# 완료 건을 명시적으로 재검증·재적재 (예: 기존 로컬 경로를 S3 키로 전환)
.venv/bin/python -B -m scripts.moel.press.run 20266 --force --skip-collection --max-embeddings 0
```

파이프라인의 적재 완료 건은 기본적으로 건너뜁니다. 완료 건의 원문·PDF·청크·벡터를 다시 읽거나 S3 HEAD·DB UPSERT를 실행하지 않습니다. 수집 단계에서 원문 수정본·첨부 경로 변경을 확인한 건과 실패·대기 건은 처리합니다. 처리 설정 변경, 로컬 파일 손상 확인, 기존 완료 건의 S3 키 전환은 `--force`로 명시적으로 실행합니다. 기존 완료 상태에 변경 추적 정보가 없다는 이유만으로 재처리하지 않습니다.

`--max-embeddings`는 신규 임베딩을 처리할 PDF 개수 제한이며, 큰 PDF는 여러 API 요청으로 나눕니다. 같은 모델·입력의 기존 임베딩은 재사용합니다. 청킹은 800자 목표를 유지하고 불확실한 제목은 본문에 남깁니다.

검증한 원본을 `moel/press/originals/<게시물ID>/<첨부ID>/<SHA-256>.<확장자>`에 업로드하고, DB의 첨부 `storage_key`와 청크 `source_file_key`에 S3 키를 저장합니다. 로컬 PDF·JSON의 경로는 유지합니다. 기존 S3 객체는 해시·크기를 확인해 재사용하며, 업로드·확인 실패 시 게시물을 적재하지 않습니다. DB 실패 후에도 업로드한 객체를 재사용할 수 있습니다.

PDF 없는 게시물도 본문·첨부 메타데이터는 적재합니다. HWP/HWPX는 `skipped`, 처리할 PDF가 없거나 PDF 처리가 완료된 게시물은 `processed`로 기록합니다. 본문 전용·HWP/HWPX 전용 게시물의 청크는 생성하지 않습니다. 필요한 PDF·청크·임베딩이 없으면 `pending`, 처리 오류는 `failed`로 남겨 재실행합니다. 청크 UUID·과거 버전은 보존하고 현재 버전은 `is_current`로 구분합니다.

### MOEL 최근 제·개정 법령

```bash
.venv/bin/python -B -m scripts.moel.revision.collect
.venv/bin/python -B -m scripts.moel.revision.collect --baseline-size 100 --max-pages 1000
```

최초 수집 대상과 이후 신규 글을 상태 파일로 관리합니다. 실패한 글·손상된 첨부는 재실행 시 재시도합니다. 데이터와 상태는 실행 시 `data/moel/revision/`에 생성합니다. 수집 기록 `structured/<게시물ID>.json`을 읽어 PDF·HWPX를 구조화합니다.

```bash
.venv/bin/python -B -m scripts.moel.revision.structure
.venv/bin/python -B -m scripts.moel.revision.structure 20261000894
```

첨부 결과는 `structured/<게시물ID>/<첨부ID>.json`에 저장합니다. 게시물 URL은 `source_url`, 첨부 다운로드 URL은 `attachment_source_url`로 기록합니다. 원본 해시와 출처·추출 버전이 같으면 결과를 재사용하며, 구조화 실패 건은 원본을 복구한 뒤 재실행할 수 있습니다.

```bash
.venv/bin/python -B -m scripts.moel.revision.chunk
.venv/bin/python -B -m scripts.moel.revision.chunk 20261000894
```

청킹 결과는 `chunks/<게시물ID>/<첨부ID>.json`에 저장합니다. 재실행 시 같은 결과는 파일을 유지하고, 입력을 읽지 못하면 기존 결과를 보존한 채 해당 첨부의 실패를 보고합니다.

```bash
# 최초 100건 수집, 이후 신규 게시물 확인과 미완료 처리
.venv/bin/python -B -m scripts.moel.revision.run --max-embeddings 5

# 특정 게시물을 수집과 신규 임베딩 없이 처리
.venv/bin/python -B -m scripts.moel.revision.run 20261000894 --skip-collection --max-embeddings 0
```

`--max-embeddings`는 새 API 요청이 필요한 첨부 수를 제한합니다. 저장된 임베딩은 한도에 포함하지 않습니다. 완료 상태는 `pipeline/state.json`에 저장하며, 수집 기록과 처리 버전이 같은 완료 건은 원본·S3·DB 적재를 건너뜁니다. 원본이나 산출물을 다시 검증하려면 `--force`를 사용합니다. 처리 실패·대기는 종료 코드 1로 보고합니다. 동일 DB의 법령 배치는 PostgreSQL 세션 잠금으로 실행을 직렬화합니다.

### MOEL 입법·행정예고

```bash
.venv/bin/python -B -m scripts.moel.lawmaking.collect
```

게시물은 `data/moel/lawmaking/structured/<게시물ID>.json`에 저장합니다. `notice_kind`는 상세 페이지의 `입법` 또는 `행정`이며, 첨부는 `attachments/`에 보관합니다. `--baseline-size`는 최초 수집 대상 수를 조절하고, 이후 실행은 신규 게시물과 실패·누락·손상된 첨부를 처리합니다.

### KOSHA 사이렌

```bash
# OCR 모델 최초 준비
.venv/bin/python -B -m scripts.checks.local_ocr --prepare-models

# 기본 수집 → OCR·구조화 → 임베딩 → DB 적재
.venv/bin/python -B -m scripts.sirens.run

# 원본 S3 보관을 포함해 처리량 제한
.venv/bin/python -B -m scripts.sirens.run --upload-images --max-downloads 1 --max-ocr 1 --max-pages 3

# 기존 JSON의 원본 이미지 점검 / 실제 업로드·키 동기화
.venv/bin/python -B -m scripts.sirens.upload_images
.venv/bin/python -B -m scripts.sirens.upload_images --apply --max-images 1

# 이전 실패로 보류된 자료 재시도
.venv/bin/python -B -m scripts.sirens.run --retry-failed --max-ocr 1

# 이미지 관련 DB 컬럼 읽기 전용 검사
.venv/bin/python -B -m scripts.sirens.check_schema
```

로컬 OCR은 `PP-OCRv5_server_det`와 `korean_PP-OCRv5_mobile_rec`를 사용하고 GPT 구조화는 `gpt-4o-mini`를 사용합니다. 원본 URL 기반 UUID·원본 URL로 DB 중복을 확인하며 제목만으로 다른 사고를 제외하지 않습니다. DB 조회가 실패하면 OCR·LLM 처리를 시작하지 않습니다.

사고 단위 트랜잭션으로 본문·연결 테이블·청크를 저장합니다. 업로드 모드는 `sirens/originals/<UUID>/<SHA-256>.<확장자>` 키를 사용하고, `sirens.image_key`, 첨부 `storage_key`, 청크 `source_file_key`·`source_sha256`를 함께 연결합니다. 단독 이미지 업로드 명령은 기존 행의 이미지·출처 필드만 동기화합니다. 본문·기존 임베딩은 보존합니다. 서명 URL은 저장하지 않고 접근 시 생성합니다.

기본 실패 한도는 3회이며 `--max-attempts`로 조절합니다. 실패 이력은 `data/sirens/failures/`에 저장합니다. OCR 결과·구조화 JSON·처리 상태를 유지해야 재실행 시 비용과 중복 처리를 줄일 수 있습니다.

## 데이터와 정기 실행

원본·현재 처리 결과·버전 이력·수집 상태는 보존합니다. 일회성 적재·검색 평가 보고서와 감사·내보내기 산출물은 정리했으며 복구용 DB 덤프는 `archive/backups/db/`에 모았습니다. 구형 법령 데이터와 검색 평가 스크립트는 유지합니다. 자세한 경로는 [데이터 안내](data/README.md)를 참고합니다.

파일 잠금은 동일 파일시스템에서의 실행만 제어합니다. 인프라의 K8s CronJob에는 `concurrencyPolicy: Forbid`를 적용해야 하며, 별도 Job·수동 실행까지 포함한 분산 중복 방지는 후속 과제입니다.

## 테스트

```bash
# 외부 연결 차단: API 비용·실제 DB 변경 없음
.venv/bin/python -B -m tests

# 명시적 격리 DB 검증: 기존 테이블은 읽기만 하고 임시 스키마 생성·삭제
RUN_ISOLATED_DB_TESTS=1 .venv/bin/python -B -m unittest tests.integration.test_source_storage -v
```

단위 테스트는 외부 연결을 차단합니다. 격리 DB 테스트는 실제 저장된 보도자료 JSON·벡터를 재사용하고 S3는 모의 클라이언트를 사용합니다. 신규 적재·중복 실행·실패 롤백·복구와 기존 DB 행의 전후 해시 동일 여부를 확인합니다. 실제 AWS 업로드·OpenAI API 호출을 검증하는 테스트는 아닙니다.
