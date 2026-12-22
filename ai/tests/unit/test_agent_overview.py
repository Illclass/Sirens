"""에이전트 모드 통계 분석(카드·설명 대상·건수/규모 분해·기사 근거·요약 작성)을 확인합니다."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from unittest.mock import patch

from app.reports.agent import overview as agent_overview
from app.reports.agent.overview import (OverviewAnalysis, _decomposition, _notable_draft, build_overview, explain_targets,
                                        flow_evidence, load_news, outlook_evidence, overview_data, prepare_evidence)
from app.reports.agent.statistics import build_statistics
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
    def test_data_bundle_carries_everything_charts_need(self):
        data = overview_data(build_statistics(dataset()), date(2026, 12, 1))

        self.assertEqual(data["upcoming_quarter"], {"quarter": 1, "months": "1~3월"})
        self.assertEqual(data["overall"]["year_to_date"]["current"], 120)
        self.assertEqual(data["overall"]["quarter_change"]["previous"], 40)
        self.assertEqual(set(data["accident_types"]), {"all", "construction", "manufacturing", "other"})
        self.assertIn("rising", data["rankings"]["accident_types"])

    def test_flow_and_outlook_evidence_explain_rather_than_restate(self):
        rows = rows_with_big_fire() + cumulative("떨어짐", {2025: [20, 25, 30, 25], 2026: [10, 15, 20]}, scope="construction")
        statistics = build_statistics(rows)

        flow = flow_evidence(statistics).text
        outlook = outlook_evidence(statistics).text

        # 전체는 줄었고(−30명), 가장 큰 기여는 떨어짐 감소, 화재는 반대로 늘었습니다.
        self.assertIn("가장 큰 기여:", flow)
        self.assertIn("사고 1건당 사망 1.0명→1.0명: 사고 1건당 사망은 그대로여서 사고 자체가 줄었습니다.", flow)
        self.assertIn("초안: 올해 사고사망 감소(-30명)의 대부분은 건설업 떨어짐(-30명)에서 나왔고", flow)
        self.assertIn("초안: 예년 비율이면 4분기에", outlook)
        self.assertIn("4분기(10~12월)부터 연말까지", outlook)
        self.assertIn("사고 1건당 사망이 가장 큰 유형은", outlook)

    def test_notable_draft_matches_the_decomposition(self):
        same_count = {"label": "화재·폭발·파열", "change": {"previous": 9, "current": 15, "change": 6},
                      "decomposition": {"accidents_before": 9, "accidents_now": 9, "per_before": 1.0, "per_now": 1.67,
                                        "driver": "규모"}}
        both = {"label": "끼임", "change": {"previous": 20, "current": 30, "change": 10},
                "decomposition": {"accidents_before": 16, "accidents_now": 20, "per_before": 1.25, "per_now": 1.5,
                                  "driver": "건수와 규모"}}

        self.assertEqual(_notable_draft(same_count), "화재·폭발·파열은 사고 수는 9건으로 같은데 사망이 9명에서 15명으로 늘었습니다.")
        self.assertEqual(_notable_draft(both), "끼임은 사고가 16건에서 20건으로 늘고, 사고 1건당 사망도 1.25명에서 1.5명으로 "
                                               "늘어 사망이 20명에서 30명으로 늘었습니다.")
        self.assertNotIn("사고 1건당 사망은 같고", _notable_draft(both))

    def test_outlook_draft_covers_the_rest_of_the_year_for_early_quarters(self):
        rows = [row for row in rows_with_big_fire()
                if not (row["period_end"].year == 2026 and row["period_end"].month == 9)]

        outlook = outlook_evidence(build_statistics(rows)).text

        self.assertIn("초안: 예년 비율이면 3분기부터 연말까지", outlook)
        self.assertNotIn("3분기에", outlook)

    def test_flow_needs_this_years_total(self):
        statistics = build_statistics(rows_with_big_fire())
        statistics["overall"]["year_to_date"] = None

        with self.assertRaises(ValueError):
            flow_evidence(statistics)

    def test_prepare_counts_only_sirens_of_the_chosen_industry_scope(self):
        statistics = {
            "basis": {"year": 2026, "quarter": 3},
            "accident_types": {
                "all": [{"name": "떨어짐", "seasonality": {"shares": [30.0, 25.0, 25.0, 20.0]}}],
                "construction": [], "manufacturing": [],
                "other": [{"name": "떨어짐", "year_to_date": {"current": 10, "previous": 5, "change": 5, "rate": None}}],
            },
        }
        sirens = [{"industry": "건설업", "description": "비계에서 떨어져"}, {"industry": "제조업", "description": "사다리에서 떨어져"},
                  {"industry": "도소매업", "description": "사다리에서 떨어져"}, {"industry": None, "description": "비계에서 떨어져"}]

        with patch.object(agent_overview, "load_type_sirens", return_value=sirens):
            found = {item.evidence_id: item.text for item in prepare_evidence(MagicMock(), statistics, date(2026, 12, 1))}

        # 그 밖의 업종 사이렌만(도소매업 1건) 세고, 건설·제조·업종 미상은 섞지 않습니다.
        self.assertIn("그 밖의 업종 떨어짐 사고 1건 · 작업별: 사다리 1건", found["prepare:sirens"])
        self.assertIn("사다리 작업 점검이 우선입니다", found["prepare"])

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

    def test_build_overview_returns_data_and_four_analyses(self):
        statistics = build_statistics(rows_with_big_fire())
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = []
        analysis = OverviewAnalysis.model_validate({
            "flow": [{"text": "올해 사고사망 감소(-30명)는 떨어짐 사고 자체가 줄어든 결과입니다.", "evidence_ids": ["flow"]}],
            "notable": [{"category": "화재·폭발·파열", "text": "사고 1건당 사망이 늘어 한 번에 여러 명이 숨졌습니다.",
                         "evidence_ids": ["target:1"]}],
            "prepare": [], "outlook": [], "gaps": []})
        client = MagicMock()
        client.chat.completions.parse.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(parsed=analysis))])

        overview = build_overview(connection, statistics, date(2026, 12, 1), client=client, model="gpt-test")

        self.assertEqual(overview["dropped"], [])
        self.assertEqual(overview["analysis"]["notable"][0]["category"], "화재·폭발·파열")
        self.assertIn("overall", overview["data"])
        self.assertEqual(sorted(overview["evidence"]), ["flow", "target:1"])


class AnalysisCheckTests(unittest.TestCase):
    def check(self, field, text):
        from app.agents.evidence import Trace
        from app.reports.agent.overview import Finding, _analysis_check

        return _analysis_check(field, Finding(text=text, evidence_ids=["flow"]), Trace(evidence={}))

    def test_vague_words_advice_and_restating_are_rejected(self):
        self.assertIn("정도를 흐리는", self.check("flow", "전체 감소는 건설업 떨어짐이 주도했습니다."))
        self.assertIn("당부 문장", self.check("outlook", "담당자는 화재 위험을 살펴야 합니다."))
        self.assertIn("다시 읽고", self.check("notable", "화재 사고사망은 38명으로 전년 같은 기간보다 12명 늘었습니다."))
        self.assertIn("한 문장", self.check("prepare", "1~3월은 무너짐이 몰립니다. 담당자는 점검해야 합니다."))
        self.assertIsNone(self.check("prepare", "1~3월은 무너짐 사망이 몰리는 시기이고 올해 늘어, 굴착 작업 점검이 우선입니다."))


if __name__ == "__main__":
    unittest.main()
