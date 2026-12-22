import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import UUID

import numpy as np

from app.agents.document_tools import document_search_tool
from app.agents.evidence import Evidence, Trace
from app.agents.incident import (
    CaseComparison, Finding, IncidentBriefing, RuleFinding, _rule_check, incident_toolbox, investigate_incident, linked_news_tool,
    load_news, load_siren,
    similar_accidents_tool, statistics_tool,
)
from app.agents.law_impact import (
    DomainImpact, LawImpactAnalysis, _impact_check, analyze_law_change, load_law_document, subject_document_tool,
)
from app.agents.loop import Plan
from app.agents.tools import ToolBox, ToolContext, ToolRequest
from app.agents.writing import check_item, write_with_evidence
from scripts.agents.run import main as run_agent


SIREN_ID = "798c7715-2ef5-5469-9f86-451be32e8571"
SIREN_ROW = (UUID(SIREN_ID), 77, "(261117)중대재해 발생 알림(4)", "울산 울주군", "기타업", None, date(2026, 11, 5), None,
             date(2026, 11, 17), "저장탱크 내부에서 화학물질 배출 작업 중 쓰러져 사망(1명 사망, 1명 부상).",
             ["밀폐공간 작업 전 산소 농도를 측정한다."], "https://example.test/siren.png", "질식")
LAW_ROW = {"id": "a" * 64, "score": 0.8, "law_name": "산업안전보건기준에 관한 규칙", "article_number": "제619조의2",
           "article_title": "산소 및 유해가스 농도의 측정", "effective_date": "20260302", "content": "작업 시작 전에 측정한다."}
ROUTING = {"domains": {"M4": {"name": "법정 선임·보건관리", "tasks": ["보건관리", "이행점검"]},
                       "M6": {"name": "사고사례 공유", "tasks": ["Safety Moment"]}}}


def empty_analysis(**fields):
    return LawImpactAnalysis(**{"background": [], "applies_to": [], "changes": [], "obligations": [], "penalties": [],
                                "related_rules": [], "history": [], "effective": [], "issues": [], "domain_impacts": [], "gaps": [],
                                **fields})


def result(fetchone=None, fetchall=()):
    return SimpleNamespace(fetchone=lambda: fetchone, fetchall=lambda: list(fetchall))


def parsed(value):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=value))])


def evidence(key, kind, text="본문", title="제목", **metadata):
    return Evidence(evidence_id=key, kind=kind, title=title, text=text, metadata=metadata)


def trace_of(*items):
    return Trace(evidence={item.evidence_id: item for item in items})


class LinkedNewsTests(unittest.TestCase):
    def test_roundup_is_skipped_before_the_two_article_limit(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchall=[
            (1, "11월 10일 오늘의 안전 상황", "https://example.test/1", "", "사고 종합", "REPRESENTATIVE_NEWS"),
            (2, "(종합) 울산 저장탱크 작업 중 사고", "https://example.test/2", "", "사고 경위", "RELATED_NEWS"),
            (3, "울산 저장탱크 작업자 사고", "https://example.test/3", "사고 요약", "", "RELATED_NEWS"),
            (4, "울산 저장탱크 사고 후속 보도", "https://example.test/4", "", "사고 조사", "RELATED_NEWS"),
        ])
        tool = linked_news_tool()
        context = ToolContext(connection=connection, extra={"subject": {"content_id": 77}})

        rows = tool.run(tool.arguments(), context)

        self.assertEqual([row.evidence_id for row in rows], ["news:2", "news:3"])


