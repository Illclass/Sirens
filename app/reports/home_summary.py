"""홈 'AI 전체 요약' 화면값. 전사 브리핑(DAILY 리포트) 소식으로 건수를 세고, 배치가 저장한 블록을 읽습니다.

- 홈에서 고른 날짜 = 전사 브리핑 발행일(report.report_date, period.as_of)입니다.
  실린 소식은 그 전날(보고 대상일, period.end)에 게시된 것입니다.
- 건수와 소식 문장은 전사 브리핑(render_index)과 같은 규칙으로 만듭니다. 분야별(CUSTOM) 리포트는 쓰지 않습니다.
- 화면 구성(미팅 결정): ① 4종 소식 건수 ② 오늘의 인사이트 한 줄(app/reports/home_insight.py)
  ③ 오늘의 이슈 1~2건(app/reports/home_issues.py) ④ 날씨(같은 DAILY 본문의 AGENT_WEATHER.today, 05시 예보 기준).
  ①②는 일일 리포트 배치가 DAILY 본문의 HOME_SUMMARY 블록(version 2)으로 저장하고, 백엔드는 그 블록을 그대로 씁니다.
- 해당 날짜의 DAILY 행이 아직 없으면 '요약 준비 중'(preparing)입니다.
"""
import re
from datetime import timedelta

from app.reports.render_common import GROUP_ORDER, _evidence_siren_id
from app.reports.render_company import (
    COMPANY_SECTION_FEEDS,
    SIREN_DATE_PREFIX,
    _company_excerpt,
    _company_siren_title,
)

# 홈 화면의 소식 목록·도넛과 같은 이름과 순서입니다.
HOME_SECTIONS = {"news": "중대재해 뉴스", "siren": "사이렌", "law": "법령", "moel": "고용노동부 소식"}
CARD_SUMMARY_CHARS = 120
# 일일 리포트 배치가 만든 홈 요약(app/reports/home_generation.py)은 실행 폴더의 이 파일에 남고,
# DB 적재 때 DAILY 본문에 이 종류의 블록으로 붙습니다.
HOME_SUMMARY_FILE = "home_summary.json"
HOME_SUMMARY_KIND = "HOME_SUMMARY"
HOME_SUMMARY_VERSION = 2
# 분야 배정 문장(주 담당 → 참조 → 검토)을 먼저 쓰고, 어느 분야에도 없는 소식은 원문 문장으로 싣습니다.
BRIEFING_GROUPS = (*GROUP_ORDER, "unassigned")


def section_counts(items):
    """도넛·범례 4칸(건수 0도 포함, 화면 순서)."""

    return [{"key": code, "label": label, "count": sum(item["section"] == code for item in items)}
            for code, label in HOME_SECTIONS.items()]


def home_summary_block(result):
    """DAILY 본문에 덧붙일 블록이자 홈 화면값(①②)입니다. 근거 ID가 없어 기존 항목·최근 동향 조회에는 섞이지 않습니다."""

    source = result["source"]
    written = {item["evidence_id"]: item for item in result["issues"]}
    issues = []

    for rank, issue in enumerate(source["issues"], 1):
        text = written[issue["evidence_id"]]
        issues.append({
            "rank": rank, "type": issue["type"], "tier": issue["tier"],
            "title": text["title"], "summary": text["summary"], "highlight": issue["highlight"],
            "deadline": issue.get("deadline"),
            "source": {key: issue[key] for key in ("evidence_id", "content_id", "siren_id", "source_url", "title")},
        })

    return {"kind": HOME_SUMMARY_KIND, "version": HOME_SUMMARY_VERSION, "target_date": source["target_date"],
            "total": source["total"], "counts": source["counts"], "insight": source.get("insight"),
            "digest": source.get("digest"), "issues": issues,
            "section_summaries": result.get("section_summaries", []),
            "generated": result["generated"], "model": result["model"]}


