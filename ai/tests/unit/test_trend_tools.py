import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.evidence import Evidence, Trace
from app.agents.incident import Finding, _rule_check
from app.agents.tools import ToolBox, ToolContext, ToolRequest
from app.agents.trend_tools import accident_trend_tool, count_sirens, judge, law_history_tool


def counting_connection(values):
    """execute()가 부를 때마다 values의 다음 건수를 돌려주는 가짜 연결."""

    numbers = iter(values)
    connection = MagicMock()
    connection.execute.side_effect = lambda *args: SimpleNamespace(fetchone=lambda: (next(numbers),))
    return connection


class JudgeTests(unittest.TestCase):
    def test_small_samples_are_not_called_a_trend(self):
        self.assertEqual(judge(2, 0, 0), "표본 적음")
        self.assertEqual(judge(1, 0, 3), "표본 적음")

    def test_rise_fall_and_steady(self):
        self.assertEqual(judge(9, 5, 6), "증가")
        self.assertEqual(judge(3, 0, 0), "증가")
        self.assertEqual(judge(3, 6, 7), "감소")
        self.assertEqual(judge(6, 5, 7), "비슷")


class TrendToolTests(unittest.TestCase):
    def test_counts_cover_each_window_and_comparison(self):
        connection = counting_connection([9, 5, 6, 20, 18, 19])

        counts = count_sirens(connection, date(2026, 11, 17), accident_type="떨어짐")

        self.assertEqual(counts[30], {"current": 9, "previous": 5, "last_year": 6, "label": "증가",
                                      "range": "2026-10-19~2026-11-17"})
        self.assertEqual(counts[90]["label"], "비슷")
        first_call = connection.execute.call_args_list[0].args[1]
        self.assertEqual(first_call[:4], (date(2026, 10, 19), date(2026, 11, 17), "떨어짐", "떨어짐"))

    def test_trend_evidence_states_counts_and_code_judgement(self):
        context = ToolContext(connection=counting_connection([4, 1, 2, 7, 6, 8]),
                              extra={"subject": {"published_date": "2026-11-17"}})
        request = ToolRequest(tool="accident_trend", reason="", arguments_json='{"keyword": "지붕"}')

        call, found = ToolBox([accident_trend_tool()]).call(request, context, 1)

        self.assertIsNone(call.error)
        self.assertEqual(found[0].kind, "trend")
        self.assertEqual(found[0].text.splitlines()[0],
                         "최근 30일(2026-10-19~2026-11-17) 4건, 직전 30일 1건, 전년 같은 기간 2건 → 증가")

        call, _ = ToolBox([accident_trend_tool()]).call(
            ToolRequest(tool="accident_trend", reason="", arguments_json="{}"), context, 1)
        self.assertIn("하나 이상", call.error)

    def test_cutoff_prefers_report_date_and_skips_when_every_date_is_missing(self):
        connection = MagicMock()
        context = ToolContext(connection=connection, extra={"subject": {"published_date": None}})
        trend = accident_trend_tool()
        history = law_history_tool()

        self.assertEqual(trend.run(trend.arguments(keyword="지붕"), context), [])
        self.assertEqual(history.run(history.arguments(law_name="산업안전보건법"), context), [])
        connection.execute.assert_not_called()
        context.as_of = date(2026, 11, 18)
        context.extra["subject"]["published_date"] = "2026-11-12"
        self.assertEqual(context.cutoff_date(), date(2026, 11, 18))

    def test_law_history_lists_recent_documents_of_the_same_law(self):
        connection = MagicMock()
        connection.execute.return_value = SimpleNamespace(fetchall=lambda: [
            (1077, "산업안전보건법 일부개정령 공포", date(2026, 10, 27), "https://example.test/1077", "MOEL_REVISION")])
        context = ToolContext(connection=connection, extra={"subject": {"published_date": "2026-11-12", "document_id": 1185}})

        found = law_history_tool().run(law_history_tool().arguments(law_name="산업안전보건법"), context)

        self.assertEqual(found[0].text, "2026-10-27 제·개정 공포 · 산업안전보건법 일부개정령 공포")
        self.assertEqual(connection.execute.call_args.args[1][-1], 1185)


class TrendCitationTests(unittest.TestCase):
    def test_trend_and_history_need_their_own_evidence(self):
        trace = Trace(evidence={key: Evidence(evidence_id=key, kind=kind, title="", text="") for key, kind in (
            ("siren:1", "siren"), ("trend:a", "trend"), ("siren:9", "similar_siren"))})

        self.assertIn("추세", _rule_check("trends", Finding(text="", evidence_ids=["siren:1"]), trace))
        self.assertIsNone(_rule_check("trends", Finding(text="", evidence_ids=["trend:a"]), trace))
        self.assertIn("과거", _rule_check("history", Finding(text="", evidence_ids=["siren:1"]), trace))
        self.assertIsNone(_rule_check("history", Finding(text="", evidence_ids=["siren:9"]), trace))


if __name__ == "__main__":
    unittest.main()
