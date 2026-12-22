import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.history import DomainFlow, FlowInsight, domain_flow, past_paragraphs, past_reports_tool
from app.agents.tools import ToolContext


PAST = {"evidence_id": "siren:old", "domain": "M5", "group": "primary", "section": "incident", "title": "지붕 채광창 추락",
        "facts": "물류창고 지붕에서 떨어져 사망했다.", "accident_type": "떨어짐", "content_id": 9,
        "source_url": "https://kosha.test/old", "analysis": {"kind": "incident", "causes": ["덮개 미설치 추정"]}}
PAYLOAD = {"period": {"as_of": "2026-11-13"},
           "reports": {"M5": {"primary": [{"evidence_id": "siren:a"}], "references": []},
                       "M1": {"primary": [], "references": []}},
           "evidence": {"siren:a": {"title": "김해 채광창 추락", "description": "지붕 위 이동 중 채광창을 밟고 떨어져 사망",
                                    "accident_type": "떨어짐", "source_url": "https://kosha.test/a"}}}


def database(past_rows, count=5):
    """과거 리포트 조회에는 past_rows를, 사이렌 건수 조회에는 count를 돌려주는 가짜 연결."""

    connection = MagicMock()

    def execute(sql, params):
        if "jsonb_array_elements" in sql:
            return SimpleNamespace(fetchall=lambda: past_rows)
        return SimpleNamespace(fetchone=lambda: (count,))

    connection.execute.side_effect = execute
    return connection


def parsed(value):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=value))])


class PastReportTests(unittest.TestCase):
    def test_same_item_is_returned_once_from_the_latest_report(self):
        rows = [(3, date(2026, 11, 12), PAST), (2, date(2026, 11, 11), PAST), (2, date(2026, 11, 11), {**PAST, "evidence_id": "x"})]

        found = past_paragraphs(database(rows), "2026-11-13", domain="M5")

        self.assertEqual([(item["report_id"], item["paragraph"]["evidence_id"]) for item in found], [(3, "siren:old"), (2, "x")])

    def test_only_domain_items_are_searched(self):
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = []
        past_paragraphs(connection, "2026-11-13")

        # 검토 후보와 전사 브리핑 전용 미배정 소식(domain 없음)은 과거 리포트 근거로 쓰지 않습니다.
        self.assertIn("->>'group' IN ('primary', 'references')", connection.execute.call_args.args[0])

    def test_tool_evidence_points_back_to_the_source(self):
        context = ToolContext(connection=database([(3, date(2026, 11, 12), PAST)]),
                              extra={"subject": {"published_date": "2026-11-13"}})
        tool = past_reports_tool()

        found = tool.run(tool.arguments(keyword="채광창"), context)

        self.assertEqual(found[0].evidence_id, "pastreport:3:siren:old")
        self.assertEqual(found[0].kind, "past_report")
        self.assertEqual((found[0].source_url, found[0].metadata["content_id"]), ("https://kosha.test/old", 9))
        self.assertIn("덮개 미설치 추정", found[0].text)


class DomainFlowTests(unittest.TestCase):
    def test_flow_keeps_law_follow_ups_and_skips_past_accidents(self):
        past_law = {"evidence_id": "document:old", "domain": "M2", "group": "primary", "section": "law",
                    "title": "산업안전보건법 시행규칙 일부개정령(안) 입법예고", "facts": "보고 대상을 넓히는 개정안을 예고했다.",
                    "content_id": 8, "source_url": "https://moel.test/old"}
        payload = {"period": {"as_of": "2026-11-13"},
                   "reports": {"M2": {"primary": [{"evidence_id": "document:new"}], "references": []}},
                   "evidence": {"document:new": {"title": "산업안전보건법 시행규칙 일부개정령 공포",
                                                 "body_excerpt": "예고한 개정안을 공포했다.", "source_url": "https://moel.test/new"}}}
        client = MagicMock()
        client.chat.completions.parse.return_value = parsed(DomainFlow(insights=[
            FlowInsight(text="지난 11-12 예고한 시행규칙 개정이 공포돼 보고 절차 반영 일정을 먼저 확인해야 한다.",
                        evidence_ids=["pastreport:3:document:old"]),
            FlowInsight(text="오늘 시행규칙 개정이 공포됐다.", evidence_ids=["today:document:new"]),
        ], gaps=[]))

        # 개편 전 리포트의 사고 항목(PAST)은 근거로 쓰지 않습니다.
        flow = domain_flow(database([(3, date(2026, 11, 12), PAST), (3, date(2026, 11, 12), past_law)]), client,
                           "gpt-6-luna", payload, "M2", "2026-11-13")

        self.assertEqual(len(flow["insights"]), 1)
        self.assertIn("pastreport:3:document:old", flow["sources"])
        sent = __import__("json").loads(client.chat.completions.parse.call_args.kwargs["messages"][1]["content"])
        self.assertNotIn("pastreport:3:siren:old", {item["evidence_id"] for item in sent["evidence"]})
        self.assertIn("맨 아래", client.chat.completions.parse.call_args.kwargs["messages"][0]["content"])

    def test_flow_drops_insights_without_repetition_or_rising_trend(self):
        trend = "trend:" + __import__("hashlib").sha256("떨어짐".encode()).hexdigest()[:10]
        client = MagicMock()
        client.chat.completions.parse.return_value = parsed(DomainFlow(insights=[
            # 기간마다 같은 건수라 추세 판정은 '비슷'이고, 리포트 항목 수 집계만으로는 인사이트가 아닙니다.
            FlowInsight(text="떨어짐 게시 건수는 직전 기간과 비슷하다.", evidence_ids=[trend]),
            FlowInsight(text="최근 30일 M5 리포트에 사고 항목이 이어졌다.", evidence_ids=["flow:M5"]),
        ], gaps=[]))

        flow = domain_flow(database([(3, date(2026, 11, 12), PAST)], count=5), client, "gpt-6-luna", PAYLOAD, "M5",
                           "2026-11-13")

        self.assertEqual(flow["insights"], [])
        self.assertEqual({item["field"] for item in flow["dropped"]}, {"insights"})

    def test_domains_without_items_or_history_do_not_call_the_model(self):
        client = MagicMock()

        self.assertIsNone(domain_flow(database([]), client, "m", PAYLOAD, "M1", "2026-11-13"))
        no_types = {**PAYLOAD, "evidence": {"siren:a": {**PAYLOAD["evidence"]["siren:a"], "accident_type": None}}}
        self.assertIsNone(domain_flow(database([]), client, "m", no_types, "M5", "2026-11-13"))
        client.chat.completions.parse.assert_not_called()


if __name__ == "__main__":
    unittest.main()