def briefing_items(blocks, target_date):
    """DAILY 본문 블록에서 전사 브리핑에 실린 소식을 브리핑과 같은 제목·요약 문장으로 돌려줍니다.

    여러 분야에 배정된 소식은 한 번만 남기고, 주 담당 → 참조 → 검토 순으로 그 분야의 문장을 씁니다.
    text는 이슈 후보 판단(인명 피해 추출)과 모델 입력에 쓰는 원문 묶음입니다.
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
        description = block.get("description") or ""

        if code == "siren":
            # 원문 사고 설명이 없는 이전 적재분은 본문 문장으로 대신합니다(초안 실패 시 두 값이 같음).
            title = _company_siren_title(title, {**block, "description": description or facts})
            facts = SIREN_DATE_PREFIX.sub("", facts.strip())

        # 브리핑은 첫 문장이 너무 길면 문장을 싣지 않고 원문 링크로 대신합니다. 홈은 빈칸 대신 줄여서 씁니다.
        summary = _company_excerpt(facts) or _shortened(facts)

        if code == "siren":
            summary = re.sub(r"\b(사망|부상)(?:[.。])?$", r"\1했다.", summary)

        items.append({
            "section": code, "section_name": HOME_SECTIONS[code], "title": title, "summary": summary,
            "text": "\n".join(dict.fromkeys(filter(None, (title, facts, description)))),
            "evidence_id": key, "feed": block.get("feed"), "content_id": block.get("content_id"),
            "siren_id": _evidence_siren_id(key) if code == "siren" else None,
            "source_url": block.get("source_url"), "accident_date": block.get("accident_date"),
        })

    return items


def _shortened(text, limit=CARD_SUMMARY_CHARS):
    """첫 문장을 limit자 안에서 어절 단위로 자르고 말줄임표를 붙입니다. 글이 없으면 빈 문자열입니다."""

    # 브리핑 발췌(_company_excerpt)처럼 '가.'·'1.' 같은 항목 기호를 떼고 첫 줄을 씁니다.
    lines = (re.sub(r"^(?:[가-하]|\d+)\.(?:\s+|$)", "", line.strip()) for line in (text or "").splitlines())
    line = next((line for line in lines if line), "")
    sentence = " ".join(re.split(r"(?<=[가-힣][.!?])\s+", line, maxsplit=1)[0].split())

    if len(sentence) <= limit:
        return sentence

    cut = sentence[:limit - 1].rsplit(" ", 1)[0] or sentence[:limit - 1]
    return cut.rstrip(",·") + "…"


def home_summary(selected_date, report):
    """선택한 날짜의 홈 'AI 전체 요약' 화면값(①②). report는 그 날짜의 DAILY 행({"report_id", "blocks"}) 또는 None입니다.

      total     도넛 가운데 건수
      counts    도넛·범례 4칸
      insight   오늘의 인사이트 한 줄 {kind, text, facts} 또는 None(코드가 계산, app/reports/home_insight.py)
      digest    에이전트 화면 오늘 소식 큰 문장 {kind, text}(인사이트 → 이번 주 최다 유형 → 건수 → 소식 없음), 이전 적재분은 None
      issues    오늘의 이슈 0~2건(제목·설명·핵심 수치·원문 이동용 ID)
      section_summaries 분류별 수집 소식 건수·요약·근거 ID, 이전 적재분은 빈 배열
      generated 이슈 문장을 모델이 썼는지(false면 원문 제목·첫 문장으로 채운 대체 문장)
    배치 블록이 없는 이전 적재분은 건수만 브리핑 소식으로 세고 이슈는 비웁니다.
    """

    target_date = selected_date - timedelta(days=1)
    blocks = [] if report is None else report["blocks"] or []
    saved = next((block for block in blocks if block.get("kind") == HOME_SUMMARY_KIND
                  and block.get("version") == HOME_SUMMARY_VERSION
                  and block.get("target_date") == target_date.isoformat()), None)
    items = [] if saved else briefing_items(blocks, target_date)

    return {
        "date": selected_date.isoformat(),
        "target_date": target_date.isoformat(),
        "status": "ready" if report is not None else "preparing",
        "report_id": None if report is None else report["report_id"],
        "total": saved["total"] if saved else len(items),
        "counts": saved["counts"] if saved else section_counts(items),
        "insight": saved.get("insight") if saved else None,
        "digest": saved.get("digest") if saved else None,
        "issues": saved["issues"] if saved else [],
        "section_summaries": saved.get("section_summaries", []) if saved else [],
        "generated": bool(saved and saved["generated"]),
    }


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
