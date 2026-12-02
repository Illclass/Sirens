"""에이전트 브리핑 사고 보고서를 씁니다(모델).

사고 한 건마다 근거를 모읍니다.
- 사고 에이전트(app.agents.incident)의 조사: 사고 설명·검증 기사·법령 조문·유사 사고·판결·추세
- 데이터 패턴(agent_patterns): 최근 1년 공개 사이렌 사고의 반복·업종·시간대, 재해조사보고서의 반복 원인·대책과 대표 사례 원문
이 근거로 핵심 발견(숫자와 의미)·비슷한 사고는 이렇게 일어났다(재해조사 사례)·예방·적용 법령과 책임·담당자가 챙길 일을 보고서체로 씁니다.
공식 사고사망 통계(agent_statistics.type_section)는 모델 문장이 아니라 코드가 만든 문장과 그래프 데이터로 따로 붙입니다.

문장마다 인용한 근거가 있는지, 숫자가 인용한 근거에 그대로 있는지 write_with_evidence가 검사하고,
통과하지 못한 문장은 보고서에서 빼고 dropped에 남깁니다.
"""
import re
from contextlib import nullcontext
from datetime import date

from pydantic import BaseModel

from app.agents.evidence import Evidence, Trace
from app.agents.incident import investigate_incident
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.writing import write_with_evidence
from app.reports.agent_patterns import build_patterns, pattern_evidence, weak_pattern
from app.reports.agent_statistics import type_section

