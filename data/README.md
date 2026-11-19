# 로컬 데이터 안내

| 경로 | 내용 | 관리 |
|---|---|---|
| `moel/press/raw` | 수집 게시물 원문 JSON·HTML | 원문·수정본 유지 |
| `moel/press/attachments` | PDF·HWP/HWPX | 원본 유지, 파일 ID로 구분 |
| `moel/press/structured` | PDF 구조화 결과 | 원본 SHA-256으로 재사용 |
| `moel/press/chunks` | 본문·표 청크 | UUID·버전·페이지 유지 |
| `moel/press/embeddings` | OpenAI 1536차원 벡터 | 같은 입력은 재사용 |
| `moel/press/collection` | 수집 이력·잠금 | 재실행 복구에 필요 |
| `moel/press/pipeline` | 단계별 성공·대기·실패 | 재실행 복구에 필요 |
| `moel/press/reports` | 검증·검색 평가·초기 적재 기록 | 날짜별 보관 |
| `sirens` | 사이렌 이미지·수집 상태·OCR·개별 JSON | 기존 DB·코드에서 사용 |
| `models/ocr` | 사이렌 OCR 모델 | 실행에 필요 |
| `laws`, `chunked_laws`, `embeddings` | 기존 법령 원문·청크·벡터 | 법령 초안 코드에서 사용 |
| `db/migrations` | DB 스키마 전환 백업 | 복구용 유지 |

이전 보도자료 `moel/raw` 등의 데이터는 `moel/press`로 이동했습니다.
DB·JSON의 출처 경로와 관련 검증 해시도 맞췄으며 원문·청크 UUID·벡터는 유지했습니다.
과거 검증 복사본과 정리 전 백업은 `../archive/backups/moel/press_cleanup_20261119/`에 있습니다.
정리 전 파일 위치와 SHA-256은 `before.json`, 이동 내역은 `changes.json`,
현재 원본으로 대체한 중복 파일은 `deduplicated_originals.json`을 확인합니다.
