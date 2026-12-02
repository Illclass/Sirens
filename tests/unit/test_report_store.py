import unittest

from app.reports.daily.store import _assignments, _citation_rows, analysis_summary, build_paragraphs


PAYLOAD = {
    "evidence": {
        "siren:a": {"feed": "KOSHA_SIRENS", "content_id": 10, "document_id": 100, "accident_type": "떨어짐",
                    "region": "경남 김해시", "cause_object": "채광창", "accident_date": "2026-11-11",
                    "source_url": "https://kosha.test/a", "chunks": []},
        "document:5": {"feed": "MOEL_LAWMAKING", "content_id": 50, "document_id": 5, "source_url": "https://moel.test/5",
                       "chunks": [{"chunk_id": "c-1", "page_start": 2, "attachment_url": "https://moel.test/5.pdf"}]},
    },
    "reports": {"M5": {"primary": [{"evidence_id": "siren:a", "code": "NEWS-SI"}], "references": [], "review": []},
                "M2": {"primary": [{"evidence_id": "document:5", "code": "LAW-SH"}], "references": [], "review": []}},
}
BUNDLE = {
    "reports": {
        "M5": {"primary": [{"evidence_id": "siren:a", "title": "채광창 추락", "facts": "지붕에서 떨어졌다.",
                            "details": [{"label": "위험성평가 재검토", "text": "채광창 덮개"},
                                        {"label": "확인 담당·시점", "text": "관리감독자 · 작업 전"}],
                            "fact_citations": [{"source": "description", "quote": "채광창을 밟고 떨어져 사망"}],
                            "action_citations": []}],
               "references": [{"evidence_id": "document:5", "title": "시행령 예고", "facts": "포상금 제도",
                               "details": [], "fact_citations": [], "action_citations": [],
                               "ai_impact": {"task": "위험성평가 고도화", "reason": "신고 대상 확대"}}],
               "review": []},
        "M2": {"primary": [{"evidence_id": "document:5", "title": "시행령 예고", "facts": "포상금 제도", "details": [],
                            "fact_citations": [{"source": "c-1", "quote": "포상금 지급 대상"}], "action_citations": []}],
               "references": [], "review": []},
    },
    "analyses": {"siren:a": {"kind": "incident", "result": {
        "suspected_causes": [{"text": "덮개가 없었을 가능성", "evidence_ids": []}],
        "applicable_rules": [{"rule": "기준규칙 제44조"}], "similar_cases": [{"case": "칠곡 물류센터 추락"}],
        "trends": [{"text": "최근 30일 지붕 사고 6건"}], "history": []}}},
}


class StoreTests(unittest.TestCase):
    def test_paragraphs_keep_domain_section_ids_and_hide_assignment_fields(self):
        paragraphs = build_paragraphs(BUNDLE, PAYLOAD)

        siren = paragraphs[0]
        self.assertEqual((siren["domain"], siren["group"], siren["section"], siren["content_id"]), ("M5", "primary", "incident", 10))
        self.assertEqual([detail["label"] for detail in siren["details"]], ["위험성평가 재검토"])
        self.assertEqual((siren["accident_type"], siren["cause_object"]), ("떨어짐", "채광창"))
        self.assertEqual(siren["analysis"]["trends"], ["최근 30일 지붕 사고 6건"])
        self.assertEqual(paragraphs[1]["ai_impact"], {"task": "위험성평가 고도화", "reason": "신고 대상 확대"})
        self.assertEqual(paragraphs[2]["section"], "law")
        self.assertEqual(siren["kind"], "SECTION")
        self.assertEqual(siren["imageContentId"], 10)
        self.assertIn("위험성평가 재검토 — 채광창 덮개", siren["body"])
        self.assertEqual(paragraphs[2]["citations"][0]["chunk_id"], "c-1")

    def test_citations_are_listed_once_per_content(self):
        rows = _citation_rows(BUNDLE, PAYLOAD)

        self.assertEqual([(row["content_id"], row["chunk_id"]) for row in rows], [(10, None), (50, "c-1")])
        self.assertEqual(rows[1]["page_number"], 2)
        self.assertEqual(rows[1]["source_url_snapshot"], "https://moel.test/5.pdf")

    def test_unlinked_content_keeps_paragraph_and_omits_citation_table_row(self):
        from copy import deepcopy

        payload = deepcopy(PAYLOAD)
        payload["evidence"]["document:5"]["content_id"] = None

        self.assertEqual([row["content_id"] for row in _citation_rows(BUNDLE, payload)], [10])
        self.assertEqual(build_paragraphs(BUNDLE, payload)[2]["citations"][0]["chunk_id"], "c-1")

    def test_assignments_record_role_and_reason_without_review_candidates(self):
        self.assertEqual(_assignments(BUNDLE, PAYLOAD), [
            (10, "M5", "PRIMARY", "배정 규칙 NEWS-SI"),
            (50, "M5", "REF", "AI 판단: 위험성평가 고도화 — 신고 대상 확대"),
            (50, "M2", "PRIMARY", "배정 규칙 LAW-SH"),
        ])

    def test_siren_signal_reference_keeps_the_signal_sentence_as_its_reason(self):
        record = {**PAYLOAD["evidence"]["siren:a"], "routing_signals": [
            {"domain": "M3", "signal": "하청·협력업체 노동자 사고", "source": "관련 기사 document:7",
             "quote": "하청업체 소속 노동자가 떨어졌다."}]}
        payload = {"evidence": {"siren:a": record},
                   "reports": {"M3": {"primary": [], "references": [{"evidence_id": "siren:a", "code": "LAW-DO"}], "review": []}}}
        bundle = {"reports": {"M3": {"primary": [], "references": [{"evidence_id": "siren:a"}], "review": []}}}

        self.assertEqual(_assignments(bundle, payload),
                         [(10, "M3", "REF", "사고 신호: 하청·협력업체 노동자 사고 — 하청업체 소속 노동자가 떨어졌다.")])

    def test_analysis_summary_keeps_only_history_relevant_fields(self):
        summary = analysis_summary(BUNDLE["analyses"]["siren:a"])

        self.assertEqual(summary, {"kind": "incident", "causes": ["덮개가 없었을 가능성"], "rules": ["기준규칙 제44조"],
                                   "similar": ["칠곡 물류센터 추락"], "trends": ["최근 30일 지붕 사고 6건"], "history": []})
        self.assertIsNone(analysis_summary(None))


if __name__ == "__main__":
    unittest.main()
