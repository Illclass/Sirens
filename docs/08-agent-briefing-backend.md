# 에이전트 브리핑 백엔드 명세

홈 '에이전트 모드'의 **사고 분석 보고서**와 **재해 통계와 전망**을 백엔드가 읽어 화면에 내려주는 방법입니다. 내용은 일일 배치가 미리 만들어 DB에 넣어 두고, 백엔드는 읽어서 전달만 합니다(모델 호출·계산 없음). 만드는 방법은 [에이전트 브리핑 설계서](07-agent-briefing.md)에 있습니다.

- **작성 기준:** 2026-12-02 `fix/agent-report-content`, 블록 `AGENT_*` `version` 1, `HOME_SUMMARY` `version` 2(`digest`·`section_summaries`는 필드만 추가)
- **예시 값:** 2026-11-18 발행분(보고 대상일 11/17) 실제 실행 결과

## 1. 어디에 있나

새 테이블은 없습니다. 4종 소식 AI 요약(`HOME_SUMMARY`)과 같은 방식으로, 데일리 리포트 행의 본문 배열에 블록으로 들어 있습니다.

| 항목 | 값 |
|---|---|
| 테이블 | `public.report` |
| 행 | `report_type = 'DAILY'`, `domain_code IS NULL`, `report_date = 발행일` |
| 열 | `body_paragraphs`(jsonb 배열) |
| 블록 | `kind = 'AGENT_CASES'`(사고 분석 보고서 묶음), `kind = 'AGENT_OVERVIEW'`(재해 통계와 전망), `kind = 'AGENT_WEATHER'`(날씨별 주의 사고·대비·관련 사고), 모두 `version = 1` |

```sql
SELECT p.value
FROM public.report r CROSS JOIN LATERAL jsonb_array_elements(r.body_paragraphs) AS p(value)
WHERE r.report_type = 'DAILY' AND r.domain_code IS NULL AND r.report_date = :date
  AND p.value->>'kind' IN ('AGENT_CASES', 'AGENT_OVERVIEW', 'AGENT_WEATHER') AND p.value->>'version' = '1';
```

- 발행일은 KST 기준이고, 보고 대상일은 발행일 전날입니다(홈 요약과 같음).
- 블록에는 `evidence_id` 키가 없어, 기존 소식 목록(`BRIEFING_ITEM` 등)을 읽는 조회에는 섞이지 않습니다. 블록을 읽을 때는 꼭 `kind`와 `version`으로 거르세요.
- 블록이 없을 수 있습니다.
  - 그날 DAILY 행이 아직 없으면 배치가 안 끝난 것입니다(홈 요약과 같은 `preparing`).
  - 행은 있는데 블록이 없으면, 에이전트 단계가 실패했거나 처음 운영하는 날이라 이전 결과도 없는 경우입니다. 다른 날짜로 대신 채우지 말고 '준비 중'으로 두세요. 이전 결과로 채우는 일은 배치가 이미 합니다(아래 2.1).

## 2. 사고 분석 보고서 묶음 (`AGENT_CASES`)