REPORT_GOAL = """안전 담당자가 읽는 사고 분석 보고서를 보고서체 존댓말("~습니다", 할 일은 "~합니다")로 쓴다. "~다."로 끝나는 반말은 쓰지 않는다.
title·headline은 어미 없는 명사형으로 끝낸다(예: "…이번 사고는 제조업"). 비유·감탄·수사적 표현을 쓰지 않는다.
한 문장은 한 가지 사실이나 판단만 담고, 숫자는 근거에 적힌 그대로 쓴다.
분석의 중심은 데이터와 재해조사 사실이다. pattern:sirens(최근 1년 공개 사이렌 사고), pattern:cases(재해조사보고서 반복 원인·대책),
case:<번호>(대표 재해조사보고서 원문: 재해발생 과정·원인·대책)를 적극 인용한다.
모든 문장은 담당자가 새로 알게 되는 사실이거나 바로 할 수 있는 일이어야 한다. "~와 별개로 주의해야 합니다",
"~를 근거로 삼지 않아야 합니다", "~를 낮게 보면 안 됩니다"처럼 어느 사고에나 붙일 수 있는 당부 문장은 쓰지 않는다.
- title: 지역·작업·사고 형태를 담은 제목(25자 이내, 숫자 없이). 예: "거제 조선소 비계 자재 유도 중 추락".
- headline: 한 줄 1개(60자 이내). investigation_notes의 headline_mode를 따른다.
  · finding: 과거 사례와 이번 사고를 비교해 확인한 사실을 한 줄로 쓴다. 공통된 작업 순간이나 위험, 또는 이번 사고의 차이부터 쓴다.
    헤드라인이 될 수 있는 발견은 판정이 '반복됨'인 ①, '드묾'인 ②, '반복 원인으로 볼 수 있음'인 ③뿐이다.
    건수만 쓰지 말고 그 건수가 말하는 바(무엇과 비교해 어떤지, 이번 사고와 무엇이 같거나 다른지)를 함께 쓴다.
    '같은 작업 사고 경위' 근거에서 반복되는 작업·순간을 찾아 쓴다. "반복됐습니다"만 덧붙이는 것은 의미가 아니다.
    작업이나 장비만 같고 피해로 이어진 경위가 다르면 해당 패턴을 헤드라인에 쓰지 말고 위험 지점 — 핵심 조치로 쓴다.
    모수·기간은 발견을 이해하는 데 필요할 때만 쓴다. '공개 사례 확인', '같은 유형이 반복됐습니다' 같은 표현으로 끝내지 않는다.
    재해조사 사례(case:<번호>)는 몇 년 전 사고이므로 그 지역을 헤드라인에 쓰지 않는다. 최근 사고와 연달아 난 것처럼 읽힌다.
    나쁜 예: "최근 1년 채광창 사고 12건, 지붕 이동 중 밟힘 사례 확인", "고양 비계 해체 추락에 이어 마포서도 추락"(고양은 재해조사 사례).
    좋은 예: "지붕 작업 중 채광창을 밟고 떨어진 사고가 김해에서도 발생".
    비교 수치가 핵심인 예: "비계 추락 17건은 모두 건설업, 이번 사고는 제조업".
    일부 경위만 제공됐다면 그 사례의 범위로 한정한다. 전체 건에 대한 집계 없이 '대부분'이나 '모두'라고 쓰지 않는다.
    판정이 붙지 않은 업종·시간대 분포 숫자(예: "기타업 18건, 9~12시 55건")는 헤드라인에 쓰지 않는다.
  · risk: 데이터 패턴이 약한 사고다. 이 사고의 위험 지점과 핵심 조치를 짧은 구절로 쓴다(40자 이내).
    "~해야 합니다" 같은 문장으로 끝내지 않고 "위험 지점 — 핵심 조치" 형태의 명사구로 쓴다.
    예: "롤러 후진 구역 진입 — 작업 구역 분리와 유도자 신호가 관건".
  · severe: 드물지만 한 번 나면 여러 명이 사망하는 유형이다. stat:severity 근거의 사고 1건당 사망자 수와
    그 위험을 막는 핵심 통제를 짧은 구절로 쓴다(45자 이내). 숫자 뒤에는 반드시 '사망'을 붙여 무엇의 수인지 밝힌다.
    예: "탱크 질식 — 사고 1건당 1.41명 사망, 진입 전 측정과 구조자 통제".
  어느 경우든 사고 시각·날짜·피해("사망했습니다")를 되풀이하지 않는다(그 내용은 summary에 쓴다).
  findings는 헤드라인을 되풀이하지 않는다. 헤드라인에 쓴 발견을 findings에 둘 때는 헤드라인에 없는 비교·기간·의미만 더한다.
- summary: 사고 개요 1개. 언제·어디서·어떤 작업 중·어떤 피해였는지 1~2문장. 검증 기사에 작업 경위가 있으면 "보도에 따르면"으로 덧붙인다.
- findings: 핵심 발견 1~3개. 각각 숫자 하나 이상과 그 의미를 2문장으로 쓴다. 의미는 사실(무엇과 같거나 다른지)로 쓰고,
  "~해야 합니다", "~를 점검합니다", "~가 핵심 항목입니다" 같은 당부는 쓰지 않는다(할 일은 checklist에 쓴다). 후보는 다음 세 가지다:
  ① 같은 유형·같은 작업 사고가 얼마나 반복됐나(공개 사이렌 사고 기준임을 밝힌다)
  ② 이번 사고가 업종·시간대·달 패턴과 같은지 다른지
  ③ 같은 작업 재해조사보고서에서 가장 많이 반복된 원인 요인과 그 비중(○건 중 ○건, pattern:cases에 적힌 사례 기준을 밝힌다)
  고르는 기준(근거의 '판정:' 줄은 코드가 정한 것이므로 그대로 따르되, '판정', '드묾', '흔함' 같은 판정 문구는 본문에 옮기지 않는다):
  - 이 사고를 이해하는 데 가장 새로운 정보를 주는 것부터 고른다. 모든 사고에 똑같이 할 말은 쓰지 않는다.
  - 판정에서 이번 업종이나 시간대가 '드묾'이면 ②를 우선한다. 둘 다 '흔함'이면 ②는 쓰지 않는다.
  - ①은 판정이 '반복됨'일 때만 '반복'이라고 쓴다. '반복으로 보지 않음'이면 반복이라는 말을 쓰지 않는다.
  - ③은 판정이 '반복 원인으로 볼 수 있음'일 때만 쓴다. 아니면 causes에서 사례로만 다룬다.
  - 사례나 표본이 적다는 사실 자체는 발견이 아니다. "사례 수가 적어 ~ 어렵습니다" 같은 문장은 쓰지 않고 그 후보를 건너뛴다.
  - 쓸 만한 발견이 적으면 적게 쓴다. 같은 근거에서 발견 두 개를 만들지 않는다. 공식 사고사망 통계는 코드가 따로 싣으므로 쓰지 않는다.
- causes: 비슷한 사고는 이렇게 일어났다 1개(3~5문장). 대표 재해조사 사례(case:<번호>) 1~3건의 재해발생 과정과 원인에서
  확인된 사실로 쓴다. 사례마다 어떤 작업 단계에서, 무엇이 없거나 잘못돼 사고로 이어졌는지를 지역·작업과 함께 단정형으로 쓰고
  (예: "부산 창호 설치 사례는 비계 단부에서 창호 위치를 맞추던 중, 추락방호망이 없어 떨어졌습니다"),
  사례가 2건 이상이면 공통된 단계나 빠진 조치를 한 문장으로 짚는다(사례가 1건이면 공통점 문장을 쓰지 않고, 이번 사고를
  사례로 세지 않는다). 이번 사고에 대입하는 문장은 마지막 한 문장만 쓰고,
  '가능성'·'추정' 표현은 그 한 문장에서만 쓴다. 사례의 대책은 prevention에서 다루므로 여기 쓰지 않는다.
- prevention: 예방 조치 2~3개. 재해조사보고서 예방대책에서 반복된 조치를 우선하고, 이번 작업에 맞게 한 문장씩 쓴다.
- legal: 적용 법령과 책임 1~2개. 이 작업에 적용되는 법령 조문의 의무(누가, 어떤 작업에서, 무엇을)를 조문 번호와 함께 쓰고,
  비슷한 사고의 판결 근거가 있으면 처벌 수준(형량·벌금)을 근거에 적힌 그대로 덧붙인다.
- statistics_insight: 통계로 본 이번 사고 1~2문장. stat:type 근거의 '이을 뜻' 줄(코드가 고른, 이번 사고와 이어지는 통계 비교)
  하나를 골라(많으면 둘까지) 그 줄의 숫자와 함께, 이번 사고의 업종·발생 시기·작업에 대해 그 뜻을 쓴다.
  근거가 '이을 뜻: 없음'이면 빈 배열로 둔다. '이을 뜻'에 없는 해석(감소 흐름 속에 났다, 감소가 위험 감소를 뜻하지 않는다 등)을
  새로 만들지 않는다. 예: "떨어짐 사고사망 124명 중 제조업은 17명(14%)뿐입니다. 이번 거제 사고는 이 유형이 드문 제조업에서 난
  비계 추락이라, 비계 위험을 건설 현장 일로만 여기기 쉬운 업종의 사고입니다."
  그래프에 보이는 숫자 하나를 그대로 읽어 주는 문장("4분기에 25.1%가 발생했습니다")은 쓰지 않는다. 숫자를 쓰면 무엇과 비교해
  어떤지(평균·전년·다른 업종)를 함께 쓴다. 분기별 비중 판정이 '몰림 없음'이면 특정 계절이 위험하다고 쓰지 않는다.
  통계와 이번 사고를 잇는 문장은 '이번 사고도 그 업종(유형)입니다', '같은 흐름에서 발생했습니다', '~에 해당합니다'처럼
  사실을 다시 말하는 데서 끝내지 않는다. 그 비교가 무엇을 뜻하는지(줄어드는 업종에서도 남은 위험, 늘어나는 흐름의 한 건,
  사망이 몰리는 분기에 든 사고, 드문 유형이라 놓치기 쉬운 위험 등)까지 쓴다. '줄었지만 위험이 남아 있습니다'는 어느 사고에나
  붙는 말이라 쓰지 않는다. '줄었는데도 이번 사고가 났다', '감소가 위험 감소를 뜻하지 않는다'처럼 바꿔 말한 것도 같다.
  감소를 쓰면 이번 사고만의 차이(다른 업종, 드문 작업, 시기)를 함께 쓴다.
  마지막 문장은 '이번 사고'를 주어로 쓰고, '~시기에 발생했습니다', '~흐름 속에서 발생했습니다', '~사례입니다'로 끝내지 않는다.
  통계 비교가 이번 사고에 대해 알려 주는 것으로 끝낸다. 좋은 끝맺음 예:
  "이번 영암 사고는 사망이 늘어나는 건설업 부딪힘의 한 건이라, 장비 후진 사고가 올해 증가분의 일부임을 보여줍니다."
  "이번 사고는 떨어짐 사망의 66%가 나오는 건설업의 비계 해체 사고라, 이 유형 사망이 가장 많이 나오는 작업 현장의 사고입니다."
  통계 사실만 있고 이번 사고와 잇는 뜻이 없으면 쓰지 말고 빈 배열로 둔다(화면은 코드가 만든 통계 문장을 대신 보여 준다).
  '~해야 합니다' 같은 당부는 쓰지 않는다(할 일은 checklist). stat:type 근거가 없으면 빈 배열로 둔다.
- checklist: 안전 담당자가 이번 주에 챙길 일 3개. headline_mode가 severe이면 그중 1개는 비상조치·구조 절차
  (감시인 배치, 구조용 보호구 비치, 구조·대피 훈련 기록 등)를 대조하는 일로 쓴다. 드문 작업은 절차를 실제로 써 볼 일이 적기 때문이다. 무엇을 본다로 끝내지 말고, 어떤 기록·서류·현장 항목을 무엇과 대조하거나
  확인하는지까지 쓴다. 예: "탱크 작업허가서의 진입 시각을 산소·유해가스 측정 기록과 대조하고, 감시인 배치표를 확인합니다",
  "비계 작업 전 점검표의 안전난간 항목을 자재 유도 위치 사진과 대조합니다". 사내에 그 기록이 있다고 단정하지 않고,
  일반적으로 쓰는 기록 이름(작업허가서·작업계획서·점검표·교육일지 등)으로 쓴다.
  세 항목이 같은 말로 끝나지 않게 한다. '대조합니다'는 한 항목까지만 쓰고, 나머지는 그 일에 맞는 동사(측정합니다·점검합니다·
  지정합니다·표시합니다·교육합니다·확인합니다 등)로 쓴다. 예: "해체 구간마다 추락방호망 설치 여부를 작업 전에 점검합니다",
  "사다리 작업 높이가 2m를 넘는 진열 구간을 표시하고 작업발판이나 이동식 비계로 바꿀 구간을 정합니다".
- "안전수칙 미준수", "안전관리 소홀"처럼 모든 사고에 해당하는 일반론은 쓰지 않는다. 근거가 없는 항목은 빈 배열로 두고 gaps에 쓴다."""


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class AgentCaseReport(BaseModel):
    title: str
    headline: list[Finding]
    summary: list[Finding]
    findings: list[Finding]
    causes: list[Finding]
    prevention: list[Finding]
    legal: list[Finding]
    statistics_insight: list[Finding]
    checklist: list[Finding]
    gaps: list[str]


