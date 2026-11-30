import unittest
from datetime import date
from html import escape
from unittest.mock import MagicMock

from app.reports.drafting import generate_daily_reports
from app.reports.home_summary import briefing_items, home_summary, load_home_summary
from app.reports.render import render_index
from app.reports.store import build_paragraphs, unassigned_paragraphs
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client
from tests.unit.test_report_sections import shared_bundle


def block(key, feed, title, facts, *, group="primary", domain="M6", published="2026-11-28", accident_date=None):
    return {"kind": "SECTION", "evidence_id": key, "feed": feed, "group": group, "domain": domain, "title": title,
            "facts": facts, "published_date": published, "accident_date": accident_date, "content_id": 1}


class HomeSummaryTests(unittest.TestCase):
    def test_items_match_the_company_briefing_titles_and_sentences(self):
        bundle = shared_bundle()  # 같은 사이렌이 M6 주 담당, M5 참조로 배정돼 있습니다.
        blocks = build_paragraphs(bundle, bundle)
        target = date.fromisoformat(bundle["period"]["end"])
        markup = render_index(bundle)
        items = briefing_items(blocks, target)

        self.assertEqual(len(items), 1)
        self.assertIn(escape(items[0]["title"]), markup)
        self.assertIn(escape(items[0]["summary"]), markup)
        self.assertNotIn("참조용 제목", items[0]["title"])
        self.assertEqual(items[0]["siren_id"], "example")

    def test_unassigned_news_in_the_briefing_is_included(self):
        payload = evidence_payload()
        base = payload["evidence"][INCIDENT]

        for index in range(3):
            payload["evidence"][f"siren:new-{index}"] = {**base, "title": f"미배정 사고 {index}", "content_id": 100 + index,
                                                         "description": f"작업자가 떨어져 사망. 사례 {index}"}

        bundle = generate_daily_reports(payload, client=model_client(ENTRY))
        blocks = build_paragraphs(bundle, payload) + unassigned_paragraphs(bundle, payload)
        markup = render_index(bundle)
        items = briefing_items(blocks, date.fromisoformat(bundle["period"]["end"]))

        self.assertEqual(len(items), 4)  # 배정된 사이렌 1건 + 미배정 3건, 브리핑의 '사이렌 4건'과 같습니다.
        self.assertIn('id="siren-title">사이렌 <span>4건</span>', markup)

        for item in items:
            self.assertIn(f">{escape(item['title'])}</a></h3>", markup)
            self.assertIn(escape(item["summary"]), markup)

        # 미배정 블록은 분야별 항목 조회(주 담당·참조)와 백엔드 리포트 상세(LEAD·SECTION·OTHER)에 섞이지 않습니다.
        unassigned = unassigned_paragraphs(bundle, payload)
        self.assertEqual({(block["kind"], block["group"]) for block in unassigned}, {("BRIEFING_ITEM", "unassigned")})
        # reports.json 근거에는 content_id가 없어도 원본 근거의 값으로 소식 상세에 이동할 수 있습니다.
        self.assertNotIn("content_id", bundle["evidence"]["siren:new-0"])
        self.assertEqual(sorted(block["content_id"] for block in unassigned), [100, 101, 102])

    def test_long_and_file_name_siren_titles_match_the_briefing(self):
        description = ("'26년 11월 12일(목) 10:12경 부산 부산진구 소재 대학교 내에서 "
                       "재해자가 펌프실 옥상 낙엽 청소를 위해 이동 중 옥상 단부로 떨어져 사망.")
        expected = "펌프실 옥상 낙엽 청소 중 추락 사고"

        for case in ("file_name", "draft_failed"):
            with self.subTest(case=case):
                bundle = shared_bundle()
                key = bundle["reports"]["M6"]["primary"][0]["evidence_id"]
                bundle["evidence"][key].update(description=description, accident_type="떨어짐")
                item = bundle["reports"]["M6"]["primary"][0]

                if case == "file_name":
                    item["title"] = "(261113)중대재해 발생 알림(1)_기타001"
                else:  # 초안이 실패하면 제목·본문이 원문 사고 설명으로 대체됩니다.
                    item["title"] = item["facts"] = description

                blocks = build_paragraphs(bundle, bundle)
                target = date.fromisoformat(bundle["period"]["end"])

                self.assertIn(f">{expected}</a></h3>", render_index(bundle))
                self.assertEqual(briefing_items(blocks, target)[0]["title"], expected)

                if case == "draft_failed":
                    # 원문 사고 설명을 저장하기 전에 적재된 본문도 같은 제목이 됩니다.
                    legacy = [{key: value for key, value in block.items() if key != "description"} for block in blocks]
                    self.assertEqual(briefing_items(legacy, target)[0]["title"], expected)

    def test_selected_date_counts_the_previous_day_without_a_saved_block(self):
        blocks = [
            {"kind": "LEAD", "text": "먼저 확인"},
            block("siren:a", "KOSHA_SIRENS", "지게차 부딪힘 사고", "작업자가 지게차에 부딪혀 다쳤다."),
            block("siren:b", "KOSHA_SIRENS", "비계 떨어짐 사고", "작업자가 비계에서 떨어져 사망."),
            block("siren:b", "KOSHA_SIRENS", "참조 제목", "참조 문장.", group="references", domain="M5"),
            block("document:1", "MOEL_LAWMAKING", "집무규정 행정예고", "규정을 정비하는 개정안을 예고했다."),
            block("document:2", "MOEL_PRESS", "합동 감독 결과 발표", "감독 결과를 발표했다."),
            block("document:3", "MOEL_PRESS", "어제 보도자료", "전날 게시된 자료다.", published="2026-11-27"),
        ]
        result = home_summary(date(2026, 11, 29), {"report_id": 7, "blocks": blocks})

        self.assertEqual((result["status"], result["target_date"], result["total"]), ("ready", "2026-11-28", 4))
        # 도넛·범례는 소식이 없는 섹션도 0건으로 싣습니다. 배치 블록이 없는 이전 적재분은 이슈를 비웁니다.
        self.assertEqual(result["counts"], [
            {"key": "news", "label": "중대재해 뉴스", "count": 0}, {"key": "siren", "label": "사이렌", "count": 2},
            {"key": "law", "label": "법령", "count": 1}, {"key": "moel", "label": "고용노동부 소식", "count": 1},
        ])
        self.assertEqual((result["issues"], result["generated"]), ([], False))

    def test_saved_block_is_the_screen_value(self):
        saved = {"kind": "HOME_SUMMARY", "version": 2, "target_date": "2026-11-28", "total": 3,
                 "counts": [{"key": "siren", "label": "사이렌", "count": 3}],
                 "issues": [{"rank": 1, "type": "accident", "title": "추락 사고"}], "generated": True, "model": "m"}
        old = {**saved, "version": None, "target_date": "2026-11-28", "total": 99}
        result = home_summary(date(2026, 11, 29), {"report_id": 1, "blocks": [old, saved]})

        self.assertEqual((result["total"], result["issues"], result["generated"]), (3, saved["issues"], True))

    def test_long_first_sentence_is_shortened_instead_of_left_blank(self):
        long_sentence = "개정안은 " + "사업주가 지켜야 할 안전보건 조치와 서식, 위임 규정을 정비하고 " * 8 + "행정예고했다."
        blocks = [block("document:1", "MOEL_LAWMAKING", "집무규정 행정예고", long_sentence)]
        summary = briefing_items(blocks, date(2026, 11, 28))[0]["summary"]

        self.assertGreater(len(long_sentence), 240)  # 브리핑은 이 문장을 싣지 않습니다.
        self.assertTrue(summary.startswith("개정안은 사업주가"))
        self.assertTrue(summary.endswith("…"))
        self.assertLessEqual(len(summary), 120)

    def test_missing_daily_report_is_preparing(self):
        connection = MagicMock()
        connection.execute.return_value.fetchone.return_value = None
        result = load_home_summary(connection, date(2026, 11, 29))

        self.assertEqual((result["status"], result["report_id"], result["issues"]), ("preparing", None, []))
        self.assertEqual((result["date"], result["target_date"]), ("2026-11-29", "2026-11-28"))
        self.assertEqual([section["count"] for section in result["counts"]], [0, 0, 0, 0])
        self.assertEqual(connection.execute.call_args.args[1], (date(2026, 11, 29),))


if __name__ == "__main__":
    unittest.main()
