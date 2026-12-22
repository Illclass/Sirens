import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from openai import APIConnectionError

from app.reports.daily.drafting import GeneratedBatch, generate_daily_reports
from app.reports.daily.ai_references import DomainImpact, ImpactBatch, ItemImpact, _valid_additions
from app.reports.render import render_daily_report
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload


DOMAINS = {"M3": {"name": "수급업체·보호구 관리", "tasks": ["도급·발주 구조", "안전보호구"], "perspective": ""},
           "M4": {"name": "법정 선임·보건관리", "tasks": ["보건관리"], "perspective": ""}}
ITEM = {"evidence_id": INCIDENT, "assigned": ["M6"], "candidates": ["M3", "M4"],
        "sources": {"title": "사다리 추락", "description": "협력업체 작업자가 떨어졌다.", "prevention_1": "안전모를 착용한다."}}


def impact(domain="M3", task="도급·발주 구조", ids=(2,), add=True):
    return DomainImpact(domain=domain, add=add, task=task, reason="협력업체 작업 중 사고다." if add else "", source_ids=list(ids))


def parsed(batch):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=batch))])


def payload_with_m3():
    payload = evidence_payload()
    payload["reports"]["M3"] = {"primary": [], "references": [], "review": [], "deadline_reminders": []}
    return payload


class ValidAdditionsTests(unittest.TestCase):
    def test_only_rule_abiding_additions_are_kept(self):
        entry = ItemImpact(item_id=1, impacts=[
            impact(),                                    # 유지
            impact(domain="M6"),                          # 이미 배정된 분야
            impact(domain="M4", task="법정 선임"),          # 그 분야의 업무가 아님
            impact(domain="M3", ids=(3,)),                # 예방대책만 근거
            impact(domain="M4", task="보건관리", ids=(9,)),  # 없는 근거 번호
        ])

        added = _valid_additions(entry, ITEM, DOMAINS)

        self.assertEqual([(item["domain"], item["task"]) for item in added], [("M3", "도급·발주 구조")])
        self.assertEqual(added[0]["citations"], [{"source": "description", "quote": "협력업체 작업자가 떨어졌다."}])

    def test_prevention_may_support_a_fact_from_the_description(self):
        entry = ItemImpact(item_id=1, impacts=[impact(task="안전보호구", ids=(2, 3))])

        self.assertEqual(len(_valid_additions(entry, ITEM, DOMAINS)), 1)

    def test_keeps_only_the_first_valid_proposal_per_domain(self):
        entry = ItemImpact(item_id=1, impacts=[
            impact(ids=(3,)),
            impact(),
            impact(task="안전보호구"),
            impact(domain="M4", task="보건관리"),
        ])

        added = _valid_additions(entry, ITEM, DOMAINS)

        self.assertEqual([(item["domain"], item["task"]) for item in added],
                         [("M3", "도급·발주 구조"), ("M4", "보건관리")])


