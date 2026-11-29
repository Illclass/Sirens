"""홈 'AI 전체 요약' 카드에 넣을 대표 소식을 전사 브리핑(DAILY 리포트)에서 고릅니다. 읽기 전용입니다.

- 홈에서 고른 날짜 = 전사 브리핑 발행일(report.report_date, period.as_of)입니다.
  실린 소식은 그 전날(보고 대상일, period.end)에 게시된 것입니다.
- 소식과 문장은 전사 브리핑(render_index)과 같은 규칙으로 만듭니다. 분야별(CUSTOM) 리포트는 쓰지 않습니다.
- 섹션(중대재해 뉴스·사이렌·법령·고용노동부 소식)마다 1개씩, 최대 4개를 고릅니다. 사망 사고를 먼저 둡니다.
- 해당 날짜의 DAILY 행이 아직 없으면 '요약 준비 중'(preparing)입니다.
"""
import re
from datetime import date, timedelta

from app.reports.render_common import GROUP_ORDER, _evidence_siren_id
from app.reports.render_company import (
    COMPANY_SECTION_FEEDS,
    SIREN_DATE_PREFIX,
    _company_excerpt,
    _company_siren_title,
)

# 홈 화면의 소식 목록·도넛과 같은 이름과 순서입니다.
HOME_SECTIONS = {"news": "중대재해 뉴스", "siren": "사이렌", "law": "법령", "moel": "고용노동부 소식"}
FATAL = re.compile(r"사망|숨[지진졌져]")
ACCIDENT_SECTIONS = {"siren", "news"}
CARD_SUMMARY_CHARS = 120
# 일일 리포트 배치가 만든 AI 요약(app/reports/home_generation.py)은 실행 폴더의 이 파일에 남고,
# DB 적재 때 DAILY 본문에 이 종류의 블록으로 붙습니다.
HOME_SUMMARY_FILE = "home_summary.json"
HOME_SUMMARY_KIND = "HOME_SUMMARY"
# 분야 배정 문장(주 담당 → 참조 → 검토)을 먼저 쓰고, 어느 분야에도 없는 소식은 원문 문장으로 싣습니다.
BRIEFING_GROUPS = (*GROUP_ORDER, "unassigned")


def home_summary_block(result):
    """DAILY 본문에 덧붙일 블록입니다. 근거 ID가 없어 기존 항목·최근 동향 조회에는 섞이지 않습니다."""

    return {"kind": HOME_SUMMARY_KIND, "target_date": result["source"]["target_date"],
            "overview": result["overview"], "topics": result["topics"], "model": result["model"]}


def briefing_items(blocks, target_date):
    """DAILY 본문 블록에서 전사 브리핑에 실린 소식을 브리핑과 같은 제목·요약 문장으로 돌려줍니다.

    여러 분야에 배정된 소식은 한 번만 남기고, 주 담당 → 참조 → 검토 순으로 그 분야의 문장을 씁니다.
    """

    target = target_date.isoformat()
    chosen = {}

    for block in blocks:
        key = block.get("evidence_id")
        code = COMPANY_SECTION_FEEDS.get(block.get("feed"))

        if not key or code is None or block.get("group") not in BRIEFING_GROUPS or block.get("published_date") != target:
            continue

        rank = BRIEFING_GROUPS.index(block["group"])

        if key not in chosen or rank < chosen[key][0]:
            chosen[key] = (rank, code, block)

    items = []

    for key, (_, code, block) in chosen.items():
        title = block.get("title") or ""
        facts = block.get("facts") or ""

        if code == "siren":
            # 원문 사고 설명이 없는 이전 적재분은 본문 문장으로 대신합니다(초안 실패 시 두 값이 같음).
            title = _company_siren_title(title, {**block, "description": block.get("description") or facts})
            facts = SIREN_DATE_PREFIX.sub("", facts.strip())

        # 브리핑은 첫 문장이 너무 길면 문장을 싣지 않고 원문 링크로 대신합니다. 홈 카드는 빈칸 대신 줄여서 보여 줍니다.
        summary = _company_excerpt(facts) or _shortened(facts)

        if code == "siren":
            summary = re.sub(r"\b(사망|부상)(?:[.。])?$", r"\1했다.", summary)

        items.append({
            "section": code, "section_name": HOME_SECTIONS[code], "title": title, "summary": summary,
            "evidence_id": key, "content_id": block.get("content_id"),
            "siren_id": _evidence_siren_id(key) if code == "siren" else None,
            "source_url": block.get("source_url"),
            # 사고 소식(사이렌·중대재해 뉴스)만 사망 여부를 봅니다. '사망사고 감축 대책' 같은 보도자료는 제외합니다.
            "fatal": code in ACCIDENT_SECTIONS and bool(FATAL.search(title) or FATAL.search(facts)),
            "accident_date": block.get("accident_date"),
        })

    return items