class HeadlineOnly(BaseModel):
    headline: list[Finding]
    gaps: list[str]


HEADLINE_ONLY = """
이번에는 headline 한 줄만 쓴다(headline_mode는 risk). 앞선 헤드라인이 검사를 통과하지 못했으므로, 건수 없이
이 사고의 위험 지점과 핵심 조치를 "위험 지점 — 핵심 조치" 명사구로 쓴다."""
SEVERITY_EVIDENCE = "stat:severity"
STATISTICS_EVIDENCE = "stat:type"
SECTIONS = ("headline", "summary", "findings", "causes", "prevention", "legal", "statistics_insight", "checklist")
QUARTER_LABELS = {1: "1분기(1~3월)", 2: "2분기(4~6월)", 3: "3분기(7~9월)", 4: "4분기(10~12월)"}
# 분기별 비중이 네 분기 평균(25%)보다 이만큼 높아야 '몰림'으로 봅니다.
SEASON_GAP = 5.0
# 이을 뜻: 이 유형 사망 중 이 업종이 이만큼 이상이면 '주된 업종', 이하면 '드문 업종'입니다. 사망자가 적으면 고르지 않습니다.
MAIN_SHARE, MINOR_SHARE = 50, 20
MIN_ANGLE_COUNT, MIN_ANGLE_TOTAL = 5, 20
# type_section이 이을 뜻을 고르려고 더한 값입니다. 화면 블록(statistics)에는 싣지 않습니다.
ANGLE_ONLY_KEYS = ("average", "type_total", "change", "scope_share")
JUDGMENT_WORDS = ("판정", "드묾", "흔함")
# 근거의 판정 줄을 본문에 옮긴 말투입니다('반복되는 유형으로 분류됐다').
JUDGMENT_PHRASE = re.compile(r"(?:유형|사고|원인)으로\s*분류|반복\s*원인으로\s*볼\s*수|반복으로\s*보지")
# 통계 해석 문장의 숫자에는 비교 대상(전년·평균·다른 업종·순위)이 함께 있어야 합니다.
# 이번 사고를 통계에 잇기만 하고 뜻이 없는 끝맺음입니다('이번 사고도 제조업에서 발생했다', '~에 해당한다').
STAT_ECHO_END = re.compile(r"(?:해당한다|사례(?:이)?다|유형이다|흐름이다|발생했다|해당합니다|사례입니다|유형입니다|흐름입니다|"
                           r"발생했습니다)\.?$")
