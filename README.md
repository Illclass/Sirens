# SafeSiren — 담당자별 산업안전 정보 분석·전파 플랫폼

수집한 산업안전 정보를 담당자의 업무 역할·사업장·관심 키워드와 연결해, 필요한 정보와 예상 업무 영향·확인 사항을 개인별 보고서로 제공하는 프로젝트입니다. 보고서를 게시하고 메일로 알리는 흐름을 목표로 합니다. RAG는 관련 사고·법령 근거를 검색하는 도구로 사용합니다.

현재 자동화된 범위는 KOSHA 사이렌 수집 → 로컬 한국어 PaddleOCR PP-OCRv5 → GPT-4o-mini 구조화 → `text-embedding-3-small` 1536차원 임베딩 → PostgreSQL 적재입니다. OCR은 로컬 모델을 사용하고 GPT 구조화·임베딩은 실행 시 OpenAI API를 호출합니다.

고용노동부 수집·청킹·임베딩·전체 실행 파일은 빈 파일만 준비했습니다. 법령·뉴스·검색 코드는 기존 초안으로 보존하며, 개인별 보고서 생성·게시·메일 발송은 아직 구현하지 않았습니다.

## 폴더 구조

```text
Sirens/
├── app/
│   ├── paths.py                         # 프로젝트·데이터·환경설정 경로
│   ├── collectors/
│   │   ├── kosha/
│   │   │   ├── collector.py             # 실제 사이렌 수집 로직
│   │   │   ├── client.py                # 웹 요청·첨부 다운로드
│   │   │   ├── existing.py              # 기존 JSON·DB 중복 확인
│   │   │   └── state.py                 # 수집 상태·잠금·재시작
│   │   └── moel/                        # 아래 파일은 모두 빈 파일
│   │       ├── client.py                # 공통 요청·재시도·다운로드용
│   │       ├── state.py                 # 수집 상태·중복 관리용
│   │       ├── press.py                 # 보도자료 수집용
│   │       ├── revision.py              # 최근 제·개정 법령 수집용
│   │       ├── legislation.py           # 입법·행정예고 수집용
│   │       ├── instruction.py           # 훈령·예규·고시 수집용
│   │       └── disaster.py              # 재해조사보고서 수집용
│   ├── ocr/
│   │   ├── local.py                     # 로컬 OCR·크롭 재인식
│   │   ├── validation.py                # 영역·날짜·본문 근거 검증·JSON 필드 정리
│   │   ├── structure.py                 # GPT 구조화·오탈자 보정
│   │   └── pipeline.py                  # OCR 단계 연결·원시/최종 JSON 저장
│   ├── db/
│   │   ├── insert.py                    # 신규 사고 임베딩·통합 DB 적재
│   │   ├── transform.py                 # 사이렌 JSON → DB 컬럼 변환
│   │   ├── links.py                     # 콘텐츠·원문·첨부·검색 조각 연결
│   │   ├── evidence.py                  # 수집 기록·로컬 파일에서 출처 확인
│   │   ├── schema.py                    # 필수 테이블·벡터 차원 확인
│   │   ├── sirens_images.py             # DB 이미지 키 갱신
│   │   └── image_schema.py              # 이미지 저장 컬럼 사전 검사
│   └── rag/                             # 검색·뉴스 처리 초안
│       ├── pipeline.py
│       ├── ranking.py
│       ├── sirens/
│       │   ├── embeddings.py            # 적재·검색 공통 임베딩
│       │   ├── bm25_retriever.py
│       │   ├── vector_retriever.py
│       │   └── hybrid_retriever.py
│       ├── laws/
│       │   └── retriever.py
│       └── news/
│           ├── retriever.py
│           ├── query_generator.py
│           ├── filter.py
│           └── pipeline.py
├── scripts/
│   ├── sirens/
│   │   ├── collect.py                   # 수집만 실행
│   │   ├── run.py                       # 수집 → OCR/GPT → 임베딩 → DB 적재
│   │   ├── upload_images.py             # 기존 원본 업로드·JSON·DB 이미지 키 반영
│   │   ├── check_schema.py              # 이미지 저장 컬럼 읽기 전용 진단
│   │   └── migrate.py                   # 초기 DB 스키마 전환
│   ├── moel/                            # 아래 파일은 모두 빈 파일
│   │   ├── collect.py                   # 수집 실행용
│   │   ├── chunk.py                     # MOEL 문서 청킹용
│   │   ├── embed.py                     # MOEL 청크 임베딩용
│   │   └── run.py                       # MOEL 전체 처리 실행용
│   ├── laws/                            # 기존 법령 처리 코드
│   │   ├── collect.py
│   │   ├── chunk.py
│   │   ├── compare.py
│   │   └── embed.py
│   ├── checks/
│   │   └── local_ocr.py                 # OCR 모델 준비·단건 OCR 실행
│   └── evaluation/
│       └── evaluate.py                  # 기존 검색 평가 코드
├── data/                                # 로컬 데이터, 기준 JSON만 Git 포함
│   ├── models/ocr/                      # OCR 모델 가중치
│   ├── sirens/
│   │   ├── all_accidents.json           # 기존 890건·중복 확인 기준
│   │   ├── collection/state.json        # 사이렌 수집 상태
│   │   ├── downloaded_cards/            # 원본 이미지
│   │   ├── raw_local/                   # 로컬 OCR 결과
│   │   └── structured/                  # 최종 개별 JSON
│   ├── moel/                            # 로컬에 빈 구조만 준비
│   │   ├── collection/state.json        # 빈 파일, 상태 형식 미정
│   │   ├── raw/
│   │   ├── attachments/
│   │   └── structured/
│   ├── laws/                            # 법령 XML
│   ├── chunked_laws/                    # 법령 청크
│   └── embeddings/                      # 기존 법령 벡터·메타데이터
├── sql/
│   ├── schema.sql
│   └── migrations/
│       └── 001_sirens_content.sql
├── tests/
│   ├── __main__.py                      # 외부 네트워크 차단 테스트 실행기
│   ├── unit/
│   │   ├── test_kosha_collection.py
│   │   ├── test_local_ocr.py
│   │   ├── test_ocr_layout.py
│   │   ├── test_description_facts.py
│   │   ├── test_siren_pipeline.py
│   │   └── test_erd_ingestion.py
│   └── fixtures/kosha/
│       ├── list.json
│       └── new-files.json
├── archive/                             # 로컬 보관, Git 제외
│   ├── maintenance/                     # 완료한 과거 보정·검증 코드
│   ├── tests/                           # 과거·보정 전용 테스트
│   └── backups/
│       ├── code/
│       ├── json/
│       └── db/
├── .env                                 # 실제 인증정보, Git 제외
├── .env.example
├── .gitignore
├── requirements.txt
└── README.md
```

