"""조사 에이전트 결과(analyze_daily)를 리포트 bundle에 붙입니다.

리포트에는 화면에 필요한 결과와 실제로 인용된 근거의 제목·링크만 남기고, 전체 조사 기록은 분석 JSON에 둡니다.
분석 대상이 리포트의 근거와 같은 사고·문서인지 확인한 뒤에만 붙입니다(다른 날짜의 분석 파일을 잘못 넣는 경우 대비).
"""
from app.reports.daily.evidence import NEWS_FEEDS


def _subject_matches(key, record, output):
    """근거 ID('siren:<UUID>', 'document:<ID>')가 분석 대상과 같은지 확인합니다. 리포트 근거에는 ID 필드가 없어 키로 비교합니다."""

    subject = output.get("subject") or {}

    if output.get("agent") == "incident_investigation":
        # 독립 사고 기사는 문서 ID로 조사합니다('document:<ID>').
        if record.get("feed") in NEWS_FEEDS:
            return key == f"document:{subject.get('document_id')}"

        return record.get("feed") == "KOSHA_SIRENS" and key == f"siren:{subject.get('siren_id')}"

    if output.get("agent") in ("law_impact", "press_impact", "verdict_impact"):
        return key == f"document:{subject.get('document_id')}"

    return False


def _cited_sources(result, trace_evidence):
    """결과 항목들이 인용한 근거만 {근거 ID: {title, kind, source_url}}로 모읍니다."""

    index = {item["evidence_id"]: item for item in trace_evidence}
    cited = {}

    for value in result.values():
        for item in value if isinstance(value, list) else []:
            for key in item.get("evidence_ids", []) if isinstance(item, dict) else []:
                if key in index and key not in cited:
                    cited[key] = {field: index[key].get(field) for field in ("title", "kind", "source_url")}

    return cited


def compact_analysis(output):
    """에이전트 결과 하나를 리포트에 넣을 형태로 줄입니다."""

    incident = output["agent"] == "incident_investigation"
    result = output["briefing"] if incident else output["analysis"]
    kind = "incident" if incident else {"press_impact": "press", "verdict_impact": "verdict"}.get(output["agent"], "law")
    compact = {
        "kind": kind, "model": output.get("model"), "result": result,
        "sources": _cited_sources(result, output["trace"]["evidence"]),
        "dropped": len(output.get("dropped", [])), "stop_reason": output.get("stop_reason"),
    }

    if kind in ("press", "verdict"):
        compact["press_kind"] = (output.get("subject") or {}).get("press_kind")
    elif not incident:
        compact["comparison_basis"] = output.get("comparison_basis")

    return compact


def attach_analyses(bundle, analyses):
    """bundle["analyses"]에 근거 ID별 분석을 붙입니다.

    입력: bundle(generate_daily_reports 결과), analyses(analyze_daily 결과)
    출력: 붙이지 못한 항목 [{"evidence_id", "reason"}]. 리포트에 없는 근거나 대상이 다른 분석은 붙이지 않습니다.
    """

    attached, skipped = {}, []

    for key, output in analyses.get("analyses", {}).items():
        record = bundle["evidence"].get(key)

        if record is None:
            skipped.append({"evidence_id": key, "reason": "리포트 근거에 없는 항목입니다."})
        elif not _subject_matches(key, record, output):
            skipped.append({"evidence_id": key, "reason": "분석 대상이 리포트 근거와 다릅니다."})
        else:
            attached[key] = compact_analysis(output)

    bundle["analyses"] = attached
    # 분야별 흐름 인사이트는 리포트에 있는 분야만 붙입니다.
    bundle["insights"] = {domain: flow for domain, flow in analyses.get("insights", {}).items() if domain in bundle["reports"]}
    return skipped


SECTIONS = ("primary", "references", "review")


def add_impact_references(bundle):
    """법령 에이전트가 영향이 있다고 판단한 분야 중 그 개정을 받지 않은 분야에 참조로 넣습니다.

    입력: bundle(attach_analyses를 거친 리포트)
    출력: 추가 내역 [{"domain", "evidence_id", "task"}]. bundle["analysis_references"]에도 남깁니다.
    항목 내용(제목·핵심 내용·근거 인용)은 이미 그 개정을 받은 분야의 초안을 그대로 쓰고, 확인·조치는 렌더링에서
    에이전트의 그 분야 영향으로 채웁니다. 초안 모델을 다시 부르지 않습니다. 'AI 판단' 표시가 붙습니다.
    분야 코드와 업무명은 에이전트 작성 단계에서 routing.json 기준으로 이미 검사했습니다.
    """

    added = []

    for key, analysis in bundle.get("analyses", {}).items():
        if analysis["kind"] != "law":
            continue

        placed = {domain: next((item for section in SECTIONS for item in report[section] if item["evidence_id"] == key), None)
                  for domain, report in bundle["reports"].items()}
        source = next((item for item in placed.values() if item), None)

        if source is None:
            continue

        for impact in analysis["result"].get("domain_impacts", []):
            domain = impact["domain"]

            if domain not in bundle["reports"] or placed[domain] is not None:
                continue

            entry = {**source, "priority": "none", "priority_line": "",
                     "ai_impact": {"task": impact["task"], "reason": impact["impact"], "citations": [],
                                   "source": "law_impact_agent"}}
            bundle["reports"][domain]["references"].append(entry)
            placed[domain] = entry
            added.append({"domain": domain, "evidence_id": key, "task": impact["task"]})

    bundle["analysis_references"] = added
    return added