# '감소했지만 위험이 남아 있다'처럼 어느 사고에나 붙는 해석입니다.
STAT_STOCK = re.compile(r"위험(?:이|은)\s*(?:여전히\s*)?(?:남아\s*있|존재|사라지지)|위험(?:이|은)\s*여전"
                        # '줄었지만 이번 사고가 났다'를 바꿔 말한 것도 같은 상투 해석입니다.
                        r"|감소(?:가|는)?\s*[^.]{0,30}(?:위험\s*)?(?:감소를\s*)?뜻하지\s*않|감소[^.]{0,25}(?:뒤에도|에도\s*불구하고)[^.]{0,40}발생했음을\s*보여")
STAT_MEANING = re.compile(r"보여준|뜻|의미|라서|이라|므로|때문|놓치|남아|여전|드러")
STAT_COMPARE = re.compile(r"보다|전년|평균|비해|대비|가장|번째|중\s|줄었|늘었|감소|증가|높|낮|많|적|차지")
# 재해조사 사례 원문의 시군구 이름('경기도 고양시' → '고양')입니다. 과거 사례라 헤드라인에 쓰면 최근 사고처럼 읽힙니다.
# 시도 이름 바로 뒤의 시군구만 잡습니다('미실시', '개인보호구' 같은 낱말을 지역으로 보지 않음).
CASE_PLACE = re.compile(r"(?:[가-힣]{1,4}(?:도|특별시|광역시|특별자치시|특별자치도)|서울|부산|대구|인천|광주|대전|울산|경기|강원|"
                        r"충남|충북|전남|전북|경남|경북|제주)\s+([가-힣]{2,3})(?:시|군|구)(?=[\s,·)]|$)"
                        r"|(서울|부산|대구|인천|광주|대전|울산|세종)(?:특별시|광역시|특별자치시)")
# 핵심 발견 끝에 붙는 당부입니다. 할 일은 챙길 일 칸에 씁니다.
FINDING_ADVICE = re.compile(r"(?:해야\s*(?:한다|합니다)|필요(?:하다|합니다)|(?:점검|확인|관리)(?:한다|합니다)|"
                            r"핵심\s*(?:항목|요소|과제)(?:이다|입니다)?|(?:점검|확인|관리)(?:할|하는)\s*것(?:이|입니다))\.?$")
# 헤드라인이 사고 개요(시각·날짜·피해)를 되풀이하는지 봅니다.
# 시간대 범위('18~24시')는 핵심 발견일 수 있어 막지 않고, 시각('17시 40분', '17시경', '17:40')만 봅니다.
SUMMARY_LIKE = re.compile(r"\d{1,2}\s*시\s*\d{1,2}\s*분|\d{1,2}\s*시\s*경|\d{1,2}:\d{2}|\d{1,2}\s*월\s*\d{1,2}\s*일|"
                          r"사망했|숨졌|숨진|목숨")
# 어느 사고에나 붙는 당부 문장입니다. 새로운 정보가 없어 다시 쓰게 합니다.
EMPTY_ADVICE = re.compile(r"별개로|근거로\s*삼지|낮게\s*보|간과해서는|경각심")
# 표본이 적다는 말만 하는 문장입니다. 발견이 아니라 판단 보류라 핵심 발견에서 뺍니다.
SMALL_SAMPLE = re.compile(r"(?:사례|표본|건수)[^.]{0,12}적(?:어|으므로|아서)|(?:설명|판단|보기|단정)하기\s*어렵")
SPECULATION = re.compile(r"가능성|추정")
# 보고서는 존댓말로 씁니다. "~다."로 끝나는 반말 문장('~습니다.'·'~니다.' 제외)을 찾습니다.
PLAIN_END = re.compile(r"(?<!니)다\.?$")
# 헤드라인은 명사형입니다. 존댓말 문장으로 끝나거나('~발생했습니다') 뜻이 흐린 말('같은 위험군')로 끝나면 다시 쓰게 합니다.
HEADLINE_SENTENCE = re.compile(r"니다\.?\s*$")
HEADLINE_VAGUE = re.compile(r"(?:같은|동일한)\s*(?:위험군|유형|위험|사례)\s*$|위험군\s*$")
SENTENCE_END = re.compile(r"(?<=다\.)\s+")
COUNTS = re.compile(r"\d+\s*건")
# 건수로 끝나 의미가 없는 헤드라인('채광창 사고 12건')과, '사망' 없이 쓴 사고당 인원('사고당 1.27명')입니다.
COUNT_ONLY = re.compile(
    r"\d+\s*건\s*\.?\s*$|\d+\s*건(?:으로|이|에\s*달해)?[,，]?\s*"
    r"(?:(?:같은\s*유형(?:\s*사고)?|관련\s*사고|유사\s*사고)(?:이|가)?\s*)?"
    r"반복(?:됐다|되었다|된다|됐습니다|되었습니다|됩니다)\.?\s*$"
)
PER_ACCIDENT = re.compile(r"(?:사고\s*1?\s*건?당|1건당)\s*[\d.]+\s*명(?!\s*(?:이\s*)?사망)")
# 문장 속 '시도 + 시군구'(예: '부산 사하구')가 인용한 근거와 맞는지 봅니다. 모델이 시도를 바꿔 쓰는 실수를 막습니다.
PROVINCES = {"서울": ("서울",), "부산": ("부산",), "대구": ("대구",), "인천": ("인천",), "광주": ("광주",), "대전": ("대전",),
             "울산": ("울산",), "세종": ("세종",), "경기": ("경기",), "강원": ("강원",), "충북": ("충북", "충청북도"),
             "충남": ("충남", "충청남도"), "전북": ("전북", "전라북도"), "전남": ("전남", "전라남도"),
             "경북": ("경북", "경상북도"), "경남": ("경남", "경상남도"), "제주": ("제주",)}
