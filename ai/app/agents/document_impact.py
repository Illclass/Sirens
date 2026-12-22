"""고용노동부 보도자료·판결 기사 업무 영향 분석 에이전트입니다(판결은 파일 아래쪽 analyze_verdict).

분야 리포트에 실린 보도자료 한 건을 받아, 무엇을 발표했는지(감독 결과의 적발 항목, 대책·제도의 핵심 조치),
누구에게 해당하는지, 언제부터인지, 같은 위반·작업이 실제 사고로 이어진 사례가 있는지, 담당 분야(M1~M7)에서
무엇을 대조할지를 정리합니다. 보도자료 종류(감독·적발, 대책·지도, 제도·예산, 지침·안내, 통계)는 코드가 제목으로
먼저 정하고, 종류에 맞는 칸만 쓰게 합니다. 조사 루프·도구·근거 검사는 사고·법령 에이전트와 같은 것을 씁니다.
DB는 읽기만 합니다.
"""
import re
from contextlib import nullcontext
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app.agents.document_tools import document_search_tool
from app.agents.evidence import Evidence
from app.agents.history import past_reports_tool
from app.agents.incident import investigation_cases_tool
from app.agents.law_impact import DomainImpact, Finding, subject_document_tool
from app.agents.law_tools import law_search_tool
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.loop import Limits, llm_planner, run_research
from app.agents.tools import Tool, ToolBox, ToolContext, clip
from app.agents.writing import write_with_evidence
from app.embeddings import embed_texts
from app.news.verdicts import COURT_STAGES
from app.reports.daily.evidence import load_routing


PRESS_FEEDS = ("MOEL_PRESS",)
# 보도자료 종류. 앞에서부터 처음 맞는 것을 씁니다('감독 결과'에 '점검'이 함께 있어도 감독·적발로 봄).
PRESS_KINDS = (
    ("감독·적발", r"적발|감독\s*결과|감독·점검\s*결과|압수|수색|송치|사법처리|과태료|처분"),
    ("대책·지도", r"대책|지도|집중\s*점검|점검\s*추진|추진|보호|캠페인|예방"),
    ("제도·예산", r"예산|제도|시행|개정|도입|신설|법안"),
    ("지침·안내", r"지침|안내|가이드|매뉴얼|고시"),
    ("통계", r"통계|현황|동향"),
)
SUBJECT_KINDS = {"press_document", "subject_chunk", "verdict_document", "verdict_record"}
CASE_KINDS = {"siren_match", "siren_count", "investigation_case", "verdict_history", "verdict_record"}
# 판결 기사(뉴스 중 판결 메타데이터가 있는 것)는 근거에서 이 피드 이름으로 들어옵니다.
VERDICT_FEED = "NEWS_VERDICT"
RULE_KINDS = {"law_article", "document_chunk:statute"}
# 보도자료 홍보 문구를 옮긴 문장입니다. 담당자에게 새 정보가 아닙니다.
PROMOTION = re.compile(r"기대(?:된다|한다|됩니다|합니다)|기여할|밝혔다|강조했다|당부했다|말했다|계획이다|방침이다")
# 발표 내용 칸에 붙인 당부입니다. 할 일은 domain_impacts의 action에만 씁니다.
ADVICE = re.compile(r"(?:해야|살펴야|유의해야|확인해야|대조해야|점검해야|구분해야)\s*(?:한다|합니다|함)|"
                    r"(?:하도록|있도록|않도록)\s*(?:한다|합니다|유의)")
FACT_FIELDS = ("summary", "analysis", "findings", "applies_to", "dates", "linked_cases", "related_rules")
MATCH_WINDOW_DAYS = 365
MAX_MATCHES = 3


def press_kind(title, body=""):
    """제목(없으면 본문 앞부분)으로 보도자료 종류를 정합니다."""

    for text in (title or "", (body or "")[:300]):
        for name, pattern in PRESS_KINDS:
            if re.search(pattern, text):
                return name

    return "기타"


