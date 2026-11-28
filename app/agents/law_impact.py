"""법령·고시 개정 영향 분석 에이전트입니다.

제·개정 법령, 입법·행정예고, 훈령·예규·고시 문서 한 건을 받아 바뀐 조항과 내용, 시행일·경과규정,
새로 생기거나 바뀌는 의무, 담당 분야(M1~M7)별 영향과 할 일을 정리합니다.

DB에는 법령의 이전 버전이 없어 조문을 직접 비교하지 않습니다. 대신 저장된 신구조문(현행·개정),
개정이유·주요내용, 신구조문대비표 청크를 근거로 쓰고, 결과에 어떤 근거로 비교했는지(comparison_basis)를 남깁니다.
DB는 읽기만 합니다.
"""
from contextlib import nullcontext
from typing import Literal

from pydantic import BaseModel, Field

from app.agents.document_tools import document_search_tool
from app.agents.evidence import Evidence
from app.agents.law_tools import law_search_tool
from app.agents.llm import DEFAULT_MODEL, make_client
from app.agents.loop import Limits, llm_planner, run_research
from app.agents.tools import Tool, ToolBox, ToolContext, clip
from app.agents.history import past_reports_tool
from app.agents.trend_tools import law_history_tool
from app.agents.writing import write_with_evidence
from app.embeddings import embed_texts
from app.rag.laws.retriever import search_laws
from app.reports.evidence import load_routing


LAW_FEEDS = ("MOEL_REVISION", "MOEL_LAWMAKING", "MOEL_INSTRUCTION")
SUBJECT_KINDS = {"law_document", "publication_item", "notice", "comparison_table", "subject_chunk"}
COMPARISON_TABLE = ("신구조문", "신·구조문", "신ㆍ구조문")
PLAN_GOAL = """이 개정 문서(subject)를 담당자가 바로 판단에 쓸 수 있게 분석할 만큼 조사한다. 문구 비교에서 멈추지 않는다.
1) 바뀐 조항과 바뀐 내용(현행→개정)과 그 실무 의미 2) 개정 이유·배경 3) 적용 대상(사업장 규모·업종·작업·설비·사람)
4) 새로 생기거나 바뀌는 사업주 의무 5) 위반 시 벌칙·과태료 6) 함께 바뀌거나 확인할 상위법·하위 고시
7) 시행일·경과규정(예고라면 의견 제출 기한) 8) 해석상 쟁점 9) company_domains의 담당 분야별 영향
10) 같은 법령의 최근 1년 개정·예고 이력(law_history)과 앞서 리포트에서 다룬 같은 법령 개정(past_reports).
- 대상 문서의 개정이유·주요내용·부칙·경과조치는 read_subject_document로 읽는다(예: "개정이유", "부칙", "경과조치").
- 바뀐 조항의 현행 조문 전체와 그 의무를 위반했을 때의 벌칙·과태료 조문은 search_law_articles로 찾는다(예: "안전인증 면제 신청 위반 과태료").
- 관련 하위 고시·지침과 정부 설명은 search_documents(instruction, press)로 확인한다.
직제·정원처럼 산업안전보건 의무와 무관한 개정이면 더 조사하지 않고 끝낸다."""
WRITE_GOAL = """개정 영향 분석을 쓴다. 문구를 옮겨 적는 데서 멈추지 말고, 담당자가 "그래서 무엇이 달라지나"를 알 수 있게 쓴다.
- background: 개정 이유·배경 1~2개. 개정이유 문장을 그대로 옮기지 말고 어떤 문제(사고, 제도 공백, 현장 부담 등)를 풀려는지 쓴다.
- applies_to: 적용 대상 1~2개. 어떤 사업장(규모·업종)·작업·설비·사람에게 해당하는지 근거에 있는 범위로 쓴다.
- changes: 바뀐 조항마다 what(조항·항목), before(현행), after(개정), meaning(실무 의미)을 쓴다. 근거에 현행·개정 문구가 없으면
  before는 빈 문자열로 두고 after에 개정이유·주요내용의 설명을 쓴다. meaning에는 기존과 비교해 의무가 생기는지·강화되는지·완화되는지,
  대상이 넓어지는지·좁아지는지, 절차·서류가 어떻게 바뀌는지, 누가 영향을 받는지를 쓴다. 단순 문구 정비면 실질 변화가 없다고 밝힌다.
  대상 문서의 근거를 반드시 인용한다.
- obligations: 새로 생기거나 바뀌는 사업주 의무. category는 교육, 선임·배치, 점검·측정, 보호구, 설비·시설, 도급·수급인,
  보고·기록, 위험성평가, 비용·예산, 기타 중 하나다.
- penalties: 이 의무를 어겼을 때의 벌칙·과태료. 벌칙 조문이나 대상 문서에 근거가 있을 때만 쓰고, 없으면 빈 배열로 둔다.
- related_rules: 이 개정과 함께 확인해야 할 상위법·시행령·시행규칙·고시와 그 이유.
- history: 같은 법령의 최근 개정·예고나 앞서 리포트에서 다룬 개정과 이번 개정의 관계(후속·재개정·위임 등) 0~2개. 이력 근거에 실제 문서가 있을 때만 쓰고, '이력이 없다'는 문장은 쓰지 않는다.
- effective: 시행일·경과규정·적용 유예, 예고라면 의견 제출 기한. 근거에 없으면 빈 배열로 두고 gaps에 쓴다.
- issues: 해석이 갈릴 수 있는 점, 확정 전 바뀔 수 있는 점, 예고안이면 의견 제출로 짚을 만한 점 1~3개.
- domain_impacts: company_domains 중 업무가 실제로 달라지는 분야만 쓴다. domain은 코드(M1~M7), task는 그 분야 tasks 중 하나를
  그대로 쓰고, impact에 그 분야 업무에서 무엇이 달라지는지 구체적으로, action에 확인할 점을 쓴다. 영향이 없는 분야는 쓰지 않는다.
  사내 현황 자료가 없어도 개정 내용이 그 분야 업무의 확인·변경 대상이면 쓰되, 사내 해당 여부를 단정하지 않는다.
- 산업안전보건 의무와 무관한 개정이면 obligations·domain_impacts를 빈 배열로 두고 gaps에 그 이유를 쓴다."""
OBLIGATION_CATEGORIES = ("교육", "선임·배치", "점검·측정", "보호구", "설비·시설", "도급·수급인", "보고·기록", "위험성평가",
                         "비용·예산", "기타")