PLACE = re.compile(r"(" + "|".join(PROVINCES) + r")[가-힣]*\s+([가-힣]{1,4}[시군구])(?![가-힣])")


def _past_case_place(text, trace):
    """헤드라인에 재해조사 사례에만 나오는 지역이 있으면 그 이름을 돌려줍니다."""

    past = {stem for source in trace.evidence.values() if source.kind == "investigation_case"
            for match in CASE_PLACE.findall(f"{source.title} {source.text}") for stem in match if stem}
    # 이번 사고·최근 사고 근거에 어떤 형태로든('서울 마포구', '김해시') 나오는 이름은 허용합니다.
    recent = " ".join(f"{source.title} {source.text}" for source in trace.evidence.values()
                      if source.kind != "investigation_case")
    return next((stem for stem in sorted(past) if stem in text and stem not in recent), None)


def _judgment_check(field, item, trace):
    """판정 문구, 개요를 되풀이하는 헤드라인, 빈 당부 문장, 추정으로만 채운 원인 분석을 다시 쓰게 합니다."""

    text = item.text
    found = next((word for word in JUDGMENT_WORDS if word in text), None)

    if found:
        return f"본문에 내부 판정 문구('{found}')가 있습니다. 판정에 맞는 사실과 의미로 다시 쓰세요."

    phrase = JUDGMENT_PHRASE.search(text)

    if phrase:
        return f"근거의 판정 줄을 옮긴 말투('{phrase.group(0)}')입니다. 판정은 쓰지 말고 건수와 그 의미만 쓰세요."

    past_place = _past_case_place(text, trace) if field == "headline" else None

    if past_place:
        return (f"헤드라인의 '{past_place}'는 재해조사 사례(과거 사고) 지역입니다. 최근 사고처럼 읽히므로 "
                "이번 사고나 최근 공개 사이렌 사고의 지역만 쓰세요.")


    summary_like = SUMMARY_LIKE.search(text) if field == "headline" else None

    if summary_like:
        return (f"헤드라인이 사고 개요('{summary_like.group(0)}')를 되풀이합니다. 개요는 summary에 두고, "
                "헤드라인은 핵심 발견이나 위험 지점과 핵심 조치로 쓰세요.")

    advice = EMPTY_ADVICE.search(text)

    if advice:
        return f"어느 사고에나 붙는 당부 문장('{advice.group(0)}')입니다. 새로 알게 되는 사실이나 할 일로 쓰세요."

    if field in ("findings", "statistics_insight"):
        advice_end = next((sentence for sentence in SENTENCE_END.split(text.strip())
                           if FINDING_ADVICE.search(sentence.strip())), None)

        if advice_end:
            return (f"당부('{advice_end.strip()[-20:]}')가 있습니다. 발견과 통계 해석은 사실과 의미로만 쓰고, "
                    "할 일은 checklist에 쓰세요.")

    if field == "statistics_insight":
        # 통계 해석은 공식 통계 근거(stat:type) 위에서만 씁니다. 근거가 없거나(공식 통계 없는 유형) 인용하지 않으면
        # 사이렌 한두 건으로 업종·유형 위험을 비교하는 문장이 생기므로 다시 쓰게 하고, 끝내 안 되면 뺍니다.
        if STATISTICS_EVIDENCE not in trace.evidence:
            return "공식 사고사망 통계 근거(stat:type)가 없는 사고입니다. statistics_insight는 빈 배열로 두세요."
        if STATISTICS_EVIDENCE not in item.evidence_ids:
            return "통계 해석은 공식 사고사망 통계 근거(stat:type)를 인용해 그 통계로만 쓰세요."

        # 이을 뜻은 코드가 고릅니다. 고른 뜻이 없으면 쓰지 않고, 있으면 그 뜻의 숫자가 해석에 들어가야 합니다.
        angles = (getattr(trace.evidence[STATISTICS_EVIDENCE], "metadata", None) or {}).get("angles")

        if angles is not None:
            if not angles:
                return "이번 사고와 이을 통계 비교가 없습니다(근거의 '이을 뜻: 없음'). statistics_insight는 빈 배열로 두세요."
            if not any(angle["anchor"] in text for angle in angles):
                return ("통계 해석이 근거의 '이을 뜻' 줄을 쓰지 않았습니다. 그 줄 하나를 골라 숫자("
                        + "·".join(angle["anchor"] for angle in angles) + ")와 함께 이번 사고에 갖는 뜻을 쓰세요.")

        # 그래프 숫자를 읽기만 하는 문장(비교 대상 없이 숫자만)은 해석이 아니라 다시 쓰게 합니다.
        bare = next((sentence for sentence in SENTENCE_END.split(text.strip())
                     if re.search(r"\d", sentence) and not STAT_COMPARE.search(sentence)), None)

        if stock := STAT_STOCK.search(text):
            return (f"'{stock.group(0)}'는 어느 사고에나 붙는 해석입니다. 이번 사고에만 해당하는 뜻을 쓰거나, "
                    "없으면 빈 배열로 두세요.")

        last = SENTENCE_END.split(text.strip())[-1].strip()

        if "이번" in last and STAT_ECHO_END.search(last) and not STAT_MEANING.search(last):
            return (f"통계 해석이 '{last[-25:]}'처럼 사실을 다시 말하고 끝납니다. 그 비교가 담당자에게 무엇을 뜻하는지 쓰거나, "
                    "뜻이 없으면 그 문장을 빼세요.")

        if bare:
            return (f"통계 해석에 숫자만 읽는 문장('{bare.strip()[:30]}')이 있습니다. 무엇과 비교해 어떤지와 "
                    "이번 사고에 갖는 의미를 함께 쓰세요.")

        if "이번" not in text:
            return ("통계 해석에 이번 사고와 잇는 문장이 없습니다. 통계 비교가 이번 사고에 대해 알려 주는 것을 쓰거나, "
                    "없으면 빈 배열로 두세요(화면은 코드 통계 문장을 대신 보여 줍니다).")

    cited = " ".join(f"{trace.evidence[key].title} {trace.evidence[key].text}" for key in item.evidence_ids
                     if key in trace.evidence)

    for province, district in PLACE.findall(text):
        sources = [source for source in trace.evidence.values() if district in f"{source.title} {source.text}"]
        if district in cited and not any(name in f"{source.title} {source.text}" for source in sources
                                         for name in PROVINCES[province]):
            return f"'{province} {district}'의 시도가 근거와 다릅니다. 근거에 적힌 지역 이름 그대로 쓰세요."

    small = SMALL_SAMPLE.search(text) if field in ("findings", "headline") else None

    if small:
        return f"표본이 적다는 문장('{small.group(0)}')은 발견이 아닙니다. 이 발견은 빼거나 다른 후보로 바꾸세요."

    if field == "headline" and len(COUNTS.findall(text)) > 1:
        return "헤드라인에 건수가 여러 개 있습니다. 판정이 붙은 사실 하나만 쓰세요."

    if field == "headline" and HEADLINE_VAGUE.search(text):
        return ("헤드라인이 '같은 위험군'처럼 뜻이 흐린 말로 끝납니다. 그 건수가 이번 사고에 대해 말하는 것"
                "(무엇이 같고 무엇이 다른지)을 쓰세요.")

    if field == "headline" and COUNT_ONLY.search(text):
        return "헤드라인이 건수만 말합니다. 그 건수가 이번 사고에 대해 말하는 바(비교·공통점·차이)를 함께 쓰세요."

    if field == "headline" and HEADLINE_SENTENCE.search(text):
        return "헤드라인이 문장('~니다')으로 끝납니다. 어미 없는 명사형으로 끝내세요(예: '…이번 사고는 제조업')."

    unlabeled = PER_ACCIDENT.search(text)

    if unlabeled:
        return f"'{unlabeled.group(0)}'가 무엇의 수인지 없습니다. '사고 1건당 ○명 사망'처럼 사망을 붙여 쓰세요."

    # 추정은 이번 사고에 대입하는 마지막 문장에서만 허용합니다(앞 문장은 재해조사 사례의 사실).
    sentences = [part for part in SENTENCE_END.split(text.strip()) if part]

    if field == "causes" and any(SPECULATION.search(sentence) for sentence in sentences[:-1]):
        return ("원인 분석의 앞 문장에 추정 표현이 있습니다. 재해조사 사례에서 확인된 사실은 단정형으로 쓰고, "
                "추정은 이번 사고에 대입하는 마지막 한 문장에서만 쓰세요.")

    # 문체는 다른 검사를 모두 통과한 뒤에 봅니다(내용 문제를 먼저 고치게 함).
    plain = next((sentence for sentence in sentences if PLAIN_END.search(sentence.strip())), None)

    if plain:
        if field == "headline":
            return f"헤드라인이 '{plain.strip()[-12:]}'로 끝납니다. 어미 없는 명사형으로 끝내세요."
        return f"반말 문장('{plain.strip()[-15:]}')이 있습니다. 보고서는 '~습니다', 할 일은 '~합니다'로 쓰세요."

    return None