PLAN_GOAL = """이 고용노동부 보도자료(subject)가 회사 안전보건 담당자의 업무에 무엇을 뜻하는지 판단할 만큼 조사한다.
subject.press_kind가 보도자료 종류다.
- 감독·적발: 적발된 위반 항목과 그 근거 조문(search_law_articles), 같은 위반·작업이 실제 사망사고로 이어진 사례
  (find_violation_accidents에 위반 설비·작업 단어, search_investigation_cases)를 찾는다.
- 대책·지도: 점검·지도 기간과 대상, 사업장이 갖출 조치 기준을 본문·첨부(read_subject_document)에서 찾고,
  대상 위험(한파·폭염·추락 등)이 실제 사고로 이어진 최근 사례(find_violation_accidents)를 찾는다.
- 제도·예산: 시행일, 적용 대상(업종·규모·노동자 조건), 사업장이 할 일, 근거 법령을 찾는다.
- 지침·안내: 바뀌거나 새로 나온 기준과 받을 곳을 찾는다.
- 앞서 리포트에서 다룬 같은 주제(past_reports)와 관련 지침·보도자료(search_documents)는 필요할 때만 본다.
산업안전보건과 무관한 소식(채용·고용 통계·행사)이면 더 조사하지 않고 끝낸다."""
WRITE_GOAL = """보도자료 업무 영향 분석을 쓴다. 보도자료 문장을 옮겨 적지 말고, 담당자가 "우리 사업장에서 무엇을 대조할지"를 알 수 있게 쓴다.
subject.press_kind(보도자료 종류)에 맞는 칸만 쓰고, 근거가 없는 칸은 빈 배열로 둔다.
- summary: 무엇을 발표했는지 1개(1~2문장). 누가·무엇을·언제를 숫자와 함께 쓴다.
- analysis: 담당자가 화면에서 읽는 본문 분석 2~3문단(항목 하나가 한 문단, 문단마다 3~4문장). 보도자료 요약이 아니라 해석이다.
  1문단: 무엇이 발표됐고 핵심이 무엇인지(적발 항목이나 핵심 조치를 숫자와 함께), 이 발표가 왜 나왔는지(배경·앞선 흐름).
  2문단: 같은 위반·작업·위험이 실제 사망사고로 이어진 사례와 근거 조문을 이어, 이 내용이 현장에서 어떤 위험을 뜻하는지.
  3문단(있을 때만): 앞서 리포트에서 다룬 같은 주제나 관련 지침과의 관계, 시행일·점검 기간처럼 일정이 업무에 주는 의미.
  findings·applies_to 등 아래 칸과 같은 사실을 써도 되지만 문장을 그대로 옮기지 말고 의미로 엮는다. 당부·할 일은 쓰지 않는다.
- findings: 감독·적발이면 적발된 위반 항목(무엇을 하지 않았는지, 몇 건인지), 그 밖이면 핵심 조치·기준 1~4개.
  보도자료 본문(press_document)이나 첨부(subject_chunk)를 인용한다. 감독·적발이 아니면 '적발'이라고 쓰지 않는다.
- applies_to: 적용·점검 대상(업종·규모·작업·노동자 조건) 0~2개. 근거에 있는 범위로만 쓴다.
- dates: 시행일·점검 기간·신청 기한 0~2개. 근거에 날짜가 없으면 빈 배열.
- linked_cases: 같은 위반·작업·위험이 실제 사망사고로 이어진 사례 0~2개. find_violation_accidents나 재해조사보고서 근거가
  있을 때만 쓰고, 건수와 그 사례가 이 보도자료 내용과 무엇이 같은지 쓴다. 비슷하지 않은 사고를 억지로 잇지 않는다.
- related_rules: 위반 항목이나 새 기준의 근거 조문 0~2개. 법령 조문 근거를 인용한다.
- domain_impacts: company_domains 중 업무가 실제로 달라지는 분야만. domain은 코드(M1~M7), task는 그 분야 tasks 중 하나를
  그대로 쓰고, impact에 그 분야 업무에서 무엇을 다시 봐야 하는지, action에 어떤 기록·현장 항목을 무엇과 대조하는지 쓴다.
  사내에 그 기록이 있다고 단정하지 않는다.
- '기대된다', '기여할 것', '~라고 밝혔다', '강조했다' 같은 보도자료 홍보 문구와 발언 인용은 쓰지 않는다.
- summary·findings·applies_to·dates·linked_cases·related_rules는 사실만 쓴다. '~해야 한다', '~하도록 한다' 같은 당부와 할 일은
  domain_impacts의 action에만 쓴다.
- 문장은 분야 리포트 문체대로 '~다'로 끝낸다(예: "확인됐다", "부과됐다", "대조한다").
- 산업안전보건과 무관한 소식이면 domain_impacts·linked_cases를 빈 배열로 두고 gaps에 이유를 쓴다."""


