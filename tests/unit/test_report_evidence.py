import unittest
from datetime import date, time
from unittest.mock import MagicMock

from app.reports.evidence import (
    _assign, _match_routes, _matched_standalone_news, _news_excerpt, _read_standalone_sources, _selection,
    _support_for, load_routing,
)


class ReportEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.rules = load_routing()["rules"]

    def test_generic_job_training_is_not_emergency_response(self):
        source = {"feed": "MOEL_PRESS", "title": "직업훈련 우수사례 수상"}

        self.assertEqual(_match_routes(source, self.rules), ([], []))

    def test_all_domains_preserve_the_report_fields_and_define_work_specific_guidance(self):
        config = load_routing()
        self.assertEqual(list(config["report_fields"]), ["facts", "action", "evidence"])
        self.assertTrue(all(config["writing_policy"].get(field) for field in ("selection", "impact", "action")))
        self.assertEqual([rule["code"] for rule in config["priority_policy"]["order"]], ["before_work", "due_soon", "operational_change"])
        self.assertEqual(set(config["domains"]), {f"M{number}" for number in range(1, 8)})

        for domain, spec in config["domains"].items():
            with self.subTest(domain=domain):
                self.assertTrue(all(spec["writing_guidance"].get(field) for field in ("impact", "action", "review")))

    def test_notice_details_need_two_keywords_to_leave_a_subject_for_review(self):
        source = {
            "feed": "MOEL_LAWMAKING", "title": "근로감독관 집무규정(산업안전보건) 행정예고",
            "major_changes": "중대재해 수사에 관한 의견 요청 근거 마련",
        }
        codes, matches = _match_routes(source, self.rules)
        self.assertEqual(codes, ["GOV-PO"])
        self.assertEqual([match["code"] for match in matches], ["GOV-PO"])

        source["major_changes"] += ", 중대재해 대응 절차 정비"
        codes, matches = _match_routes(source, self.rules)
        reports = {"M5": {"primary": [], "references": [], "review": []}}

        _assign(reports, "document:1", self.rules, codes, matches)

        self.assertEqual(codes, ["GOV-PO"])
        # 정부 정책·감독(GOV-PO)은 '관련 업무 담당자'를 참조로 붙이므로 검토 후보가 아니라 참조가 됩니다.
        self.assertEqual(reports["M5"]["review"], [])
        self.assertEqual(reports["M5"]["references"], [{"evidence_id": "document:1", "code": "LAW-CS"}])

    def test_safety_law_amendment_goes_to_m2_and_to_the_subject_in_its_details(self):
        source = {"feed": "MOEL_LAWMAKING", "title": "「산업안전보건법 시행규칙」 일부개정령(안) 입법예고"}
        self.assertEqual(_match_routes(source, self.rules)[0], ["LAW-SH"])

        source["major_changes"] = "위험성평가 절차를 보완하고 유해·위험요인 기록 기준을 정비"
        codes, matches = _match_routes(source, self.rules)
        reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M2", "M5", "M6")}

        _assign(reports, "document:2", self.rules, codes, matches)

        self.assertEqual(codes, ["LAW-SH", "LAW-RA"])
        self.assertEqual([item["code"] for item in reports["M2"]["primary"]], ["LAW-SH"])
        self.assertEqual([item["code"] for item in reports["M5"]["primary"]], ["LAW-RA"])
        self.assertEqual([item["code"] for item in reports["M6"]["references"]], ["LAW-RA"])

    def test_added_subject_keywords_route_previously_unclassified_titles(self):
        cases = {
            "(참고) 산업안전보건본부장, 대불산단 불시점검": "GOV-PO",
            "「작업시간대 조정 집중 지도」 한파 대비 노동자 건강보호 대책 추진": "LAW-HL",
            "\"현장이 원하는 걸 물었다\" 종사자 설문 통해 「현장 안전 핸드북」 제작·배포": "EDU-SH",
            "산업재해예방시설자금 융자금 지원사업 및 클린사업장 조성지원사업 운영규정 일부 개정": "LAW-BU",
            "2026년 안전보건 우수사례 경진대회 시상": "GRP-SHE",
        }

        for title, code in cases.items():
            with self.subTest(title=title):
                self.assertEqual(_match_routes({"feed": "MOEL_PRESS", "title": title}, self.rules)[0], [code])

        for title in ("(2026년 사업주훈련 우수사례 경진대회) 대상 수상", "청년 노동자의 장시간 노동 기획감독 실시",
                      "산업안전보건업무 수수료 일부개정안 행정예고"):
            with self.subTest(title=title):
                self.assertEqual(_match_routes({"feed": "MOEL_PRESS", "title": title}, self.rules), ([], []))

    def test_siren_goes_to_m5_as_primary_and_m6_as_reference(self):
        source = {"feed": "KOSHA_SIRENS", "description": "작업자가 사다리에서 떨어져 사망했다."}
        codes, matches = _match_routes(source, self.rules)
        reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M5", "M6")}

        _assign(reports, "siren:1", self.rules, codes, matches)

        self.assertEqual(codes, ["NEWS-SI"])
        self.assertEqual([item["code"] for item in reports["M5"]["primary"]], ["NEWS-SI"])
        self.assertEqual(reports["M6"]["primary"], [])
        self.assertEqual([item["code"] for item in reports["M6"]["references"]], ["NEWS-SI"])

    def test_standalone_news_is_dropped_when_the_same_accident_has_a_published_siren(self):
        def news(title, municipality, kind):
            facts = {"accident_date": "2026-11-11", "province": "충남", "municipality": municipality, "kind": kind,
                     "severity": "사망", "evidence": "공장에서 근로자가 숨졌다.", "locality": None}
            return {"feed": "NAVER_NEWS", "title": title, "accident_date": date(2026, 11, 11), "accident_news": facts}

        cur = MagicMock()
        cur.fetchall.side_effect = [
            [news("한솔제지 또 사망사고", "서천군", "끼임"), news("논산 공장 사망", "논산시", "끼임")],
            [{"accident_date": date(2026, 11, 11), "region": "충남 서천군", "kind": "부딪힘"}],
        ]

        rows = _read_standalone_sources(cur, date(2026, 11, 12), date(2026, 11, 12))

        self.assertEqual([row["title"] for row in rows], ["논산 공장 사망"])
        self.assertNotIn("accident_news", rows[0])
        self.assertEqual(cur.execute.call_args.args[1][0], date(2026, 11, 12))

    def test_roundup_articles_are_not_listed_as_standalone_accidents(self):
        cur = MagicMock()
        cur.fetchall.return_value = [{"feed": "NAVER_NEWS", "title": "11월 12일 오늘의 안전 상황",
                                      "accident_date": date(2026, 11, 11), "accident_news": {}}]

        self.assertEqual(_read_standalone_sources(cur, date(2026, 11, 12), date(2026, 11, 12)), [])
        self.assertEqual(cur.execute.call_count, 1)

    def test_standalone_news_of_the_same_accident_joins_the_siren_as_related_news(self):
        facts = {"accident_date": "2026-11-11", "province": "충남", "municipality": "서천군", "kind": "끼임",
                 "severity": "사망", "evidence": "장항공장에서 종이롤에 끼여 숨졌다.", "locality": None}
        cur = MagicMock()
        cur.fetchall.return_value = [
            {"feed": "NAVER_NEWS", "document_id": 7, "title": "장항공장서 협력사 직원 종이롤에 끼여 숨져",
             "source_url": "https://news.test/7", "content_id": 70, "accident_news": facts},
            {"feed": "NAVER_NEWS", "document_id": 8, "title": "11월 12일 오늘의 안전 상황",
             "source_url": "https://news.test/8", "content_id": 80, "accident_news": facts},
            {"feed": "NAVER_NEWS", "document_id": 9, "title": "논산 공장 사망", "source_url": "https://news.test/9",
             "content_id": 90, "accident_news": {**facts, "municipality": "논산시"}},
        ]
        sirens = [{"content_id": 1, "accident_date": date(2026, 11, 10), "region": "충남 서천군", "accident_type": "부딪힘"}]

        matched = _matched_standalone_news(cur, sirens)

        # 사고일 ±1일·같은 시군구·비슷한 유형(끼임↔부딪힘)인 단일 사고 기사만 붙고, 종합 기사와 다른 지역 기사는 빠집니다.
        self.assertEqual(matched, {1: [{"relation_type": "RELATED_NEWS", "document_id": 7,
                                        "title": "장항공장서 협력사 직원 종이롤에 끼여 숨져",
                                        "source_url": "https://news.test/7", "feed": "NAVER_NEWS"}]})

    def test_standalone_accident_news_goes_to_m6_and_m5(self):
        source = {"feed": "NAVER_NEWS", "title": "물류창고 작업자가 지게차에 치여 숨져"}
        codes, matches = _match_routes(source, self.rules)
        reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M5", "M6")}

        _assign(reports, "document:4", self.rules, codes, matches)

        self.assertEqual([item["code"] for item in reports["M6"]["primary"]], ["NEWS-AC"])
        self.assertEqual([item["code"] for item in reports["M5"]["references"]], ["NEWS-AC"])

    def test_policy_and_accident_rules_add_related_work_owners_as_references(self):
        source = {"feed": "MOEL_PRESS", "title": "(참고) 대불산단 불시점검",
                  "body_text": "협력사 작업장에서 안전모와 안전대 미착용이 확인됐다."}
        codes, matches = _match_routes(source, self.rules)
        reports = {domain: {"primary": [], "references": [], "review": []} for domain in ("M2", "M3", "M5")}

        _assign(reports, "document:3", self.rules, codes, matches)

        self.assertEqual(codes, ["GOV-PO"])
        self.assertEqual([item["code"] for item in reports["M2"]["primary"]], ["GOV-PO"])
        self.assertEqual([item["code"] for item in reports["M3"]["references"]], ["LAW-PPE"])
        self.assertEqual(reports["M5"]["review"], [])

        source["body_text"] = "협력사 작업장에서 안전모 미착용이 확인됐다."
        self.assertEqual([m for m in _match_routes(source, self.rules)[1] if m["basis"] == "related_work"], [])

        siren = {"feed": "KOSHA_SIRENS", "description": "안전모와 안전대를 착용하지 않은 채 작업했다."}
        self.assertEqual([m for m in _match_routes(siren, self.rules)[1] if m["basis"] == "related_work"], [])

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