def insight_angles(section, quarter):
    """통계 해석이 이번 사고와 이을 뜻을 코드가 고릅니다. 모델은 여기서 고른 뜻으로만 씁니다.

    줄어드는 흐름과 몰림 없는 분기는 이을 뜻이 아니라서 고르지 않습니다('줄었지만 사고가 났다'는 어느 사고에나 붙음).
    출력: [{"code", "line"(근거 문장), "anchor"(해석에 들어가야 할 숫자)}]. 없으면 빈 목록(해석은 빈 배열).
    """

    name, scope_label, angles = section["name"], section.get("scope_label"), []
    severity, average = section.get("severity"), section.get("average")

    if section.get("severe") and severity and average:
        ratio = round(severity["per_accident"] / average["per_accident"], 1)
        angles.append({"code": "severe", "anchor": f"{ratio}배",
                       "line": f"한 번 나면 큰 유형: {name}은 사고 1건당 {severity['per_accident']}명이 사망해 전체 평균의 "
                               f"{ratio}배입니다. → 이번 사고도 피해가 여러 명으로 커질 수 있는 유형이라는 뜻"})

    change = section.get("change")

    if change and change["change"] > 0 and change["current"] >= MIN_ANGLE_COUNT:
        angles.append({"code": "rising", "anchor": f"{change['change']}명",
                       "line": f"늘어나는 흐름: {scope_label}의 {name} 사고사망이 전년 같은 기간 {change['previous']}명에서 "
                               f"{change['current']}명으로 {change['change']}명 늘었습니다. → 이번 사고는 늘어나는 흐름의 한 건이라는 뜻"})

    share, total = section.get("scope_share"), section.get("type_total") or 0

    if share is not None and change and total >= MIN_ANGLE_TOTAL and section.get("scope") != "other":
        if share >= MAIN_SHARE:
            angles.append({"code": "main_industry", "anchor": f"{share}%",
                           "line": f"주된 업종: {name} 사고사망 {total}명 중 {scope_label}이 {change['current']}명({share}%)입니다. "
                                   f"→ 이번 사고는 이 유형 사망의 절반 이상이 나오는 업종의 사고라는 뜻"})
        elif share <= MINOR_SHARE:
            angles.append({"code": "minor_industry", "anchor": f"{share}%",
                           "line": f"드문 업종: {name} 사고사망 {total}명 중 {scope_label}은 {change['current']}명({share}%)뿐입니다. "
                                   f"→ 이번 사고는 이 유형이 드문 업종에서 나, 그 업종에서는 놓치기 쉬운 위험이라는 뜻"})

    seasonality = section["chart"].get("seasonality")

    if seasonality and quarter:
        shares = seasonality["shares"]
        peak = max(range(4), key=lambda index: shares[index])

        if peak == quarter - 1 and shares[peak] - 25 >= SEASON_GAP:
            angles.append({"code": "peak_quarter", "anchor": f"{shares[peak]}%",
                           "line": f"몰리는 분기: 이번 사고가 난 {QUARTER_LABELS[quarter]}는 예년 {name} 연간 사망의 {shares[peak]}%가 "
                                   f"발생한 분기로, 네 분기 평균 25%보다 높습니다. → 이번 사고는 사망이 몰리는 시기의 사고라는 뜻"})

    return angles