트리에서는 패키지별 `__init__.py`와 가상환경·Git 내부 파일·캐시·개별 데이터 파일을 생략했습니다.

MOEL 영역은 폴더와 빈 파일만 준비한 상태입니다. 수집·정규화·적재 로직은 아직 구현하지 않았습니다. 기존 KOSHA 코드는 기관별 패키지로 옮기고 import 경로만 변경했습니다.

MOEL의 데이터 디렉터리와 빈 `state.json`은 로컬에만 생성했으며 Git에서 제외합니다. 새 클론에서는 필요할 때 같은 경로를 생성해야 합니다. 빈 `state.json`에는 아직 JSON 데이터나 상태 스키마를 작성하지 않았습니다.

`collect.py`는 수집만 실행하는 CLI이며 실제 KOSHA 수집 로직은 `app/collectors/kosha/collector.py`에 있습니다. `scripts/sirens/run.py`는 이 수집 로직을 직접 호출해 OCR·구조화·임베딩·적재로 연결합니다.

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
```

OCR 처리에서는 준비된 로컬 모델만 읽습니다. OCR 모델은 `PP-OCRv5_server_det`와 `korean_PP-OCRv5_mobile_rec`이며, 각 모델 폴더에 `inference.json`, `inference.pdiparams`, `inference.yml`이 필요합니다. 사이렌 임베딩과 검색 질의는 공통 `text-embedding-3-small` 모델과 `dimensions=1536` 설정을 사용합니다. 임베딩 모델 다운로드는 필요하지 않으며, 실제 실행 시 `OPENAI_API_KEY`가 필요합니다.

### DB 준비

현재 파이프라인은 이미 준비된 1536차원 DB를 사용합니다. `sirens.image_key`·`document_attachment.storage_key` 컬럼, `sirens.content_id` 연결과 `sirens.embedding`·`document_chunks.embedding`의 `vector(1536)` 정의를 실행 전에 SELECT로 검사합니다. DB 구조를 변경하거나 기존 벡터를 자르기·패딩·재생성하지 않습니다.

`sql/schema.sql`, `sql/migrations/001_sirens_content.sql`, `scripts/sirens/migrate.py`는 이전 1024차원 구성의 이력입니다. 현재 1536차원 DB 오류를 해결하려고 해당 마이그레이션을 실행하지 마세요. 기존 벡터가 다른 모델로 생성되었다면 차원이 같더라도 같은 의미 공간이라고 보장할 수 없습니다. 기존 벡터의 모델 확인과 일괄 재임베딩은 별도 작업이며 신규 적재가 자동 수행하지 않습니다.

## 실행

프로젝트 루트에서 실행합니다.

```bash
# 기본: 목록 최대 3페이지 조회, 신규 이미지 개수 제한 없이 수집 후 구조화·적재
.venv/bin/python -B -m scripts.sirens.run