class Finding(BaseModel):
    text: str
    evidence_ids: list[str]


class Change(BaseModel):
    what: str
    before: str
    after: str
    meaning: str
    evidence_ids: list[str]


class Obligation(BaseModel):
    category: Literal[OBLIGATION_CATEGORIES]
    text: str
    evidence_ids: list[str]


class DomainImpact(BaseModel):
    domain: str
    task: str
    impact: str
    action: str
    evidence_ids: list[str]


class LawImpactAnalysis(BaseModel):
    background: list[Finding]
    applies_to: list[Finding]
    changes: list[Change]
    obligations: list[Obligation]
    penalties: list[Finding]
    related_rules: list[Finding]
    history: list[Finding]
    effective: list[Finding]
    issues: list[Finding]
    domain_impacts: list[DomainImpact]
    gaps: list[str]


class SubjectSearchArguments(BaseModel):
    keyword: str = Field(min_length=2, max_length=40, description="대상 문서에서 찾을 조문 번호나 단어(예: 제32조, 경과조치)")


def _date(value):
    return str(value) if value else None


def load_law_document(connection, document_id):
    """개정 문서 한 건을 조사 대상과 시작 근거로 읽습니다.

    출력: (subject dict, seed Evidence 목록, comparison_basis). 근거는 문서 본문, 공포 항목(신구조문·주요내용),
          예고 정보(목적·주요내용·기한), 신구조문대비표 청크(최대 3개)입니다.
    """

    row = connection.execute(
        """
        SELECT d.document_id, f.code, d.title, d.source_url, d.published_date, d.body_text, cd.content_id
        FROM public.source_document d
        JOIN public.source_feed f ON f.feed_id = d.feed_id
        LEFT JOIN public.content_document cd ON cd.document_id = d.document_id AND cd.item_key = d.external_id
        WHERE d.document_id = %s
        """,
        (document_id,),
    ).fetchone()

    if row is None:
        raise ValueError(f"문서를 찾을 수 없습니다: {document_id}")

    document_id, feed, title, url, published, body, content_id = row

    if feed not in LAW_FEEDS:
        raise ValueError(f"법령·고시 개정 문서가 아닙니다: {feed}")

    seed = []

    if body and body.strip():
        seed.append(Evidence(evidence_id=f"doc:{document_id}", kind="law_document", title=f"{title} · 게시 본문",
                             text=clip(body, 2500), source_url=url, metadata={"published_date": _date(published)}))

    for item_id, target, number, promulgated, effective, amendment, changes, before, after in connection.execute(
        """
        SELECT publication_item_id, target_name, publication_number, promulgation_date, effective_date,
               amendment_type, major_changes, before_text, after_text
        FROM public.legal_publication_items WHERE content_id = %s ORDER BY item_order
        """,
        (content_id,),
    ).fetchall() if content_id else []:
        parts = [f"공포일: {promulgated}" if promulgated else "", f"시행일: {effective}" if effective else "",
                 f"주요 개정내용: {clip(changes, 1200)}" if changes else "",
                 f"현행: {clip(before, 1200)}" if before else "", f"개정: {clip(after, 1200)}" if after else ""]
        seed.append(Evidence(evidence_id=f"publication:{item_id}", kind="publication_item",
                             title=" ".join(part for part in (target, amendment, number) if part) or title,
                             text="\n".join(part for part in parts if part), source_url=url,
                             metadata={"promulgation_date": _date(promulgated), "effective_date": _date(effective),
                                       "has_before_after": bool(before and after)}))

    notice = connection.execute(
        """
        SELECT notice_kind, notice_number, announced_on, opinion_start_date, opinion_end_date, purpose, major_changes
        FROM public.legal_notices WHERE content_id = %s
        """,
        (content_id,),
    ).fetchone() if content_id else None

    if notice:
        kind, number, announced, opinion_start, opinion_end, purpose, changes = notice
        parts = [f"공고일: {announced}" if announced else "",
                 f"의견 제출 기간: {opinion_start or ''}~{opinion_end}" if opinion_end else "",
                 f"개정 이유·목적: {clip(purpose, 1200)}" if purpose else "",
                 f"주요내용: {clip(changes, 1500)}" if changes else ""]
        seed.append(Evidence(evidence_id=f"notice:{content_id}", kind="notice",
                             title=" ".join(part for part in (kind, number) if part) or title,
                             text="\n".join(part for part in parts if part), source_url=url,
                             metadata={"opinion_end_date": _date(opinion_end)}))

    tables = connection.execute(
        """
        SELECT chunk_id, chunk_text, page_start FROM public.document_chunks
        WHERE document_id = %s AND is_current
          AND (chunk_text LIKE ANY(%s) OR (chunk_text ~ '현\s*행' AND chunk_text ~ '개\s*정\s*안'))
        ORDER BY chunk_index LIMIT 3
        """,
        (document_id, [f"%{word}%" for word in COMPARISON_TABLE]),
    ).fetchall()

    for chunk_id, text, page in tables:
        seed.append(Evidence(evidence_id=f"chunk:{chunk_id}", kind="comparison_table",
                             title=f"{title} · 신구조문대비표" + (f" p.{page}" if page else ""), text=clip(text, 2000),
                             source_url=url))

    kinds = {item.kind for item in seed}
    has_before_after = any(item.metadata.get("has_before_after") for item in seed)
    basis = ("신구조문대비표" if has_before_after or "comparison_table" in kinds
             else "개정이유·주요내용" if kinds & {"publication_item", "notice"} else "게시 본문")
    subject = {"document_id": document_id, "feed": feed, "title": title, "published_date": _date(published),
               "source_url": url, "comparison_basis": basis}
    return subject, seed, basis