def statistics_evidence(section, as_of, accident_date=None):
    """'통계로 본 이번 사고'의 근거입니다. 코드가 계산한 통계 문장에 같은 분기 최근 3년 값과 분기별 비중 판정을 더합니다."""

    if not section:
        return None

    name, quarter = section["name"], (as_of.month - 1) // 3 + 1
    lines = list(section["lines"])

    accident_quarter = quarter

    # 해석은 이번 사고의 시기와 잇는 것이라, 사고 날짜를 근거에 두어 '11월에 발생' 같은 숫자가 근거로 인정되게 합니다.
    if accident_date:
        day = accident_date if isinstance(accident_date, date) else date.fromisoformat(str(accident_date)[:10])
        accident_quarter = (day.month - 1) // 3 + 1
        lines.insert(0, f"이번 사고: {day.year}년 {day.month}월 {day.day}일({accident_quarter}분기)")
    same = sorted((point for point in section["chart"]["all"] if point["quarter"] == quarter),
                  key=lambda point: point["year"])[-3:]

    if same:
        lines.append(f"{QUARTER_LABELS[quarter]} {name} 사고사망(최근 3개 연도): "
                     + ", ".join(f"{point['year']}년 {point['fatalities']}명" for point in same))

    seasonality = section["chart"].get("seasonality")

    if seasonality:
        shares = seasonality["shares"]
        peak = max(range(4), key=lambda index: shares[index])
        crowded = shares[peak] - 25 >= SEASON_GAP
        lines.append("분기별 사망 비중(예년 평균): " + ", ".join(f"{index + 1}분기 {share}%" for index, share in enumerate(shares)))
        lines.append("판정: " + (f"{peak + 1}분기에 몰림(네 분기 평균 25%보다 {round(shares[peak] - 25, 1)}%p 높음)" if crowded
                                 else "특정 분기 몰림 없음(네 분기 모두 평균 25% 안팎)"))

    angles = insight_angles(section, accident_quarter)
    lines += ([f"이을 뜻({index}) {angle['line']}" for index, angle in enumerate(angles, 1)] if angles
              else ["이을 뜻: 없음(이번 사고와 이을 통계 비교가 없어 statistics_insight는 빈 배열)"])

    return Evidence(evidence_id=STATISTICS_EVIDENCE, kind="statistics",
                    title=f"고용노동부 사고사망 통계 · {name}({section['scope_label'] or '전체 업종'})", text="\n".join(lines),
                    metadata={"angles": [{key: angle[key] for key in ("code", "anchor")} for angle in angles]})


def _title_check(report):
    """제목은 근거 검사를 받지 않는 칸이라 숫자를 막고 길이를 제한합니다. 어기면 빈 값으로 둡니다."""

    title = report.title if report.title and not any(ch.isdigit() for ch in report.title) and len(report.title) <= 30 else ""
    return report.model_copy(update={"title": title})


