# SafeSiren

산업안전 소식을 수집하고 담당자의 업무와 연결해 분석·보고서를 제공하는 프로젝트입니다. 현재 구현된 수집·적재 경로와 향후 분석 기능을 구분합니다.

| 소스 | 현재 구현 범위 | 실행 위치 |
|---|---|---|
| KOSHA 사이렌 | 수집 → 로컬 OCR → GPT 구조화 → 선택적 S3 보관 → 임베딩 → DB 적재 | `scripts/sirens/` |
| MOEL 보도자료 | 수집 → PDF 구조화 → 청킹 → 임베딩 → S3 원본 보관 → DB 적재 | `scripts/moel/press/` |
| MOEL 최근 제·개정 법령 | 최초 100건과 이후 신규·정정 게시물 수집, PDF·HWPX 구조화·청킹, S3 원본 보관, 임베딩, DB 적재 | `scripts/moel/revision/` |
| MOEL 입법·행정예고 | 최초 100건과 이후 신규·정정 게시물 수집, PDF·HWPX 구조화·청킹, S3 원본 보관, 임베딩, 예고 상세·청크 적재 | `scripts/moel/lawmaking/` |
| MOEL 훈령·예규·고시 | 최초 100건과 이후 신규·정정 게시물 수집, PDF·HWPX 구조화·청킹, S3 원본 보관, 임베딩·DB 적재 | `scripts/moel/instruction/` |
| MOEL 재해조사보고서 | 최초 100건과 이후 신규 게시물 수집, PDF 구조화·청킹, 임베딩, DB 적재 | `scripts/moel/investigation/` |
| 중대재해 알림e 조사통계 | 잠정·확정 집계 수집·검증, 선택적 DB 적재 | `scripts/moel/fatal_accident_statistics/` |
| 산업안전 법령 원문 | 국가법령정보센터 현행 XML 수집·조문 청킹, 별도 로컬 임베딩 명령 | `scripts/laws/` |

담당 분야별 맞춤 리포트의 근거를 읽기 전용으로 조회하고 일일 HTML 초안을 생성할 수 있습니다. 게시·메일 발송은 향후 구현 범위입니다.

## 뉴스 검색 범위 확인

`.env`에 NAVER API HUB의 `NAVER_CLIENT_ID`와 `NAVER_CLIENT_SECRET`을 설정합니다.

```bash
.venv/bin/python -m scripts.news.collect
.venv/bin/python -m scripts.news.collect --days 14 --query '작업자 추락 사망' --query '공장 끼임 사고'
```

기본 검색어 10개에는 `노동자 추락`, `작업자 치여 숨져`, `작업자 맞아 숨져` 등 사이렌 비교에서 사용한 보도 표현이 포함됩니다. `--query`를 지정하면 기본 검색어를 대체합니다. 최신순으로 검색어마다 최대 5페이지를 조회하고 기간 내 결과 수와 고유 기사 URL 수를 JSON으로 출력합니다.

`cutoff_reached`는 기간 경계에 도달했음을, `results_exhausted`는 검색 결과가 끝났음을, `page_limit`은 기간 전체를 확인하기 전에 페이지 한도에 도달했음을 뜻합니다. 검색어별 실패는 `error`로 표시하며 다른 검색어의 집계도 출력합니다. 종료 코드 1은 조회 실패가 포함됐다는 뜻입니다.

### 사이렌에 없는 중대 산업재해 기사 수집

`--save`를 사용하면 사고일·지역·작업·피해가 공개 원문에 명시된 산업재해 사망·중상 기사 중 대표 기사 한 건을 본문 및 요약과 함께 `NEWS`로 적재합니다. 시군구와 사고일·유형이 같고 개별 사고임을 구별할 근거가 없는 기사는 함께 저장하지 않습니다. 같은 사고의 신규 사이렌이 적재되면 검색 전에 기존 기사의 원문을 대조해 `REPRESENTATIVE_NEWS`로 연결합니다. 기사 분류와 요약에 기존 `OPENAI_API_KEY`를 사용합니다.

독립 기사는 기사 게시일 기준으로 리포트의 ‘현장 사고’에 포함됩니다. 사고사례(NEWS-AC)로 M6 주 담당, M5 참조에 배정합니다. 같은 기간에 해당 사고의 사이렌이 있으면 기사는 그 사이렌의 관련 보도로 표시합니다.

기본 사이렌 정기 배치에서도 독립 뉴스 수집을 실행합니다. 사이렌 적재와 대표 기사 연결을 먼저 처리한 뒤, KST 기준 오늘과 직전 이틀의 후보를 확인해 최대 10건을 적재합니다.

```bash
.venv/bin/python -m scripts.news.collect --save --days 3 --limit 10
.venv/bin/python -m scripts.news.collect --save --through 2026-11-25 --days 11 --limit 3
```

### 신규 사이렌의 관련 기사 검색