class ImpactInReportTests(unittest.TestCase):
    def test_ai_reference_is_drafted_labelled_and_recorded(self):
        judgment = ImpactBatch(items=[ItemImpact(item_id=1, impacts=[impact(ids=(2,))])])
        drafts = GeneratedBatch.model_validate({"entries": [
            ENTRY, {**ENTRY, "item_id": 2, "details": ["협력업체 작업과 관련된다."],
                    "priority": "none", "priority_line": ""},
        ]})
        client = MagicMock()
        client.chat.completions.parse.side_effect = [parsed(judgment), parsed(drafts)]

        bundle = generate_daily_reports(payload_with_m3(), client=client, impact=True)

        sent = json.loads(client.chat.completions.parse.call_args_list[1].kwargs["messages"][1]["content"])["items"]
        self.assertEqual(sent[1]["assignment_reason"], "도급·발주 구조: 협력업체 작업 중 사고다.")
        self.assertNotIn("ai_impact", sent[0])
        reference = bundle["reports"]["M3"]["references"][0]
        self.assertEqual(reference["ai_impact"]["task"], "도급·발주 구조")
        self.assertEqual(bundle["impact_references"][0]["domain"], "M3")
        markup = render_daily_report(bundle, "M3")
        self.assertNotIn("· AI 판단", markup)
        self.assertIn('<h2 id="incident-title">현장 사고 <span class="report-count">1건</span></h2>', markup)
        self.assertNotIn("· 참조", markup)
        self.assertNotIn("<dt>배정 이유</dt>", markup)

    def test_primary_and_reference_items_share_the_source_section(self):
        judgment = ImpactBatch(items=[ItemImpact(item_id=1, impacts=[impact(domain="M5", task="위험성평가 고도화", ids=(2,))])])
        payload = payload_with_m3()
        payload["reports"]["M5"] = {"primary": [], "references": [], "review": [], "deadline_reminders": []}
        drafts = GeneratedBatch.model_validate({"entries": [
            ENTRY, {**ENTRY, "item_id": 2, "details": ["사다리 최상부 발판 위험", "발판 사용 제한"]},
        ]})
        client = MagicMock()
        client.chat.completions.parse.side_effect = [parsed(judgment), parsed(drafts)]
        bundle = generate_daily_reports(payload, client=client, impact=True)
        bundle["reports"]["M5"]["primary"] = [dict(bundle["reports"]["M5"]["references"][0], ai_impact=None,
                                                   evidence_id=INCIDENT)]

        markup = render_daily_report(bundle, "M5")

        incident = markup.split('<h2 id="incident-title">현장 사고 <span class="report-count">2건</span></h2>', 1)[1].split("</section>", 1)[0]
        self.assertIn('id="incident-1"', incident)
        self.assertIn('id="incident-2"', incident)
        self.assertNotIn("· AI 판단", incident)
        self.assertNotIn("· 주 담당", markup)
        self.assertNotIn("· 참조", markup)

    def test_failed_ai_reference_draft_keeps_the_assignment_reason(self):
        judgment = ImpactBatch(items=[ItemImpact(item_id=1, impacts=[impact(ids=(2,))])])
        invalid = {**ENTRY, "item_id": 2, "details": ["필드가 두 개라", "검증에 실패하는 초안"]}
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            parsed(judgment),
            parsed(GeneratedBatch.model_validate({"entries": [ENTRY, invalid]})),
            parsed(GeneratedBatch.model_validate({"entries": [{**invalid, "item_id": 1}]})),
        ]

        bundle = generate_daily_reports(payload_with_m3(), client=client, impact=True)
        reference = bundle["reports"]["M3"]["references"][0]
        markup = render_daily_report(bundle, "M3")

        self.assertTrue(reference["draft_failed"])
        self.assertEqual(reference["ai_impact"]["task"], "도급·발주 구조")
        self.assertNotIn("· AI 판단", markup)
        self.assertNotIn("<dt>배정 이유</dt>", markup)

    def test_judgment_failure_keeps_the_keyword_assignments(self):
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            APIConnectionError(request=MagicMock()), parsed(GeneratedBatch.model_validate({"entries": [ENTRY]})),
        ]

        bundle = generate_daily_reports(payload_with_m3(), client=client, impact=True)

        self.assertEqual(bundle["impact_references"], [])
        self.assertIn("업무 영향 판단을 건너뛰었습니다", bundle["impact_error"])
        self.assertEqual(len(bundle["reports"]["M6"]["primary"]), 1)

    def test_ai_reference_omitted_by_the_draft_is_not_filled_from_the_source(self):
        judgment = ImpactBatch(items=[ItemImpact(item_id=1, impacts=[impact(ids=(2,))])])
        omitted = {**ENTRY, "item_id": 2, "decision": "omit", "title": "", "facts": "", "details": [],
                   "fact_sources": [], "action_sources": [], "priority": "none", "priority_line": ""}
        client = MagicMock()
        client.chat.completions.parse.side_effect = [
            parsed(judgment), parsed(GeneratedBatch.model_validate({"entries": [ENTRY, omitted]})),
        ]

        bundle = generate_daily_reports(payload_with_m3(), client=client, impact=True)

        self.assertEqual(bundle["reports"]["M3"]["references"], [])
        self.assertIn({"domain": "M3", "evidence_id": INCIDENT, "section": "references"}, bundle["draft_omissions"])

    def test_impact_is_off_unless_requested(self):
        client = MagicMock()
        client.chat.completions.parse.return_value = parsed(GeneratedBatch.model_validate({"entries": [ENTRY]}))

        bundle = generate_daily_reports(payload_with_m3(), client=client)

        self.assertEqual(client.chat.completions.parse.call_count, 1)
        self.assertEqual(bundle["impact_references"], [])


if __name__ == "__main__":
    unittest.main()
