# 산출물 문서

SafeSiren AI의 데이터 수집부터 리포트 생성·조회까지의 설계·검증 산출물입니다. WBS의 '산출물 링크/저장 위치'는 이 문서들을 가리킵니다.

| 문서 | 내용 | 관련 WBS |
|---|---|---|
| [01. 데이터 수집·적재 정의서](01-data-pipeline.md) | 수집 대상·주기·처리 단계·검증·적재 테이블·적재 현황 | 2.1.2, 2.2.x, 2.3.x |
| [02. 담당 분야 배정 규칙 정의서](02-routing-rules.md) | M1~M7 업무, 배정 규칙, 사고 신호, AI 업무 영향, 먼저 확인·분석 우선순위 | 2.1.3, 2.4.1, 2.4.2, 2.5.5 |
| [03. AI 분석 설계서](03-ai-analysis.md) | LangGraph 조사 흐름, 근거 검증, 사고·법령 에이전트, 추세·최근 동향 | 2.5.x |
| [04. 리포트 생성·출력 설계서](04-report-generation.md) | `run_daily` 단계, 초안 검증, 리포트 구성, 출력 양식, DB 적재 | 2.4.3~2.4.6, 2.6.1 |
| [05. 조회 API 명세서](05-api-spec.md) | 경로·파라미터·응답 필드·예시·오류 ([OpenAPI](api/openapi.json)) | 2.6.3 |
| [06. 배포·운영 가이드](06-deploy-operations.md) | CI/CD, 실행 단위, 환경 변수, 인프라 요청, 배포 후 확인, 장애 대응 | 2.2.7, 2.6.2, 2.6.4, 2.6.5 |
| [07. 테스트 결과서](07-test-report.md) | 단위·통합 테스트 결과, 실데이터 검증, 알려진 제한 | 전 영역 |
| [리포트 결과물 예시](samples/README.md) | 2026-11-10 전사·M1~M7 PDF | 2.4.x |
| [수집·적재 결과물 샘플](samples/data/README.md) | 사이렌 원본·OCR·구조화, 고용노동부 문서 구조화·청크, 뉴스·판결 추출, 리포트 실행 데이터 | 2.2.x, 2.3.x, 2.4.x, 2.5.x |

- **작성 기준:** 2026-11-28 `develop`과 조회 API(`feat/api`)를 합친 상태입니다.
- **설정 문서:** 배정 규칙 정의서의 분야·규칙 표는 `app/reports/routing.json`에서 옮긴 것이라, 설정을 바꾸면 문서도 함께 갱신해야 합니다.
- **API 명세:** OpenAPI 사본(`api/openapi.json`)은 API를 바꾸면 다시 내보냅니다.
  ```bash
  python -c "import json; from app.api.main import app; json.dump(app.openapi(), open('docs/api/openapi.json','w'), ensure_ascii=False, indent=2)"
  ```
