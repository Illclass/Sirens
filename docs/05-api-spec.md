# 조회 API 명세서

DB에 적재된 일일 리포트를 읽기만 하는 FastAPI 앱(`app/api/`)입니다. 서버 연동 테스트용이며 인증이 없으므로 클러스터 내부에서만 접근합니다.

- **기본 주소:** `http://<서비스>:8000`
- **문서:** `/docs`(Swagger UI), `/openapi.json`. 저장소 사본은 [api/openapi.json](api/openapi.json)입니다.
- **형식:** JSON, UTF-8. 날짜는 `YYYY-MM-DD`(KST 발행일)입니다.

## 1. 경로 목록

| 메서드 | 경로 | 설명 | 응답 코드 |
|---|---|---|---|
| GET | `/health` | 프로세스 확인(DB를 보지 않음). livenessProbe용 | 200 |
| GET | `/health/db` | DB에 `SELECT 1`. readinessProbe용 | 200, 503 |
| GET | `/reports/daily` | 전사 일일 리포트 요약 | 200, 404, 422, 503 |
| GET | `/reports/daily/{report_date}/{domain}` | 분야별 일일 리포트 | 200, 404, 422, 503 |

`/`로 접속하면 `/docs`로 이동합니다.

## 2. 헬스체크

```bash
curl http://localhost:8000/health
curl http://localhost:8000/health/db
```
```json
{"status": "ok"}
```

DB에 연결하지 못하면(설정 누락 포함) 503을 돌려줍니다. 응답에는 오류 종류만 담고 접속 정보는 넣지 않습니다.
```json
{"status": "error", "error": "OperationalError"}
```

## 3. 전사 일일 리포트 요약

`GET /reports/daily?date=YYYY-MM-DD`

| 파라미터 | 위치 | 필수 | 설명 |
|---|---|---|---|
| `date` | query | 아니오 | 발행일. 생략하면 가장 최근 리포트 |

| 필드 | 타입 | 설명 |
|---|---|---|
| `report_id` | int | 전사(DAILY) 리포트 ID |
| `report_date` | date | 발행일 |
| `title` | string | 리포트 제목 |
| `headline` | string | 분야별 항목 수 한 줄(적재 시 검토 후보 포함 집계) |
| `summary` | string | '먼저 확인' 항목, 줄마다 "분야 · 제목" |
| `domains` | object | 분야별 항목 수(주 담당 + 참조, 검토 후보 제외). **화면 집계에는 이 값을 사용** |
| `trends` | array | 분야별 '최근 동향' `{title, body}`. 제목은 "M5 최근 동향" 형식 |

```json
{
  "report_id": 1,
  "report_date": "2026-11-13",
  "title": "안전보건 일일 리포트 2026-11-13",
  "headline": "M1 0건 · M2 5건 · M3 0건 · M4 0건 · M5 4건 · M6 4건 · M7 0건",
  "summary": "M2 · 「위험기계·기구 안전인증 고시」 일부개정안 행정예고\nM5 · 지붕패널 설치 작업 중 채광창을 밟고 떨어져 사망",
  "domains": {"M1": 0, "M2": 4, "M3": 0, "M4": 0, "M5": 4, "M6": 4, "M7": 0},
  "trends": [{"title": "M5 최근 동향", "body": "최근 30일 사이렌 '떨어짐'은 16건으로 직전 10건보다 증가했다. 고소 작업 전 추락 방호 상태를 확인하는 데 특별히 신경 써야 한다."}]
}
```

## 4. 분야별 일일 리포트

`GET /reports/daily/{report_date}/{domain}`

| 파라미터 | 위치 | 필수 | 설명 |
|---|---|---|---|
| `report_date` | path | 예 | 발행일 |
| `domain` | path | 예 | `M1`~`M7`(소문자 가능) |

분야별 리포트(CUSTOM 행)를 읽습니다. 분야별 행이 없는 이전 날짜는 전사 리포트(DAILY)에서 그 분야 항목과 최근 동향만 골라 돌려주며, 이때 `title`·`headline`·`summary`는 `null`입니다.

| 필드 | 타입 | 설명 |
|---|---|---|
| `report_id` | int | 분야 리포트 ID(이전 날짜는 전사 리포트 ID) |
| `report_date`, `domain` | date, string | 발행일, 분야 |
| `title`, `headline`, `summary` | string \| null | 분야 리포트 제목, 항목 수, '먼저 확인' 제목 |
| `trends` | array | '최근 동향' `{title, body}` |
| `items` | array | 리포트 항목(주 담당 → 참조, 검토 후보 제외) |

**`items[]` 항목**