class WritingTests(unittest.TestCase):
    def test_items_need_recorded_citations_and_cited_numbers(self):
        trace = trace_of(evidence("siren:1", "siren", "1명 사망, 1명 부상"))

        self.assertIsNone(check_item(Finding(text="1명이 사망했다.", evidence_ids=["siren:1"]), trace))
        self.assertIn("없는 근거", check_item(Finding(text="사망", evidence_ids=["siren:9"]), trace))
        self.assertIn("1~4개", check_item(Finding(text="사망", evidence_ids=[]), trace))
        self.assertIn("3", check_item(Finding(text="3명이 사망했다.", evidence_ids=["siren:1"]), trace))

    def test_numbers_are_compared_as_tokens_across_date_and_comma_styles(self):
        trace = trace_of(evidence("siren:1", "siren", "2026-11-05 1명 사망, 비용 1000원", score=0.8142,
                                  document_id=1105, effective_date="20260302"))

        for text in ("2026.11.05 1명 사망", "2026년 11월 5일", "1,000원", "2026. 3. 2. 시행"):
            with self.subTest(text=text):
                self.assertIsNone(check_item(Finding(text=text, evidence_ids=["siren:1"]), trace))

        # 근거 숫자의 일부(2026의 6)나 검색 지표(점수 0.8142, 문서 ID 1105)와 겹쳐도 근거에 없는 수치는 통과하지 않습니다.
        for text, number in (("6명 사망", "6"), ("8명 부상", "8"), ("15명 사망", "15"), ("0.8 증가", "0.8")):
            with self.subTest(text=text):
                self.assertEqual(check_item(Finding(text=text, evidence_ids=["siren:1"]), trace),
                                 f"인용한 근거에 없는 수치입니다: {number}")

    def test_limitation_sentences_are_kept_out_of_report_items(self):
        trace = trace_of(evidence("siren:1", "siren", "1명 사망"))

        for text in ("증가로 해석할 근거는 없다.", "측정 여부는 확인되지 않는다.", "두 집계를 합산해 해석하지 않아야 한다.",
                     "제공된 자료만으로는 판단하기 어렵다."):
            with self.subTest(text=text):
                self.assertIn("gaps로 옮기고", check_item(Finding(text=text, evidence_ids=["siren:1"]), trace))

        self.assertIsNone(check_item(Finding(text="작업 전 채광창 덮개 설치 여부를 점검한다.", evidence_ids=["siren:1"]), trace))

    def test_domain_codes_are_not_checked_as_numbers(self):
        trace = trace_of(evidence("doc:1", "law_document", "교육내용을 강화한다."))
        item = DomainImpact(domain="M4", task="이행점검", impact="교육내용 강화", action="반영 확인", evidence_ids=["doc:1"])

        self.assertIsNone(check_item(item, trace))

    def test_failing_items_are_retried_once_then_dropped(self):
        state = {"subject": {}, "trace": trace_of(evidence("siren:1", "siren", "1명 사망")), "assessments": []}
        bad = IncidentBriefing(overview=[Finding(text="2명 사망", evidence_ids=["siren:1"]),
                                         Finding(text="1명 사망", evidence_ids=["siren:1"])],
                               suspected_causes=[], applicable_rules=[], similar_cases=[], statistics=[],
                               prevention_points=[], trends=[], history=[], gaps=[])
        client = MagicMock()
        client.chat.completions.parse.side_effect = [parsed(bad), parsed(bad)]

        written, dropped = write_with_evidence(client, "gpt-6-luna", "목표", state, IncidentBriefing)

        retry = client.chat.completions.parse.call_args_list[1].kwargs["messages"][0]["content"]
        self.assertIn("overview[0]: 인용한 근거에 없는 수치입니다: 2", retry)
        self.assertEqual([item.text for item in written.overview], ["1명 사망"])
        self.assertEqual(dropped[0]["field"], "overview")


class DocumentToolTests(unittest.TestCase):
    def test_chunks_become_evidence_and_the_subject_document_is_excluded(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchall=[
            (11, 5, "탱크 내부 작업 중 질식", 3, 4, "군산 탱크 질식 사고", "https://example.test/r", date(2024, 1, 2), 0.71234),
        ])
        tool = document_search_tool(("investigation",), embed=lambda texts: np.ones((1, 1536)))
        context = ToolContext(connection=connection, extra={"subject_document_id": 99})

        call, found = ToolBox([tool]).call(ToolRequest(tool="search_documents", reason="",
                                                        arguments_json='{"query": "탱크 질식", "source": "investigation"}'),
                                           context, 1)

        self.assertIsNone(call.error)
        self.assertEqual(found[0].evidence_id, "chunk:11")
        self.assertEqual(found[0].title, "군산 탱크 질식 사고 p.3-4")
        self.assertEqual(found[0].metadata["similarity"], 0.7123)
        self.assertEqual(connection.execute.call_args.args[1][1:4], ("MOEL_ACCIDENT_INVESTIGATION", 99, 99))

        call, _ = ToolBox([tool]).call(ToolRequest(tool="search_documents", reason="",
                                                    arguments_json='{"query": "탱크 질식", "source": "press"}'), context, 1)
        self.assertIn("쓰지 않는 출처", call.error)


