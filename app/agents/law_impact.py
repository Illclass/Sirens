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
from app.agents.writing import write_with_evidence
from app.embeddings import embed_texts
from app.rag.laws.retriever import search_laws
from app.reports.evidence import load_routing


LAW_FEEDS = ("MOEL_REVISION", "MOEL_LAWMAKING", "MOEL_INSTRUCTION")
SUBJECT_KINDS = {"law_document", "publication_item", "notice", "comparison_table", "subject_chunk"}
COMPARISON_TABLE = ("신구조문", "신·구조문", "신ㆍ구조문")
PLAN_GOAL = """이 개정 문서(subject)에 대해 다음을 근거로 정리할 수 있을 만큼 조사한다.
1) 바뀐 조항과 바뀐 내용(현행→개정) 2) 시행일·경과규정(예고라면 의견 제출 기한) 3) 새로 생기거나 바뀌는 사업주 의무
4) company_domains의 담당 분야별 영향과 할 일.
대상 문서의 내용이 더 필요하면 read_subject_document로 해당 대목을 읽는다. 바뀐 의무의 현행 조문은 search_law_articles,
관련 하위 고시·지침은 search_documents로 확인한다. 직제·정원처럼 산업안전보건 의무와 무관한 개정이면 더 조사하지 않고 끝낸다."""
WRITE_GOAL = """개정 영향 분석을 쓴다.
- changes: 바뀐 조항마다 what(조항·항목), before(현행), after(개정)를 쓴다. 근거에 현행·개정 문구가 없으면 before는 빈 문자열로 두고
  after에 개정이유·주요내용의 설명을 쓴다. 대상 문서의 근거를 반드시 인용한다.
- effective: 시행일·경과규정·적용 유예, 예고라면 의견 제출 기한. 근거에 없으면 빈 배열로 두고 gaps에 쓴다.
- obligations: 새로 생기거나 바뀌는 사업주 의무. category는 교육, 선임·배치, 점검·측정, 보호구, 설비·시설, 도급·수급인,
  보고·기록, 위험성평가, 비용·예산, 기타 중 하나다.
- domain_impacts: company_domains 중 업무가 실제로 달라지는 분야만 쓴다. domain은 코드(M1~M7), task는 그 분야 tasks 중 하나를
  그대로 쓰고, impact에 무엇이 달라지는지, action에 담당자가 할 일을 쓴다. 영향이 없는 분야는 쓰지 않는다.
  사내 현황 자료가 없어도 개정 내용이 그 분야 업무의 확인·변경 대상이면 쓴다. 이때 사내 해당 여부를 단정하지 말고
  action에 해당 여부 확인과 반영할 일을 쓴다(예: 교육 교안에 개정 교육내용 반영 여부 확인, 대상 작업자 해당 여부 확인).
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
    changes: list[Change]
    effective: list[Finding]
    obligations: list[Obligation]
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
    ])


def analyze_law_change(connection, document_id, *, client=None, model=DEFAULT_MODEL,
                       limits=Limits(max_steps=3, max_calls_per_step=4, max_calls=10),
                       law_search=search_laws, embed=embed_texts, routing=None):
    """개정 문서 한 건의 영향을 분석해 결과와 조사 기록을 돌려줍니다.

    입력: connection(DB, 읽기만 함), document_id, client·model, limits, law_search·embed·routing(테스트 대체용)
    출력: {"agent", "model", "subject", "comparison_basis", "analysis", "dropped", "stop_reason", "assessments", "trace"}
    """

    subject, seed, basis = load_law_document(connection, document_id)
    config = routing or load_routing()
    domains = {code: {"name": spec["name"], "tasks": spec["tasks"]} for code, spec in config["domains"].items()}
    subject = {**subject, "company_domains": domains}
    context = ToolContext(connection=connection, extra={"subject": subject, "subject_document_id": document_id})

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
