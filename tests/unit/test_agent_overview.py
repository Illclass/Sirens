"""에이전트 모드 통계 분석(카드·설명 대상·건수/규모 분해·기사 근거·요약 작성)을 확인합니다."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports.agent_overview import (OverviewWriting, _decomposition, build_overview, explain_targets, load_news,
                                        overview_cards)
from app.reports.agent_statistics import build_statistics
from tests.unit.test_agent_statistics import cumulative, dataset


def rows_with_big_fire():
    """제조업 화재가 사고 수는 같은데 사망이 크게 늘어난(대형 사고) 통계입니다."""

    rows = dataset()
    fire = cumulative("화재·폭발·파열", {2025: [4, 4, 4, 4], 2026: [12, 4, 4]})
    fire_scope = cumulative("화재·폭발·파열", {2025: [4, 4, 4, 4], 2026: [12, 4, 4]}, scope="manufacturing")
    # 사고 건수는 해마다 분기 3건으로 같게 둡니다(2026년 1분기 사망 12명도 사고 3건에서 발생).
    for row in fire + fire_scope:
        row["accident_count"] = 3 * (row["period_end"].month // 3)
    return rows + fire + fire_scope


class OverviewTests(unittest.TestCase):
    def test_cards_cover_year_industries_rankings_season_and_severity(self):
        cards = overview_cards(build_statistics(dataset()), date(2026, 12, 1))

        self.assertIn("2026년 1~9월 전체 사고사망은 120명으로 전년 같은 기간 150명보다 30명(-20.0%) 줄었다.", cards["year"]["lines"])
        self.assertEqual(cards["season"]["title"], "다가오는 분기(1~3월)에 많아지는 유형")
        self.assertEqual([group["scope"] for group in cards["industries"]["groups"]], ["construction", "manufacturing", "other"])
        self.assertEqual(cards["rankings"]["groups"]["accident_types"]["rising"][0]["name"], "끼임")

    def test_decomposition_tells_count_driven_from_size_driven(self):
        size = _decomposition({"current": 31, "previous": 13, "change": 18,
                               "accidents": {"current": 12, "previous": 13, "change": -1}})
        count = _decomposition({"current": 41, "previous": 30, "change": 11,
                                "accidents": {"current": 41, "previous": 30, "change": 11}})

        self.assertEqual((size["driver"], size["per_before"], size["per_now"]), ("규모", 1.0, 2.58))
        self.assertEqual(count["driver"], "건수")
        self.assertIsNone(_decomposition({"current": 3, "previous": 0, "change": 3,
                                          "accidents": {"current": 3, "previous": 0, "change": 3}}))

    def test_targets_include_type_rise_with_industry_contributions_and_scope_spike(self):
        targets = explain_targets(build_statistics(rows_with_big_fire()))
        fire = next(target for target in targets if target["label"] == "화재·폭발·파열")

        self.assertEqual(fire["decomposition"]["driver"], "규모")
        self.assertEqual(fire["contributions"]["manufacturing"], 8)
        self.assertIn("제조업 화재·폭발·파열", [target["label"] for target in targets])

    def test_news_skips_past_year_and_sentencing_articles(self):
        rows = [(1, "NAVER_NEWS", date(2026, 9, 18), "대전 공장 화재 13명 송치", "14명이 숨진 화재", "u1"),
                (2, "NAVER_NEWS", date(2026, 10, 18), "아울렛 화재 소장 징역 3년", "7명이 숨진 화재", "u2"),
                (3, "NAVER_NEWS", date(2026, 10, 1), "공장 화재 수사", "지난 2022년 7명이 숨진 화재", "u3"),
                (4, "NAVER_NEWS", date(2026, 8, 31), "천안 공장 화재", "3명이 숨진 화재", "u4")]
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = rows

        found = load_news(connection, "화재", date(2026, 1, 1), date(2026, 12, 1))

        self.assertEqual([item["document_id"] for item in found], [1, 4])
        self.assertEqual(found[0]["deaths"], 14)

    def test_build_overview_writes_summary_and_reasons_from_evidence(self):
        statistics = build_statistics(rows_with_big_fire())
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = []
        writing = OverviewWriting.model_validate({
            "summary": [{"text": "2026년 1~9월 전체 사고사망은 120명이다.", "evidence_ids": ["stat:overview"]}],
            "reasons": [{"category": "화재·폭발·파열", "text": "사고 1건당 사망이 늘어 대형 사고 영향이다.",
                         "evidence_ids": ["target:1"]}],
            "gaps": []})
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=writing))])

        overview = build_overview(connection, statistics, date(2026, 12, 1), client=client, model="gpt-test")

        self.assertEqual(overview["dropped"], [])
        self.assertEqual(overview["summary"][0]["text"], "2026년 1~9월 전체 사고사망은 120명이다.")
        self.assertIn("화재·폭발·파열", overview["reasons"])
        self.assertTrue(overview["targets"][0]["lines"])
        self.assertIn("stat:overview", overview["evidence"])


if __name__ == "__main__":
    unittest.main()