class IncidentAgentTests(unittest.TestCase):
    def test_siren_becomes_subject_and_seed_evidence(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchone=SIREN_ROW)

        subject, seed = load_siren(connection, SIREN_ID)

        self.assertEqual(subject["accident_type"], "질식")
        self.assertEqual([item.evidence_id for item in seed], [f"siren:{SIREN_ID}", f"siren:{SIREN_ID}:prevention"])

    def test_standalone_news_becomes_subject_and_seed_evidence(self):
        facts = {"accident_date": "2026-11-12", "province": "경기", "municipality": "여주시", "locality": "산북면",
                 "kind": "끼임", "severity": "사망", "evidence": "콘크리트 피니셔  부품 분리 중 끼임"}
        row = (2810, "고속도로 공사현장 노동자 사망", "https://example.test/news", date(2026, 11, 17), "기사 본문", facts)
        connection = MagicMock()
        connection.execute.return_value = result(fetchone=row)

        subject, seed = load_news(connection, 2810)

        self.assertEqual((subject["document_id"], subject["accident_type"], subject["region"], subject["accident_date"]),
                         (2810, "끼임", "경기 여주시 산북면", "2026-11-12"))
        self.assertEqual(subject["description"], "콘크리트 피니셔 부품 분리 중 끼임")
        self.assertEqual([(item.evidence_id, item.kind, item.text) for item in seed], [("news:2810", "accident_news", "기사 본문")])

    def test_standalone_news_is_investigated_without_siren_only_tools(self):
        names = set(incident_toolbox(law_search=lambda query, top_k: [], siren=False).tools)

        self.assertNotIn("find_similar_sirens", names)
        self.assertNotIn("get_linked_news", names)
        self.assertIn("accident_trend", names)

    def test_similar_case_cannot_cite_only_the_subject_article(self):
        trace = trace_of(evidence("news:2810", "accident_news"))
        item = CaseComparison(case="같은 사고", common="끼임", different="없음", evidence_ids=["news:2810"])

        self.assertIsNotNone(_rule_check("similar_cases", item, trace))

    def test_similar_accidents_are_looked_up_by_uuid(self):
        subject = {"siren_id": SIREN_ID, "description": "", "region": "울산 울주군", "cause_object": None,
                   "accident_type": "질식", "published_date": "2026-11-17"}
        similar = {UUID(SIREN_ID): [{"siren_id": "b", "accident_date": date(2025, 5, 23), "summary": "반응기 내부 질식",
                                     "source_url": "https://example.test/b"}]}

        with patch("app.agents.incident.read_similar_accidents", return_value=similar) as read:
            found = similar_accidents_tool().run(None, ToolContext(connection=MagicMock(), extra={"subject": subject}))

        self.assertEqual(read.call_args.args[1][0]["siren_id"], UUID(SIREN_ID))
        self.assertEqual(found[0].evidence_id, "siren:b")

    def test_similar_accidents_bring_their_linked_verdicts(self):
        subject = {"siren_id": SIREN_ID, "description": "", "region": "서울 강서구", "cause_object": None,
                   "accident_type": "떨어짐", "published_date": "2026-11-17"}
        similar = {UUID(SIREN_ID): [{"siren_id": "b", "accident_date": date(2024, 6, 25), "summary": "맨홀 사다리 추락",
                                     "source_url": "https://example.test/b"}]}
        connection = MagicMock()
        connection.execute.return_value = result(fetchall=[
            ("b", date(2024, 6, 25), 3820, "맨홀 참변…원청·대표 송치", "https://news.test/3820",
             "T사 송치: 대표 기소 의견 송치", "건설업체 T사와 대표를 중대재해처벌법 위반 혐의로 기소 의견 송치했다.")])

        with patch("app.agents.incident.read_similar_accidents", return_value=similar):
            found = similar_accidents_tool().run(None, ToolContext(connection=connection, extra={"subject": subject}))

        self.assertEqual([(item.evidence_id, item.kind) for item in found], [("siren:b", "similar_siren"), ("verdict:3820", "verdict")])
        self.assertIn("기소 의견 송치", found[1].text)
        self.assertEqual(connection.execute.call_args.args[1], (["b"],))

    def test_similar_accidents_fall_back_to_the_accident_date_without_a_publish_date(self):
        subject = {"siren_id": SIREN_ID, "description": "", "region": "", "cause_object": None,
                   "accident_type": "질식", "published_date": None, "accident_date": "2026-11-05"}

        with patch("app.agents.incident.read_similar_accidents", return_value={}) as read:
            similar_accidents_tool().run(None, ToolContext(connection=MagicMock(), extra={"subject": subject}))

        self.assertEqual(str(read.call_args.args[2]), "2026-11-05")

    def test_statistics_lines_keep_period_and_kind(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchall=[
            ("provisional", date(2026, 1, 1), date(2026, 9, 30), 5, 5, "https://example.test/s"),
            ("final", date(2024, 1, 1), date(2024, 12, 31), 1, 1, "https://example.test/s"),
        ])
        arguments = statistics_tool().arguments(category="산소결핍")

        found = statistics_tool().run(arguments, ToolContext(connection=connection))

        self.assertEqual(found[0].text, "2026-01-01~2026-09-30 잠정: 사고 5건, 사망 5명\n2024-01-01~2024-12-31 확정: 사고 1건, 사망 1명")

    def test_rules_cases_and_statistics_must_cite_their_kind_of_evidence(self):
        trace = trace_of(evidence("siren:1", "siren"), evidence("law:1", "law_article"), evidence("case:1", "investigation_case"))
        rule = RuleFinding(rule="제619조의2", requirement="측정", relevance="탱크", evidence_ids=["siren:1"])
        case = CaseComparison(case="군산", common="탱크", different="작업", evidence_ids=["siren:1"])

        self.assertIn("법령 조문", _rule_check("applicable_rules", rule, trace))
        self.assertIsNone(_rule_check("applicable_rules", rule.model_copy(update={"evidence_ids": ["law:1"]}), trace))
        self.assertIn("그 사례", _rule_check("similar_cases", case, trace))
        self.assertIsNone(_rule_check("similar_cases", case.model_copy(update={"evidence_ids": ["case:1"]}), trace))
        self.assertIn("통계", _rule_check("statistics", Finding(text="", evidence_ids=["siren:1"]), trace))

    def test_investigation_runs_tools_and_writes_a_checked_briefing(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchone=SIREN_ROW)
        seed_id = f"siren:{SIREN_ID}"
        law_id = "law:" + "a" * 16
        briefing = IncidentBriefing(
            overview=[Finding(text="1명 사망, 1명 부상", evidence_ids=[seed_id])], suspected_causes=[],
            applicable_rules=[RuleFinding(rule="산업안전보건기준에 관한 규칙 제619조의2", requirement="작업 전 측정",
                                          relevance="탱크 내부 작업", evidence_ids=[law_id])],
            similar_cases=[], statistics=[], prevention_points=[], trends=[], history=[], gaps=["측정 여부 미확인"])
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            parsed(Plan(assessment="기준 필요", finish=False, requests=[ToolRequest(
                tool="search_law_articles", reason="측정 기준", arguments_json='{"query": "밀폐공간 산소 측정"}')])),
            parsed(Plan(assessment="충분", finish=True, requests=[])),
            parsed(briefing),
        ]

        output = investigate_incident(connection, SIREN_ID, client=client, law_search=lambda query, top_k: [LAW_ROW])

        self.assertEqual(output["briefing"]["applicable_rules"][0]["evidence_ids"], [law_id])
        self.assertEqual(output["dropped"], [])
        self.assertEqual(output["trace"]["calls"][0]["tool"], "search_law_articles")
        self.assertEqual({item["evidence_id"] for item in output["trace"]["evidence"]},
                         {seed_id, f"{seed_id}:prevention", law_id})
        first_plan = json.loads(client.chat.completions.parse.call_args_list[0].kwargs["messages"][1]["content"])
        self.assertEqual(first_plan["evidence"][0]["evidence_id"], seed_id)