def subject_document_tool():
    def run(arguments, context):
        rows = context.connection.execute(
            """
            SELECT chunk_id, chunk_text, page_start FROM public.document_chunks
            WHERE document_id = %s AND is_current AND strpos(chunk_text, %s) > 0
            ORDER BY chunk_index LIMIT 3
            """,
            (context.extra["subject_document_id"], arguments.keyword),
        ).fetchall()
        subject = context.extra["subject"]
        return [Evidence(evidence_id=f"chunk:{chunk_id}", kind="subject_chunk",
                         title=f"{subject['title']} · 본문·첨부" + (f" p.{page}" if page else ""), text=clip(text, 2000),
                         source_url=subject["source_url"])
                for chunk_id, text, page in rows]

    return Tool("read_subject_document", "대상 개정 문서의 본문·첨부(신구조문대비표, 부칙 등)에서 단어가 들어간 대목을 읽는다.",
                SubjectSearchArguments, run)


def _impact_check(domains):
    def check(field, item, trace):
        kinds = {trace.evidence[key].kind for key in item.evidence_ids}

        if field == "changes" and not kinds & SUBJECT_KINDS:
            return "바뀐 내용은 대상 문서의 근거를 인용해야 합니다."

        if field == "penalties" and not kinds & (SUBJECT_KINDS | {"law_article", "document_chunk:statute"}):
            return "벌칙·과태료는 법령 조문이나 대상 문서의 근거를 인용해야 합니다."

        if field == "history" and not kinds & {"law_history", "past_report"}:
            return "개정 이력은 개정 이력이나 과거 리포트 근거를 인용해야 합니다."

        if field == "domain_impacts":
            if item.domain not in domains:
                return f"알 수 없는 담당 분야입니다: {item.domain}"

            if item.task not in domains[item.domain]["tasks"]:
                return f"{item.domain}의 업무 목록에 없는 업무입니다: {item.task}"

        return None

    return check


