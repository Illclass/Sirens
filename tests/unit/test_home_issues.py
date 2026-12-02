import unittest
from datetime import date

from app.reports.daily.evidence import VERDICT_FEED
from app.reports.home.issues import (
    accident_candidates,
    casualties,
    deadline_candidates,
    penalty,
    penalty_candidates,
    select_issues,
    verdict_severity,
    won,
)

TARGET = date(2026, 11, 28)


def item(key, text, section="siren", accident_date=None):
    return {"section": section, "evidence_id": key, "content_id": 1, "siren_id": None, "source_url": "u",
            "title": text, "summary": text, "text": text, "accident_date": accident_date}


def verdict(key, stage, *outcomes, casualties_text="1명 사망", published="2026-11-28"):
    return key, {"feed": VERDICT_FEED, "published_date": published, "title": f"{key} 판결", "content_id": 5,
                 "source_url": "v", "body_excerpt": "판결 기사 요약.",
                 "verdict_news": {"stage": stage, "defendants": [{"role": "대표", "outcome": value} for value in outcomes],
                                  "accidents": [{"casualties": casualties_text}]}}


class CasualtyTests(unittest.TestCase):
    def test_counts_are_read_from_the_stored_phrases(self):
        cases = {
            "1명 사망, 1명 부상": (1, 1), "사망 6명": (6, 0), "작업자 2명이 추락하여 사망": (2, 0), "50대 작업자 2명 차량 사이 끼여 숨져": (2, 0),
            "근로자 14명 사망, 58명 상해": (14, 58), "근로자 1명이 숨지고 3명이 크게 다쳤다": (1, 3),
            "노동자 사망": (1, 0), "작업자가 지게차에 부딪혀 다쳤다.": (0, 0), "두 명이 숨졌다": (2, 0),
            # 다른 사고를 합친 통계 숫자는 이 사고의 피해가 아닙니다.
            "올해 건설현장 사망자 120명 중 1명 사망": (1, 0),
            # 함께 있던 사람 수, 앞 사람의 부상 인원, 0명 표기는 사망 인원이 아닙니다.
            "동료 2명과 작업 중 떨어져 사망": (1, 0), "작업자 2명이 다치고 한 명이 숨져": (1, 2),
            "사망 0명, 부상 2명": (0, 2),
        }

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(casualties(text), expected)


class PenaltyTests(unittest.TestCase):
    def test_fine_amounts(self):
        cases = {"2억5000만": 250_000_000, "2억5천만": 250_000_000, "1억 5천만": 150_000_000, "1천500만": 15_000_000,
                 "2,000만": 20_000_000, "20억": 2_000_000_000, "100만": 1_000_000}

        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(won(text), expected)

    def test_outcomes(self):
        self.assertEqual(penalty("징역 2년에 집행유예 3년과 벌금 100만 원"),
                         {"rank": 2, "kind": "징역", "months": 24, "probation": 36, "fine": 1_000_000})
        self.assertEqual(penalty("징역 1년 4개월")["rank"], 3)
        self.assertEqual(penalty("징역 6월, 집행유예 1년")["probation"], 12)
        self.assertEqual(penalty("중대재해처벌법 위반 무죄, 산업안전보건법 위반 벌금 2억5천만원 확정")["fine"], 250_000_000)

        for outcome in ("무죄 확정", "징역 8년 구형", "기소", None):
            with self.subTest(outcome=outcome):
                self.assertIsNone(penalty(outcome))

    def test_tiers_and_highlights(self):
        def severity(stage, *outcomes):
            value = verdict_severity({"stage": stage, "defendants": [{"outcome": item} for item in outcomes]})
            return value and (value["tier"], value["highlight"])

        self.assertEqual(severity("상고심", "징역 4년", "징역 7년과 벌금 100만원", "벌금 8억원"), ("A", "징역 7년"))
        self.assertEqual(severity("1심", "징역 2년에 집행유예 3년"), ("B", "징역 2년·집행유예 3년"))
        self.assertEqual(severity("항소심", "벌금 1억원"), ("B", "벌금 1억 원"))
        self.assertEqual(severity("항소심", "벌금 1000만원"), ("C", "벌금 1000만 원"))
        self.assertEqual(severity("항소심", "벌금 5000원"), ("C", "벌금 5,000원"))
        self.assertEqual(severity("상고심", "징역 1년 집행유예 확정"), ("B", "징역 1년·집행유예"))
        self.assertIsNone(severity("1심", "무죄"))
        # 송치·기소·구형은 아직 처벌 결과가 없어 후보가 아닙니다.
        for stage in ("송치", "기소", "구형"):
            self.assertIsNone(severity(stage, "징역 8년"))