| 필드 | 타입 | 설명 |
|---|---|---|
| `kind` | string | 블록 종류(항목은 `SECTION`) |
| `evidence_id` | string | 근거 ID(`siren:<UUID>` 또는 `document:<ID>`) |
| `content_id` | int \| null | 소식 콘텐츠 ID |
| `domain`, `group` | string | 분야, `primary`(주 담당) 또는 `references`(참조) |
| `section` | string | `incident`(현장 사고) · `law`(법령·제도) · `verdict`(판결·수사) · `policy`(보도자료) |
| `feed` | string \| null | 원천 피드(`KOSHA_SIRENS`, `MOEL_PRESS` 등) |
| `title`, `facts` | string | 제목, 핵심 내용 |
| `body` | string \| null | 화면용 본문(핵심 내용 + 확인 항목 + 분석 요약) |
| `details` | array | 분야별 확인 항목 `{label, text}` |
| `priority_line` | string | '먼저 확인'에 오른 경우 그 문장 |
| `ai_impact` | object \| null | AI 업무 영향 판단으로 붙은 참조일 때 `{task, reason}` |
| `citations` | array | 인용 원문 `{source, quote, chunk_id, page_number, source_url}` |
| `imageContentId` | int \| null | 사이렌 카드 이미지를 가진 콘텐츠 ID |
| `accident_date`, `published_date` | date \| null | 사고일, 게시일 |
| `accident_type`, `region`, `cause_object` | string \| null | 재해유형, 지역, 기인물 |
| `source_url` | string \| null | 원문 링크 |
| `analysis` | object \| null | 심층 분석 요약(사고: `causes`, `rules`, `similar`, `trends`, `history` / 법령: `background`, `changes`, `obligations`, `history`, `issues`) |

```json
{
  "report_id": 105,
  "report_date": "2026-11-10",
  "domain": "M5",
  "title": "M5 위험성평가·중대재해 대응 일일 리포트 2026-11-10",
  "headline": "M5 7건",
  "summary": "폐기물 처리 사업장 컨베이어 위 절단 작업 중 추락",
  "trends": [{"title": "최근 동향", "body": "최근 30일 사이렌 '떨어짐'은 …"}],
  "items": [
    {
      "kind": "SECTION",
      "evidence_id": "siren:6d21acf4-2ba3-5de9-b77e-234592f7b311",
      "content_id": 1015,
      "domain": "M5",
      "group": "primary",
      "section": "incident",
      "feed": "KOSHA_SIRENS",
      "title": "지붕패널 설치 작업 중 채광창을 밟고 떨어져 사망",
      "facts": "경남 김해시 물류창고 지붕 위에서 지붕패널 설치 작업을 위해 이동하던 중 채광창을 밟고 떨어져 사망했다.",
      "details": [{"label": "위험성평가 재검토", "text": "지붕 작업 위험성평가에서 이동 중 채광창을 밟거나 추락할 위험이 빠지지 않았는지 확인합니다."}],
      "citations": [{"source": "description", "quote": "채광창을 밟고 떨어져 사망", "chunk_id": null, "page_number": null, "source_url": "https://portal.kosha.or.kr/…"}],
      "imageContentId": 1015,
      "accident_type": "떨어짐",
      "region": "경남 김해시",
      "analysis": {"kind": "incident", "causes": ["추정: 채광창에 견고한 덮개나 안전한 이동용 발판이 설치되지 않았을 가능성이 있다."], "rules": ["산업안전보건기준에 관한 규칙 제45조(지붕 위에서의 위험 방지)"]}
    }
  ]
}
```
예시의 `…`는 문서에서 줄인 부분입니다.

## 5. 오류 응답

| 상황 | 코드 | 응답 |
|---|---|---|
| 해당 날짜 리포트 없음 | 404 | `{"detail": "해당 날짜의 일일 리포트가 없습니다."}` |
| 분야 코드 오류(예: `M9`) | 404 | `{"detail": "담당 분야는 M1, M2, M3, M4, M5, M6, M7 중 하나입니다."}` |
| 날짜 형식 오류 | 422 | FastAPI 입력 검증 오류 형식 |
| DB 연결·조회 실패 | 503 | `{"status": "error", "error": "<오류 종류>"}` |

## 6. 동작 방식
- 요청마다 읽기 전용 DB 연결을 열고 닫습니다(연결 제한 5초, 쿼리 제한 10초).
- 리포트 생성 같은 오래 걸리는 작업은 API에서 하지 않습니다. 데이터는 `run_daily --store`가 적재합니다([리포트 생성·출력 설계서](04-report-generation.md)).
- 로컬 실행: `uvicorn app.api.main:app --reload --port 8000`
