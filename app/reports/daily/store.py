"""전사·분야별 리포트와 인용 근거를 한 트랜잭션으로 적재합니다."""
import json
from pathlib import Path

from app.reports.agent.briefing import AGENT_FILE, agent_blocks, archive_notes, read_agent_file
from app.reports.daily.evidence import load_routing
from app.reports.home.summary import HOME_SUMMARY_FILE, home_summary_block
from app.reports.render import ASSIGNMENT_LABELS, SECTION_FEEDS, published_domains
from app.reports.render.company import COMPANY_SECTIONS, company_section


GROUPS = ("primary", "references", "review")


def analysis_summary(analysis):
    """심층 분석에서 이력 조회에 쓸 핵심만 남깁니다(전체는 분석 JSON과 reports.json에 있음)."""

    if not analysis:
        return None

    result = analysis["result"]

    def texts(key):
        return [item["text"] for item in result.get(key, [])]

    if analysis["kind"] == "incident":
        return {"kind": "incident", "causes": texts("suspected_causes"),
                "rules": [item["rule"] for item in result.get("applicable_rules", [])],
                "similar": [item["case"] for item in result.get("similar_cases", [])],
                "trends": texts("trends"), "history": texts("history")}

    if analysis["kind"] in ("press", "verdict"):
        return {"kind": analysis["kind"], "findings": texts("findings"), "applies_to": texts("applies_to"),
                "linked": texts("linked_cases"), "dates": texts("dates")}

    return {"kind": "law", "background": texts("background"),
            "changes": [{"what": item["what"], "meaning": item.get("meaning", "")} for item in result.get("changes", [])],
            "obligations": texts("obligations"), "history": texts("history"), "issues": texts("issues")}


def analysis_text(summary):
    """소식 상세에서 읽을 수 있도록 구조화된 분석을 한국어 문단으로 바꿉니다."""

    if not summary:
        return None

    labels = {"causes": "사고 원인", "rules": "관련 법령", "similar": "유사 사고", "trends": "최근 동향",
              "history": "이력", "background": "개정 배경", "changes": "바뀐 내용", "obligations": "새 의무",
              "issues": "검토 쟁점", "findings": "핵심 내용", "applies_to": "적용 대상", "linked": "관련 사고",
              "dates": "일정"}
    lines = []

    for key, label in labels.items():
        values = summary.get(key, [])

        if key == "changes":
            values = [" ".join(filter(None, (item["what"], item.get("meaning")))) for item in values]

        if values:
            lines.append(f"{label} — " + " / ".join(values))

    return "\n".join(lines) or None


def _paragraph_citations(item, record):
    chunks = {chunk["chunk_id"]: chunk for chunk in record.get("chunks", [])}
    citations = []

    for citation in item.get("fact_citations", []) + item.get("action_citations", []):
        chunk = chunks.get(citation["source"], {})
        citations.append({**citation, "chunk_id": chunk.get("chunk_id"),
                          "page_number": chunk.get("page_start"),
                          "source_url": chunk.get("attachment_url") or record.get("source_url")})

    return citations


def build_paragraphs(bundle, payload):
    """리포트 항목을 body_paragraphs 배열로 바꿉니다. 이력 조회에 쓰도록 원천 ID와 사고 속성을 함께 둡니다."""

    paragraphs = []

    for domain, report in bundle["reports"].items():
        for group in GROUPS:
            for item in report[group]:
                key = item["evidence_id"]
                record = payload["evidence"].get(key, {})
                analysis = analysis_summary(bundle.get("analyses", {}).get(key))
                details = [detail for detail in item.get("details", []) if detail["label"] not in ASSIGNMENT_LABELS]
                action = item.get("action") if not item.get("details") else None
                parts = [item["facts"], *(f"{detail['label']} — {detail['text']}" for detail in details),
                         action, analysis_text(analysis)]
                paragraphs.append({
                    "kind": "OTHER" if group == "review" else "SECTION",
                    "body": "\n\n".join(filter(None, parts)),
                    "imageContentId": record.get("content_id") if record.get("feed") == "KOSHA_SIRENS" else None,
                    "domain": domain, "group": group, "section": SECTION_FEEDS.get(record.get("feed"), "policy"),
                    "evidence_id": key, "content_id": record.get("content_id"), "feed": record.get("feed"),
                    "title": item["title"], "facts": item["facts"],
                    "details": details, "citations": _paragraph_citations(item, record),
                    "priority_line": item.get("priority_line") or "",
                    "ai_impact": ({"task": item["ai_impact"]["task"], "reason": item["ai_impact"]["reason"]}
                                  if item.get("ai_impact") else None),
                    "accident_date": record.get("accident_date"), "published_date": record.get("published_date"),
                    "accident_type": record.get("accident_type"), "region": record.get("region"),
                    "cause_object": record.get("cause_object"), "source_url": record.get("source_url"),
                    # 전사 브리핑은 파일명·긴 제목 사이렌의 제목을 원문 사고 설명으로 다시 만듭니다(홈 요약도 같은 규칙).
                    "description": record.get("description") if record.get("feed") == "KOSHA_SIRENS" else None,
                    "analysis": analysis,
                })

    return paragraphs


