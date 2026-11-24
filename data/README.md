# 로컬 데이터 안내

원본과 재실행에 필요한 산출물·상태만 현재 데이터 폴더에 둡니다. 모델과 법령 보존 자료를 제외하면 소스별로 경로를 구분합니다.

| 경로 | 내용 | 유지 이유 |
|---|---|---|
| `moel/<소스>/raw/` | 상세 HTML·원문 | 출처 확인 |
| `moel/<소스>/attachments/<게시물ID>/` | 첨부 원본 | 추출·원문 제공 |
| `moel/<소스>/structured/<게시물ID>/<첨부ID>.json` | 첨부별 구조화 JSON | 해시 기반 재사용 |
| `moel/<소스>/chunks/<게시물ID>/<첨부ID>.json` | 첨부별 청크 JSON | UUID·페이지·원문 근거 유지 |
| `moel/<소스>/embeddings/<게시물ID>/<첨부ID>.json` | 임베딩을 실행하는 소스의 첨부별 벡터 | API 재호출 비용 절약 |
| `moel/<소스>/collection/` | 수집 상태·잠금 | 최초 수집 구간·실패 복구 |
| `moel/<소스>/pipeline/` | 배치 잠금 및 적재 파이프라인 상태 | 동시 실행 방지·재실행 |
| `moel/lawmaking/notices/<게시물ID>.json` | 공고번호·의견 제출 정보와 출처 | 예고 단위 조회·적재 |
| `sirens/all_accidents.json` | 사이렌 기준 JSON | 기존 자료·중복 확인 |
| `sirens/downloaded_cards/` | 원본 이미지 | OCR·출처 확인·S3 보관 |
| `sirens/raw_local/` | 로컬 OCR 캐시 | 재처리 비용·시간 절약 |
| `sirens/structured/` | 개별 구조화 JSON | 재적재·실패 복구 |
| `sirens/collection/`, `sirens/failures/` | 수집·실패 상태 | 중복 방지·재시도 한도 |
| `models/ocr/` | OCR 모델·런타임 캐시 | 사이렌 OCR 실행 |
| `laws/effective/`, `chunked_laws/effective/` | 시행일별 법령 XML·조문 청크 | 같은 MST의 서로 다른 시행본을 보존 |
| `embeddings/laws/` | 별도 실행으로 생성하는 1536차원 법령 원문 색인 | 공통 모델로 로컬 검색 |
| `laws/`, `chunked_laws/`, `embeddings/`의 기존 파일 | 기존 법령 XML·청크·BGE 벡터 | 기존 법령 결과와 검색을 보존 |

MOEL 문서 소스명은 `press`(보도자료), `revision`(최근 제·개정 법령), `lawmaking`(입법·행정예고), `instruction`(훈령·예규·고시), `investigation`(재해조사보고서)입니다. 첨부 산출물은 `<단계>/<게시물ID>/<첨부ID>.json`에 저장하며, 청크 JSON 하나에 해당 첨부의 여러 청크가 들어 있습니다.

게시물 단위의 수집 JSON은 보도자료와 재해조사보고서의 경우 `raw/<게시물ID>.json`, 법령 게시판 세 곳은 `structured/<게시물ID>.json`에 둡니다. 보도자료의 원문 수정본과 처리 이력은 해당 단계의 `revisions/` 경로에서 보존합니다. 재해조사보고서는 `collection/sync.json`에 수집 상태를, `pipeline/state.json`에 처리 단계를 기록합니다.

`revisions/`는 한 번 쓰고 버리는 검증 데이터가 아닙니다. 수정 전 원문·청크·벡터를 보존하므로 일괄 삭제하지 않습니다. 원본 이미지는 오래됐다는 이유만으로 삭제하지 않습니다. OCR 모델 내부 캐시도 실행 환경에 영향을 줄 수 있어 이번 정리 대상에서 제외했습니다.

다음 일회성 산출물은 삭제했습니다.

- `moel/press/reports/`: 과거 적재·파이프라인·검색 평가 보고서, 로그, 평가용 질의 벡터
- `sirens/audit/`, `sirens/exports/`: 과거 감사·내보내기 검증 산출물

복구용 `.dump`·`.sql`은 삭제하지 않고 `../archive/backups/db/`로 옮겼습니다. 이전 `data/db/migrations/` 폴더도 이 위치로 정리했습니다. 코드 정리 전 백업과 삭제·이동 목록, 보존 파일 SHA-256은 `../archive/backups/code/structure_cleanup_*/`에서 확인합니다.

보도자료 신규 적재는 S3 객체 키를 DB에 저장하지만 로컬 원본·추출 JSON의 출처 경로는 유지합니다. 이번 폴더 정리에서는 기존 DB 값을 변경하지 않았습니다. `.env`, 가상환경, 실제 데이터·벡터·모델·상태와 `archive/`는 Git에 포함하지 않습니다. 이 안내와 `sirens/all_accidents.json`은 Git에서 관리합니다.