```json
{
  "kind": "AGENT_CASES", "version": 1,
  "target_date": "2026-11-17",
  "source_date": "2026-11-17",
  "groups": [
    {"accident_type": "떨어짐", "official_type": "떨어짐", "cases": [{...}, {...}]},
    {"accident_type": "맞음", "official_type": "물체에 맞음", "cases": [{...}]}
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `target_date` | 이 블록을 실은 날의 보고 대상일 |
| `source_date` | 보고서를 실제로 만든 날의 보고 대상일. `target_date`와 다르면 새 사고가 없어 이전 묶음을 다시 실은 것입니다. 화면에 "11월 13일 사고 기준"처럼 표시하세요. |
| `groups` | 사고 유형별 묶음. 이미 화면 순서대로 정렬돼 있습니다(사고가 많은 유형 → 사망자가 많은 유형). |
| `groups[].accident_type` | 사이렌 재해유형(화면 표시용) |
| `groups[].official_type` | 공식 통계 유형. 대응 항목이 없으면 `null` |
| `groups[].cases` | 그 유형의 사고. 사망자 → 부상자 → 최근 사고일 순 |

**화면 이동**
- 대표 보고서: `groups[0].cases[0]`
- 다른 사고 보기: 같은 `groups[i]` 안에서 다음 `cases[j+1]`
- 다른 유형 보기: 다음 `groups[i+1].cases[0]`

### 2.1 언제 바뀌나
- 보고 대상일에 새 사이렌 사고가 있으면 그 사고들로 새로 만듭니다(전부 만듦, 2026-11-17은 9건 중 8건 성공).
- 새 사고가 없거나 모두 실패한 날은 직전 DAILY의 묶음을 그대로 다시 싣습니다(`source_date`가 그대로 남음).
- 다만 `source_date`가 보고 대상일보다 **7일 넘게 지났으면 다시 싣지 않습니다.** 그날은 `AGENT_CASES` 블록이 없으니 화면은 "최근 새 사고 없음"으로 보여주세요. 주말·연휴는 넘기고, 수집이 멈추면 일주일 안에 옛 사고가 내려갑니다.
- 일부만 실패하면 성공한 사고만 들어갑니다. 같은 날 배치를 다시 돌리면 실패한 사고만 다시 만들어 채웁니다.

### 2.2 사고 한 건 (`cases[]`)

| 필드 | 예 | 뜻 |
|---|---|---|
| `siren_id` | `"798c7715-…"` | 사이렌 ID. 사이렌 원문 링크·사고 상세 이동에 씁니다. |
| `title` | `"(261117)중대재해 발생 알림(4)_기타001"` | 사이렌 원문 제목. **화면 제목은 `report.title`을 쓰세요.** |
| `accident_type`, `official_type` | `"질식"`, `"산소결핍"` | 사이렌 유형, 공식 통계 유형(`null` 가능) |
| `accident_date`, `accident_time` | `"2026-11-05"`, `"13:43:00"` | 사고일, 사고 시각(`null` 가능) |
| `region`, `industry` | `"울산 울주군"`, `"기타업"` | 지역, 업종 |
| `deaths`, `injuries` | `1`, `1` | 사망자·부상자 수(사고 설명에서 추출) |
| `published_date` | `"2026-11-17"` | 사이렌 게시일 |
| `illustration` | `{"code": "scaffold", "name": "비계 발판 떨어짐", "url": "https://…/illustrations/scaffold-v1.webp", "matched_by": "cause_object"}` | 사고 그림. 미리 만든 44장 중 배치가 고른 것(기인물 → 사고 설명의 작업 단어 → 재해유형별 기본 → 일반 순). `url`을 그대로 `<img>`에 쓰세요. 그림 주소 설정(`ILLUSTRATION_BASE_URL`)이 없으면 `null`이고, 그때는 그림 자리를 숨깁니다. AI 표시는 붙이지 않습니다. |
| `illustration_code` | `"scaffold"` | 배치가 고른 그림 이름. 주소가 없어도 늘 남겨, 나중에 주소가 생기면 같은 그림을 되살릴 때 씁니다. 화면에서는 쓰지 않습니다. |
| `headline_mode` | `"severe"` | 헤드라인 방식: `finding`(핵심 발견) · `risk`(위험 지점·조치) · `severe`(한 번 나면 큰 유형) |
| `report` | | 보고서 본문(아래) |
| `statistics` | | 통계 칸(아래). 공식 통계 유형이 없으면 `null` |
| `evidence` | `{근거 ID: 근거}` | 본문이 인용한 근거만 담은 사전 |
| `archive` | `"같은 작업 사고 — …\n관련 법령 — …"` | 아카이빙 '핵심 분석'용 세 줄 요약. 배치가 사이렌의 `content.analysis`(비어 있을 때만)에 넣으므로 에이전트 화면에서는 쓰지 않습니다. 근거가 없으면 `null` |

### 2.3 보고서 본문 (`report`)

`title`과 `gaps`를 빼면 모두 문장 배열이고, 문장마다 `{"text", "evidence_ids"}`입니다. `evidence_ids`는 같은 사고의 `evidence` 키입니다. 빈 배열이면 그 칸을 숨기세요. 문장은 모두 존댓말입니다(사실은 '~습니다', 할 일은 '~합니다'). `title`·`headline`은 명사형으로 끝납니다.

| 필드 | 화면 이름 | 내용 |
|---|---|---|
| `title` | 제목(문자열) | 지역·작업·사고 형태. 예: "울산 저장탱크 배출 중 질식" |
| `headline` | 헤드라인 | 보통 1문장. 예: "질식 — 산소결핍 사고 1건당 1.41명 사망, 측정·환기와 구조자 보호" |
| `summary` | 사고 개요 | 언제·어디서·어떤 작업 중·피해 |
| `findings` | 핵심 발견 | 코드가 판정한 패턴 0~3개(반복, 드묾, 재해조사 반복 원인) |
| `causes` | 비슷한 사고는 이렇게 일어났다 | 재해조사 사례의 작업 단계와 빠진 조치, 마지막 문장만 이번 사고에 대입 |
| `prevention` | 예방 조치 | 재해조사·사이렌 대책에서 반복된 조치 |
| `legal` | 적용 법령과 책임 | 조문 의무와 판결 처벌 수준 |
| `statistics_insight` | 통계로 본 이번 사고 | AI가 공식 통계(비중·순위·업종 증감·같은 분기 3년 값·분기 몰림 판정·전망)를 이번 사고의 업종·시기·작업과 이어 쓴 해석 1~2문장. 근거 `stat:type`. 문장마다 이 공식 통계 근거를 인용해야 하고(사이렌 몇 건만으로 업종·유형 위험을 비교하는 문장은 막음), 숫자만 되읽는 문장·당부도 검사로 막음. 공식 통계가 없는 유형이면 빈 배열 |
| `checklist` | 담당자가 이번 주에 챙길 일 | 3개 안팎 |
| `gaps` | (표시 안 함 권장) | 자료에서 확인하지 못한 점. 내부 검토용 문자열 배열 |

### 2.4 통계 칸 (`statistics`)

| 필드 | 뜻 |
|---|---|
| `name`, `scope`, `scope_label` | 공식 통계 유형, 사고 업종 범위(`construction`·`manufacturing`·`other`)와 이름. 사고 업종이 없거나 미상이면 `scope`·`scope_label`은 `null`이고 `chart.scope`는 빈 배열입니다(업종 증감 문장도 없음). |
| `lines` | 코드가 만든 통계 문장(비중·순위, 업종 증감, 올해 남은 기간 전망, 드문 유형이면 사고 1건당 사망). 그대로 보여주세요. |
| `severe`, `severity` | 한 번 나면 큰 유형 여부와 `{accidents, fatalities, per_accident, years}` |
| `basis` | `{year, quarter, kind}` 통계 기준(예: 2026년 3분기 잠정) |
| `source` | 출처 이름 |
| `chart.all`, `chart.scope` | 전체 업종·사고 업종의 분기 값 `[{year, quarter, accidents, fatalities}]` |
| `chart.seasonality` | 분기 비중 `{shares[4], peak_quarter, basis_years}` 또는 `null` |
| `chart.forecast` | `{this_year: {low, mid, high, basis_years, year_to_date}, next_year: {low, mid, high, basis_years}}` |

### 2.5 근거 (`evidence`)

```json
"law:983a1d69-…": {
  "evidence_id": "law:983a1d69-…", "kind": "law_article",
  "title": "산업안전보건기준에 관한 규칙 제619조의2(산소 및 유해가스 농도의 측정 및 기록 등)",
  "text": "…원문 발췌…", "source_url": "https://www.law.go.kr/…", "metadata": {…}
}
```

| `kind` | 근거 | 링크 |
|---|---|---|
| `siren`, `siren_prevention` | 이번 사고 사이렌 개요·공식 예방대책 | 사이렌 원문 |
| `news` | 검증 기사·관련 보도 | 기사 |
| `law_article` | 법령 조문 | 국가법령정보센터 |
| `investigation_case` | 재해조사보고서 사례 | 고용노동부 |
| `pattern` | 공개 사이렌 패턴 계산 결과 | 없음(`source_url` null) |
| `statistics` | 공식 통계 계산 결과 | 없음 |

근거는 문장 옆 출처 표시(회색 글자)와 링크에만 쓰고, `text`는 펼쳐 보기용입니다.

## 3. 재해 통계와 전망 (`AGENT_OVERVIEW`)

```json
{
  "kind": "AGENT_OVERVIEW", "version": 1,
  "fingerprint": "5b36…", "quarter": "2026-Q4", "as_of": "2026-11-18",
  "data": {...},
  "analysis": {"flow": [...], "notable": [...], "prepare": [...], "outlook": [...]},
  "targets": [{"label": "화재·폭발·파열", "kind": "type"}],
  "evidence": {...}, "gaps": [], "dropped": []
}
```

- `fingerprint`(통계 값 지문), `quarter`(발행 분기), `writer`(작성 방식 버전)가 같으면 배치가 전날 결과를 그대로 다시 싣습니다. 보통 분기에 한 번(통계가 들어올 때, 분기가 바뀔 때)만 내용이 바뀌고, 작성 방식을 바꾼 배포 뒤에는 한 번 새로 씁니다(`writer` 2 = 존댓말).
- `as_of`는 이 분석을 실제로 쓴 발행일입니다.

### 3.1 AI 분석 (`analysis`)

문장 배열이고 문장마다 `{"text", "evidence_ids"}`입니다(`notable`만 `category`가 더 있음). 근거는 같은 블록의 `evidence`입니다.

| 필드 | 화면 이름 | 2026년 3분기 예 |
|---|---|---|
| `flow` | 올해 흐름 | 올해 사고사망 감소(-91명)의 대부분은 건설업 떨어짐(-54명)에서 나왔고, 사고 1건당 사망은 그대로여서 떨어짐 사고 자체가 줄었습니다. … |
| `notable` | 눈에 띄는 변화(유형별 카드, `category`가 제목) | 화재·폭발·파열은 사고 수가 21건에서 17건으로 줄었는데 사망이 26명에서 38명으로 늘었습니다. … |
| `prepare` | 다가오는 분기 대비 | 1~3월은 예년 무너짐 사망의 31%가 몰린 시기입니다. … |
| `outlook` | 전망이 뜻하는 것 | 예년 비율이면 4분기에 사고사망자가 96~121명 더 나올 수 있습니다. … |

### 3.2 숫자 데이터 (`data`, 그래프용)

| 필드 | 내용 |
|---|---|
| `basis` | 출처, 기준 연도·분기, 기간 `{start, end}`, `kind`(`provisional` 잠정), 확정 연도 목록, 수집 시각, 출처 URL |
| `overall` | 전체 합계: `year_to_date`, `quarterly`, `seasonality`, `forecast`, `severity`, `quarter_change`(전 분기 대비) |
| `accident_types` | `{all, construction, manufacturing, other}` 범위별 유형 목록(각 항목은 `name`, `year_to_date`, `quarterly`, `seasonality`, `forecast`, `severity`) |
| `industries`, `regions` | 업종·시도 목록(같은 형태) |
| `rankings` | `{accident_types, industries, regions}` 각각 `{rising, falling}` 상위 5개 `{name, current, previous, change, rate}` |
| `upcoming_quarter` | `{quarter, months}` 예: `{1, "1~3월"}` |
| `severity_average` | 전체 사고 1건당 사망 평균 |

`year_to_date`는 `{current, previous, change, rate, accidents{current, previous, change}, decomposition}`입니다. `rate`는 전년이 10명 미만이면 `null`입니다. `decomposition.driver`는 증감이 사고 수(`건수`)·사고 1건당 사망(`규모`)·둘 다(`건수와 규모`) 중 무엇에서 왔는지입니다.

**크기 주의:** `data`가 약 170KB입니다(업종·지역 전체 분기 값 포함). 프론트가 쓸 그래프가 정해지면 배치에서 그 범위로 줄일 예정이니, 지금은 백엔드에서 필요한 필드만 골라 내려도 됩니다.

## 4. 날씨별 주의 사고·대비·관련 사고 (`AGENT_WEATHER`)

**배치가 새벽에 기상청 단기예보로 오늘 도별 날씨를 받아, 도마다 띄울 항목까지 골라 둡니다(`today`). 백엔드는 이 블록을 읽어 내려주기만 하면 되고, 에이전트 모드 날씨를 위해 기상청을 따로 부르지 않습니다.** 날씨 종류마다 주의할 사고, 대비 문구, 관련 사고 소식도 같은 블록에 매일 새로 만듭니다(모델 없음, 숫자·판정 없음).

- **예보만 씁니다.** 예보 기준을 특보 기준과 같게 두어(폭염 33℃, 한파 -12℃, 강풍 14m/s) 낮에 나올 특보 대부분을 새벽 예보로 미리 잡습니다. 예보에 없던 갑작스러운 호우·강풍이나 낮에 해제된 특보는 다음 날 반영됩니다.
- **화면에는 꼭 `today.base`(예: "12월 1일 05시 예보 기준")를 붙여** 실시간 특보처럼 보이지 않게 합니다. AI가 쓴 문장이 아니므로 AI 표시도 붙이지 않습니다.
- **날씨는 이 블록 하나만 씁니다.** 백엔드는 기상청 특보를 따로 받지 않습니다. 홈 화면 날씨도 같은 `today`로 그립니다: 에이전트 화면 예보 줄과 같은 문장('기상청 오늘 예보 · 05시 기준 — 한파 4곳 · 대설 2곳', 걸린 곳이 없으면 '오늘 전국 특이 날씨 없음'), `today`가 `null`이면 홈 날씨 칸을 숨깁니다. '특보'라는 말은 쓰지 않습니다(예보 기준이므로). `hazards[].warnings`(특보 이름)는 참고용으로만 남아 있습니다.
- `today`가 `null`이면(기상청 키 없음, 17개 시도 모두 조회 실패, 과거 날짜 재실행) 오늘 칸을 숨기고 `season`·`hazards`만 보여줍니다. 조회 실패면 `today_error`에 이유가 남습니다(예: 키를 인코딩 키로 넣어 기상청이 XML을 돌려준 경우). `today.date`가 오늘이 아니면 쓰지 않습니다(조회 실패한 날은 직전 블록이 그대로 실릴 수 있음).

**`today` 형식**
```json
"today": {
  "date": "2026-12-01", "base": "2026-12-01 05:00", "source": "기상청 단기예보", "checked": 17,
  "provinces": [
    {"province": "강원", "point": "춘천",
     "values": {"precipitation_mm": 3.0, "precipitation_type": "눈", "max_temperature_c": 1.0,
                "min_temperature_c": -13.0, "wind_speed_ms": 6.2},
     "hazards": ["heavy_snow", "cold"],
     "message": "강원은 오늘 눈 예보로 대설 대비 대상, 최저기온 -13℃로 한파 기준(-12℃ 이하)에 해당합니다. 쌓인 눈의 무게로 창고·가설건축물 지붕 무너짐, 결빙된 통로·계단 미끄러짐에 주의하세요."}
  ],
  "groups": [
    {"hazard": "cold", "name": "한파", "count": 4, "provinces": ["강원", "경북", "충북", "경기"],
     "message": "오늘 강원·경북·충북 등 4개 시도의 최저기온이 -12℃ 이하로 한파 기준에 해당합니다(가장 낮은 곳 강원 -15℃). 결빙된 통로·계단 미끄러짐, 콘크리트 보온용 갈탄·난로 사용 공간의 일산화탄소 중독에 주의하세요."}
  ],
  "errors": {"서울": "Timeout"}
}
```
- `provinces`: **대비 항목이 있는 시도만** 들어갑니다. `today`가 있는데 비어 있으면 "오늘 전국 특이 날씨 없음"으로 보여주세요(아래 계절 항목은 그대로, 6.4). 한 시도 이상 예보를 받았을 때만 `today`가 있으므로, 조회 실패가 '특이 날씨 없음'으로 보이지 않습니다.
- `checked`: 예보를 받은 시도 수(최대 17). 조회에 실패한 도는 `errors`에 남습니다. 대표 지점은 도청 소재지 한 곳이라, 강원 영동·영서처럼 날씨가 갈리는 곳은 거칠 수 있습니다.
- `hazards`: 그 도에서 띄울 항목 `code`(아래 `hazards[].code`).
- `message`: 화면에 그대로 보여줄 안내 한 문장. 예보 값·기준·주의할 사고를 배치가 코드 틀로 만듭니다(모델 없음). 대비 문구가 더 필요하면 `hazards[].advice`를 함께 보여주세요. 어떤 날씨에 무엇을 띄울지와 문구는 모두 배치(`app/reports/agent/weather.py`)에서 정하므로 백엔드는 판단하지 않습니다.
- `groups`: 같은 날씨 항목이 걸린 시도를 묶은 카드. **걸린 시도가 많은 항목부터** 정렬돼 있고(같으면 `hazards` 순서), `provinces`는 값이 심한 순(이상 기준은 큰 순, 이하 기준은 작은 순)입니다. 화면 카드는 `groups`로 그리고, 도별 `message`는 카드 안 '지역별 보기'에 둡니다(6.4).
  - `message`: 묶음 안내 한 문장. 시도가 한 곳이면 그 도의 이 항목만 다룬 문장(예: "서울은 오늘 최고기온 34℃로 폭염 기준(33℃ 이상)에 해당합니다. …"), 여러 곳이면 앞 3곳 이름 + "등 N개 시도"와 가장 심한 곳 값, 12곳 이상이면 "전국 대부분(N개 시도)"으로 씁니다. 대설처럼 숫자 기준이 없는 항목은 묶인 시도의 실제 예보 값으로 씁니다. 예: "오늘 강원·전북에 눈 예보가 있어 대설 대비 대상입니다.", 섞이면 "눈·비/눈 예보"

```json
{
  "kind": "AGENT_WEATHER", "version": 1, "as_of": "2026-12-01",
  "season": ["heavy_snow", "cold", "dry_fire"], "upcoming": null,
  "hazards": [
    {
      "code": "heavy_snow", "name": "대설", "warnings": ["대설주의보", "대설경보"],
      "forecast": {"precipitation_type": {"in": ["눈", "비/눈"]}}, "months": [12, 1, 2],
      "risks": ["쌓인 눈의 무게로 창고·가설건축물 지붕 무너짐", "지붕 위 제설 중 떨어짐", "눈길·빙판 미끄러짐"],
      "advice": ["눈이 쌓이기 전에 창고·가설건축물·비닐하우스 지붕의 하중을 확인하고, …"],
      "sirens": [{"siren_id": "…", "accident_date": "2024-11-28", "region": "경기 안성시", "accident_type": "무너짐",
                  "deaths": 1, "injuries": 0, "weather_phrase": "적설", "excerpt": "…적설로 인해 자재창고 지붕 구축물이 무너지며…"}],
      "news": [{"document_id": 1, "feed": "NAVER_NEWS", "published_date": "…", "title": "…", "source_url": "…"}],
      "press": [{"document_id": 2, "feed": "MOEL_PRESS", "published_date": "…", "title": "…", "source_url": "…"}]
    }
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `season` | 이번 달이 계절 기간인 항목 `code`. 특보가 없어도 계절 대비로 보여줄 때 씁니다(12월: 대설·한파·건조기 화재, 4월: 강풍·건조기 화재, 7월: 호우·폭염). 지금 항목으로는 10월만 비어 있습니다. |
| `upcoming` | `season`이 빌 때만 `{month: 다음 달, codes: [그 달 계절 항목]}`. 다음 달에도 시작하는 항목이 없으면 `null`이고 날씨 칸을 숨깁니다(10월 → 11월 건조기 화재). `season`이 있으면 늘 `null` |
| `hazards[].code`, `name` | `heavy_rain` 호우·장마, `typhoon` 태풍, `wind` 강풍, `heat` 폭염, `heavy_snow` 대설, `cold` 한파, `thaw` 해빙기, `dry_fire` 건조기 화재 |
| `hazards[].warnings` | 기상청 특보 이름. 홈의 기존 특보 표시와 항목을 맞출 때 씁니다. 예: '호우주의보' → `heavy_rain`. 해빙기는 특보가 없어 빈 배열입니다. |
| `hazards[].forecast` | 예보 값으로 이 항목을 띄울 기준. `{값 이름: {gte(이상)·lte(이하)·in(목록)}}`, 여러 값이면 모두 맞아야 함. 태풍·해빙기·건조기 화재는 `null`(특보·계절로만, 단기예보에 건조 판단 값이 없음) |
| `hazards[].months` | 계절 기간(달) |
| `risks` | 그 날씨에 주의할 사고(화면 목록) |
| `advice` | 대비 문구 1~2문장(코드 고정, 법정 기준 숫자 포함) |
| `sirens` | 공개 사이렌 사고 중 설명에 그 날씨가 원인으로 적힌 사고(최근 순, 최대 5건). `weather_phrase`는 원문에서 찾은 날씨 표현, `excerpt`는 그 표현이 보이는 발췌 |
| `news` | 최근 1년 기사 중 제목에 날씨 단어와 사고 단어가 함께 있는 것(판결 기사 제외, 최대 3건) |
| `press` | 최근 1년 고용노동부 보도자료 중 제목에 날씨 단어가 있는 것(최대 2건) |

- 사이렌 사고는 원문에 날씨 원인이 적힌 것만 싣습니다. 2026-12 기준 호우 2건, 강풍 1건, 폭염 1건, 대설 2건이 있고, 태풍·한파·해빙기·건조기 화재는 아직 없습니다. 사례가 없는 항목은 `risks`·`advice`만 보여주면 됩니다.
- 기사는 2026년 7월부터 수집돼 있어 지금은 적습니다(과거 기사를 채우면 같은 로직으로 늘어남).

**예보 기준(`forecast`)**

| 항목 | 기준 | 값 이름(기상청 단기예보) |
|---|---|---|
| 호우·장마 | 일 강수량 30mm 이상 | `precipitation_mm`(강수량 PCP 합) |
| 강풍 | 최대 풍속 14m/s 이상 | `wind_speed_ms`(풍속 WSD 최대) |
| 폭염 | 최고기온 33℃ 이상 | `max_temperature_c`(TMX) |
| 대설 | 강수형태 눈 또는 비/눈 | `precipitation_type`(PTY) |
| 한파 | 최저기온 -12℃ 이하 | `min_temperature_c`(TMN) |

배치는 이 기준으로 `today.provinces[].hazards`를 이미 골라 둡니다(`app/reports/agent/weather.py`의 `forecast_hazards`).
- 화면 예: "경남 호우주의보 · 주의할 사고: 빗길 지게차 전도, 비탈면 무너짐 … · 대비: … · 관련 사고: 2026-10-24 전남 여수 빗길 지게차 깔림"

## 5. 응답 제안

백엔드 API 모양은 백엔드가 정하면 되고, 홈 요약과 맞춘 예시는 이렇습니다.

```
GET /api/home/agent?date=2026-11-18
```

```json
{
  "date": "2026-11-18",
  "target_date": "2026-11-17",
  "status": "ready",
  "cases": {"source_date": "2026-11-17", "groups": [...]},
  "overview": {"as_of": "2026-11-18", "analysis": {...}, "data": {...}, "evidence": {...}},
  "weather": {"season": ["heavy_snow", "cold", "dry_fire"], "upcoming": null, "today": {...}, "hazards": [...]}
}
```

- `status`: DAILY 행이 없으면 `preparing`, 있으면 `ready`. 블록이 없는 쪽은 `null`로 내려주세요.
- 보고서 한 건이 근거 포함 10~15KB, 하루 묶음이 약 120KB입니다. 첫 화면을 가볍게 하려면 목록(유형·사고 요약)과 보고서 상세를 나눠도 됩니다. 이 경우 상세는 `siren_id`로 같은 블록 안에서 찾으면 됩니다.

## 6. 에이전트 모드 화면 구성 (프론트 `#ax` 화면, 가빈 UI 시안 v2 기준)

프론트의 에이전트 모드("Sirens Agent 실시간 브리핑")를 지금 배치 데이터로 채우는 방법입니다. 모두 그날 DAILY 본문 블록에서 읽고, 즉석 생성은 없습니다(배치가 미리 만듦).

**빼는 것:** 위험 점수(예: '고위험 · 84점'), 팀 업무 대입(예: '통신 설비 유지보수'), 영하일과 사고 짝짓기(Step 2 '집계 조건' 접힘 칸과 인사이트 문장), 즉석 생성 버튼('사망사고 상세 통계 생성'·'데일리 상세 분석 생성'은 이미 만든 화면으로 이동하는 링크로), 브리핑 PDF(에이전트 브리핑 PDF는 아직 없음).

### 6.1 화면 전체 규칙
- **AI 표시(✦)는 Step 1 큰 제목 앞 한 곳에만** 붙입니다. 'Agent 사고 개요', 'Agent 핵심 발견', 'Agent 인사이트' 같은 칸 제목에는 별을 붙이지 않습니다. 날씨 칸은 AI가 쓴 문장이 아니므로 표시하지 않습니다.
- **증감은 부호 대신 색 화살표**로 씁니다. 늘면 빨강 ▲, 줄면 파랑 ▼입니다(예: `+18명` → 빨강 '▲18명', `-27.6%` → 파랑 '▼27.6%'). 단위가 명·건·%·%p인 증감 숫자에만 쓰고, 날짜·기준값 같은 다른 숫자는 그대로 둡니다. 사고사망은 느는 쪽이 나쁜 쪽이라 빨강을 씁니다.

### 6.2 평소 (그날 `AGENT_CASES`가 있음)

| 화면 | 데이터 | 비고 |
|---|---|---|
| 상단: 분석 기준일, 수집 소식 N건 분석 완료 | DAILY `report_date`, `HOME_SUMMARY.total` | 팀 이름은 표시하지 않음 |
| **Step 1 사고 패턴 추출** | 대표 사고 `AGENT_CASES.groups[0].cases[0]` | 두 사고 비교 대신 '이번 사고 + 비슷한 재해조사 사례' |
| 작은 표시 | `accident_type`, `region`, `accident_date` | 예: '떨어짐 · 경남 거제시 · 2026.11.13 사고'. `source_date`가 대상일과 다르면 '○월 ○일 사고 기준'(6.3) |
| 큰 제목 | `report.headline[0].text` | 앞에 ✦. 빨간 강조는 `report.headline[0].highlight`(제목 안의 부분 문자열: 줄표 ' — ' 뒤, 없으면 마지막 쉼표 뒤 구절, 나눌 곳이 없으면 `null`). 필드가 없는 이전 적재분은 같은 규칙으로 화면에서 대신 계산 |
| Agent 사고 개요 | `report.summary` | |
| Agent 핵심 발견 | `report.findings` | 0~3개, 없으면 숨김 |
| 현장 수칙 N가지(접힘) | `report.prevention` | 개수는 항목 수대로 |
| 사고 그림 | `illustration.url` | 큰 제목 옆 그림 자리. `illustration`이 `null`이면 숨김. 그림 아래 설명은 `report.title` |
| 비슷한 재해조사 사례(접힘·표) | `report.causes` + `evidence`의 `case:*` | 이번 사고 행 + 재해조사 사례 행(기록 링크는 `evidence[case:*].source_url`). 마지막 대입 문장은 표 아래 |
| 사례 리포트 자세히 보기 | 같은 사고의 `report.legal`·`report.checklist`·`statistics` | 상세 화면 |
| 다른 사고·다른 유형 보기 | `groups[i].cases[j+1]`, `groups[i+1]` | 유형별 개수 칩(예: 떨어짐 3·맞음 2) |
| **Step 2 같은 분기 통계 대조** | 대표 사고의 `statistics.chart.all` | 발행일이 속한 분기의 최근 3년 값(예: 4분기 2023·2024·2025). 올해 같은 분기는 집계 전 |
| 큰 숫자·증감 | 위 3년 중 마지막 해와 전년 | 예: '50명 ▼22% · 최근 3년 중 최저'(파랑 화살표) |
| Agent 인사이트(통계로 본 이번 사고) | `report.statistics_insight` | AI 해석. 그래프 숫자를 되읽지 않고 이번 사고에 대한 의미를 씀. 비면 `statistics.lines`(코드 문장)로 대신 |
| 연간 전망 | `statistics.forecast` | '올해 ○○ 사고사망 연간 전망 ○~○명(예년 분기 비율 기준)'처럼 유형과 기준을 함께 표시 |
| 집계 기준(접힘) | `statistics.source`, `statistics.chart.seasonality` | 공식 통계 분기 값·잠정 여부, 이 분기의 예년 비중 |
| **Step 2.1 재해 통계와 전망** | `AGENT_OVERVIEW.analysis`의 `prepare`·`outlook`과 `data` | 브리핑 화면이라 '무엇을 준비할지'(다가오는 분기 대비·전망)를 펼쳐 보여 줌. `flow`·`notable`은 접어 두거나 '재해 통계에서 보기'(#stats) 링크로 넘김(6.5) |
| 눈에 띄는 변화(접힘) | `analysis.notable[].category`·`text` | `category`(예: 업종·유형 이름)를 문장 앞에 함께 표시 |
| **Step 3 이번 주 확인할 것 · 현장 점검 N가지** | 대표 사고의 `report.checklist` | 항목마다 `evidence_ids`의 근거 이름으로 링크(예: '사이렌 경남 거제시 떨어짐 ↗'). '근거 1·2' 같은 번호 대신 `evidence[id].title`, 주소는 `source_url`. 부제 '○○ 사고 기준 · Step 1에서 사고를 바꾸면 함께 바뀝니다'. 날씨·버튼은 넣지 않음 |
| **Step 3.1 오늘 소식 요약** | `HOME_SUMMARY` | 홈 요약과 같은 내용. 모든 계정 동일 |
| 큰 문장 | `HOME_SUMMARY.digest.text` | 배치가 아래 순서로 처음 만들어지는 문장 하나를 넣어 둠(`digest.kind`). 화면은 그대로 표시. `digest`가 없는 이전 적재분은 `insight.text`, 그것도 없으면 숨김 |
| ↳ `digest.kind` | `insight` → `week` → `counts` → `empty` | `insight`: 오늘의 인사이트 그대로. `week`: 인사이트가 없을 때 이번 주 공개 사이렌 최다 유형 + 확인할 것(예: '이번 주 공개 사이렌 5건 중 떨어짐이 3건으로 가장 많고, 그중 2건이 지붕 작업이었습니다. 높이 2m 이상 작업 전 작업발판·안전난간과 안전대 부착설비를 확인하세요.' 이번 주 3건 이상, 1위가 2건 이상·단독일 때만). `counts`: '어제 소식 5건: 뉴스 2 · 법령 2 · 고용노동부 1'. `empty`: '어제 수집된 소식이 없습니다'(도넛 숨김) |
| 소식별 요약 | `HOME_SUMMARY.section_summaries[]` | 분야마다 `{key(news·siren·law·moel), count, summary, evidence_ids, content_ids}`. `summary`(1~3문장, 모델이 쓰고 근거·숫자·피해 인용을 코드가 검사)를 그대로 표시하고 `count`는 도넛 `counts`와 같은 기준(데일리 리포트에 실린 소식). 사고는 '양주에서는 ~하던 중, 광주에서는 ~직후 떨어졌습니다' 모양. 소식이 없는 분야는 항목이 없고, 이전 적재분·생성 실패한 날은 빈 배열이라 칸을 숨김 |
| 오늘의 이슈 | `HOME_SUMMARY.issues[0]`의 `highlight`·`title`·`summary` | '오늘의 이슈 · {highlight}' 아래 '{title} — {summary}'. 이슈가 없으면 숨김 |
| 수집 소식 구성(도넛) | `HOME_SUMMARY.total`, `counts[]`(`label`·`count`) | 가운데 총 건수, 0건 칸은 도넛에서 빼고 범례에는 남김 |
| 날씨 | `AGENT_WEATHER` | 아래 6.4 |

### 6.3 사고가 없는 날
- **새 사고가 없지만 직전 사고가 7일 이내:** 배치가 직전 묶음을 다시 실으므로(`source_date` ≠ `target_date`) 평소 화면을 그대로 쓰고, Step 1 작은 표시에 '○월 ○일 사고 기준'(`source_date`)을 붙입니다.
- **7일 넘게 새 사고가 없음(`AGENT_CASES` 블록 없음, `sources.cases = expired`):** 사고에 기댄 칸을 빼고 순서를 당깁니다.

| 화면 | 데이터 | 비고 |
|---|---|---|
| Step 1 · 새 사고 | 없음(안내 한 줄) | '최근 7일 새로 공개된 중대재해 사이렌이 없습니다'. 아래 작은 글씨로 마지막 사고 분석 날짜와 '사고 분석 보고서에서 다시 볼 수 있습니다'. ✦ 없음 |
| Step 2 · 재해 통계와 전망 | `AGENT_OVERVIEW` | 평소 Step 2.1을 Step 2로 올림. 같은 분기 통계 대조(대표 사고 기준)는 없음 |
| Step 3 · 오늘 소식 | `HOME_SUMMARY` + `AGENT_WEATHER` | 평소 Step 3.1과 같은 내용. 현장 점검(사고 기준)은 없음 |

### 6.4 날씨 칸 (Step 3.1 안, 상태별)

`AGENT_WEATHER`에서 아래 순서로 처음 맞는 것 하나만 보여줍니다. 어느 경우든 `today.base`(예: '12월 1일 05시 예보 기준')를 붙여 실시간 특보처럼 보이지 않게 합니다.

| 상태 | 판단 | 보여줄 것 |
|---|---|---|
| ① 대비 지역 있음 | `today.groups`가 비어 있지 않음 | 날씨 항목 카드: `groups` 앞 2개(화면 2칸). 제목 '{name} · {count}개 시도'(한 곳이면 시도 이름), 본문 `message` 그대로, 아래에 그 항목(`hazards[code = hazard]`)의 `advice[0]`·관련 사고(`sirens`)·보도자료(`press`). 도별 `today.provinces[].message`는 '지역별 보기'에 접어 둠. 3번째 항목부터는 예보 줄에만 |
| ② 대비 지역 없음 + 이달 계절 항목 있음 | `today.provinces`가 비었거나 `today`가 `null`, `season`이 비어 있지 않음 | '이맘때의 날씨 위험 · ○월 계절 항목' 계절 카드: `season`의 항목마다 `risks` 앞 2개, `advice[0]`, 관련 사고·보도자료 |
| ③ 이달 계절 항목도 없음 | `season`이 비고 `upcoming`이 있음 | '다가오는 날씨 위험 · {upcoming.month}월부터': `upcoming.codes`의 항목 카드 |
| ④ 셋 다 아님 | 대비 지역 없음, `season`·`upcoming` 모두 비어 있음 | 날씨 칸 숨김(예보 줄이 있으면 예보 줄만) |

- **예보 줄:** `today`가 있으면 칸 제목 아래에 '기상청 오늘 예보 · {checked}개 시도 확인 — 한파 4곳 · 대설 2곳'(`groups`의 `name`·`count`, 비면 '오늘 전국 특이 날씨 없음')를 씁니다. `today`가 `null`(키 없음, 전 시도 조회 실패, 과거 날짜 재실행)이거나 `today.date`가 오늘이 아니면 **예보 줄만 숨기고** ②·③·④로 계속 판단합니다.
- 판단과 문구는 모두 배치가 정한 값입니다. 백엔드·프론트는 예보 값을 다시 비교하지 않습니다.

### 6.5 재해 통계 화면(#stats)과 나눠 쓰기

재해 통계 화면의 '✦ AI 요약'과 '날씨별 현장 위험'도 같은 블록을 읽습니다. 지금 두 칸은 프론트 고정 코드(숫자로 채운 문장, '11월' 고정 카드)라 AI 표시와 내용이 맞지 않습니다. 같은 블록에서 **화면마다 다른 필드**를 골라, 두 화면 문장이 어긋나지 않으면서 똑같이 반복되지도 않게 합니다.

| 칸 | 에이전트 화면 | 재해 통계 화면(#stats) |
|---|---|---|
| 통계 분석 | Step 2.1: `prepare`·`outlook` 펼침, `flow`·`notable` 접힘 | ✦ AI 요약: `flow`(올해 흐름) + `notable`(눈에 띄는 변화, `category`와 함께) |
| 날씨 | Step 3.1: 6.4 순서(`today.groups` → `season` → `upcoming`) | 날씨별 현장 위험: 이달 `season` 항목만, 카드마다 `name`과 `risks[0]` 한 줄 |

- **통계 분석 기간:** `AGENT_OVERVIEW`는 최신 통계 분기 하나만 분석합니다. 기준은 `data.basis.year`·`data.basis.quarter`(예: 2026년 3분기, 1~9월 누적)이고, 블록의 `quarter`(발행 분기, 예: 2026-Q4)와는 다릅니다. #stats에서 고른 연도·분기가 `data.basis`와 같을 때만 AI 요약에 `flow`·`notable`을 쓰고, 지난 분기를 고르면 지금의 코드 문장을 쓰되 **✦·'AI 요약' 표시를 떼고** '요약'으로 보여 주세요.
- **어느 날 블록을 읽나:** #stats는 날짜를 고르지 않으므로 가장 최근 DAILY 행(`report_date` 최댓값)의 `AGENT_OVERVIEW`·`AGENT_WEATHER`를 씁니다. 블록이 없으면 AI 요약은 코드 문장(표시 없이), 날씨 칸은 숨김.
- **날씨 달 표시:** 카드 제목의 달은 고정값 대신 `AGENT_WEATHER.as_of`의 달로 씁니다. `season`이 비면 `upcoming`(다음 달 항목, '○월부터')을, 그것도 없으면 칸을 숨깁니다.
- **AI 표시:** `analysis` 문장만 AI가 쓴 것입니다(✦ 표시). 날씨 카드는 코드 고정 문구라 AI 표시를 붙이지 않습니다.
- 응답 모양은 백엔드가 정하면 됩니다. 예: `GET /stats/fatal-accidents` 응답에 `ai: {"year", "quarter", "flow", "notable"} | null`(연도·분기는 `data.basis` 값), `weather: {"month", "items": [{"code", "name", "risk"}]} | null`을 더하는 방식.

**주의:** 비슷한 재해조사 사례 표의 행 설명은 지금 `report.causes` 한 문단에 들어 있어, 화면에서 사례별로 나누려면 문장 순서(사례 1, 사례 2, 공통점, 이번 사고 대입)에 기대야 합니다. 표를 정식으로 쓰려면 배치에서 사례별 필드(`case_id`, 작업 단계, 빠진 조치)로 나눠 주는 작업이 필요합니다.

## 7. 바뀔 수 있는 것
- 프론트 화면 구성이 정해지면 `data` 범위와 묶음 구조(유형별 묶음 ↔ 단순 목록)를 맞춥니다. 구조가 바뀌면 `version`을 올립니다.
- 독립 사고 기사(사이렌에 없는 사고)는 다음 단계에서 추가합니다. 그때 사고 항목에 `document_id`와 출처 구분 필드가 생깁니다.