네이버 API 데이터의 저장과 서비스 사용 범위를 확인한 뒤, 대상 PostgreSQL에 `app/db/news/siren_search.sql`을 한 번 적용합니다. 이후 신규 사이렌이 적재될 때 같은 트랜잭션으로 검색 대기열이 생성됩니다. 사이렌 배치는 DB 적재 후 사고일 00:00 KST부터 지역과 기인물·재해유형으로 최신순 검색하며, 페이지 한도에 도달하면 관련도순 첫 페이지도 확인합니다. [NAVER API HUB 검색 약관 개정 공지](https://www.ncloud.com/support/notice/all/2243)

사고마다 동일 사고로 검증된 대표 기사 한 건의 제목, 언론사 원문 링크, 공개 페이지에서 추출한 본문을 적재합니다. 본문은 `source_document.body_text`에 저장하며 기존 본문이 있는 경우 보존합니다. 원문 발행일과 시각은 `source_document`에 저장하고 `content.content_date`는 원문 발행 기준으로 정렬합니다. 원문에서 발행일을 확인할 수 없으면 콘텐츠 시각에 검색 결과의 발행 시각 또는 등록 시각을 사용합니다. 여러 사고에서 같은 기사를 대표로 쓰면 기사 콘텐츠를 공유합니다.

OpenAI 웹 검색 폴백, 독립 사고 기사 추출과 기사 요약은 `gpt-6-luna`를 사용합니다. 모두 추론을 끄고 기존 원문 대조와 중복 검사를 적용합니다.

배치는 언론사의 공개 원문에서 사고일·지역·작업 경위를 같은 대목에서 확인합니다. 시각 또는 별도의 작업장 단서까지 일치한 기사 중 근거가 가장 구체적인 한 건을 `REPRESENTATIVE_NEWS`로 연결합니다. 기존 대표 기사는 재실행 시 그대로 사용합니다. 후보 기사는 실행 중 검증에만 사용합니다. 과거에 검증 뉴스가 여러 건 연결된 DB는 사고마다 대표 연결 한 건을 남긴 뒤 `siren_search.sql`의 고유 인덱스를 적용합니다.

네이버 검색과 원문 검증을 한 배치 안에서 최대 3회 연속 실행합니다. 첫 검색은 지역·기인물을 사용하고, 두 번째 검색은 장비 별칭과 세부 지역을, 세 번째 검색은 사고일과 언론 보도에 쓰이는 표현을 사용합니다. 검증된 기사가 생기면 검색을 끝냅니다.

세 번째 검색까지 검증된 기사가 없으면 `OPENAI_API_KEY`로 외부 웹 검색 도구를 한 번 호출합니다. 외부 검색의 인용 URL에 같은 원문 검증을 적용하며, 새로 저장하는 외부 기사는 `WEB_NEWS`에 등록합니다. 기존 뉴스 문서와 같은 기사 주소면 기존 콘텐츠에 연결합니다. 검색과 검증이 끝나면 확보 여부와 오류를 기록하고 작업을 종료합니다. 기존 예약 작업도 다음 배치에서 바로 처리합니다.

기인물이나 작업장 정보가 없는 경우 지역·재해유형으로 후보를 찾고, 원문 사고일·사고 시각·지역·재해유형이 맞을 때 검증합니다. 검증된 기사가 없는 사고를 다시 처리하려면 아래 명령에 사고 ID를 지정합니다.

```bash
.venv/bin/python -m scripts.news.link_sirens
.venv/bin/python -m scripts.news.link_sirens --retry-unverified <SIREN_ID>
```

### 신규 사이렌의 관련 법령 연결

배포 DB에 `app/db/sirens/law_links.sql`을 한 번 적용합니다. 신규 사이렌이 적재되면 같은 트랜잭션에서 조문 연결 대기열이 생성되고, 사이렌 배치가 적재를 마친 뒤 이를 처리합니다. 적재일(KST)에 시행 중인 법령을 확인해 원문 직접 인용(`source_citation`)을 먼저 선택하고, 작업 기준에 따른 예방 참고(`related_work`)를 포함해 최대 세 조문을 저장합니다. 시행본이나 청크가 아직 없는 조문은 다음 날 다시 확인합니다. 기존 연관 법령 API는 저장된 조문을 조회하며, 연결 근거 구분은 DB의 `content_law_article.relation_basis`에 남습니다.

## 맞춤 리포트 근거 조회

`app/reports/routing.json`에 M1~M7 업무와 분류 코드별 주 담당·참조·기본 조치를 관리합니다. 담당자 계정이나 `content_domain` 적재 없이 담당 코드를 선택해 조회할 수 있습니다.

```bash
.venv/bin/python -m scripts.reports.collect_evidence --domain M5 --domain M6 \
  --start 2026-11-18 --end 2026-11-24 --as-of 2026-11-25 \
  --output data/exports/sirens-report-evidence-m5-m6-20261118-24.json
```

게시일이 지정 기간에 속하는 사이렌·MOEL 자료와 기준일에 의견 제출 마감이 지나지 않은 예고를 조회합니다. 근거에는 원문 링크, 현재 청크의 식별자·페이지·발췌, DB에 보존된 마감일과 검증 뉴스가 포함됩니다. `primary`·`references`는 출처와 제목을 기반으로 제안한 배정이고, `review`는 문서 검토가 필요한 후보입니다. 설계 표의 분류 규칙에 더해, 주제 키워드가 없는 산업안전 법령 제·개정(`LAW-SH`, 주 담당 M2)과 안전교육·교육자료(`EDU-SH`, 주 담당 M6) 규칙을 둡니다. 재해예방시설자금·클린사업장은 안전보건관리비·예산(`LAW-BU`)으로 배정합니다. 사이렌은 설계대로 M5 주 담당, M6 참조로 배정하고, 검증 기사는 같은 사고의 근거로 함께 씁니다. 정부 정책·감독(`GOV-PO`)과 사고사례(`NEWS-AC`)는 설계의 '관련 업무 담당자'에 따라, 제목·본문·예고 상세에서 다른 규칙의 키워드가 서로 다른 2개 이상 나오면 그 규칙의 주 담당 분야를 참조로 붙입니다. 이 명령은 DB를 읽기 전용으로 사용하고 OpenAI API를 호출하지 않습니다.

관련 법령은 소식에서 직접 인용한 조문과 설정에 명시된 작업별 조문을 찾습니다. 발행 기준일에 시행 중인 적재본의 조문과 청크로 연결하고, HTML 근거란에 국가법령정보센터 조문과 적재 시행본 링크를 표시합니다.

일일 조회에서는 `--start`, `--end`, `--as-of` 대신 `--report-date 2026-11-25`를 지정합니다. 본문 대상은 발행일 전날(KST) 게시 자료입니다. 지연 공개 사고는 게시일 기준으로 선정되며, 실제 사고일은 별도 필드에 보존됩니다. 이전에 게시된 예고는 D-7, D-3, D-1, 당일에 담당 분야의 `deadline_reminders`로만 반환합니다. 게시 자료가 없는 날에도 조회 범위를 이전 날짜로 넓히지 않습니다.

M1~M7 모두 `핵심 내용 → 확인·조치 → 근거` 순서를 사용합니다. `확인·조치`에는 왜 이 업무와 관련되는지와 확인할 내용을 적고, 담당자·시점을 정해 일을 배정하지 않습니다. `먼저 확인`의 기준은 작업 전 안전조치, 오늘·내일 공식 기한, 실제 절차·점검 항목 변경 순이며 최대 3건을 표시합니다. `writing_policy`, `priority_policy` 및 분야별 `writing_guidance`는 초안 작성에 사용하는 설정입니다.

### 일일 리포트 생성

```bash
mkdir -p data/exports
.venv/bin/python -m scripts.reports.collect_evidence --report-date 2026-11-25 \
  --domain M1 --domain M2 --domain M3 --domain M4 --domain M5 --domain M6 --domain M7 \
  --output data/exports/report-evidence-2026-11-25.json
.venv/bin/python -m scripts.reports.generate_daily \
  --input data/exports/report-evidence-2026-11-25.json \
  --output-dir data/reports/2026-11-25
```

`generate_daily`는 저장된 일일 근거 JSON을 받아 `.env`의 `OPENAI_API_KEY`로 본문 초안을 작성합니다. 기본 모델은 추론 모델 `gpt-6-luna`입니다. 추론 모델에는 temperature를 보내지 않고(기본값 1만 지원), 추론 토큰을 포함해 출력 한도를 32,000토큰으로 둡니다. 같은 근거로도 실행마다 문장이 조금씩 달라질 수 있습니다. `--model gpt-4.1-mini`처럼 일반 모델을 지정하면 temperature 0, 출력 한도 16,000토큰으로 요청합니다. 응답이 출력 한도에 걸리거나 입력과 맞지 않으면 해당 배치만 한 번 다시 요청하고, 그래도 안 되면 그 배치의 항목을 원문 발췌로 대체합니다. 새로 배정된 자료가 없는 날에는 API 호출 없이 공식 기한과 빈 섹션을 표시합니다. 담당 코드·출처·공식 기한은 입력에서 가져옵니다. 모델이 선택한 근거 번호와 본문 수치를 검사한 뒤 인용문을 해당 근거에서 가져옵니다. 사이렌 사고일·시각은 코드가 표시하므로 모델 입력에서는 빼고, 인용문에는 원문 그대로 남깁니다. 검사에 실패한 항목만 한 번 다시 요청하며, 그래도 실패한 항목은 리포트 전체를 멈추지 않고 원문 발췌와 배정 규칙의 기본 조치로 대체합니다. 이런 항목은 HTML에 `자동 요약 실패(원문 발췌)`로 표시하고, `reports.json`의 `draft_failures`와 표준 오류에 사유를 남깁니다. 배정 규칙이 주 담당으로 넣은 항목은 담당 업무와 명백히 무관할 때만 모델이 제외하며, 제외한 주 담당·검토 후보는 `reports.json`의 `draft_omissions`와 표준 오류에 남깁니다. 초안 작성 전에는 업무 영향 판단을 한 번 거칩니다. 키워드 배정은 출처·제목에 묶여 있어, 예를 들어 협력업체 사고가 수급업체 담당(M3)에 가지 않는 일이 생깁니다. 모델은 이미 배정된 소식마다 나머지 분야 중 업무에 실제 영향이 있는 분야를 제안하고, 코드는 그 분야의 업무명(tasks), 원문 근거 번호(1~3개), 소식당 최대 3개 분야를 검사해 통과한 것만 참조로 추가합니다. 공식 예방대책만을 근거로 한 추가는 버리고, 도급·수급업체 업무는 하청·도급 관계가 사고 원인이나 안전관리 책임과 연결될 때만 추가합니다. 주 담당을 바꾸거나 기존 배정을 빼지는 않습니다. 이렇게 추가된 항목은 HTML에 `AI 판단`으로 표시하고, 배정 이유와 업무명은 `reports.json`에 기록합니다. 초안 모델이 원문에서 그 연결을 확인하지 못하면 원문 발췌로 채우지 않고 `draft_omissions`에 남긴 채 뺍니다. 추가 내역은 `reports.json`의 `impact_references`(항목별 근거 인용은 `ai_impact.citations`)에 남습니다. 판단 요청이 실패하면 리포트는 키워드 배정만으로 만들고 `impact_error`와 표준 오류에 경고를 남깁니다. `--no-impact`로 이 단계를 끌 수 있습니다. 결과 경로에는 담당별 HTML, 전체 목록인 `index.html`, 인용문을 포함한 `reports.json`이 생성됩니다.

분야별 리포트는 흰 배경 공문서 양식입니다. 머리글에 기본 정보와 `주요 마감일 · 의견 제출` 표를 두고, `먼저 확인` 아래에 출처 기준 3개 섹션을 세로로 배치합니다. 항목은 `○ 제목 · 주 담당/참조/검토 후보`로 표시하고, `확인·조치`에는 `AI 제안`을 표시합니다. `확인·조치`는 `routing.json`의 `detail_fields`에 정한 필드별로 나눠 씁니다. 법령·정책 문서와 일반 사고는 `업무 영향`, M5 사고는 `위험성평가 재검토·감소대책`, M6 사고는 `전달 대상·핵심 메시지·교육 포인트·공유 채널`을 씁니다. 무엇이 일어났거나 바뀌었는지는 `핵심 내용`이 맡습니다. 공식 예방대책 원문은 근거 링크와 `reports.json`에 남기고, 모델이 쓴 항목 아래에는 다시 붙이지 않습니다. 항목이 없는 섹션은 `소식 없음`으로 표시합니다.

| 섹션 | 출처 |
|---|---|
| 현장 사고 | KOSHA 사이렌, 재해조사보고서. 사고일·시각 최신순 |
| 법령·제도 변경 | 최근 제·개정 법령, 입법·행정예고, 훈령·예규·고시, 의견 제출 마감 |
| 정책·감독 결과 | 고용노동부 보도자료 |

사이렌 사고 항목에는 `근거` 아래에 그 사고의 `관련 보도`(검증 기사 링크)와 `과거 유사 사고`를 함께 붙입니다. 근거에 이미 인용한 기사는 관련 보도에 다시 넣지 않습니다.

전사 종합 `index.html`도 같은 양식과 3개 섹션을 사용하고, 사고 항목에 관련 보도와 과거 유사 사고를 붙입니다. 여러 분야에 배정된 소식은 한 번만 표시하고, `M5 주 담당`·`M6 참조` 같은 링크로 각 분야 리포트의 해당 항목에 연결합니다. 제목은 주 담당 분야의 초안을 우선합니다. 머리글에는 분야별 리포트 목록과 전체 마감일 표를, `먼저 확인`에는 분야별 우선 항목을 모아 보여줍니다. 분야별 결과만 모으므로 OpenAI를 다시 호출하지 않습니다.

`.env`의 `REPORT_SIREN_URL_TEMPLATE`(예: `https://app.example.com/sirens/{siren_id}`)을 지정하면 사이렌 제목과 유사 사고 링크가 프론트엔드 상세 화면으로 연결됩니다. 비워 두면 사이렌 제목에는 링크를 걸지 않고, 근거란과 유사 사고는 KOSHA 원본으로 연결합니다.

레이아웃이나 CSS만 바꾼 경우에는 저장된 `reports.json`으로 HTML을 다시 만듭니다. OpenAI와 DB를 호출하지 않으므로 같은 본문으로 화면만 비교할 수 있습니다. 결과는 항상 새 디렉터리에 쓰며, 기존 리포트 디렉터리는 덮어쓰지 않습니다.

```bash
.venv/bin/python -m scripts.reports.render_daily \
  --input data/reports/2026-11-25/reports.json \
  --output-dir data/reports/2026-11-25-rerender
```

### 일일 리포트 한 번에 만들기

근거 수집 → 심층 분석 → 초안·HTML → PDF를 한 명령으로 실행합니다. 결과는 `data/reports/daily/<발행일>/`에 단계별로 남습니다(`evidence.json`, `analyses.json`, `report/`, `pdf/`, `run.json`).

```bash
.venv/bin/python -m scripts.reports.run_daily --report-date 2026-11-27 --pdf
```

- 다시 실행하면 완료된 결과를 재사용합니다. 심층 분석이 전부 실패했으면 다시 시도하고, 성공하면 저장된 초안으로 HTML을 갱신합니다. 이전 PDF는 갱신 대상으로 돌리고, `--pdf`를 지정하면 새 HTML로 다시 만듭니다.
- 심층 분석이 실패하면 실행 기록에 남기고 확인된 결과만으로 리포트를 만듭니다. 근거 수집이나 초안 생성이 실패하면 1을 돌려주고 멈춥니다.
- `run.json`에 단계별 상태·시간·분석 완료·실패 건수와 초안 실패·제외 건수를 남깁니다.
- PDF는 크롬(크로미움)으로 인쇄합니다. `REPORT_CHROME_PATH` 또는 PATH에서 찾고, 없으면 PDF 단계만 건너뜁니다.
- 스케줄, 크롬 설치, 비밀값 같은 서버 환경은 인프라에서 정합니다. 서버의 사이렌·MOEL 수집 배치가 끝난 뒤 실행해야 전날 게시 자료가 들어갑니다.

### 사고 심층 분석과 법령 개정 영향 (선택)

조사 에이전트(`app/agents`, LangGraph)를 일일 근거에 배정된 사이렌과 법령·고시 개정 문서에 실행해 리포트 항목에 붙일 수 있습니다. 리포트 생성과 분리된 단계라 분석 결과를 파일로 남기고 다시 쓸 수 있습니다.

```bash
.venv/bin/python -m scripts.reports.analyze_daily \
  --input data/exports/report-evidence-2026-11-25.json \
  --output data/exports/agents/analyses-2026-11-25.json
.venv/bin/python -m scripts.reports.generate_daily \
  --input data/exports/report-evidence-2026-11-25.json \
  --analyses data/exports/agents/analyses-2026-11-25.json \
  --output-dir data/reports/2026-11-25
```

- 대상은 본문(주 담당·참조)에 배정된 항목만이며 검토 후보는 분석하지 않습니다. 항목마다 계획 모델이 도구(법령 조문, 재해조사보고서, 유사 사이렌, 사망통계, 검증 기사, 고시·보도자료, 대상 문서 본문)를 골라 조사한 뒤 결과를 씁니다.
- 결과 항목마다 인용 근거가 조사 기록에 있는지, 수치가 인용 근거에 있는지 검사하고, 실패한 항목은 한 번 다시 쓰게 한 뒤에도 실패하면 빼고 `dropped`에 사유를 남깁니다.
- 사고 항목에는 `심층 분석`(원인 추정, 적용 기준, 유사 사례의 공통점·차이점, 관련 통계)을, 법령 항목에는 `개정 영향`(개정 이유, 적용 대상, 바뀐 내용과 실무 의미, 새 의무, 위반 시 제재, 함께 볼 규정, 시행·기한, 검토 쟁점)을 표시합니다. 법령 분석의 분야별 영향은 `확인·조치`의 업무 영향에 반영합니다. 분석이 인용한 문서는 항목의 `근거`에 합치고, 재발 방지와 확인하지 못한 점은 `reports.json`에 남깁니다. 분석 문장은 자르지 않습니다. 대신 분야별 리포트가 A4 5쪽을 넘지 않도록, 분석이 있는 항목을 `routing.json`의 `analysis_priority` 순서('먼저 확인' 항목 → 주 담당 → 공식 사고 설명의 사망·부상 인원 → 개정의 새 의무 수 → 의견 제출 기한 → 최근 1년 유사 사고 → 최근 순)로 세워 한 단계씩(없음→brief→standard→full) 올리며 쪽수 추정(`app/reports/pages.py`, 크롬 PDF 인쇄 쪽수로 보정)이 5쪽 안일 때만 유지합니다. 내용이 적은 날은 전체 분석을 싣고 1~3쪽으로 끝나며, 분석 없이도 넘치면 참조·검토 후보 항목을 핵심 내용과 근거만 남깁니다. 항목별 단계와 추정 쪽수는 HTML의 `data-analysis-detail`·`data-estimated-pages`에, 전체 결과는 `reports.json`의 `analyses`, 조사 기록은 분석 JSON에 남습니다.
- DB에는 법령의 이전 버전이 없어 조문을 직접 비교하지 않고 신구조문·개정이유·신구조문대비표를 근거로 씁니다. 어떤 근거로 비교했는지는 `reports.json`의 분석 결과에 남깁니다.
- DB는 읽기 전용 세션으로 읽고, 한 항목의 실패는 다른 항목을 멈추지 않습니다. 실패한 항목은 분석 JSON의 `errors`와 표준 오류에 남습니다. 분석 대상이 리포트 근거와 다르면(다른 날짜 파일 등) 붙이지 않고 경고합니다.
- 항목 하나는 약 40~75초, 기본 3건씩 동시에 실행합니다(`--workers`, `--limit`). 에이전트 한 건만 실행하려면 `scripts.agents.run`을 씁니다.

## 폴더 구조

```text
app/
├── paths.py                   # 프로젝트·데이터·환경설정 경로
├── api/                       # 서버 테스트용 조회 API(FastAPI, 읽기 전용)
├── collectors/
│   ├── kosha/                 # 사이렌 수집·다운로드·중복 확인·상태
│   ├── news/                  # 네이버·외부 웹 검색과 언론사 원문 읽기
│   └── moel/
│       ├── client.py          # 보도자료·법령 웹 요청과 첨부 다운로드
│       ├── state.py           # 원자적 상태 저장·파일 잠금
│       ├── storage.py         # 보도자료 원본 S3 저장과 MOEL S3 키 검증
│       ├── press.py           # 보도자료 목록·상세 파싱
│       ├── law_board.py       # 법령 게시판 공통 수집·첨부 검증
│       ├── revision.py        # 최근 제·개정 법령 수집
│       ├── lawmaking.py       # 입법·행정예고 수집
│       ├── instruction.py     # 훈령·예규·고시 수집
│       ├── investigation.py   # 재해조사보고서 수집
│       └── fatal_accident_statistics.py  # 사망사고 조사통계 수집
├── documents/
│   ├── pdf/                   # 자료 종류와 무관한 PDF 처리
│   │   ├── __init__.py
│   │   ├── extract.py         # PDF 원본 글자·글꼴·좌표 읽기
│   │   ├── tables.py          # 검출된 표 셀 읽기와 선 좌표 연결 도구
│   │   ├── structure.py       # 선택된 레이아웃 규칙에 따른 구조화
│   │   └── moel/              # 보도자료·법령·예고·고시 PDF 레이아웃 규칙
│   ├── hwpx.py                # HWPX XML 본문·표·병합 셀 추출
│   └── chunkers/              # 소스별 청킹 규칙과 공통 법령 도구
├── db/
│   ├── sirens/                # 사이렌 적재·중복 조회·출처·이미지 키 동기화
│   ├── news/                  # 사이렌 뉴스 대기열·기사 연결·대표 기사 저장
│   └── moel/                  # 공통 원문 적재·스키마 검사와 소스별 콘텐츠 적재
├── news/
│   ├── pipeline.py            # 사이렌별 뉴스 검색과 검증 순서
│   ├── siren.py               # 사이렌 단서·네이버 검색어·기사 URL 정규화
│   └── verification.py        # 기사 원문과 사고 단서 대조
├── ocr/                       # 사이렌 로컬 OCR·구조화·검증
├── storage/s3_client.py       # 사이트별 정책과 무관한 S3 버킷 설정·클라이언트
├── sirens/
│   ├── accident_types.py      # 재해유형 후보 매칭
│   ├── embeddings.py          # 사이렌 적재·검색 임베딩
│   ├── image_keys.py          # 원본 이미지 S3 키 검증
│   ├── images.py              # S3 보관·JSON·DB 이미지 키 동기화
│   └── processing.py          # 원자적 JSON 저장·실패 이력·재시도 제한
└── rag/                       # 사이렌·법령·뉴스 리트리버와 질의 처리
scripts/
├── sirens/                    # collect, run, upload_images, check_schema
├── news/                      # collect, link_sirens
├── moel/
│   ├── press/                 # collect, structure, chunk, embed, load, run
│   ├── revision/              # 최근 제·개정 법령
│   ├── lawmaking/             # 입법·행정예고
│   ├── instruction/           # collect, structure, chunk, embed, load, run
│   ├── investigation/         # collect, structure, chunk, embed, load, run
│   ├── fatal_accident_statistics/ # 조사통계 검증·적재 명령
│   ├── embed_chunks.py         # MOEL 첨부 청크 임베딩과 체크포인트
│   └── law_common/            # 법령 게시판 CLI, 첨부 구조화·청크 저장·게시물 적재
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

`documents/pdf/extract.py`는 원본 텍스트·글꼴·좌표·이미지 경계를 읽고, `documents/hwpx.py`는 XML에 명시된 문단과 셀을 읽습니다. PDF의 표 감지, 문단 병합, 일반 읽기 순서는 소스별로 `documents/pdf/moel/`에서 설정합니다. `documents/pdf/structure.py`는 선택된 규칙으로 페이지를 조립합니다.

법령 게시판의 명령 입출력, 첨부 구조화, 청크 파일 저장, 게시물 적재는 `scripts/moel/law_common/`에서 공유합니다. 법령과 재해조사보고서의 임베딩은 `scripts/moel/embed_chunks.py`에서 공유합니다. S3 연결은 `app/storage/s3_client.py`에 두고, MOEL 원본 보관은 `app/collectors/moel/storage.py`, 사이렌 이미지 경로·접근 URL 정책은 `app/sirens/images.py`에서 처리합니다. 공통 DB 연결·원문/첨부 적재는 `app/db/moel/source.py`, 공통 스키마 검사는 `app/db/moel/schema.py`에 있습니다. 예고 상세가 적재됐는지 확인하는 조회는 `app/db/moel/lawmaking.py`에 있습니다.

게시판 파싱, 보도자료의 원본 이력, 조문·변경 지시·표의 청킹 경계, 예고의 제출 정보, 콘텐츠 적재 규칙은 각 소스 모듈에서 처리합니다. 훈령·예규·고시 PDF는 선으로 확인한 격자와 병합 셀을 복구하고, 청킹할 때 좌우가 확인된 대비표 연속 페이지와 가로형 2단 문서에 별도 읽기 순서를 적용합니다. HWPX 위임전결표 머리글 규칙은 `chunkers/instruction_layout.py`에 있습니다.

청킹 규칙은 소스별로 둡니다. 보도자료는 제목·붙임·본문·표를 처리합니다. 제·개정 법령은 조문·부제목·별표로 나누고, 입법·행정예고는 예고 항목과 개정 조문을 나눕니다. HWPX 대비표는 대응이 명확한 현행·개정안 셀을 묶고, 대응이 불확실한 PDF 대비표는 페이지와 원문 텍스트를 보존합니다.

`hwpx.py`는 추가 의존성이나 OCR 없이 HWPX XML의 본문·표를 `sections[].elements` 구조로 직접 추출합니다. 문서 순서는 패키지의 spine을 따르고, 표는 `rows[].cells[]`에 셀 위치와 `row_span`·`col_span`을 보존합니다. 병합된 영역의 나머지 칸은 `text: null`, `covered_by: <기준 cell_id>`로 표시해 내용을 중복하지 않습니다. 중첩 표는 해당 셀의 `elements`에 유지합니다. 제목·표 헤더의 의미는 임의로 확정하지 않습니다.

본문과 표 셀의 문단에는 `spans`로 구간별 텍스트·`char_style_id`·`font_size`(pt)·`bold`를 보존합니다. `Contents/header.xml`의 문자 서식을 run의 `charPrIDRef`로 연결하며, `font_size`는 `charPr.height / 100`인 기본 글자 크기입니다. 문단의 공백 아닌 구간이 모두 같은 서식일 때만 문단에도 해당 `font_size`·`bold`를 제공합니다. 법령 청커는 조문·별표·부칙 표시와 HWPX 문단의 서식을 함께 사용해 제목 후보를 판단합니다.

HWPX의 `sections`는 `section_index`·`source_section`으로 구분하고 요소·셀 ID를 청크 JSON의 출처에 연결합니다. DB에는 원본 S3 키와 SHA-256, 청크 텍스트를 저장하며 HWPX의 페이지 값은 `NULL`입니다. 출력 형식은 `hwpx-v3`입니다.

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
| `OPENAI_API_KEY` | 사이렌 GPT 구조화, 사이렌·MOEL 임베딩, 외부 뉴스 검색 |
| `LAW_API_OC` | 국가법령정보센터 법령 API의 OC 식별자 |
| `OCR_MODEL_DIR` | 프로젝트 기준 상대 경로 또는 절대 경로의 OCR 모델 폴더 |
| `S3_BUCKET`, `AWS_REGION` | MOEL 원본 및 사이렌 이미지 보관 |
| AWS 인증 설정 | 환경변수 또는 SDK 프로필·역할 인증 |
| `S3_PREFIX` | 사이렌만 사용, 기본 `sirens/originals` |
| `S3_PUBLIC_BASE_URL` | 사이렌 접근 URL 조합용 선택 설정 |

사이렌·MOEL·법령 원문의 신규 임베딩은 `text-embedding-3-small`, 1536차원입니다. 기존 법령 BGE-M3·1024차원 벡터는 보존합니다.

DB 스키마를 실행 중에 생성·변경하지 않습니다. MOEL 문서 파이프라인은 적재에 필요한 테이블·컬럼 및 `vector(1536)` 정의를 검사합니다. 담당 분야 M1~M7과 `route_code` 자동 분류는 아직 적재하지 않습니다.

`source_feed.last_success_at`에는 게시물 또는 법령 시행본의 적재를 완료한 시각을 기록합니다. 일부 첨부가 대기 상태인 게시물이나 롤백한 적재는 이 값을 갱신하지 않습니다. 수집 재개는 소스별 로컬 상태 파일을 기준으로 합니다.

KOSHA 사이렌은 `data/sirens/collection/state.json`에서 수집 재개 지점을 읽습니다. 새 KOSHA 적재 코드를 배포하고 이전 버전의 적재 작업이 모두 종료되면 [`app/db/drop_source_feed_cursor.sql`](app/db/drop_source_feed_cursor.sql)로 기존 `source_feed.cursor` 컬럼을 삭제할 수 있습니다.

## 실행

프로젝트 루트에서 실행합니다.

### 산업안전 법령 원문

```bash
.venv/bin/python -B -m scripts.laws.run
```

국가법령정보센터의 시행일 기준 API로 한국 시간 기준 현행 법률·시행령·시행규칙·안전보건기준 규칙을 가져옵니다. `LAW_API_OC`를 사용합니다. 원문과 조문 청크는 `data/laws/effective/`와 `data/chunked_laws/effective/`에 `법령명_법령ID_MST_시행일`로 저장합니다. 별표·서식·부칙은 원문 XML에 함께 보존합니다. 기존 경로의 원문과 청크도 재사용할 수 있습니다.

`run`은 수집 → 청킹 → 임베딩 → DB 적재까지 실행합니다. 같은 입력의 유효한 색인은 재사용하고, 신규 색인은 `data/embeddings/laws/versions/`에 입력 해시별로 저장합니다. 수집·청킹까지만 하려면 `run --chunk-only`, S3 없이 적재하려면 `run --without-s3`를 사용합니다. 기존 로컬 검색용 기본 색인은 `.venv/bin/python -B -m scripts.laws.embed`로 별도 생성할 수 있습니다.

```bash
.venv/bin/python -B -m scripts.laws.load
```

적재는 `DATABASE_URL`의 기존 `laws`, `law_versions`, `law_articles` 및 콘텐츠·청크 테이블을 사용합니다. XML과 청크·색인의 버전 및 순서를 대조한 뒤 핵심 4종을 한 트랜잭션으로 적재합니다. 시행본은 `법령ID:MST:시행일`로 구분합니다. 조문마다 원문을 저장하고, 여러 부분으로 나뉜 조문은 `document_chunks`의 벡터들을 같은 조문에 연결합니다. 국가법령정보센터 시행본 URL과 원본 해시를 기록합니다.

`load`는 시행본 XML을 `laws/originals/<법령ID>/<MST>/<시행일>/<SHA-256>.xml`에 보관하고 문서 메타데이터와 청크에 S3 키를 기록합니다. PostgreSQL만 적재할 때는 `load --without-s3`를 사용합니다.

로컬 XML이 없으면 기존 보관 기록을 기준으로 S3에서 내려받아 SHA-256을 검증한 뒤 수집·청킹·적재를 계속합니다. 적재는 로컬 보관 기록이 없을 때 DB의 보관 정보도 확인합니다. 기본 적재는 커밋 후 S3 원본 바이트를 다시 검증하고 로컬 XML을 자동 삭제합니다. 복구에 쓰는 `*.xml.archive.json`과 청크·색인은 보존합니다.

### 원본 다운로드 URL을 백엔드에 연결

백엔드의 로그인 처리 후 `app.storage.downloads.issue_original_download`에 인증된 사용자(`principal`), 서버의 문서 열람 정책(`can_read(user, document_id)`), `document_id`를 전달합니다. 재해조사보고서 PDF는 `attachment_id`도 전달하고 법령 XML은 생략합니다. 백엔드는 사용자 요청에서 S3 키나 권한 값을 받지 않고, 문서와 첨부 ID를 전달합니다.

권한을 통과하면 DB에 연결된 PDF 또는 XML에 대해 120초짜리 S3 GET URL을 반환합니다. 응답은 `Cache-Control: no-store`로 전달하고 서명 URL은 저장하거나 로그에 남기지 않습니다. 권한이 없으면 `PermissionError`, 연결된 보관 원본이 없으면 `FileNotFoundError`가 발생합니다. 백엔드의 S3 역할에는 해당 원본 경로의 `s3:GetObject` 권한이 필요합니다.

### 고용노동부 게시판과 조사통계

보도자료·최근 제·개정·입법·행정예고·훈령·예규·고시는 `scripts.moel.<소스>.run [게시물ID]` 형태로 적재까지 실행합니다. `--skip-collection`을 붙이면 저장된 수집 기록부터 처리합니다. 재해조사보고서의 신규분은 `scripts.moel.investigation.run pipeline`으로 처리합니다.

### 중대재해 알림e 조사통계

재해조사 대상 사망사고의 발생건수와 사망자수를 수동으로 수집합니다. 업종·산업, 재해유형, 사업장 규모, 시·도별 집계를 숫자로 제공합니다. 규모는 건설업 공사금액과 업종별 근로자 수를 구분합니다.

```bash
# 수집 및 검증 결과를 JSON으로 출력
.venv/bin/python -m scripts.moel.fatal_accident_statistics.run provisional 2026 --quarter 3
.venv/bin/python -m scripts.moel.fatal_accident_statistics.run final 2024

# 대상 PostgreSQL에 app/db/moel/fatal_accident_statistics.sql을 1회 적용한 뒤 실행
.venv/bin/python -m scripts.moel.fatal_accident_statistics.run provisional 2026 --quarter 3 --load
.venv/bin/python -m scripts.moel.fatal_accident_statistics.run final 2024 --load
```

잠정통계는 해당 연도 1월부터 선택한 분기 말까지의 누계입니다. 확정통계는 연간 집계입니다. 발표 후 해당 기간을 실행합니다. 전국 총계가 비어 있거나 0으로 반환된 기간은 공표 여부 확인을 위해 실패 처리합니다. 적재 시 `DATABASE_URL`의 `moel_fatal_accident_statistics`에서 해당 집계 구분과 기간을 한 트랜잭션으로 갱신합니다. 집계표별 총계는 `is_total`로 표시합니다. 출처 URL, 응답 SHA-256, 수집 시각을 각 행에 저장합니다.

`--load`는 검증된 공식 JSON 응답을 `moel/statistics/originals/<구분>/<기간 시작일>/<기간 종료일>/<응답 구분>/<응답 SHA-256>.json`에 보관합니다. 실행 결과의 `storage_keys`와 DB의 `response_sha256`으로 원본을 확인할 수 있습니다. PostgreSQL만 적재할 때는 `--load --without-s3`를 사용합니다.

일부 과거 공표본은 건설업 사고가 있어도 근로자 수 기준 건설업 규모표가 전부 0입니다. 이 경우 해당 규모표를 미제공으로 처리하고, 건설업 공사금액별 규모표와 나머지 집계표를 적재합니다.

### MOEL 재해조사보고서

고용노동부 공개 게시판의 사고일·등록일과 PDF를 수집하고, 본문을 사고 경위·조사 근거·원인·예방대책으로 구조화합니다. 자료는 `data/moel/investigation/`에 저장합니다.

```bash
# 최초에는 게시판 앞 100건, 이후에는 신규 게시물과 실패 건을 수집
.venv/bin/python -B -m scripts.moel.investigation.collect

# 지정한 페이지 또는 특정 게시물만 수동 수집
.venv/bin/python -B -m scripts.moel.investigation.collect --page 3
.venv/bin/python -B -m scripts.moel.investigation.collect --post-id 20261000311
```

최초 100건 수집 이후에는 최신 3페이지를 확인합니다. 3페이지째에도 미확인 게시물이 있으면 이미 확인한 페이지가 나올 때까지 더 조회합니다. 다운로드에 실패한 게시물은 다음 실행에서 다시 시도합니다.

```bash
# 신규 보고서 수집 → 구조화 → 청킹 → 임베딩 → PostgreSQL 적재
.venv/bin/python -B -m scripts.moel.investigation.run pipeline
```

`pipeline`은 기존 최초 수집 목록 이후에 수집된 보고서만 처리합니다. 신규 볼륨에서는 첫 실행에 최초 수집 목록을 만들고, 이후 실행부터 신규 보고서를 처리합니다. 기존 데이터에 이어서 실행할 때는 같은 `--data-dir`을 사용합니다. 수집 상태(`collection/sync.json`), 원본 PDF와 산출물, 처리 상태(`pipeline/state.json`)를 영속 볼륨에 보존합니다. 실패한 보고서는 다음 실행에서 마지막으로 완료한 단계 다음부터 재시도합니다. 변경된 신규 보고서는 구조화부터 다시 처리합니다. 임베딩과 DB 적재에는 기존 환경 설정을 사용합니다.

```bash
# 지정한 게시판 페이지에서 한 보고서를 수집해 청킹까지 실행
.venv/bin/python -m scripts.moel.investigation.run run --page 1 --post-id 20261000311

# 이미 수집한 보고서 재처리
.venv/bin/python -m scripts.moel.investigation.run structure
.venv/bin/python -m scripts.moel.investigation.run chunk
```

`collect`, `structure`, `chunk`를 개별 실행할 수 있습니다. `--page`와 `--post-id`는 반복 지정할 수 있습니다. 청크는 PDF 뷰어의 1부터 시작하는 페이지 번호, 원문 줄 좌표, 추정·진술 등 원문 표현에서 감지한 표지를 포함합니다. 표·캡션·사진 위치를 기록하며 사진의 내용 판독과 OCR은 추후 단계입니다. PDF의 사고일이 게시판과 다르거나 주요 절을 찾지 못한 보고서는 결과의 `warnings`에 표시합니다.

단계별 명령은 `scripts.moel.investigation.collect`, `scripts.moel.investigation.structure`, `scripts.moel.investigation.chunk`로도 실행할 수 있습니다. 배치는 게시물·첨부별 실패를 결과 JSON에 기록하고 처리 가능한 보고서는 계속 처리합니다. 실패가 하나라도 있으면 종료 코드 1을 반환합니다. 예전 버전의 구조화 JSON은 `structure`를 다시 실행한 뒤 청킹합니다.

```bash
# 현재 원본과 일치하는 청크만 검증해 로컬에 임베딩
.venv/bin/python -m scripts.moel.investigation.embed 20261000311
```

임베딩은 기존 MOEL 모델과 체크포인트를 사용합니다. 완료 벡터는 `embeddings/<게시물ID>/<첨부ID>.json`에 저장하며 입력과 일치하면 재실행에서 재사용합니다.

```bash
# 준비된 PostgreSQL의 기존 사고 사례·문서 청크 테이블로 적재
.venv/bin/python -m scripts.moel.investigation.load 20261000311
```

적재는 `DATABASE_URL`을 사용합니다. 사고일은 `accident_cases`, 공개일은 `source_document`에 기록합니다. 검증된 로컬 청크 ID, 페이지 범위, 벡터는 `document_chunks`에 저장하며 PDF 출처는 첨부의 공개 URL과 SHA-256으로 연결합니다. 보고서 한 건의 적재는 한 트랜잭션으로 실행합니다.

`run pipeline`과 `load`는 PDF를 `moel/investigation/originals/<게시물ID>/<첨부ID>/<SHA-256>.pdf`에 보관하고 첨부와 청크에 S3 키를 기록합니다. 둘 다 `--without-s3`를 지원합니다. 이전에 적재한 보고서의 원본도 보관하려면 기존 산출물로 `load`를 실행합니다.

구조화·청킹·임베딩·적재에 필요한 로컬 PDF가 없으면 수집 기록의 SHA-256으로 S3 파일을 복구합니다. 기본 `run pipeline`과 `load`는 적재 커밋 후 S3 원본 바이트를 다시 검증하고 해당 로컬 PDF를 자동 삭제합니다. 수집 기록, 보관 기록(`*.pdf.archive.json`), 청크·임베딩은 보존합니다.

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

검증한 원본을 `moel/press/originals/<게시물ID>/<첨부ID>/<SHA-256>.<확장자>`에 업로드하고, DB의 첨부 `storage_key`와 청크 `source_file_key`에 S3 키를 저장합니다. 적재와 검증이 끝난 원본은 로컬에서 삭제하고 필요할 때 같은 경로로 복구합니다. 기존 S3 객체는 해시·크기를 확인해 재사용하며, 업로드·확인 실패 시 게시물을 적재하지 않습니다. DB 실패 후에도 업로드한 객체를 재사용할 수 있습니다.

PDF 없는 게시물도 본문·첨부 메타데이터는 적재합니다. HWP/HWPX는 `skipped`, 처리할 PDF가 없거나 PDF 처리가 완료된 게시물은 `processed`로 기록합니다. 본문 전용·HWP/HWPX 전용 게시물의 청크는 생성하지 않습니다. 필요한 PDF·청크·임베딩이 없으면 `pending`, 처리 오류는 `failed`로 남겨 재실행합니다. 청크 UUID·과거 버전은 보존하고 현재 버전은 `is_current`로 구분합니다.

### MOEL 최근 제·개정 법령

```bash
.venv/bin/python -B -m scripts.moel.revision.collect
.venv/bin/python -B -m scripts.moel.revision.collect --baseline-size 100 --max-pages 1000
```

데이터와 상태는 `data/moel/revision/`에 저장합니다. 수집 기록 `structured/<게시물ID>.json`을 읽어 PDF·HWPX를 구조화합니다. 적재된 조문·별표는 `app/db/moel/revision_search.py`에서 벡터 유사도, 별표 번호, 키워드를 함께 사용해 검색할 수 있습니다.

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

### MOEL 입법·행정예고

```bash
.venv/bin/python -B -m scripts.moel.lawmaking.collect
.venv/bin/python -B -m scripts.moel.lawmaking.run --max-embeddings 5
.venv/bin/python -B -m scripts.moel.lawmaking.run 20261100364 --skip-collection --max-embeddings 0
```

게시물은 `data/moel/lawmaking/structured/<게시물ID>.json`, 공고번호·의견 제출 마감일과 원문 근거는 `notices/<게시물ID>.json`에 저장합니다. 예고 구분, 공고번호, 의견 제출 마감일은 `legal_notices`에 적재하고, 마감일 근거는 `source_document.metadata`에 보존합니다.

### 제·개정 법령과 입법·행정예고 공통 운영

- `--baseline-size`는 최초 수집 대상 수를 정하며 기본값은 100건입니다. 이후에는 최근 2페이지의 기존 글 상세를 다시 읽고, 신규 글이 이어지면 뒤쪽 목록도 확인합니다. 실패 건과 발견된 누락·손상 첨부는 재시도합니다.
- 새 임베딩 요청 전에 원본을 S3에 보관하고 검증합니다. S3 키는 `moel/<revision|lawmaking>/originals/<게시물ID>/<첨부ID>/<SHA-256>.<확장자>` 형식입니다. `--max-embeddings`는 새 API 요청이 필요한 첨부 수를 제한하며, `0`을 지정하면 저장된 임베딩만 사용합니다.
- `pipeline/state.json`과 대상 DB의 적재 버전을 확인해 같은 버전의 완료 건을 건너뜁니다. `--skip-collection`은 저장된 수집 기록을 사용하고, `--force`는 완료 건도 재검증합니다. 실패·대기가 있으면 종료 코드 1을 반환합니다.
- 수집에 성공한 전체 첨부 목록과 저장 기록의 해시가 일치하는 경우, 목록에서 빠진 첨부를 `skipped`로 표시하고 해당 청크를 현재 검색에서 제외합니다. 원본과 기존 청크 UUID는 이력으로 보존합니다.

### MOEL 훈령·예규·고시

```bash
# 수집 → 구조화 → 청킹 → 임베딩 → DB 적재
.venv/bin/python -B -m scripts.moel.instruction.run
.venv/bin/python -B -m scripts.moel.instruction.run 20261100126 --skip-collection --max-embeddings 2
.venv/bin/python -B -m scripts.moel.instruction.run 20261100126 --skip-collection --local-only
.venv/bin/python -B -m scripts.moel.instruction.run --skip-collection --max-embeddings 0 --without-s3

# 단계별 실행
.venv/bin/python -B -m scripts.moel.instruction.collect
.venv/bin/python -B -m scripts.moel.instruction.structure
.venv/bin/python -B -m scripts.moel.instruction.chunk
.venv/bin/python -B -m scripts.moel.instruction.embed 20261100126
.venv/bin/python -B -m scripts.moel.instruction.load 20261100126
```

고용노동부 훈령·예규·고시 통합 게시판에서 최초 100건을 수집합니다. 이후에는 최근 2페이지에서 신규·정정 게시물을 확인하고, 신규 글이 이어지면 뒤쪽 목록도 조회합니다. 실패한 게시물과 누락·손상된 첨부는 재실행 시 다시 수집합니다.

`data/moel/instruction/`에 상세 HTML, 본문·게시물 유형·목록에 표시된 행정규칙번호를 담은 JSON, 첨부 원본과 수집 상태를 저장합니다. 행정규칙번호와 본문의 발령번호 표기가 다르면 두 원문 표기가 각각 보존됩니다.

구조화와 청킹 명령에는 게시물 ID를 선택적으로 전달할 수 있습니다. PDF·HWPX 결과는 각각 `structured/<게시물ID>/<첨부ID>.json`, `chunks/<게시물ID>/<첨부ID>.json`에 저장됩니다. 조문, 변경 지시, 부칙, 별표·별지 경계를 구분하고, 대응이 명확한 HWPX 대비표는 현행과 개정안 셀을 같은 청크에 넣습니다. PDF 표는 선으로 확인한 격자와 병합 셀 관계를 보존합니다. 구형 HWP와 XLSX는 수집 원본으로 보관합니다.

임베딩은 `embeddings/<게시물ID>/<첨부ID>.json`에 저장합니다. 적재는 `MOEL_INSTRUCTION` 피드에 훈령·예규·고시 구분과 행정규칙번호를 기록합니다. PDF·HWPX·구형 HWP는 `moel/instruction/originals/<게시물ID>/<첨부ID>/<SHA-256>.<확장자>`에 보관하고, XLSX는 원본 다운로드 URL과 메타데이터를 적재합니다. `--max-embeddings 0`으로 실행하면 완성된 벡터를 재사용하며 신규 요청이 필요한 게시물은 대기로 표시합니다. `--local-only`는 청킹까지 실행합니다.

`--without-s3`은 훈령·예규·고시의 원본 다운로드 URL과 검증된 SHA-256으로 적재하는 모드입니다. 이미 보관한 동일 원본의 키는 유지합니다. 이후 일반 `run`은 URL 기반으로 적재한 게시물의 원본 보관을 완료할 수 있습니다. 단계별 `load`에도 같은 옵션을 사용할 수 있습니다.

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

로컬 OCR은 `PP-OCRv5_server_det`와 `korean_PP-OCRv5_mobile_rec`를 사용하고 GPT 구조화는 추론을 끈 `gpt-6-luna`를 사용합니다. 원본 URL 기반 UUID·원본 URL로 DB 중복을 확인하며 제목만으로 다른 사고를 제외하지 않습니다. DB 조회가 실패하면 OCR·LLM 처리를 시작하지 않습니다.

사고 단위 트랜잭션으로 본문·연결 테이블·청크를 저장합니다. 업로드 모드는 `sirens/originals/<UUID>/<SHA-256>.<확장자>` 키를 사용하고, `sirens.image_key`, 첨부 `storage_key`, 청크 `source_file_key`·`source_sha256`를 함께 연결합니다. 단독 이미지 업로드 명령은 기존 행의 이미지·출처 필드만 동기화합니다. 본문·기존 임베딩은 보존합니다. 서명 URL은 저장하지 않고 접근 시 생성합니다.

기본 실패 한도는 3회이며 `--max-attempts`로 조절합니다. 실패 이력은 `data/sirens/failures/`에 저장합니다. OCR 결과·구조화 JSON·처리 상태를 유지해야 재실행 시 비용과 중복 처리를 줄일 수 있습니다.

## 데이터와 정기 실행

S3 보관과 DB 적재를 완료한 MOEL 원본 첨부, 재해조사보고서 PDF, 법령 XML 및 사이렌 업로드 모드의 카드 원본은 S3에서 SHA-256을 다시 검증한 뒤 로컬에서 자동 삭제합니다. 보관 기록, 수집 상태, 청크와 임베딩은 영속 볼륨에 보존합니다. S3 보관 대상이 아니거나 적재에 실패한 파일은 재처리를 위해 보존합니다. 구형 법령 데이터와 검색 평가 스크립트의 경로는 [데이터 안내](data/README.md)를 참고합니다.

파일 잠금은 동일 파일시스템의 실행을 제어합니다. 두 법령 파이프라인은 PostgreSQL 세션 잠금으로 동일 DB를 쓰는 같은 배치의 동시 실행도 제어합니다. K8s CronJob에는 `concurrencyPolicy: Forbid`를 적용합니다.

## 조회 API (서버 테스트용)

`app/api`는 헬스체크와 DB에 적재된 일일 리포트를 읽기만 하는 FastAPI 앱입니다. 리포트 생성처럼 오래 걸리는 작업은 기존 크론잡이 맡습니다.

```bash
# 로컬 실행 후 http://localhost:8000/docs 에서 API 문서와 호출 테스트
.venv/bin/uvicorn app.api.main:app --reload --port 8000
```

| 경로 | 설명 |
| --- | --- |
| `GET /health` | 프로세스 확인(DB를 보지 않음). livenessProbe용 |
| `GET /health/db` | DB `SELECT 1`. 실패하면 503. readinessProbe용 |
| `GET /reports/daily?date=YYYY-MM-DD` | 전사 일일 리포트 요약, 분야별 항목 수, 분야별 최근 동향. `date`를 생략하면 가장 최근 리포트 |
| `GET /reports/daily/{date}/{M1~M7}` | 분야 리포트의 제목·먼저 확인·최근 동향과 항목(주 담당 → 참조, 검토 후보 제외) |

DB 연결은 요청마다 읽기 전용으로 열고, DB 오류는 오류 종류만 담아 503으로 돌려줍니다. 리포트는 `run_daily --store`가 적재한 `report` 테이블을 읽습니다. 전사는 DAILY(`domain_code` 없음), 분야는 CUSTOM(`domain_code`=M1~M7) 행이고, 분야별 행이 없는 이전 날짜는 DAILY에서 그 분야만 골라 돌려줍니다.

배포는 배치와 같은 이미지를 Deployment로 띄웁니다. 인프라에서 준비할 항목은 다음과 같습니다.

- `u2-3` 네임스페이스에 Deployment `ai-api`(컨테이너 이름 `ai-api`)와 클러스터 내부 Service, 포트 8000
- 실행 명령: `uvicorn app.api.main:app --host 0.0.0.0 --port 8000` (이미지 기본 명령은 사이렌 배치이므로 덮어씁니다)
- livenessProbe `/health`, readinessProbe `/health/db`
- 환경 변수 `DATABASE_URL`: 배치 크론잡과 같은 시크릿
- 인증이 없으므로 외부 공개 없이 클러스터 안에서만 접근

`deploy.yml`은 `deployment/ai-api`가 있을 때만 새 이미지로 교체하고, 없으면 그 단계를 건너뜁니다.

## 테스트

```bash
# 외부 연결 차단: API 비용·실제 DB 변경 없음
.venv/bin/python -B -m tests

# 명시적 격리 DB 검증: 기존 테이블은 읽기만 하고 임시 스키마 생성·삭제
RUN_ISOLATED_DB_TESTS=1 .venv/bin/python -B -m unittest tests.integration.test_source_storage -v
```

단위 테스트는 외부 연결을 차단합니다. 격리 DB 테스트는 실제 저장된 보도자료 JSON·벡터를 재사용하고 S3는 모의 클라이언트를 사용합니다. 신규 적재·중복 실행·실패 롤백·복구와 기존 DB 행의 전후 해시 동일 여부를 확인합니다. 실제 AWS 업로드·OpenAI API 호출을 검증하는 테스트는 아닙니다.