def unassigned_paragraphs(bundle, payload):
    """전사 브리핑에는 실리지만 어느 분야에도 배정되지 않은 보고 대상일 소식입니다(DAILY 본문 전용).

    전사 브리핑(render_company.render_index)과 같은 기준·문장을 씁니다. kind·group을 따로 둬서
    분야별 항목 조회(주 담당·참조), 백엔드 리포트 상세(LEAD·SECTION·OTHER), 과거 리포트 검색에 섞이지 않습니다.
    """

    assigned = {item["evidence_id"] for report in bundle["reports"].values() for group in GROUPS
                for item in report[group]}
    paragraphs = []

    for key, record in (bundle.get("evidence") or payload["evidence"]).items():
        code = company_section(record)

        if code is None or record.get("published_date") != bundle["period"]["end"] or key in assigned:
            continue

        facts = record.get("description") or record.get("major_changes") or record.get("body_excerpt")
        # reports.json의 근거에는 content_id가 없어 원본 근거(evidence.json)에서 가져옵니다(소식 상세 이동용).
        source = payload["evidence"].get(key, {})
        paragraphs.append({
            "kind": "BRIEFING_ITEM", "group": "unassigned", "domain": None, "evidence_id": key,
            "content_id": source.get("content_id", record.get("content_id")), "feed": record.get("feed"),
            "title": record.get("title") or COMPANY_SECTIONS[code], "facts": facts,
            "accident_date": record.get("accident_date"), "published_date": record.get("published_date"),
            "accident_type": record.get("accident_type"), "region": record.get("region"),
            "cause_object": record.get("cause_object"), "source_url": record.get("source_url"),
            "description": record.get("description") if record.get("feed") == "KOSHA_SIRENS" else None,
        })

    return paragraphs


def _citation_rows(bundle, payload):
    """상세 API에 소식당 한 행을 보냅니다. 추가 인용은 본문 JSON에 남깁니다."""

    rows = {}

    for report in bundle["reports"].values():
        for group in GROUPS:
            for item in report[group]:
                record = payload["evidence"].get(item["evidence_id"], {})
                content_id = record.get("content_id")
                document_id = record.get("document_id")

                if not content_id:
                    continue

                citations = _paragraph_citations(item, record)
                cited = next((value for value in citations if document_id and value["chunk_id"]), None)
                cited = cited or next(iter(citations), {})

                current = rows.get(content_id)

                if current and (bool(current["chunk_id"]), bool(current["quote"])) >= (
                    bool(document_id and cited.get("chunk_id")), bool(cited.get("quote"))
                ):
                    continue

                rows[content_id] = {"content_id": content_id, "document_id": document_id,
                                    "chunk_id": cited.get("chunk_id") if document_id else None,
                                    "page_number": cited.get("page_number"), "quote": cited.get("quote"),
                                    "source_url_snapshot": cited.get("source_url") or record.get("source_url")}

    return list(rows.values())


def _assignments(bundle, payload):
    """content_domain 후보: (content_id, 분야, 역할, 메모). 검토 후보는 배정이 확정되지 않아 넣지 않습니다."""

    codes = {(domain, item["evidence_id"]): item.get("code")
             for domain, report in payload["reports"].items() for group in GROUPS for item in report.get(group, [])}
    assignments = []

    for domain, report in bundle["reports"].items():
        for group, role in (("primary", "PRIMARY"), ("references", "REF")):
            for item in report[group]:
                record = payload["evidence"].get(item["evidence_id"], {})
                content_id = record.get("content_id")

                if not content_id:
                    continue

                impact = item.get("ai_impact")
                signal = next((signal for signal in record.get("routing_signals", []) if signal["domain"] == domain), None)
                note = (f"AI 판단: {impact['task']} — {impact['reason']}" if impact
                        else f"사고 신호: {signal['signal']} — {signal['quote']}" if signal
                        else f"배정 규칙 {codes.get((domain, item['evidence_id'])) or '-'}")
                assignments.append((content_id, domain, role, note))

    return assignments


