import unittest

from app.reports.home.sections import GeneratedSections, section_sources, short_place, validate_sections


class HomeSectionTests(unittest.TestCase):
    def test_single_accident_uses_body_and_requires_outcome(self):
        items = section_sources({
            "document:1": {"feed": "NAVER_NEWS", "published_date": "2026-11-17", "content_id": 11,
                           "title": "공사현장 끼임 사고",
                           "body_excerpt": "장비 해체 중 작업자가 끼였습니다. 나흘 뒤 숨졌습니다."},
            "document:2": {"feed": "NAVER_NEWS", "published_date": "2026-11-16", "content_id": 12},
        }, "2026-11-17")
        self.assertEqual(len(items[0]["items"]), 1)
        self.assertIn("나흘 뒤 숨졌습니다", items[0]["items"][0]["body"])
        missing = GeneratedSections(sections=[{"key": "news", "summary": "장비 해체 중 작업자가 끼였습니다.",
                                               "evidence_ids": ["document:1"]}])
        with self.assertRaisesRegex(ValueError, "사망·부상 결과"):
            validate_sections(missing, items)

        complete = GeneratedSections(sections=[{"key": "news", "summary": "장비 해체 중 끼인 작업자가 나흘 뒤 숨졌습니다.",
                                                "evidence_ids": ["document:1"]}])
        self.assertEqual(validate_sections(complete, items), [
            {"key": "news", "count": 1, "summary": "장비 해체 중 끼인 작업자가 나흘 뒤 숨졌습니다.",
             "evidence_ids": ["document:1"], "content_ids": [11]},
        ])

    def test_single_accident_keeps_confirmed_injuries(self):
        items = section_sources({
            "siren:1": {"feed": "KOSHA_SIRENS", "published_date": "2026-11-17",
                        "description": "저장탱크 작업 중 1명 사망, 1명 부상."},
        }, "2026-11-17")
        incomplete = GeneratedSections(sections=[{"key": "siren", "summary": "저장탱크 작업 중 1명이 숨졌습니다.",
                                                  "evidence_ids": ["siren:1"]}])
        with self.assertRaisesRegex(ValueError, "사망·부상 결과"):
            validate_sections(incomplete, items)

    def test_unassigned_press_and_legal_details_are_included(self):
        items = section_sources({
            "document:1": {"feed": "MOEL_PRESS", "published_date": "2026-11-17", "suggested_routes": [],
                           "body_excerpt": "보도자료 본문"},
            "document:2": {"feed": "MOEL_LAWMAKING", "published_date": "2026-11-17",
                           "major_changes": "주요 개정 내용",
                           "chunks": [{"excerpt": "첨부 원문"}]},
        }, "2026-11-17")
        self.assertEqual([group["key"] for group in items], ["law", "moel"])
        self.assertEqual(items[0]["items"][0]["body"], "주요 개정 내용\n첨부 원문")

    def test_only_briefed_news_is_summarized_when_the_batch_passes_the_briefing(self):
        evidence = {
            "document:1": {"feed": "MOEL_PRESS", "published_date": "2026-11-09", "title": "합동 감독 결과"},
            "document:2": {"feed": "MOEL_PRESS", "published_date": "2026-11-09", "title": "일자리 어워드 수상"},
        }
        # 배치는 전사 브리핑에 실린 소식(홈 도넛과 같은 기준)만 넘겨, 안전보건과 무관한 보도자료가 섞이지 않게 합니다.
        items = section_sources(evidence, "2026-11-09", {"document:1"})
        self.assertEqual([item["evidence_id"] for item in items[0]["items"]], ["document:1"])
        self.assertEqual(len(section_sources(evidence, "2026-11-09")[0]["items"]), 2)

    def test_short_press_years_count_as_four_digit_years(self):
        from app.reports.daily.drafting import source_numbers

        numbers = source_numbers("한파 안전 대책기간(’26.11.15.~’27.3.15.) 운영")
        self.assertTrue({"2026", "2027", "11", "15", "3"} <= numbers)
        self.assertNotIn("2015", source_numbers("감독 대상 15.3%"))

    def test_evidence_ids_written_inside_the_summary_are_removed(self):
        items = section_sources({
            "document:2819": {"feed": "NAVER_NEWS", "published_date": "2026-11-13", "content_id": 5,
                              "title": "용인 현장 8m 추락", "body_excerpt": "노동자가 8m 아래로 추락해 숨졌다."},
        }, "2026-11-13")
        written = GeneratedSections(sections=[{"key": "news", "summary": "노동자가 8m 아래로 추락해 숨졌습니다(document:2819).",
                                               "evidence_ids": ["document:2819"]}])
        self.assertEqual(validate_sections(written, items)[0]["summary"], "노동자가 8m 아래로 추락해 숨졌습니다.")

    def test_accident_place_is_shortened_like_the_screen_example(self):
        self.assertEqual([short_place(region) for region in ("경기 양주시", "전남광주 북구", "서울 마포구", "충북 영동군", "", None)],
                         ["양주", "광주", "마포", "영동", None, None])

