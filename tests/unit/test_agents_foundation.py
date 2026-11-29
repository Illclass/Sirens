import json
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from openai import LengthFinishReasonError
from pydantic import BaseModel

from app.agents.evidence import CitationError, Evidence, Trace, check_citations
from app.agents.law_tools import law_search_tool
from app.agents.llm import AgentModelError, completion_options, parse_structured
from app.agents.loop import Limits, Plan, llm_planner, run_research
from app.agents.tools import Tool, ToolBox, ToolContext, ToolRequest


LAW_ROWS = [
    {"id": "a" * 64, "score": 0.81, "law_name": "산업안전보건기준에 관한 규칙", "article_number": "제619조의2",
     "article_title": "산소 및 유해가스 농도의 측정", "effective_date": "20260302", "content": "사업주는 밀폐공간에서 …"},
    {"id": "b" * 64, "score": 0.77, "law_name": "산업안전보건법", "article_number": "제38조",
     "article_title": "안전조치", "effective_date": "20261027", "content": "사업주는 다음 각 호의 …"},
]


class Query(BaseModel):
    query: str


def request(tool="search_law_articles", reason="밀폐공간 기준 확인", **arguments):
    return ToolRequest(tool=tool, reason=reason, arguments_json=json.dumps(arguments, ensure_ascii=False))


def fake_search(query, top_k=5):
    return LAW_ROWS[:top_k]


def toolbox(*extra):
    return ToolBox([law_search_tool(search=fake_search), *extra])


def parsed(value):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=value))])


def cited_writer(state):
    ids = list(state["trace"].evidence)
    check_citations(state["trace"], ids)
    return {"cited": ids}


class LawToolTests(unittest.TestCase):
    def test_default_search_uses_the_database_and_report_date(self):
        connection = MagicMock()
        cur = connection.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [{**LAW_ROWS[0], "chunk_id": "split-part",
                                       "source_url": "https://www.law.go.kr/법령"}]
        embed = MagicMock(return_value=[[1.0] + [0.0] * 1535])
        as_of = date(2026, 11, 29)
        context = ToolContext(connection=connection, as_of=as_of, extra={"subject": {"published_date": "2024-04-02"}})
        call, found = ToolBox([law_search_tool(embed=embed)]).call(
            request(query="밀폐공간", top_k=2), context, 1,
        )

        self.assertIsNone(call.error)
        self.assertEqual(found[0].evidence_id, "law:split-part")
        self.assertEqual(found[0].source_url, cur.fetchall.return_value[0]["source_url"])
        self.assertEqual(cur.execute.call_args.args[1]["as_of"], as_of)
        self.assertEqual(cur.execute.call_args.args[1]["limit"], 2)
        embed.assert_called_once_with(["밀폐공간"])

    def test_standalone_search_uses_the_subject_date(self):
        connection = MagicMock()
        cur = connection.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = []
        box = ToolBox([law_search_tool(embed=lambda _: [[1.0] + [0.0] * 1535])])

        for field in ("published_date", "accident_date"):
            with self.subTest(field=field):
                context = ToolContext(connection=connection, extra={"subject": {field: "2024-04-02"}})
                call, _ = box.call(request(query="밀폐공간"), context, 1)

                self.assertIsNone(call.error)
                self.assertEqual(cur.execute.call_args.args[1]["as_of"], date(2024, 4, 2))

    def test_search_results_become_traceable_evidence(self):
        call, found = toolbox().call(request(query="밀폐공간 산소농도 측정", top_k=2), ToolContext(), 1)

        self.assertIsNone(call.error)
        self.assertEqual(found[0].evidence_id, "law:" + "a" * 16)
        self.assertEqual(found[0].title, "산업안전보건기준에 관한 규칙 제619조의2(산소 및 유해가스 농도의 측정)")
        self.assertEqual(found[0].metadata["effective_date"], "20260302")
        self.assertEqual(found[1].metadata["score"], 0.77)

    def test_arguments_are_checked_before_searching(self):
        search = MagicMock()
        box = ToolBox([law_search_tool(search=search)])

        call, found = box.call(request(query="x", top_k=20), ToolContext(), 1)

        self.assertIn("인자 검증 실패", call.error)
        self.assertEqual(found, [])
        search.assert_not_called()


class ToolBoxTests(unittest.TestCase):
    def test_failures_are_recorded_instead_of_raised(self):
        def broken(arguments, context):
            raise ConnectionError("DB 연결이 끊겼습니다.")

        box = toolbox(Tool("broken", "실패하는 도구", Query, broken))

        self.assertIn("알 수 없는 도구", box.call(request(tool="nope"), ToolContext(), 1)[0].error)
        self.assertIn("JSON", box.call(ToolRequest(tool="broken", reason="", arguments_json="{"), ToolContext(), 1)[0].error)
        self.assertEqual(box.call(request(tool="broken", query="a"), ToolContext(), 1)[0].error,
                         "ConnectionError: DB 연결이 끊겼습니다.")

    def test_results_are_capped(self):
        many = Tool("many", "많은 결과", Query, lambda arguments, context: [
            Evidence(evidence_id=f"e{i}", kind="x", title="t", text="") for i in range(20)])

        self.assertEqual(len(ToolBox([many], max_results=3).call(request(tool="many", query="a"), ToolContext(), 1)[1]), 3)