def _save_report(connection, report_type, report_date, domain, title, headline, summary, paragraphs, rows, pdf_key):
    selected = connection.execute(
        """
        SELECT report_id FROM public.report
        WHERE report_type = %s AND report_date = %s AND domain_code IS NOT DISTINCT FROM %s
        FOR UPDATE
        """,
        (report_type, report_date, domain),
    ).fetchone()
    body = json.dumps(paragraphs, ensure_ascii=False, default=str)
    values = (title, headline, summary, body)

    if selected is None:
        report_id = connection.execute(
            """
            INSERT INTO public.report (report_type, report_date, domain_code, title, headline, summary, body_paragraphs, pdf_key)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s) RETURNING report_id
            """,
            (report_type, report_date, domain, *values, pdf_key),
        ).fetchone()[0]
        status = "stored"
    else:
        report_id = selected[0]
        changed = connection.execute(
            """
            UPDATE public.report
            SET title = %s, headline = %s, summary = %s, body_paragraphs = %s::jsonb,
                pdf_key = COALESCE(%s, pdf_key), updated_at = now()
            WHERE report_id = %s
              AND (title, headline, summary, body_paragraphs, pdf_key)
                  IS DISTINCT FROM (%s, %s, %s, %s::jsonb, COALESCE(%s, pdf_key))
            """,
            (*values, pdf_key, report_id, *values, pdf_key),
        ).rowcount
        status = "updated" if changed else "exists"

    desired = [(row["content_id"], row["document_id"], str(row["chunk_id"]) if row["chunk_id"] else None, order,
                row["page_number"] if (row["page_number"] or 0) > 0 else None,
                row["quote"], row["source_url_snapshot"]) for order, row in enumerate(rows)]
    current = connection.execute(
        """
        SELECT content_id, document_id, chunk_id::text, sort_order, page_number, quote, source_url_snapshot
        FROM public.report_content WHERE report_id = %s ORDER BY sort_order
        """,
        (report_id,),
    ).fetchall()

    if current != desired:
        connection.execute("DELETE FROM public.report_content WHERE report_id = %s", (report_id,))

        for row in desired:
            connection.execute(
                """
                INSERT INTO public.report_content (report_id, content_id, document_id, chunk_id, sort_order,
                                                   page_number, quote, source_url_snapshot)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (report_id, *row),
            )

        if status == "exists":
            status = "updated"

    return report_id, status


def store_daily_report(connection, folder, *, pdf_keys=None):
    """날짜별 DAILY와 분야별 CUSTOM을 같은 트랜잭션에서 저장하거나 갱신합니다."""

    folder = Path(folder)
    payload = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
    bundle = json.loads((folder / "report" / "reports.json").read_text(encoding="utf-8"))
    report_date = bundle["period"]["as_of"]
    # 소식이 없는 분야는 리포트를 만들지 않으므로 CUSTOM 행과 PDF도 만든 분야만 다룹니다.
    domains_published = published_domains(bundle)
    if pdf_keys is not None and (set(pdf_keys) != {None, *domains_published} or not all(pdf_keys.values())):
        raise ValueError("전사 및 분야별 PDF 키가 모두 있어야 합니다.")

    domains = load_routing()["domains"]
    paragraphs = build_paragraphs(bundle, payload)
    unassigned = unassigned_paragraphs(bundle, payload)
    # 배치가 만든 홈 AI 요약은 전사(DAILY) 본문에만 붙입니다. 파일이 없거나, 다른 날짜이거나,
    # 이전 형식(generated 없음)으로 만든 파일이면 붙이지 않습니다.
    home_path = folder / HOME_SUMMARY_FILE
    home = json.loads(home_path.read_text(encoding="utf-8")) if home_path.exists() else None
    home_blocks = ([home_summary_block(home)]
                   if home and "generated" in home and home["source"]["target_date"] == bundle["period"]["end"] else [])
    # 에이전트 브리핑(사고 분석 보고서 묶음, 재해 통계와 전망)도 같은 대상일 파일만 DAILY 본문에 붙입니다.
    agent = read_agent_file(folder / AGENT_FILE)
    home_blocks += agent_blocks(agent, bundle["period"]["end"])
    results = {}
    content_count = 0

    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"sirens.report:{report_date}",))

        for code, spec in domains.items():
            connection.execute(
                """
                INSERT INTO public.work_domain (domain_code, name, tasks_description) VALUES (%s, %s, %s)
                ON CONFLICT (domain_code) DO UPDATE
                SET name = EXCLUDED.name, tasks_description = EXCLUDED.tasks_description
                WHERE (work_domain.name, work_domain.tasks_description)
                      IS DISTINCT FROM (EXCLUDED.name, EXCLUDED.tasks_description)
                """,
                (code, spec["name"], ", ".join(spec["tasks"])),
            )

        for domain in (None, *domains_published):
            reports = bundle["reports"] if domain is None else {domain: bundle["reports"][domain]}
            items = [paragraph for paragraph in paragraphs if domain is None or paragraph["domain"] == domain]
            priorities = [f"{code} · {item['title']}" if domain is None else item["title"]
                          for code, report in reports.items() for item in report.get("priorities", [])]
            summary = "\n".join(priorities) or None
            counts = {code: sum(len(report[group]) for group in GROUPS) for code, report in reports.items()}
            headline = " · ".join(f"{code} {count}건" for code, count in counts.items())
            title = (f"안전보건 일일 리포트 {report_date}" if domain is None
                     else f"{domain} {domains[domain]['name']} 일일 리포트 {report_date}")
            trends = [{"kind": "SECTION", "title": "최근 동향" if domain else f"{code} 최근 동향",
                       "body": "\n".join(item["text"] for item in flow["insights"])}
                      for code, flow in bundle.get("insights", {}).items() if code in reports and flow.get("insights")]
            blocks = (([{"kind": "LEAD", "text": summary}] if summary else []) + trends + items
                      + (unassigned + home_blocks if domain is None else []))
            rows = _citation_rows({"reports": reports}, payload)

            if domain is None:
                content_count = len(rows)

            results[domain] = _save_report(connection, "CUSTOM" if domain else "DAILY", report_date, domain,
                                           title, headline, summary, blocks, rows, (pdf_keys or {}).get(domain))

        assigned = 0

        for content_id, domain, role, note in _assignments(bundle, payload):
            if role == "PRIMARY" and connection.execute(
                    "SELECT 1 FROM public.content_domain WHERE content_id = %s AND domain_role = 'PRIMARY'",
                    (content_id,)).fetchone():
                role = "REF"

            assigned += connection.execute(
                """
                INSERT INTO public.content_domain (content_id, domain_code, domain_role, relevance_note)
                VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
                """,
                (content_id, domain, role, note[:1000]),
            ).rowcount

        filled = 0

        for key, analysis in bundle.get("analyses", {}).items():
            content_id = payload["evidence"].get(key, {}).get("content_id")
            text = analysis_text(analysis_summary(analysis))

            if content_id and text:
                # 소식 상세의 기존 분석을 보존합니다. 재실행 결과는 리포트 본문에서 갱신합니다.
                filled += connection.execute(
                    "UPDATE public.content SET analysis = %s WHERE content_id = %s AND analysis IS NULL",
                    (text, content_id),
                ).rowcount

        # 그날 새로 쓴 에이전트 사고 보고서의 세 줄 요약(같은 작업 사고·재해조사 반복 원인·관련 법령)으로
        # 사이렌 아카이빙 '핵심 분석'을 채웁니다. 사고는 담당자 리포트 심층 분석 대상이 아니라 이 경로로만 채워집니다.
        archived = 0

        for siren_id, note in archive_notes(agent, bundle["period"]["end"]):
            archived += connection.execute(
                """
                UPDATE public.content c SET analysis = %s
                FROM public.sirens s
                WHERE s.id = %s::uuid AND c.content_id = s.content_id AND c.analysis IS NULL
                """,
                (note, siren_id),
            ).rowcount

    report_id, daily_status = results.pop(None)
    statuses = {status for _, status in results.values()} | {daily_status}
    status = "stored" if "stored" in statuses else "updated" if "updated" in statuses else "exists"

    return {"status": status, "report_id": report_id, "custom_reports": {code: id_ for code, (id_, _) in results.items()},
            "paragraphs": len(paragraphs), "contents": content_count, "assignments": assigned, "analyses": filled,
            "archive_notes": archived}
