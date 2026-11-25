import unittest
from datetime import date, time

from app.reports.evidence import _assign, _match_routes, _news_excerpt, _selection, _support_for, load_routing


class ReportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rules = load_routing()["rules"]

    def test_generic_job_training_is_not_emergency_response(self):
        source = {"feed": "MOEL_PRESS", "title": "직업훈련 우수사례 수상"}

        self.assertEqual(_match_routes(source, self.rules, []), ([], []))

    def test_all_domains_preserve_the_report_fields_and_define_work_specific_guidance(self):
        config = load_routing()
        self.assertEqual(list(config["report_fields"]), ["facts", "action", "evidence"])
        self.assertTrue(all(config["writing_policy"].get(field) for field in ("selection", "impact", "action")))
        self.assertEqual([rule["code"] for rule in config["priority_policy"]["order"]], ["before_work", "due_soon", "operational_change"])
        self.assertEqual(set(config["domains"]), {f"M{number}" for number in range(1, 8)})

        for domain, spec in config["domains"].items():
            with self.subTest(domain=domain):
                self.assertTrue(all(spec["writing_guidance"].get(field) for field in ("impact", "action", "review")))

    def test_notice_details_leave_a_subject_for_review(self):
        source = {
            "feed": "MOEL_LAWMAKING", "title": "근로감독관 집무규정(산업안전보건) 행정예고",
            "major_changes": "중대재해 수사에 관한 의견 요청 근거 마련",
        }
        codes, matches = _match_routes(source, self.rules, [])
        reports = {"M5": {"primary": [], "references": [], "review": []}}

        _assign(reports, "document:1", self.rules, codes, matches)

        self.assertEqual(codes, ["GOV-PO"])
        self.assertEqual(reports["M5"]["review"], [{"evidence_id": "document:1", "possible_codes": ["LAW-CS"]}])

    def test_siren_with_verified_news_gives_each_domain_one_primary_entry(self):
        source = {"feed": "KOSHA_SIRENS"}
        codes, matches = _match_routes(source, self.rules, [{"relation_type": "REPRESENTATIVE_NEWS"}])
        reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M5", "M6")}

        _assign(reports, "siren:1", self.rules, codes, matches)

        self.assertEqual([reports[domain]["primary"][0]["code"] for domain in reports], ["NEWS-SI", "NEWS-AC"])
        self.assertTrue(all(not report["references"] for report in reports.values()))

    def test_shared_document_does_not_cite_another_accidents_chunk(self):
        chunks = [
            {"content_id": 11, "chunk_text": "사다리"},
            {"content_id": 12, "chunk_text": "비계"},
        ]

        self.assertEqual(_support_for({"content_id": 12}, chunks, []), [{"content_id": 12, "excerpt": "비계"}])

    def test_roundup_only_supplies_the_matching_accident_to_the_report(self):
        accident = {
            "accident_date": date(2026, 11, 7), "accident_time": time(8, 55),
            "region": "전남광주 북구", "cause_object": "철판",
            "description": "철판 절단 작업 중 추락", "accident_type": "떨어짐",
        }
        body = (
            "① 11.7. 08:55경 / 전남광주 북구 월출동 / 철판 절단 작업 중 추락 "
            "② 11.7. 10:22경 / 경기 안성시 / 용접 작업 중 추락"
        )

        self.assertEqual(_news_excerpt(accident, body), "11.7. 08:55경 / 전남광주 북구 월출동 / 철판 절단 작업 중 추락")
        self.assertIsNone(_news_excerpt({**accident, "region": "경기 안성시"}, body))

    def test_inspection_report_prioritizes_equipment_findings_over_repeated_headings(self):
        source = {"content_id": 1, "feed": "MOEL_PRESS", "title": "산업안전 합동 감독 결과"}
        chunks = [{"content_id": 1, "chunk_text": "산업안전 합동 감독 결과 개요"} for _ in range(3)]
        chunks.append({"content_id": 1, "chunk_text": "주요 위반사항 두부 제조기 체인 덮개와 믹서기 방호울 미설치"})

        self.assertIn("두부 제조기 체인 덮개", _support_for(source, chunks, ["합동 감독"])[0]["excerpt"])

    def test_daily_deadline_is_separated_from_new_report_items(self):
        report_date = date(2026, 11, 25)
        previous_day = date(2026, 11, 24)
        notice = {
            "published_date": date(2026, 11, 20),
            "opinion_end_date": date(2026, 11, 26),
            "deadline_not_elapsed": True,
        }
        offsets = load_routing()["daily_deadline_days"]
        labels, remaining = _selection(notice, previous_day, previous_day, report_date, offsets)
        reports = {"M5": {"primary": [], "references": [], "review": [], "deadline_reminders": []}}

        _assign(reports, "document:1", self.rules, ["LAW-RA"], [{"code": "LAW-RA"}], reminder_days=remaining)

        self.assertEqual(labels, ["deadline_reminder"])
        self.assertEqual(reports["M5"]["primary"], [])
        self.assertEqual(reports["M5"]["deadline_reminders"][0]["days_remaining"], 1)
        notice["opinion_end_date"] = date(2026, 11, 27)
        self.assertEqual(_selection(notice, previous_day, previous_day, report_date, offsets), ([], None))