class PressImpactAnalysis(BaseModel):
    summary: list[Finding]
    analysis: list[Finding]
    findings: list[Finding]
    applies_to: list[Finding]
    dates: list[Finding]
    linked_cases: list[Finding]
    related_rules: list[Finding]
    domain_impacts: list[DomainImpact]
    gaps: list[str]


class ViolationArguments(BaseModel):
    keywords: list[str] = Field(min_length=1, max_length=3,
                                description="사고 설명에 함께 들어가야 할 설비·작업·위험 단어(예: 컨베이어, 끼임)")


def _date(value):
    return value.isoformat() if isinstance(value, date) else None


def load_press_document(connection, document_id):
    """보도자료 한 건을 조사 대상과 시작 근거로 읽습니다. 출력: (subject dict, seed Evidence 목록)"""

    row = connection.execute(
        """
        SELECT d.document_id, f.code, d.title, d.source_url, d.published_date, d.body_text
        FROM public.source_document d JOIN public.source_feed f ON f.feed_id = d.feed_id
        WHERE d.document_id = %s
        """,
        (document_id,),
    ).fetchone()

    if row is None:
        raise ValueError(f"문서를 찾을 수 없습니다: {document_id}")

    document_id, feed, title, url, published, body = row

    if feed not in PRESS_FEEDS:
        raise ValueError(f"고용노동부 보도자료가 아닙니다: {feed}")

    kind = press_kind(title, body)
    seed = [Evidence(evidence_id=f"doc:{document_id}", kind="press_document", title=f"{title} · 보도자료 본문",
                     text=clip(body or title or "", 3000), source_url=url,
                     metadata={"published_date": _date(published), "press_kind": kind})]
    subject = {"document_id": document_id, "feed": feed, "title": title, "published_date": _date(published),
               "source_url": url, "press_kind": kind}
    return subject, seed


def violation_accidents_tool():
    """보도자료의 위반·작업·위험 단어가 모두 들어간 최근 1년 공개 사이렌 사고를 찾습니다(건수 + 최근 사례)."""

    def run(arguments, context):
        words = list(dict.fromkeys(word.strip() for word in arguments.keywords if len(word.strip()) >= 2))

        if not words:
            raise ValueError("두 글자 이상 단어를 하나 이상 주세요.")

        until = context.cutoff_date() or date.today()
        since = until - timedelta(days=MATCH_WINDOW_DAYS)
        rows = context.connection.execute(
            """
            SELECT s.id, s.accident_date, s.region, s.industry, s.description, s.source_image_url, t.name
            FROM public.sirens s LEFT JOIN public.accident_types t ON t.id = s.accident_type_id
            WHERE s.accident_date >= %s AND s.accident_date < %s
              AND (SELECT bool_and(strpos(concat_ws(' ', s.title, s.description, s.cause_object), k.word) > 0)
                   FROM unnest(%s::text[]) AS k(word))
            ORDER BY s.accident_date DESC, s.id
            """,
            (since, until, words),
        ).fetchall()
        label = "·".join(f"'{word}'" for word in words)
        found = [Evidence(
            evidence_id=f"sirencount:{'-'.join(words)}", kind="siren_count",
            title=f"최근 1년 공개 사이렌 중 {label}이 함께 나온 사고(코드 집계)",
            text=f"{since.isoformat()}~{until.isoformat()} 공개 사이렌 중 {label}이 함께 나온 사고 {len(rows)}건",
            metadata={"count": len(rows), "keywords": words})]

        for siren_id, day, region, industry, description, url, kind in rows[:MAX_MATCHES]:
            found.append(Evidence(
                evidence_id=f"siren:{siren_id}", kind="siren_match",
                title=f"공개 사이렌 {day} {region or ''} {kind or ''}".strip(),
                text=clip(f"{industry or ''} {description or ''}".strip(), 500), source_url=url,
                metadata={"accident_date": str(day), "accident_type": kind}))

        return found

    return Tool("find_violation_accidents",
                "보도자료의 위반 설비·작업·위험 단어가 모두 들어간 최근 1년 공개 사이렌 사망사고 건수와 최근 사례를 찾는다.",
                ViolationArguments, run)