def _shortened(text, limit=CARD_SUMMARY_CHARS):
    """첫 문장을 limit자 안에서 어절 단위로 자르고 말줄임표를 붙입니다. 글이 없으면 빈 문자열입니다."""

    # 브리핑 발췌(_company_excerpt)처럼 '가.'·'1.' 같은 항목 기호를 떼고 첫 줄을 씁니다.
    lines = (re.sub(r"^(?:[가-하]|\d+)\.(?:\s+|$)", "", line.strip()) for line in text.splitlines())
    line = next((line for line in lines if line), "")
    sentence = " ".join(re.split(r"(?<=[가-힣][.!?])\s+", line, maxsplit=1)[0].split())

    if len(sentence) <= limit:
        return sentence

    cut = sentence[:limit].rsplit(" ", 1)[0] or sentence[:limit]
    return cut.rstrip(",·") + "…"


def pick_highlights(items):
    """섹션마다 1개(사망 사고 → 최근 사고일 → 브리핑 순서)를 고르고, 사망 사고 → 화면 섹션 순서로 늘어놓습니다."""

    best = {}

    for index, item in enumerate(items):
        score = (not item["fatal"], _negated_day(item["accident_date"]), index)

        if item["section"] not in best or score < best[item["section"]][0]:
            best[item["section"]] = (score, item)

    order = list(HOME_SECTIONS)
    picked = [item for _, item in best.values()]
    return sorted(picked, key=lambda item: (not item["fatal"], order.index(item["section"])))


def _negated_day(value):
    """최근 날짜가 앞에 오도록 정렬 키를 뒤집습니다. 날짜가 없으면 맨 뒤입니다."""

    try:
        return -date.fromisoformat(value).toordinal()
    except (TypeError, ValueError):
        return 0


def home_summary(selected_date, report):
    """선택한 날짜의 홈 'AI 전체 요약' 카드 값. report는 그 날짜의 DAILY 행({"report_id", "blocks"}) 또는 None입니다.

    화면 요소와 1:1로 대응합니다.
      total          도넛 가운데 건수, '수집 자료 N건'
      topic_count    'N개 주제'(요약 카드 수)
      sections       도넛·범례 4칸(건수 0도 포함, 화면 순서)
      collection     '수집 현황' 문장(건수가 있는 섹션만)
      overview       AI가 쓴 전체 한 줄 요약(배치에서 생성하지 못했으면 None)
      topics         요약 카드(제목·요약 문장·이동용 ID). generated가 false면 브리핑 문장 그대로입니다.
    """

    target_date = selected_date - timedelta(days=1)
    blocks = [] if report is None else report["blocks"] or []
    items = briefing_items(blocks, target_date)
    generated = next((block for block in blocks if block.get("kind") == HOME_SUMMARY_KIND
                      and block.get("target_date") == target_date.isoformat()), None)
    written = {topic["evidence_id"]: topic for topic in (generated or {}).get("topics", [])}
    counts = {code: 0 for code in HOME_SECTIONS}

    for item in items:
        counts[item["section"]] += 1

    collected = ", ".join(f"{HOME_SECTIONS[code]} {count}건" for code, count in counts.items() if count)
    topics = pick_highlights(items)

    if report is None:
        collection = None
    elif collected:
        collection = f"{collected}을 모았습니다."
    else:
        collection = "새로 모은 소식이 없습니다."

    return {
        "date": selected_date.isoformat(),
        "target_date": target_date.isoformat(),
        "status": "ready" if report is not None else "preparing",
        "report_id": None if report is None else report["report_id"],
        "total": len(items),
        "topic_count": len(topics),
        "sections": [{"key": code, "label": label, "count": counts[code]} for code, label in HOME_SECTIONS.items()],
        "collection": collection,
        "overview": generated["overview"] if generated else None,
        "topics": [_topic(item, written.get(item["evidence_id"])) for item in topics],
    }


def _topic(item, written):
    """요약 카드 하나. 배치가 쓴 짧은 제목·요약이 있으면 그것을, 없으면 브리핑 문장을 씁니다."""

    return {"section": item["section"], "label": item["section_name"],
            "title": written["title"] if written else item["title"],
            "summary": written["summary"] if written else item["summary"],
            "generated": written is not None, "fatal": item["fatal"], "evidence_id": item["evidence_id"],
            "content_id": item["content_id"], "siren_id": item["siren_id"], "source_url": item["source_url"]}


def load_home_summary(connection, selected_date):
    """선택한 날짜에 발행된 DAILY 행만 읽습니다. 다른 날짜로 대체하지 않습니다."""

    row = connection.execute(
        """
        SELECT report_id, body_paragraphs FROM public.report
        WHERE report_type = 'DAILY' AND domain_code IS NULL AND report_date = %s
        ORDER BY report_id DESC
        LIMIT 1
        """,
        (selected_date,),
    ).fetchone()
    report = None if row is None else {"report_id": row[0], "blocks": row[1]}
    return home_summary(selected_date, report)
