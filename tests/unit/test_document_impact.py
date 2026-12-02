import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.agents.law_impact import DomainImpact, Finding
from app.agents.document_impact import (_press_check, _verdict_text, press_kind, verdict_history_tool,
                                     violation_accidents_tool)
from app.agents.tools import ToolContext


DOMAINS = {"M6": {"name": "현장", "tasks": ["현장 점검"]}}


def trace(**kinds):
    return SimpleNamespace(evidence={key: SimpleNamespace(kind=kind) for key, kind in kinds.items()})


class PressKindTests(unittest.TestCase):
    def test_kind_comes_from_the_title_first(self):
        self.assertEqual(press_kind("㈜아워홈 산업안전·근로기준 합동 감독·점검 결과 발표"), "감독·적발")
        self.assertEqual(press_kind("(참고) 고소작업대 과부하방지장치 '위법 개조' 적발"), "감독·적발")
        self.assertEqual(press_kind("「작업시간대 조정 집중 지도」 한파 대비 노동자 건강보호 대책 추진"), "대책·지도")
        self.assertEqual(press_kind("'산재보상 대리인 제도' 정부 예산안 확정"), "제도·예산")
        self.assertEqual(press_kind("2026년 10월 고용행정 통계로 본 노동시장 동향"), "통계")
        self.assertEqual(press_kind("일하는 사람의 든든한 사회안전매트, 국민이 이름 짓는다!"), "기타")


class PressCheckTests(unittest.TestCase):
    def test_findings_cite_the_press_release_and_skip_promotion(self):
        check = _press_check(DOMAINS, "감독·적발")
        evidence = trace(**{"doc:7": "press_document", "law:1": "law_article", "sirencount:a": "siren_count"})

        self.assertIsNone(check("findings", Finding(text="컨베이어 끼임 방지조치 미실시 3건", evidence_ids=["doc:7"]), evidence))
        self.assertIn("본문이나 첨부", check("findings", Finding(text="끼임 방지조치 미실시", evidence_ids=["law:1"]), evidence))
        self.assertIn("홍보 문구", check("summary", Finding(text="안전문화 확산에 기여할 것으로 기대된다", evidence_ids=["doc:7"]),
                                     evidence))
        self.assertIn("사고 연결", check("linked_cases", Finding(text="비슷한 사고가 많다", evidence_ids=["doc:7"]), evidence))
        self.assertIsNone(check("linked_cases", Finding(text="'컨베이어'·'끼임' 사고 4건", evidence_ids=["sirencount:a"]), evidence))

    def test_non_inspection_release_does_not_say_violations_and_impacts_use_known_tasks(self):
        check = _press_check(DOMAINS, "대책·지도")
        evidence = trace(**{"doc:7": "press_document"})

        self.assertIn("적발", check("findings", Finding(text="한파 취약 사업장 적발", evidence_ids=["doc:7"]), evidence))
        impact = DomainImpact(domain="M6", task="없는 업무", impact="한랭질환 점검", action="쉼터 기록을 대조합니다",
                              evidence_ids=["doc:7"])
        self.assertIn("업무 목록", check("domain_impacts", impact, evidence))
        self.assertIsNone(check("domain_impacts", impact.model_copy(update={"task": "현장 점검"}), evidence))


class ViolationAccidentsToolTests(unittest.TestCase):
    def test_counts_all_matching_sirens_and_returns_recent_examples(self):
        connection = MagicMock()
        rows = [(f"id{i}", date(2026, 10, i + 1), "경기 화성시", "제조업", "컨베이어 벨트에 끼임", "https://example.test", "끼임")
                for i in range(5)]
        connection.execute.return_value.fetchall.return_value = rows
        tool = violation_accidents_tool()
        context = ToolContext(connection=connection, as_of=date(2026, 11, 10), extra={"subject": {}})

        found = tool.run(tool.arguments(keywords=["컨베이어", "끼임", " "]), context)

        self.assertEqual(found[0].kind, "siren_count")
        self.assertIn("'컨베이어'·'끼임'이 함께 나온 사고 5건", found[0].text)
        self.assertEqual([item.kind for item in found[1:]], ["siren_match"] * 3)
        self.assertEqual(connection.execute.call_args.args[1][2], ["컨베이어", "끼임"])