def press_impact_toolbox(*, law_search=None, embed=embed_texts):
    return ToolBox([
        subject_document_tool(), violation_accidents_tool(), investigation_cases_tool(),
        law_search_tool(search=law_search, embed=embed),
        document_search_tool(("instruction", "press", "statute"), embed=embed), past_reports_tool(),
    ])


def _press_check(domains, kind):
    def check(field, item, trace):
        text = getattr(item, "text", None) or f"{getattr(item, 'impact', '')} {getattr(item, 'action', '')}"
        kinds = {trace.evidence[key].kind for key in item.evidence_ids if key in trace.evidence}

        if promotion := PROMOTION.search(text):
            return f"보도자료 홍보 문구('{promotion.group(0)}')입니다. 담당자가 확인할 사실로 다시 쓰세요."

        if field in FACT_FIELDS and (advice := ADVICE.search(text)):
            return f"당부('{advice.group(0)}')가 있습니다. 이 칸은 사실만 쓰고, 할 일은 domain_impacts의 action에 쓰세요."

        if field in ("summary", "findings") and not kinds & SUBJECT_KINDS:
            return "발표 내용은 보도자료 본문이나 첨부 근거를 인용해야 합니다."

        if field == "findings" and kind not in ("감독·적발", "판결") and "적발" in text:
            return "감독 결과 보도자료가 아닙니다. '적발'이 아니라 핵심 조치·기준으로 쓰세요."

        if field == "linked_cases" and not kinds & CASE_KINDS:
            return "사고 연결은 공개 사이렌 집계·사례나 재해조사보고서 근거를 인용해야 합니다."

        if field == "related_rules" and not kinds & RULE_KINDS:
            return "관련 법령은 법령 조문 근거를 인용해야 합니다."

        if field == "domain_impacts":
            if item.domain not in domains:
                return f"알 수 없는 담당 분야입니다: {item.domain}"

            if item.task not in domains[item.domain]["tasks"]:
                return f"{item.domain}의 업무 목록에 없는 업무입니다: {item.task}"

        return None

    return check


def analyze_press_release(connection, document_id, *, client=None, model=DEFAULT_MODEL,
                          limits=Limits(max_steps=4, max_calls_per_step=4, max_calls=12),
                          law_search=None, embed=embed_texts, routing=None, as_of=None):
    """보도자료 한 건의 업무 영향을 분석해 결과와 조사 기록을 돌려줍니다.

    입력: connection(DB, 읽기만 함), document_id, client·model, limits, law_search·embed·routing(테스트 대체용), as_of
    출력: {"agent", "model", "subject", "analysis", "dropped", "stop_reason", "assessments", "trace"}
    """

    subject, seed = load_press_document(connection, document_id)
    config = routing or load_routing()
    domains = {code: {"name": spec["name"], "tasks": spec["tasks"]} for code, spec in config["domains"].items()}
    subject = {**subject, "company_domains": domains}
    context = ToolContext(connection=connection, as_of=as_of,
                          extra={"subject": subject, "subject_document_id": document_id})

    # 받은 클라이언트는 호출한 쪽이 닫고, 여기서 만든 클라이언트는 실행이 끝나면 닫습니다.
    with nullcontext(client) if client else make_client(model) as active:
        def writer(state):
            return write_with_evidence(active, model, WRITE_GOAL, state, PressImpactAnalysis,
                                       extra_check=_press_check(domains, subject["press_kind"]))

        state = run_research(subject, planner=llm_planner(active, model, PLAN_GOAL), writer=writer,
                             toolbox=press_impact_toolbox(law_search=law_search, embed=embed), context=context,
                             limits=limits, seed=seed)
    analysis, dropped = state["result"]
    return {
        "agent": "press_impact", "model": model,
        "subject": {key: value for key, value in subject.items() if key != "company_domains"},
        "analysis": analysis.model_dump(), "dropped": dropped,
        "stop_reason": state.get("stop_reason"), "assessments": state.get("assessments", []),
        "trace": {"calls": [call.model_dump() for call in state["trace"].calls],
                  "evidence": [item.model_dump() for item in state["trace"].evidence.values()]},
    }