def law_impact_toolbox(*, law_search=search_laws, embed=embed_texts):
    return ToolBox([
        subject_document_tool(), law_search_tool(search=law_search),
        document_search_tool(("instruction", "revision", "lawmaking", "press", "statute"), embed=embed),
        law_history_tool(), past_reports_tool(),
    ])


def analyze_law_change(connection, document_id, *, client=None, model=DEFAULT_MODEL,
                       limits=Limits(max_steps=4, max_calls_per_step=4, max_calls=14),
                       law_search=search_laws, embed=embed_texts, routing=None, as_of=None):
    """개정 문서 한 건의 영향을 분석해 결과와 조사 기록을 돌려줍니다.

    입력: connection(DB, 읽기만 함), document_id, client·model, limits, law_search·embed·routing(테스트 대체용)
    출력: {"agent", "model", "subject", "comparison_basis", "analysis", "dropped", "stop_reason", "assessments", "trace"}
    """

    subject, seed, basis = load_law_document(connection, document_id)
    config = routing or load_routing()
    domains = {code: {"name": spec["name"], "tasks": spec["tasks"]} for code, spec in config["domains"].items()}
    subject = {**subject, "company_domains": domains}
    context = ToolContext(connection=connection, as_of=as_of,
                          extra={"subject": subject, "subject_document_id": document_id})

    # 받은 클라이언트는 호출한 쪽이 닫고, 여기서 만든 클라이언트는 실행이 끝나면 닫습니다.
    with nullcontext(client) if client else make_client(model) as active:
        def writer(state):
            return write_with_evidence(active, model, WRITE_GOAL, state, LawImpactAnalysis,
                                       extra_check=_impact_check(domains))

        state = run_research(subject, planner=llm_planner(active, model, PLAN_GOAL), writer=writer,
                             toolbox=law_impact_toolbox(law_search=law_search, embed=embed), context=context,
                             limits=limits, seed=seed)
    analysis, dropped = state["result"]
    return {
        "agent": "law_impact", "model": model, "subject": {key: value for key, value in subject.items() if key != "company_domains"},
        "comparison_basis": basis, "analysis": analysis.model_dump(), "dropped": dropped,
        "stop_reason": state.get("stop_reason"), "assessments": state.get("assessments", []),
        "trace": {"calls": [call.model_dump() for call in state["trace"].calls],
                  "evidence": [item.model_dump() for item in state["trace"].evidence.values()]},
    }