class LawImpactAgentTests(unittest.TestCase):
    def law_connection(self, *, before_after=True, feed="MOEL_REVISION"):
        connection = MagicMock()
        connection.execute.side_effect = [
            result(fetchone=(1105, feed, "산업안전보건법 시행규칙 일부개정령", "https://example.test/1105",
                             date(2025, 5, 30), "이 규칙은 2025년 6월 1일부터 시행한다.", 501)),
            result(fetchall=[(7, "산업안전보건법 시행규칙", "고용노동부령 제1호", None, None, "일부개정", "교육내용 강화",
                              "현행 문구" if before_after else None, "개정 문구" if before_after else None)]),
            result(fetchone=None),
            result(fetchall=[]),
        ]
        return connection

    def test_subject_evidence_and_comparison_basis(self):
        subject, seed, basis = load_law_document(self.law_connection(), 1105)

        self.assertEqual(basis, "신구조문대비표")
        self.assertEqual([item.evidence_id for item in seed], ["doc:1105", "publication:7"])
        self.assertIn("현행: 현행 문구", seed[1].text)
        self.assertEqual(load_law_document(self.law_connection(before_after=False), 1105)[2], "개정이유·주요내용")

        with self.assertRaisesRegex(ValueError, "개정 문서가 아닙니다"):
            load_law_document(self.law_connection(feed="MOEL_PRESS"), 1105)

    def test_subject_chunks_keep_the_document_link(self):
        connection = MagicMock()
        connection.execute.return_value = result(fetchall=[(31, "부칙 제1조 이 규칙은 공포한 날부터 시행한다.", 4)])
        subject = {"title": "시행규칙 개정", "source_url": "https://example.test/1105"}
        tool = subject_document_tool()

        found = tool.run(tool.arguments(keyword="부칙"),
                         ToolContext(connection=connection, extra={"subject": subject, "subject_document_id": 1105}))

        self.assertEqual((found[0].evidence_id, found[0].source_url), ("chunk:31", "https://example.test/1105"))

    def test_created_model_client_is_closed_after_the_run(self):
        client = MagicMock()
        client.__enter__.return_value = client
        client.chat.completions.parse.side_effect = [
            parsed(Plan(assessment="충분", finish=True, requests=[])),
            parsed(empty_analysis()),
        ]

        with patch("app.agents.law_impact.make_client", return_value=client):
            analyze_law_change(self.law_connection(), 1105, routing=ROUTING, law_search=lambda query, top_k: [])

        client.__exit__.assert_called_once()

    def test_domain_impacts_use_known_domains_and_tasks(self):
        check = _impact_check(ROUTING["domains"])
        trace = trace_of(evidence("doc:1", "law_document"), evidence("law:1", "law_article"))
        impact = DomainImpact(domain="M4", task="보건관리", impact="", action="", evidence_ids=["doc:1"])

        self.assertIsNone(check("domain_impacts", impact, trace))
        self.assertIn("알 수 없는", check("domain_impacts", impact.model_copy(update={"domain": "M9"}), trace))
        self.assertIn("업무 목록", check("domain_impacts", impact.model_copy(update={"task": "Safety Moment"}), trace))
        self.assertIn("대상 문서", check("changes", SimpleNamespace(evidence_ids=["law:1"]), trace))
        # 벌칙·과태료는 법령 조문이나 대상 문서로만 뒷받침할 수 있습니다(기사·보도자료만으로는 안 됨).
        trace = trace_of(evidence("law:1", "law_article"), evidence("chunk:9", "document_chunk:press"))
        self.assertIsNone(check("penalties", SimpleNamespace(evidence_ids=["law:1"]), trace))
        self.assertIn("벌칙", check("penalties", SimpleNamespace(evidence_ids=["chunk:9"]), trace))

    def test_analysis_records_basis_and_hides_the_domain_catalog(self):
        analysis = empty_analysis(domain_impacts=[DomainImpact(domain="M4", task="보건관리", impact="교육내용 강화",
                                                               action="반영 확인", evidence_ids=["publication:7"])])
        client = MagicMock()
        client.chat.completions.parse.side_effect = [parsed(Plan(assessment="충분", finish=True, requests=[])),
                                                     parsed(analysis)]

        output = analyze_law_change(self.law_connection(), 1105, client=client, routing=ROUTING,
                                    law_search=lambda query, top_k: [])

        self.assertEqual(output["comparison_basis"], "신구조문대비표")
        self.assertEqual(output["analysis"]["domain_impacts"][0]["domain"], "M4")
        self.assertNotIn("company_domains", output["subject"])
        plan = json.loads(client.chat.completions.parse.call_args_list[0].kwargs["messages"][1]["content"])
        self.assertEqual(plan["subject"]["company_domains"]["M4"]["tasks"], ["보건관리", "이행점검"])