def write_case_report(investigation, statistics=None, official_type=None, patterns=None, *, industry=None, as_of=None,
                      accident_date=None, client=None, model=DEFAULT_MODEL):
    """사고 에이전트 조사 결과와 데이터 패턴으로 보고서를 씁니다.

    입력: investigation(investigate_incident 결과), statistics(agent_statistics.build_statistics 결과),
          official_type(공식 통계 유형), patterns(agent_patterns.build_patterns 결과), industry(사고 업종 글자),
          as_of(발행일), accident_date(사고일, 통계 해석 근거에 넣음), client·model(OpenAI)
    출력: {"report": AgentCaseReport dict, "dropped": [...], "headline_mode", "statistics": 통계 칸(코드 문장·그래프, 없으면 None),
          "evidence": {근거 ID: 근거 dict}}
          evidence는 보고서가 인용한 근거만 담아 화면의 근거 링크에 씁니다.
    """

    trace = Trace(evidence={item["evidence_id"]: Evidence.model_validate(item)
                            for item in investigation["trace"]["evidence"]})

    # 재해조사 대표 사례는 원문(재해발생 과정·원인·대책)을 더합니다. 사고 에이전트가 같은 사례를 찾았으면 그 발췌도 남겨,
    # 조사 메모(incident_briefing)가 인용한 숫자가 근거에서 사라지지 않게 합니다.
    for item in pattern_evidence(patterns) if patterns else []:
        found = trace.evidence.get(item.evidence_id)
        trace.evidence[item.evidence_id] = (item.model_copy(update={"text": f"{item.text}\n{found.text}"})
                                            if found else item)

    section = type_section(statistics, official_type, industry, as_of)
    statistics_item = statistics_evidence(section, as_of or date.today(), accident_date)

    if statistics_item:
        trace.evidence[STATISTICS_EVIDENCE] = statistics_item

    # 드물지만 한 번 나면 큰 유형은 사고당 사망자 수를 근거로 넣고 헤드라인 방식을 severe로 둡니다.
    if section and section["severe"]:
        severity = section["severity"]
        trace.evidence[SEVERITY_EVIDENCE] = Evidence(
            evidence_id=SEVERITY_EVIDENCE, kind="statistics", title=f"고용노동부 사고사망 통계 · {official_type} 사고당 사망자",
            text=next(line for line in section["lines"] if "사고 1건당" in line),
            metadata={"accidents": severity["accidents"], "fatalities": severity["fatalities"]})

    headline_mode = ("severe" if section and section["severe"]
                     else "risk" if weak_pattern(patterns) else "finding")
    state = {"subject": investigation["subject"], "trace": trace,
             "assessments": [{"headline_mode": headline_mode}, {"incident_briefing": investigation["briefing"]}]}

    with nullcontext(client) if client else make_client(model) as active:
        report, dropped = write_with_evidence(active, model, REPORT_GOAL, state, AgentCaseReport,
                                              extra_check=_judgment_check, drop_unknown_ids=True)

    report = _title_check(report)

    if not report.summary:
        siren = trace.evidence.get(f"siren:{investigation['subject'].get('siren_id')}")
        if siren and siren.kind == "siren" and siren.text.strip():
            report = report.model_copy(update={
                "summary": [Finding(text=siren.text.strip(), evidence_ids=[siren.evidence_id])],
            })

    # 헤드라인이 검사에서 모두 빠지면 위험 지점·핵심 조치 방식으로 한 번 더 씁니다(빈 헤드라인으로 내보내지 않음).
    if not report.headline:
        state["assessments"][0] = {"headline_mode": "risk"}

        with nullcontext(client) if client else make_client(model) as active:
            fallback, more = write_with_evidence(active, model, REPORT_GOAL + HEADLINE_ONLY, state, HeadlineOnly,
                                                 extra_check=_judgment_check, drop_unknown_ids=True)

        report = report.model_copy(update={"headline": fallback.headline})
        dropped = dropped + more
        headline_mode = "risk" if fallback.headline else headline_mode

    cited = {key for name in SECTIONS for item in getattr(report, name) for key in item.evidence_ids}
    return {"report": report.model_dump(), "dropped": dropped, "headline_mode": headline_mode,
            "statistics": section and {key: value for key, value in section.items() if key not in ANGLE_ONLY_KEYS},
            "evidence": {key: trace.evidence[key].model_dump() for key in sorted(cited) if key in trace.evidence}}


def build_case_report(connection, case, statistics=None, *, client=None, model=DEFAULT_MODEL, as_of=None):
    """사고 한 건을 조사하고 보고서까지 씁니다. 출력은 write_case_report 결과에 사고 정보와 조사 메타를 더한 dict입니다."""

    as_of = as_of or date.today()

    with nullcontext(client) if client else make_client(model) as active:
        investigation = investigate_incident(connection, case["siren_id"], client=active, model=model, as_of=as_of)
        patterns = build_patterns(connection, case, as_of)
        written = write_case_report(investigation, statistics, case.get("official_type"), patterns,
                                    industry=case.get("industry"), as_of=as_of, accident_date=case.get("accident_date"),
                                    client=active, model=model)

    return {**written, "patterns": patterns, "siren_id": case["siren_id"], "accident_type": case.get("accident_type"),
            "official_type": case.get("official_type"),
            "investigation": {"model": investigation["model"], "stop_reason": investigation["stop_reason"],
                              "dropped": investigation["dropped"]}}
