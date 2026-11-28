"""일일 리포트 실행 결과를 DB의 report·report_content·content_domain에 적재합니다(ERD 변경 없음).

ERD에서 DAILY 리포트는 날짜당 한 건(domain_code 없음)이므로, 분야별 항목은 body_paragraphs 배열에 분야·섹션·구분을
붙여 담습니다. 분야별 과거 리포트는 이 배열을 분야로 걸러 읽습니다.

- 같은 날짜의 DAILY 리포트가 이미 있으면 아무것도 바꾸지 않고 건너뜁니다(덮어쓰지 않음).
- work_domain(M1~M7)은 없을 때만 넣습니다.
- content_domain은 소식별 배정입니다. 이미 있는 배정은 바꾸지 않고, 주 담당은 소식당 하나만 둡니다.
- content.analysis는 비어 있을 때만 심층 분석 요약으로 채웁니다.
- 한 트랜잭션으로 넣어, 중간에 실패하면 아무것도 남기지 않습니다.
"""
import json
from pathlib import Path

from app.reports.evidence import load_routing
from app.reports.render import ASSIGNMENT_LABELS, SECTION_FEEDS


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

    return {"kind": "law", "background": texts("background"),
            "changes": [{"what": item["what"], "meaning": item.get("meaning", "")} for item in result.get("changes", [])],
            "obligations": texts("obligations"), "history": texts("history"), "issues": texts("issues")}


def build_paragraphs(bundle, payload):
    """리포트 항목을 body_paragraphs 배열로 바꿉니다. 이력 조회에 쓰도록 원천 ID와 사고 속성을 함께 둡니다."""

    paragraphs = []

    for domain, report in bundle["reports"].items():
        for group in GROUPS:
            for item in report[group]:
                key = item["evidence_id"]
                record = payload["evidence"].get(key, {})
                analysis = bundle.get("analyses", {}).get(key)
                paragraphs.append({
                    "domain": domain, "group": group, "section": SECTION_FEEDS.get(record.get("feed"), "policy"),
                    "evidence_id": key, "content_id": record.get("content_id"), "feed": record.get("feed"),
                    "title": item["title"], "facts": item["facts"],
                    "details": [detail for detail in item.get("details", []) if detail["label"] not in ASSIGNMENT_LABELS],
                    "priority_line": item.get("priority_line") or "",
                    "ai_impact": ({"task": item["ai_impact"]["task"], "reason": item["ai_impact"]["reason"]}
                                  if item.get("ai_impact") else None),
                    "accident_date": record.get("accident_date"), "published_date": record.get("published_date"),
                    "accident_type": record.get("accident_type"), "region": record.get("region"),
                    "cause_object": record.get("cause_object"), "source_url": record.get("source_url"),
                    "analysis": analysis_summary(analysis),
                })

    return paragraphs


def _citation_rows(bundle, payload):
    """report_content 행: 항목마다 원천 소식 한 행과, 인용한 문서 청크마다 한 행."""

    rows, seen = [], set()

    for report in bundle["reports"].values():
        for group in GROUPS:
            for item in report[group]:
                record = payload["evidence"].get(item["evidence_id"], {})
                citations = item.get("fact_citations", []) + item.get("action_citations", [])
                chunks = {chunk["chunk_id"]: chunk for chunk in record.get("chunks", [])}
                base = (record.get("content_id"), record.get("document_id"))

                if base[0] and (base, None) not in seen:
                    seen.add((base, None))
                    rows.append({"content_id": base[0], "document_id": base[1], "chunk_id": None, "page_number": None,
                                 "quote": citations[0]["quote"] if citations else None,
                                 "source_url_snapshot": record.get("source_url")})

                for citation in citations:
                    chunk = chunks.get(citation["source"])

                    if chunk and base[1] and (base, chunk["chunk_id"]) not in seen:
                        seen.add((base, chunk["chunk_id"]))
                        rows.append({"content_id": base[0], "document_id": base[1], "chunk_id": chunk["chunk_id"],
                                     "page_number": chunk.get("page_start"), "quote": citation["quote"],
                                     "source_url_snapshot": chunk.get("attachment_url") or record.get("source_url")})

    return rows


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
                        else f"사이렌 신호: {signal['signal']} — {signal['quote']}" if signal
                        else f"배정 규칙 {codes.get((domain, item['evidence_id'])) or '-'}")
                assignments.append((content_id, domain, role, note))

    return assignments