# ---- 판결 기사 ----------------------------------------------------------------------------------------------------
# 같은 프로필(조사 루프·도구·검사·결과 칸)을 판결 기사에도 씁니다. 형량만 옮기지 않고 무엇이 유죄·무죄를 갈랐는지,
# 같은 혐의 판결의 흐름과 비교해 이 판결이 경영책임자 의무 이행에 무엇을 뜻하는지를 씁니다.
VERDICT_KIND = "판결"
VERDICT_WINDOW_DAYS = 365
VERDICT_OUTCOMES = (("무죄", r"무죄"), ("집행유예", r"집행유예"), ("실형", r"징역|금고"), ("벌금", r"벌금"))

VERDICT_PLAN_GOAL = """이 판결 기사(subject)가 회사의 경영책임자·안전보건 담당자에게 무엇을 뜻하는지 판단할 만큼 조사한다.
근거의 verdict_record에 법원·심급·혐의·피고인별 형량·원래 사고가 정리돼 있다.
- 판결 본문(read_subject_document)에서 유죄·무죄를 가른 쟁점(경영책임자가 무엇을 하지 않았다고 봤는지, 안전보건관리체계
  구축·이행 의무 중 어떤 항목이 문제였는지, 예견 가능성·인과관계 판단)을 찾는다(예: "안전보건관리체계", "위험성평가", "무죄").
- 적용 조문(중대재해처벌법 제4조·제6조, 같은 법 시행령 제4조, 산업안전보건법 조문)은 search_law_articles로 확인한다.
- 같은 혐의 판결의 흐름은 compare_verdicts(혐의 단어 예: 중대재해처벌법)로 본다(최근 1년 판결 수와 형량 구분, 코드 집계).
- 원래 사고와 같은 작업·설비의 사고가 최근에도 있었는지는 find_violation_accidents로 볼 수 있다."""
VERDICT_WRITE_GOAL = """판결 업무 영향 분석을 쓴다. 형량을 옮겨 적는 데서 멈추지 말고, 무엇이 유죄·무죄를 갈랐고 그것이 회사의
경영책임자 의무 이행에 무엇을 뜻하는지 쓴다. 근거가 없는 칸은 빈 배열로 둔다.
- summary: 어느 회사의 어떤 사고에 대한 몇 심 판결인지와 핵심 형량 1개(1~2문장). 피고인이 여럿이면 경영책임자와 법인만 쓴다.
- analysis: 담당자가 화면에서 읽는 본문 분석 2~3문단(항목 하나가 한 문단, 문단마다 3~4문장).
  1문단: 어떤 사고(작업·피해)였고 법원이 무엇을 근거로 유죄·무죄를 판단했는지(지켜지지 않은 의무, 쟁점).
  2문단: 같은 혐의 판결 흐름(compare_verdicts의 건수·형량 구분)과 비교해 이 판결이 어떤 위치인지(예: 무죄가 뒤집힌 항소심,
  드문 실형), 적용 조문이 정한 의무와 이어서.
  3문단(있을 때만): 원래 사고와 같은 작업·설비 사고가 최근에도 있었는지, 회사 의무 이행 증적에 주는 의미.
  당부·할 일은 쓰지 않는다. 앞 문단의 뜻을 받아 다음 문단을 이어 하나의 글로 읽히게 쓴다.
- findings: 판결 쟁점 1~3개(무엇을 이행하지 않았다고 봤는지, 무죄면 무엇이 인정됐는지). 판결 본문을 인용한다.
- applies_to: 피고인·혐의 0~2개(경영책임자·법인 중심).
- dates: 선고일 0~1개.
- linked_cases: 원래 사고, 같은 혐의 판결 흐름, 같은 작업 최근 사고 0~2개(verdict_history·사이렌 근거 필수).
- related_rules: 적용 조문 0~2개. 법령 조문 근거를 인용한다.
- domain_impacts: company_domains 중 업무가 실제로 달라지는 분야만(경영책임자 의무 이행 점검·경영진 보고는 M1). domain은 코드,
  task는 그 분야 tasks 중 하나 그대로, impact에 그 분야 업무에서 무엇을 다시 봐야 하는지, action에 어떤 증적·기록을 무엇과
  대조하는지 쓴다(예: 안전보건관리체계 이행 점검표의 반기 점검 기록, 위험성평가 결과 보고 기록). 사내 현황을 단정하지 않는다.
- '~라고 밝혔다', '~고 말했다' 같은 기사 문구와 발언 인용은 쓰지 않는다. 사실 칸에는 '~해야 한다' 같은 당부를 쓰지 않는다.
- 문장은 '~다'로 끝낸다."""