# 처리량 제한
.venv/bin/python -B -m scripts.sirens.run --max-downloads 1 --max-ocr 1 --max-pages 3

# 신규 다운로드·OCR 없이 기존 JSON의 DB 적재 단계까지 실행
.venv/bin/python -B -m scripts.sirens.run --max-downloads 0 --max-ocr 0

# 기본 3회 실패 후 보류되는 한도 변경 / 보류 건도 이번에 한 번 재시도
.venv/bin/python -B -m scripts.sirens.run --max-attempts 5
.venv/bin/python -B -m scripts.sirens.run --retry-failed --max-ocr 1
```

원본 URL 기반 UUID5를 사용하며 OCR·LLM 호출 전에 DB의 UUID·원본 URL·제목으로 중복을 다시 확인합니다. DB 조회가 실패하면 유료 처리를 시작하지 않습니다. 구조화 프롬프트에 DB의 재해유형 목록을 전달하고, null·목록 밖의 값은 해당 건만 실패 처리합니다. 신규 사고만 임베딩하고, 사고와 연결 테이블을 한 사고 단위의 트랜잭션으로 커밋합니다. 검증·임베딩·INSERT가 실패해도 다른 사고를 계속 적재합니다. 기존 한글 구조화 JSON과 `raw_local/` OCR 캐시는 유지합니다. 전체 실행은 파일 잠금으로 동시 실행을 막습니다.

재해유형은 DB 이름과 정확히 일치하는 항목을 우선합니다. 일치하지 않더라도 `질식(추정)`·`질식 (추정)`처럼 끝에 `(추정)`이 붙은 경우, 기본 분류 `질식`이 DB 목록에 있을 때만 해당 ID로 매칭합니다. JSON의 `재해유형`·사고 내용과 임베딩 입력의 추정 표현은 원문 그대로 유지합니다. 다른 괄호나 유사어는 임의로 제거·재분류하지 않습니다. 이전 실패로 보류된 건은 `--retry-failed`를 사용하면 재시도할 수 있습니다.

실패 횟수·단계·사유·시각은 `data/sirens/failures/ocr.json`과 `insert.json`에 기록합니다. API·DB 예외 원문 대신 오류 코드와 예외 종류를 저장합니다. OCR·구조화 처리와 DB 적재는 각각 동일 입력이 기본 3회 실패하면 보류하며, 성공하면 이력을 지웁니다. `--max-attempts`로 한도를 바꾸고 `--retry-failed`로 보류 건을 실행당 한 번 재시도할 수 있습니다. 구조화 JSON 내용이 수정되면 적재 실패 횟수는 새 입력 기준으로 다시 계산합니다. `--max-ocr` 한도는 중복·보류 건을 제외한 처리 건수에 적용됩니다. 실패 또는 보류가 남으면 종료 코드 1을 반환하고, 처리량 제한으로 다음 실행에 미룬 건만 있으면 0을 반환합니다.

사고·배포 날짜와 시각은 필수이며 날짜 영역을 다시 읽어 검증합니다. 원본 요일이 달력과 다르면 경고를 남기고 인쇄된 날짜·요일을 보존합니다. `--upload-images`를 사용하면 원본 카드를 S3에 업로드한 뒤 JSON의 `원본이미지`를 S3 객체 키로 교체하고 같은 키를 DB `sirens.image_key`에 저장합니다. JSON에 별도의 `image_url` 필드를 만들지 않습니다.

### 이미지 DB 컬럼 확인

SQL 파일을 바꿔도 기존 DB의 컬럼명은 자동으로 변경되지 않습니다. 다음 명령은 `DATABASE_URL`이 가리키는 DB에서 이미지 저장 관련 테이블의 컬럼명만 읽기 전용으로 조회합니다. AWS에는 접속하지 않고 DB 데이터·구조도 변경하지 않습니다. 연결 문자열·인증정보는 출력하지 않습니다.

```bash
.venv/bin/python -B -m scripts.sirens.check_schema
```

결과의 `columns`는 실제 컬럼명이고 `missing`은 코드가 필요로 하지만 없는 컬럼입니다. `sirens.image_key`, `document_attachment.storage_key`가 없고 예전 `image_url`·`storage_url`이 있다면, 대상 DB와 적용한 스키마를 대조해야 합니다. 업로드 명령의 DB 반영 모드는 이 검사를 S3 업로드와 JSON 변경 전에 실행하여 동일한 컬럼 오류가 모든 사고에서 반복되지 않게 합니다. 이 검사는 이미지 갱신에 필요한 컬럼만 검사하며 전체 파이프라인의 임베딩 차원 검사를 대신하지 않습니다.

### 원본 카드 S3 업로드

`.env.example`의 S3 항목을 참고해 실행할 컴퓨터의 `.env`에 `AWS_REGION`, `S3_BUCKET`과 인증 정보를 직접 설정합니다. SDK의 AWS 프로필·역할 인증도 사용할 수 있습니다. 설정과 키는 출력하지 않습니다. 다음 명령에서 `--apply`를 빼면 AWS 설정을 읽거나 S3·DB에 접속하지 않는 로컬 미리보기입니다.

```bash
# 의존성 설치
.venv/bin/python -m pip install -r requirements.txt