class SelectionTests(unittest.TestCase):
    def evidence(self, *pairs):
        return dict(pairs)

    def test_heaviest_accident_is_the_only_issue(self):
        accidents = accident_candidates([item("siren:a", "1명 사망"), item("siren:b", "작업자 3명 사망"),
                                         item("document:1", "1명 부상", section="news")])
        penalties = penalty_candidates(self.evidence(verdict("document:9", "1심", "징역 1년에 집행유예 2년")), TARGET)
        issues = select_issues(accidents, penalties, [])

        self.assertEqual([(issue["evidence_id"], issue["tier"], issue["highlight"]) for issue in issues],
                         [("siren:b", "A", "사망 3명")])

    def test_verdict_articles_in_the_news_section_are_not_accidents(self):
        verdict_item = {**item("document:9", "근로자 5명 숨지고 전 대표 기소", section="news"), "feed": VERDICT_FEED}

        self.assertEqual(accident_candidates([verdict_item]), [])

    def test_both_tier_a_show_accident_then_penalty(self):
        accidents = accident_candidates([item("siren:a", "작업자 2명 사망")])
        penalties = penalty_candidates(self.evidence(verdict("document:9", "상고심", "징역 4년")), TARGET)

        self.assertEqual([issue["type"] for issue in select_issues(accidents, penalties, [])], ["accident", "penalty"])

    def test_heavier_penalty_wins_over_a_lighter_accident(self):
        accidents = accident_candidates([item("siren:a", "1명 부상")])
        penalties = penalty_candidates(self.evidence(verdict("document:9", "1심", "징역 1년 4개월")), TARGET)

        self.assertEqual([issue["type"] for issue in select_issues(accidents, penalties, [])], ["penalty"])

    def test_same_tier_prefers_the_accident(self):
        accidents = accident_candidates([item("siren:a", "1명 사망")])
        penalties = penalty_candidates(self.evidence(verdict("document:9", "1심", "벌금 2억 원")), TARGET)

        self.assertEqual([issue["type"] for issue in select_issues(accidents, penalties, [])], ["accident"])

    def test_long_verdict_text_keeps_the_sentences(self):
        key, record = verdict("document:9", "1심", "징역 1년 4개월")
        record["body_excerpt"] = "가" * 1100  # 판결 근거 대목의 최대 길이
        issue = select_issues([], penalty_candidates({key: record}, TARGET), [])[0]

        self.assertIn("대표: 징역 1년 4개월", issue["text"])

    def test_early_stage_and_other_day_verdicts_are_not_candidates(self):
        evidence = self.evidence(verdict("document:1", "기소", "기소"), verdict("document:2", "송치", "송치"),
                                 verdict("document:3", "1심", "징역 3년", published="2026-11-27"))

        self.assertEqual(penalty_candidates(evidence, TARGET), [])

    def test_day_without_accidents_uses_the_closest_deadline_within_three_days(self):
        as_of = date(2026, 11, 29)
        evidence = {
            f"document:{days}": {"feed": "MOEL_LAWMAKING", "title": f"예고 {days}", "opinion_end_date": str(date(2026, 12, days)),
                                 "deadline_not_elapsed": True, "purpose": "개정 목적."}
            for days in (1, 2, 5)
        }
        evidence["document:elapsed"] = {**evidence["document:1"], "deadline_not_elapsed": False}
        deadlines = deadline_candidates(evidence, as_of)

        # 12월 1일은 D-2, 12월 2일은 D-3, 12월 5일은 D-6(제외)입니다.
        self.assertEqual(sorted(item["evidence_id"] for item in deadlines), ["document:1", "document:2"])
        issues = select_issues([], [], deadlines)
        self.assertEqual([(issue["type"], issue["highlight"], issue["deadline"]) for issue in issues],
                         [("deadline", "의견 마감 D-2", "2026-12-01")])
        self.assertEqual(select_issues([], [], []), [])
        # 사고가 하나라도 있으면 마감 예고로 넘어가지 않습니다.
        self.assertEqual(select_issues(accident_candidates([item("siren:a", "1명 부상")]), [], deadlines)[0]["type"],
                         "accident")


if __name__ == "__main__":
    unittest.main()