def _verdict_text(verdict):
    """판결 메타데이터를 근거 문장으로 펼칩니다(코드 정리, 모델 없음)."""

    lines = [" · ".join(filter(None, (verdict.get("court"), verdict.get("stage"), verdict.get("company")))),
             "혐의: " + ", ".join(verdict.get("charges") or []) if verdict.get("charges") else "",
             "선고일: " + verdict["decision_date"] if verdict.get("decision_date") else ""]
    lines += [f"{item.get('role')}: {item.get('outcome')}" for item in verdict.get("defendants") or []
              if isinstance(item, dict) and item.get("outcome")]
    lines += ["원래 사고: " + " ".join(filter(None, (item.get("accident_month"), item.get("province"), item.get("municipality"),
                                                   item.get("kind"), item.get("casualties"))))
              for item in verdict.get("accidents") or [] if isinstance(item, dict) and any(item.values())]
    return "\n".join(line for line in lines if line)


def load_verdict_document(connection, document_id):
    """판결 기사 한 건(판결 메타데이터가 있는 뉴스)을 조사 대상과 시작 근거로 읽습니다. 출력: (subject, seed)"""

    row = connection.execute(
        """
        SELECT d.document_id, d.title, d.source_url, d.published_date, d.body_text, d.metadata->'verdict_news'
        FROM public.source_document d WHERE d.document_id = %s
        """,
        (document_id,),
    ).fetchone()

    if row is None:
        raise ValueError(f"문서를 찾을 수 없습니다: {document_id}")

    document_id, title, url, published, body, verdict = row

    if not verdict:
        raise ValueError(f"판결 기사가 아닙니다: {document_id}")

    seed = [Evidence(evidence_id=f"doc:{document_id}", kind="verdict_document", title=f"{title} · 판결 기사 본문",
                     text=clip(body or title or "", 3000), source_url=url, metadata={"published_date": _date(published)}),
            Evidence(evidence_id=f"verdict:{document_id}", kind="verdict_record", title=f"{title} · 판결 정리(코드)",
                     text=_verdict_text(verdict), source_url=url,
                     metadata={"stage": verdict.get("stage"), "company": verdict.get("company")})]
    subject = {"document_id": document_id, "feed": VERDICT_FEED, "title": title, "published_date": _date(published),
               "source_url": url, "press_kind": VERDICT_KIND, "company": verdict.get("company"),
               "stage": verdict.get("stage"), "charges": verdict.get("charges") or []}
    return subject, seed


class VerdictCompareArguments(BaseModel):
    charge: str = Field(min_length=2, max_length=30, description="혐의 단어(예: 중대재해처벌법, 업무상과실치사)")


def _outcome(text):
    # 검찰 구형('징역 2년 구형')은 선고가 아니므로 형량으로 세지 않습니다(단계 필터와 함께 이중으로 막음).
    if re.search(r"구형", text or ""):
        return None
    return next((name for name, pattern in VERDICT_OUTCOMES if re.search(pattern, text or "")), None)