# 기존 통합 JSON과 structured/*.json의 로컬 원본 이미지 점검 (파일 변경 없음)
.venv/bin/python -B -m scripts.sirens.upload_images

# S3 업로드 → JSON 원본이미지 객체 키 교체·사고이미지 제거 → 기존 DB 이미지 키 갱신
.venv/bin/python -B -m scripts.sirens.upload_images --apply

# 한 건으로 먼저 실행하거나, JSON만 변경하고 DB 갱신은 생략
.venv/bin/python -B -m scripts.sirens.upload_images --apply --max-images 1
.venv/bin/python -B -m scripts.sirens.upload_images --apply --skip-db

# 지정한 JSON 파일·폴더만 처리 (--input 반복 지정 가능)
.venv/bin/python -B -m scripts.sirens.upload_images --apply --input data/sirens/structured

# 이후 신규 수집 파이프라인: 수집 → OCR·구조화 → S3·JSON → 임베딩·DB 적재
.venv/bin/python -B -m scripts.sirens.run --upload-images

# 수집·OCR 없이 이미 만들어진 structured JSON의 업로드와 신규 DB 적재만 실행
.venv/bin/python -B -m scripts.sirens.run --upload-images --max-downloads 0 --max-ocr 0
```

실행 결과 JSON의 `uploaded`는 새 업로드, `reused`는 기존 S3 객체 재사용, `json_updated`는 변경된 파일 수입니다. `database_updated`·`database_unchanged`·`database_missing`은 각각 기존 DB 행의 갱신·동일 객체 키·UUID 미등록 건수입니다. 단독 업로드 명령은 기존 행의 이미지 키만 갱신합니다. `database_missing`이 있으면 종료 코드 1을 반환하며, 신규 structured 사고의 INSERT는 `run --upload-images`로 수행합니다. 업로드 모드에서는 S3에서 확인된 객체 키가 없는 사고를 임베딩·신규 INSERT하지 않습니다. 일반 `run`은 기존 동작을 유지하며 AWS 설정을 읽지 않습니다.

JSON의 `원본이미지`가 `downloaded_cards/카드.png`에서 `sirens/originals/UUID/파일해시.png` 형태의 객체 키로 바뀝니다. 기존 S3·설정된 CloudFront URL도 같은 명령을 재실행하면 S3 객체를 확인한 뒤 키로 바뀝니다. 서명 URL은 변환 입력으로 받지 않습니다. 출처인 `이미지링크`는 보존하고 `사고이미지`는 제거합니다. 별도 JSON 백업은 생성하지 않으며 임시 파일에 완전히 저장한 뒤 원자적으로 교체합니다. S3 키는 사고 UUID·이미지 SHA-256으로 고정하며 이미 있는 객체는 메타데이터를 확인해 재사용합니다. DB 실패 후에도 JSON의 객체 키는 남으므로 재실행 시 다시 업로드하지 않습니다. 실패한 업로드는 로컬 경로를 유지하고 그 건의 DB 갱신을 건너뜁니다. JSON 저장이 실패하면 해당 파일의 DB 갱신도 하지 않습니다.

기존 DB 행은 UUID·출처를 대조하고 `sirens.image_key`과 연결된 원본 첨부의 `storage_key`만 건별 트랜잭션으로 갱신합니다. 본문·분류·기존 임베딩·DB 구조·수집기 코드는 변경하지 않습니다. S3에는 `PutObject`·`GetObject` 권한이 필요하며, 없는 객체의 HEAD 조회를 404로 구분하려면 해당 prefix의 `ListBucket` 권한도 필요합니다.

영구 저장 값은 URL이나 AWS 인증 키가 아닌 S3 객체 키입니다. 버킷은 실행 환경의 `S3_BUCKET`으로 정하며, 객체를 보존하는 동안 키를 계속 사용할 수 있습니다. 버킷 정책·공개 권한은 코드가 변경하지 않습니다. `S3ImageStore.access_url(key)`는 화면에 표시할 때 호출할 수 있는 헬퍼입니다. `S3_PUBLIC_BASE_URL`이 있으면 CloudFront 주소를 조합하고, 없으면 기본 900초짜리 S3 서명 URL을 생성합니다. 반환된 서명 URL은 JSON·DB에 저장하지 않습니다. CloudFront의 읽기 권한·OAC 구성과 서비스의 조회 응답 연결은 별도로 준비해야 합니다. 선택 항목 `S3_PREFIX`의 기본값은 `sirens/originals`입니다.

### JSON 형식

기존 필드와 값을 보존하고 `지역`, `기인물`, `수집정보`, `게시판링크`, `원본이미지`를 유지합니다. `사고이미지` 필드는 신규 JSON에서 생성하지 않고 기존 JSON 처리 시 제거합니다. 수집 기록과 같은 사고의 기존 JSON·실제 파일로 확인되는 값만 보충하고, 모르는 값은 null 또는 빈 객체로 둡니다. 기존 경로 값은 파일이 현재 없어도 덮어쓰지 않습니다.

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