class PressAdviceTests(unittest.TestCase):
    def test_fact_fields_hold_facts_and_actions_go_to_domain_impacts(self):
        check = _press_check(DOMAINS, "감독·적발")
        evidence = trace(**{"doc:7": "press_document"})
        advice = "안전검사를 받지 않은 컨베이어 2건이 확인됐다. 설비 단위로 확인해야 한다."

        self.assertIn("당부", check("findings", Finding(text=advice, evidence_ids=["doc:7"]), evidence))
        self.assertIn("당부", check("applies_to", Finding(text="협력업체 인원을 누락하지 않도록 유의해야 한다.",
                                                          evidence_ids=["doc:7"]), evidence))
        impact = DomainImpact(domain="M6", task="현장 점검", impact="컨베이어 검사 상태", action="검사 대상 목록과 대조해야 한다",
                              evidence_ids=["doc:7"])
        self.assertIsNone(check("domain_impacts", impact, evidence))


VERDICT = {"court": "전주지법 군산지원", "stage": "1심", "charges": ["중대재해처벌법", "산업안전보건법"], "company": "세아베스틸",
           "decision_date": "2026-11-24",
           "defendants": [{"role": "전 대표이사", "outcome": "징역 2년에 집행유예 3년"}, {"role": "법인", "outcome": "벌금 2억5000만 원"}],
           "accidents": [{"kind": "끼임", "province": "전북", "municipality": "군산", "casualties": "노동자 1명 사망",
                          "accident_date": None, "accident_month": "2022-09"},
                         {"kind": None, "province": None, "municipality": None, "casualties": None,
                          "accident_date": None, "accident_month": None}]}


class VerdictTests(unittest.TestCase):
    def test_verdict_record_lists_court_charges_defendants_and_the_original_accident(self):
        text = _verdict_text(VERDICT)

        self.assertEqual(text.splitlines(), [
            "전주지법 군산지원 · 1심 · 세아베스틸", "혐의: 중대재해처벌법, 산업안전보건법", "선고일: 2026-11-24",
            "전 대표이사: 징역 2년에 집행유예 3년", "법인: 벌금 2억5000만 원", "원래 사고: 2022-09 전북 군산 끼임 노동자 1명 사망"])

    def test_compare_verdicts_counts_leader_outcomes_for_the_same_charge(self):
        connection = MagicMock()
        rows = [(1, "가", "u1", {**VERDICT, "defendants": [{"role": "대표", "outcome": "징역 1년에 집행유예 2년"}]}),
                (2, "나", "u2", {**VERDICT, "defendants": [{"role": "전 대표이사", "outcome": "무죄"}]}),
                (3, "다", "u3", {**VERDICT, "defendants": [{"role": "경영책임자", "outcome": "징역 1년"},
                                                         {"role": "법인", "outcome": "벌금 1억 원"}]})]
        connection.execute.return_value.fetchall.return_value = rows
        tool = verdict_history_tool()
        context = ToolContext(connection=connection, as_of=date(2026, 11, 27), extra={"subject": {}, "subject_document_id": 9})

        found = tool.run(tool.arguments(charge="중대재해처벌법"), context)

        self.assertEqual(found[0].text, "최근 1년 판결 기사 중 '중대재해처벌법' 혐의 판결 3건. 대표·경영책임자 형량: 무죄 1명, 집행유예 1명, 실형 1명")
        self.assertEqual([item.evidence_id for item in found[1:]], ["verdict:1", "verdict:2", "verdict:3"])
        # 지금 분석하는 판결 자신은 비교 대상에서 빼고, 송치·기소·구형 기사는 법원 선고 단계 필터로 뺍니다.
        params = connection.execute.call_args.args[1]
        self.assertEqual((params[2], params[3]), (9, ["1심", "항소심", "상고심"]))
        self.assertIn("->>'stage' = ANY(%s)", connection.execute.call_args.args[0])

    def test_prosecutor_demand_is_not_counted_as_a_prison_sentence(self):
        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = [
            (1, "가", "u1", {**VERDICT, "defendants": [{"role": "대표", "outcome": "징역 1년6개월 구형"}]})]
        tool = verdict_history_tool()
        context = ToolContext(connection=connection, as_of=date(2026, 11, 27), extra={"subject": {}})

        found = tool.run(tool.arguments(charge="중대재해처벌법"), context)

        self.assertEqual(found[0].text, "최근 1년 판결 기사 중 '중대재해처벌법' 혐의 판결 1건")

    def test_verdict_findings_may_name_violations_but_not_quote_reporters(self):
        check = _press_check(DOMAINS, "판결")
        evidence = trace(**{"doc:9": "verdict_document"})

        self.assertIsNone(check("findings", Finding(text="법원은 위험성평가 절차를 마련하지 않은 점을 유죄 근거로 봤다.",
                                                    evidence_ids=["doc:9"]), evidence))
        self.assertIn("홍보 문구", check("summary", Finding(text="재판부는 이같이 밝혔다.", evidence_ids=["doc:9"]), evidence))


if __name__ == "__main__":
    unittest.main()