class AgentCommandTests(unittest.TestCase):
    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            existing = Path(folder) / "result.json"
            existing.write_text("{}", encoding="utf-8")

            with self.assertRaises(SystemExit), patch("sys.stderr"):
                run_agent(["law", "--document-id", "1", "--output", str(existing)])

            self.assertEqual(existing.read_text(encoding="utf-8"), "{}")

    def test_missing_output_folder_fails_before_running_the_agent(self):
        with tempfile.TemporaryDirectory() as folder, patch("sys.stderr"), \
                patch("scripts.agents.run.analyze_law_change") as analyze:
            with self.assertRaises(SystemExit):
                run_agent(["law", "--document-id", "1", "--output", str(Path(folder) / "없음" / "result.json")])

        analyze.assert_not_called()


class ApplicableArticlesSeedTests(unittest.TestCase):
    SUBJECT = {"siren_id": SIREN_ID, "description": "지게차가 후진 중 근로자와 충돌", "published_date": "2026-11-17"}
    ROW = {"id": "a" * 32, "law_name": "산업안전보건기준에 관한 규칙", "article_number": "제179조",
           "article_title": "전조등 등의 설치", "content": "사업주는 지게차에 전조등과 후미등을 갖추어야 한다.", "score": 1.0}

    def run_with(self, **options):
        from app.agents import incident
        state = {"result": (MagicMock(model_dump=lambda: {}), []), "trace": Trace()}
        with patch.object(incident, "run_research", return_value=state) as research:
            incident._investigate(MagicMock(), self.SUBJECT, [], siren=True, client=MagicMock(), **options)
        return research.call_args.kwargs["seed"]

    def test_applicable_articles_are_given_as_starting_evidence(self):
        with patch("app.agents.incident.find_applicable_articles", return_value=[self.ROW]) as find:
            seed = self.run_with()

        self.assertEqual(find.call_args.args[1], "지게차가 후진 중 근로자와 충돌")
        self.assertEqual(find.call_args.kwargs["as_of"], date(2026, 11, 17))
        self.assertEqual([(item.kind, item.title) for item in seed],
                         [("law_article", "산업안전보건기준에 관한 규칙 제179조(전조등 등의 설치)")])

    def test_model_failure_leaves_law_search_to_the_planner(self):
        with patch("app.agents.incident.find_applicable_articles", side_effect=ValueError("형식 오류")):
            self.assertEqual(self.run_with(), [])

    def test_fake_law_search_skips_applicable_articles(self):
        with patch("app.agents.incident.find_applicable_articles") as find:
            self.run_with(law_search=lambda query, top_k: [])
        find.assert_not_called()


if __name__ == "__main__":
    unittest.main()