def verdict_history_tool():
    """같은 혐의의 최근 1년 판결을 코드로 셉니다: 판결 수, 경영책임자(대표)·법인 형량 구분, 최근 사례 3건.

    판결 메타데이터에는 송치·기소·구형 기사도 함께 있어, 법원 선고 단계(1심·항소심·상고심)만 셉니다.
    """

    def run(arguments, context):
        until = context.cutoff_date() or date.today()
        rows = context.connection.execute(
            """
            SELECT d.document_id, d.title, d.source_url, d.metadata->'verdict_news'
            FROM public.source_document d
            WHERE d.metadata ? 'verdict_news' AND d.published_date >= %s AND d.published_date <= %s
              AND d.document_id <> %s
              AND d.metadata->'verdict_news'->>'stage' = ANY(%s)
              -- 조건 평가 순서는 보장되지 않아, 배열이 아닌 charges는 함수 안에서 빈 배열로 바꿔 오류를 막습니다.
              AND EXISTS (SELECT 1 FROM jsonb_array_elements_text(
                              CASE WHEN jsonb_typeof(d.metadata->'verdict_news'->'charges') = 'array'
                                   THEN d.metadata->'verdict_news'->'charges' ELSE '[]'::jsonb END) c
                          WHERE strpos(c, %s) > 0)
            ORDER BY d.published_date DESC, d.document_id
            """,
            (until - timedelta(days=VERDICT_WINDOW_DAYS), until, context.extra.get("subject_document_id") or 0,
             list(COURT_STAGES), arguments.charge),
        ).fetchall()
        leaders = {}

        for _, _, _, verdict in rows:
            for item in (verdict or {}).get("defendants") or []:
                if isinstance(item, dict) and re.search(r"대표|경영책임자|사장|회장", item.get("role") or "") and (kind := _outcome(item.get("outcome"))):
                    leaders[kind] = leaders.get(kind, 0) + 1

        summary = ", ".join(f"{name} {leaders[name]}명" for name, _ in VERDICT_OUTCOMES if leaders.get(name))
        found = [Evidence(
            evidence_id=f"verdicts:{arguments.charge}", kind="verdict_history",
            title=f"최근 1년 '{arguments.charge}' 판결(코드 집계)",
            text=f"최근 1년 판결 기사 중 '{arguments.charge}' 혐의 판결 {len(rows)}건" +
                 (f". 대표·경영책임자 형량: {summary}" if summary else ""),
            metadata={"count": len(rows), "leaders": leaders})]

        for document_id, title, url, verdict in rows[:MAX_MATCHES]:
            found.append(Evidence(evidence_id=f"verdict:{document_id}", kind="verdict_history", title=title,
                                  text=_verdict_text(verdict), source_url=url))

        return found

    return Tool("compare_verdicts", "같은 혐의(예: 중대재해처벌법)의 최근 1년 판결 수와 대표·경영책임자 형량 구분(무죄·집행유예·실형·벌금), "
                                    "최근 판결 3건을 본다(코드 집계).", VerdictCompareArguments, run)


def verdict_impact_toolbox(*, law_search=None, embed=embed_texts):
    return ToolBox([
        subject_document_tool(), verdict_history_tool(), violation_accidents_tool(),
        law_search_tool(search=law_search, embed=embed), past_reports_tool(),
    ])


def analyze_verdict(connection, document_id, *, client=None, model=DEFAULT_MODEL,
                    limits=Limits(max_steps=4, max_calls_per_step=4, max_calls=12),
                    law_search=None, embed=embed_texts, routing=None, as_of=None):
    """판결 기사 한 건의 업무 영향을 분석합니다. 출력 모양은 analyze_press_release와 같고 agent만 'verdict_impact'입니다."""

    subject, seed = load_verdict_document(connection, document_id)
    config = routing or load_routing()
    domains = {code: {"name": spec["name"], "tasks": spec["tasks"]} for code, spec in config["domains"].items()}
    subject = {**subject, "company_domains": domains}
    context = ToolContext(connection=connection, as_of=as_of,
                          extra={"subject": subject, "subject_document_id": document_id})

    with nullcontext(client) if client else make_client(model) as active:
        def writer(state):
            return write_with_evidence(active, model, VERDICT_WRITE_GOAL, state, PressImpactAnalysis,
                                       extra_check=_press_check(domains, VERDICT_KIND))

        state = run_research(subject, planner=llm_planner(active, model, VERDICT_PLAN_GOAL), writer=writer,
                             toolbox=verdict_impact_toolbox(law_search=law_search, embed=embed), context=context,
                             limits=limits, seed=seed)
    analysis, dropped = state["result"]
    return {
        "agent": "verdict_impact", "model": model,
        "subject": {key: value for key, value in subject.items() if key != "company_domains"},
        "analysis": analysis.model_dump(), "dropped": dropped,
        "stop_reason": state.get("stop_reason"), "assessments": state.get("assessments", []),
        "trace": {"calls": [call.model_dump() for call in state["trace"].calls],
                  "evidence": [item.model_dump() for item in state["trace"].evidence.values()]},
    }