def store_daily_report(connection, folder):
    """실행 폴더(evidence.json, report/reports.json)를 DB에 적재합니다.

    입력: connection(쓰기 가능한 DB 연결), folder(run_daily 결과 폴더)
    출력: {"status": "stored"|"exists", "report_id", "paragraphs", "contents", "assignments", "analyses"}
    """

    folder = Path(folder)
    payload = json.loads((folder / "evidence.json").read_text(encoding="utf-8"))
    bundle = json.loads((folder / "report" / "reports.json").read_text(encoding="utf-8"))
    report_date = bundle["period"]["as_of"]
    domains = load_routing()["domains"]

    with connection.transaction():
        for code, spec in domains.items():
            connection.execute(
                """
                INSERT INTO public.work_domain (domain_code, name, tasks_description) VALUES (%s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (code, spec["name"], ", ".join(spec["tasks"])),
            )

        existing = connection.execute(
            "SELECT report_id FROM public.report WHERE report_type = 'DAILY' AND report_date = %s AND domain_code IS NULL",
            (report_date,),
        ).fetchone()

        if existing:
            return {"status": "exists", "report_id": existing[0]}

        paragraphs = build_paragraphs(bundle, payload)
        priorities = [f"{domain} · {item['title']}" for domain, report in bundle["reports"].items()
                      for item in report.get("priorities", [])]
        counts = {domain: sum(len(report[group]) for group in GROUPS) for domain, report in bundle["reports"].items()}
        report_id = connection.execute(
            """
            INSERT INTO public.report (report_type, report_date, domain_code, title, headline, summary, body_paragraphs)
            VALUES ('DAILY', %s, NULL, %s, %s, %s, %s::jsonb) RETURNING report_id
            """,
            (report_date, f"안전보건 일일 리포트 {report_date}",
             " · ".join(f"{domain} {count}건" for domain, count in counts.items())[:200],
             "\n".join(priorities) or None, json.dumps(paragraphs, ensure_ascii=False, default=str)),
        ).fetchone()[0]

        rows = _citation_rows(bundle, payload)

        for order, row in enumerate(rows):
            connection.execute(
                """
                INSERT INTO public.report_content (report_id, content_id, document_id, chunk_id, sort_order, page_number,
                                                   quote, source_url_snapshot)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (report_id, row["content_id"], row["document_id"], row["chunk_id"], order,
                 row["page_number"] if row["page_number"] and row["page_number"] > 0 else None,
                 row["quote"], row["source_url_snapshot"]),
            )

        assigned = 0

        for content_id, domain, role, note in _assignments(bundle, payload):
            if role == "PRIMARY" and connection.execute(
                    "SELECT 1 FROM public.content_domain WHERE content_id = %s AND domain_role = 'PRIMARY'",
                    (content_id,)).fetchone():
                role = "REF"  # 소식당 주 담당은 하나입니다(uq_content_domain_primary). 먼저 배정된 분야를 유지합니다.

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

            if content_id:
                filled += connection.execute(
                    "UPDATE public.content SET analysis = %s WHERE content_id = %s AND analysis IS NULL",
                    (json.dumps(analysis_summary(analysis), ensure_ascii=False), content_id),
                ).rowcount

    return {"status": "stored", "report_id": report_id, "paragraphs": len(paragraphs), "contents": len(rows),
            "assignments": assigned, "analyses": filled}
