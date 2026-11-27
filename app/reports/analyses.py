"""조사 에이전트 결과(analyze_daily)를 리포트 bundle에 붙입니다.

리포트에는 화면에 필요한 결과와 실제로 인용된 근거의 제목·링크만 남기고, 전체 조사 기록은 분석 JSON에 둡니다.
분석 대상이 리포트의 근거와 같은 사고·문서인지 확인한 뒤에만 붙입니다(다른 날짜의 분석 파일을 잘못 넣는 경우 대비).
"""


def _subject_matches(key, record, output):
    """근거 ID('siren:<UUID>', 'document:<ID>')가 분석 대상과 같은지 확인합니다. 리포트 근거에는 ID 필드가 없어 키로 비교합니다."""

    subject = output.get("subject") or {}

    if output.get("agent") == "incident_investigation":
        return record.get("feed") == "KOSHA_SIRENS" and key == f"siren:{subject.get('siren_id')}"

    if output.get("agent") == "law_impact":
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
    compact = {
        "kind": "incident" if incident else "law", "model": output.get("model"), "result": result,
        "sources": _cited_sources(result, output["trace"]["evidence"]),
        "dropped": len(output.get("dropped", [])), "stop_reason": output.get("stop_reason"),
    }

    if not incident:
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
    return skipped