class TraceTests(unittest.TestCase):
    def test_same_evidence_is_kept_once_and_citations_are_checked(self):
        item = Evidence(evidence_id="law:1", kind="law_article", title="조문", text="본문")
        box = toolbox()
        call, _ = box.call(request(query="밀폐공간"), ToolContext(), 1)
        trace = Trace().recorded(call, [item]).recorded(call, [item])

        self.assertEqual(list(trace.evidence), ["law:1"])
        self.assertEqual([c.evidence_ids for c in trace.calls], [["law:1"], ["law:1"]])
        check_citations(trace, ["law:1"])

        with self.assertRaisesRegex(CitationError, "law:9"):
            check_citations(trace, ["law:1", "law:9"])


class ResearchLoopTests(unittest.TestCase):
    def test_plans_calls_tools_and_writes_with_the_collected_evidence(self):
        plans = iter([
            Plan(assessment="밀폐공간 기준이 없다.", finish=False,
                 requests=[request(query="밀폐공간 산소농도 측정", top_k=1)]),
            Plan(assessment="충분하다.", finish=True, requests=[]),
        ])

        state = run_research({"title": "저장탱크 질식"}, planner=lambda *args: next(plans), writer=cited_writer,
                             toolbox=toolbox(), context=ToolContext())

        self.assertEqual(state["result"], {"cited": ["law:" + "a" * 16]})
        self.assertEqual(state["assessments"], ["밀폐공간 기준이 없다.", "충분하다."])
        self.assertEqual(state["trace"].calls[0].reason, "밀폐공간 기준 확인")
        self.assertEqual(state["stop_reason"], "근거가 충분하다고 판단했습니다.")

    def test_repeated_calls_are_not_executed_again(self):
        search = MagicMock(side_effect=fake_search)
        same = request(query="밀폐공간", top_k=1)
        plans = iter([Plan(assessment="", finish=False, requests=[same]),
                      Plan(assessment="", finish=False, requests=[same]),
                      Plan(assessment="", finish=True, requests=[])])

        state = run_research({}, planner=lambda *args: next(plans), writer=cited_writer,
                             toolbox=ToolBox([law_search_tool(search=search)]), context=ToolContext())

        self.assertEqual(search.call_count, 1)
        self.assertEqual(state["trace"].calls[1].error, "같은 인자로 이미 호출했습니다.")

    def test_limits_stop_the_loop_and_still_write(self):
        counter = iter(range(100))
        planner = lambda *args: Plan(assessment="", finish=False,
                                     requests=[request(query=f"검색 {next(counter)}") for _ in range(5)])

        state = run_research({}, planner=planner, writer=cited_writer, toolbox=toolbox(), context=ToolContext(),
                             limits=Limits(max_steps=3, max_calls_per_step=2, max_calls=5))

        self.assertEqual(len(state["trace"].calls), 5)
        self.assertEqual(state["stop_reason"], "도구 호출 한도에 도달했습니다.")
        self.assertIn("cited", state["result"])

    def test_planner_failure_writes_with_what_was_found(self):
        def planner(state, box, limits):
            raise AgentModelError("모델 응답이 출력 한도에 걸렸습니다.")

        state = run_research({}, planner=planner, writer=cited_writer, toolbox=toolbox(), context=ToolContext())

        self.assertEqual(state["result"], {"cited": []})
        self.assertEqual(state["stop_reason"], "계획 실패: 모델 응답이 출력 한도에 걸렸습니다.")


class ModelCallTests(unittest.TestCase):
    def test_llm_planner_sends_tools_evidence_history_and_budget(self):
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            parsed(Plan(assessment="기준 필요", finish=False, requests=[request(query="밀폐공간")])),
            parsed(Plan(assessment="충분", finish=True, requests=[])),
        ]

        run_research({"title": "질식"}, planner=llm_planner(client, "gpt-6-luna", "적용 기준을 찾는다."),
                     writer=cited_writer, toolbox=toolbox(), context=ToolContext())

        second = client.chat.completions.parse.call_args_list[1].kwargs
        payload = json.loads(second["messages"][1]["content"])
        self.assertTrue(second["messages"][0]["content"].endswith("적용 기준을 찾는다."))
        self.assertEqual(payload["tools"][0]["name"], "search_law_articles")
        self.assertEqual(payload["calls"][0]["found"], 2)
        self.assertEqual(len(payload["evidence"]), 2)
        self.assertEqual(payload["budget"], {"remaining_steps": 3, "remaining_calls": 11, "per_step": 4})
        self.assertNotIn("temperature", second)

    def test_unusable_model_responses_raise_agent_errors(self):
        client = MagicMock()
        client.chat.completions.parse.side_effect = [parsed(None), LengthFinishReasonError(completion=MagicMock())]

        for _ in range(2):
            with self.assertRaises(AgentModelError):
                parse_structured(client, "gpt-4.1-mini", "지시", {}, Plan)

        self.assertEqual(completion_options("gpt-4.1-mini")["temperature"], 0)


if __name__ == "__main__":
    unittest.main()
