import unittest

from app.reports.drafting import generate_daily_reports
from app.reports.render import check_siren_url_template, render_daily_report, render_index
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client


def sections(markup):
    """섹션별 HTML을 나눕니다. 분야마다 섹션 순서가 다르고 빈 섹션은 없으므로 화면에 나온 순서대로 자릅니다."""

    found = sorted((markup.index(f'id="{code}-title"'), code) for code in ("incident", "law", "verdict", "policy")
                   if f'id="{code}-title"' in markup)
    ends = [position for position, _ in found[1:]] + [len(markup)]
    return {code: markup[position:end] for (position, code), end in zip(found, ends)}


def siren(base, key, accident_date, accident_time, title):
    return key, {**base, "title": title, "accident_date": accident_date, "accident_time": accident_time}


class SectionLayoutTests(unittest.TestCase):
    def test_empty_day_leaves_out_every_section_in_a_domain_report(self):
        bundle = generate_daily_reports(evidence_payload(section=None))
        markup = render_daily_report(bundle, "M6")

        self.assertEqual(sections(markup), {})
        self.assertIn("새로 배정된 소식이 없습니다", markup)

    def test_items_are_split_by_source_and_deadlines_stay_in_the_header(self):
        bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
        markup = render_daily_report(bundle, "M6")
        header = markup.split('id="priority-title"', 1)[0]
        parts = sections(markup)

        self.assertIn(f"○ {ENTRY['title']} <span class=\"review-label\">· 주 담당</span>", parts["incident"])
        self.assertIn("주요 마감일 · 의견 제출", header)
        self.assertIn('id="deadline-1"', header)
        self.assertEqual(list(parts), ["incident"])  # 소식이 없는 법령·판결·보도자료 섹션은 싣지 않습니다.
        self.assertNotIn("report-badge", markup)

    def test_domains_order_sections_by_role(self):
        from app.reports.render import section_order

        self.assertEqual(section_order("M1"), ["verdict", "incident", "law", "policy"])
        self.assertEqual(section_order("M2")[0], "law")
        self.assertEqual(section_order(), ["incident", "law", "verdict", "policy"])

    def test_sirens_are_ordered_by_accident_date_and_time(self):
        bundle = generate_daily_reports(evidence_payload(), client=model_client(ENTRY))
        entry = bundle["reports"]["M6"]["primary"][0]
        base = bundle["evidence"][INCIDENT]
        records = dict((
            siren(base, "siren:old", "2026-11-20", "15:00:00", "오래된 사고"),
            siren(base, "siren:morning", "2026-11-23", "09:00:00", "오전 사고"),
            siren(base, "siren:evening", "2026-11-23", "18:30:00", "저녁 사고"),
        ))
        bundle["evidence"] = records
        bundle["reports"]["M6"]["primary"] = [
            {**entry, "evidence_id": key, "title": record["title"]} for key, record in records.items()
        ]
        bundle["reports"]["M6"]["priorities"] = []
        incident = sections(render_daily_report(bundle, "M6"))["incident"]
        positions = [incident.index(title) for title in ("저녁 사고", "오전 사고", "오래된 사고")]

        self.assertEqual(positions, sorted(positions))

    def test_siren_links_open_the_frontend_detail_page_when_configured(self):
        payload = evidence_payload()
        payload["evidence"][INCIDENT]["related_news"] = [{
            "title": "사다리 추락 보도", "source_url": "https://example.test/news", "relation_type": "RELATED_NEWS",
        }]
        payload["evidence"][INCIDENT]["similar_accidents"] = [{
            "siren_id": "11111111-1111-1111-1111-111111111111", "accident_date": "2026-10-01",
            "summary": "사다리 작업 중 추락", "source_url": "https://example.test/old-kosha",
        }]
        bundle = generate_daily_reports(payload, client=model_client(ENTRY))
        template = "https://app.example.test/sirens/{siren_id}"
        parts = sections(render_daily_report(bundle, "M6", siren_url=template))

        self.assertIn('href="https://app.example.test/sirens/example"', parts["incident"])
        self.assertIn('href="https://example.test/kosha"', parts["incident"])
        # 관련 보도와 과거 유사 사고는 별도 섹션 없이 그 사고 항목의 근거 아래에 붙습니다.
        self.assertNotIn('id="news-title"', "".join(parts.values()))
        entry = parts["incident"].split('<article id="incident-1"', 1)[1].split("</article>", 1)[0]
        self.assertIn('<dt>관련 보도</dt><dd class="report-source"><ul class="report-news-list"><li><a href="https://example.test/news"',
                      entry)
        self.assertIn('<dt>과거 유사 사고</dt>', entry)
        self.assertIn('href="https://app.example.test/sirens/11111111-1111-1111-1111-111111111111"', entry)
        self.assertLess(entry.index("<dt>근거</dt>"), entry.index("<dt>관련 보도</dt>"))

        default = sections(render_daily_report(bundle, "M6"))
        self.assertNotIn("app.example.test", "".join(default.values()))
        self.assertIn('href="https://example.test/old-kosha"', default["incident"])

    def test_standalone_accident_uses_the_incident_section_and_publisher_citation(self):
        payload = evidence_payload()
        record = payload["evidence"][INCIDENT]
        record.update(feed="NAVER_NEWS", source_url="https://example.test/publisher", prevention_measures=[])
        entry = {**ENTRY, "action_sources": [2], "priority": "none", "priority_line": ""}
        bundle = generate_daily_reports(payload, client=model_client(entry))

        part = sections(render_daily_report(bundle, "M6"))["incident"]

        self.assertIn(entry["title"], part)
        self.assertIn("언론사 원문", part)
        self.assertIn('href="https://example.test/publisher"', part)

    def test_invalid_siren_url_template_is_rejected(self):
        self.assertIsNone(check_siren_url_template(""))

        for template in ("https://app.example.test/sirens", "javascript:alert({siren_id})", "/sirens/{siren_id}"):
            with self.assertRaises(ValueError):
                check_siren_url_template(template)


def shared_bundle():
    """M6 주 담당, M5 참조로 같은 사이렌이 배정되고 M6에 마감 알림이 있는 bundle입니다."""

    bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
    entry = bundle["reports"]["M6"]["primary"][0]
    bundle["reports"]["M5"] = {
        "name": "위험성평가", "primary": [], "review": [], "deadline_reminders": [], "priorities": [],
        "references": [{**entry, "title": "참조용 제목"}],
    }
    return bundle


class DeadlineTableTests(unittest.TestCase):
    def test_deadline_shows_the_date_without_time(self):
        payload = evidence_payload(section=None, reminder=True)
        payload["evidence"]["document:notice"]["deadline_time"] = "18:00"
        markup = render_daily_report(generate_daily_reports(payload), "M6")

        self.assertIn('<time datetime="2026-11-26">11. 26.</time>', markup)
        self.assertNotIn("18:00", markup)

    def test_review_candidate_deadline_is_listed_without_the_label(self):
        payload = evidence_payload(section=None, reminder=True)
        payload["reports"]["M6"]["deadline_reminders"][0]["routing_status"] = "review"
        bundle = generate_daily_reports(payload)

        markup = render_daily_report(bundle, "M6")
        deadlines = markup.split('id="deadline-title"', 1)[1].split('id="priority-title"', 1)[0]

        self.assertIn('id="deadline-1"', deadlines)
        self.assertNotIn("검토 후보", deadlines)


class CompanyIndexTests(unittest.TestCase):
    def test_shared_item_is_listed_once_with_links_to_each_domain_card(self):
        bundle = shared_bundle()
        parts = sections(render_index(bundle))

        self.assertEqual(parts["incident"].count('class="report-item report-brief"'), 1)
        self.assertIn(ENTRY["title"], parts["incident"])
        self.assertNotIn("참조용 제목", parts["incident"])
        self.assertIn('href="M6.html#incident-1">M6 주 담당</a>', parts["incident"])
        self.assertIn('href="M5.html#incident-1">M5 참조</a>', parts["incident"])
        self.assertIn('id="incident-1"', render_daily_report(bundle, "M5"))

    def test_deadline_and_priority_link_to_the_domain_report(self):
        markup = render_index(shared_bundle())
        parts = sections(markup)

        header = markup.split('id="priority-title"', 1)[0]
        self.assertIn("주요 마감일 · 의견 제출", header)
        self.assertIn('href="M6.html#deadline-1">M6</a>', header)
        self.assertIn("<span class=\"deadline-dday\">D-1</span>", header)
        self.assertNotIn("의견 제출 안내", parts["law"])
        priority = markup.split('id="priority-title"', 1)[1].split('id="incident-title"', 1)[0]
        self.assertIn('href="M6.html#incident-1">M6</a>', priority)
        self.assertIn('href="M6.html#deadline-1">M6</a>', priority)

    def test_shared_priority_ranks_the_strongest_reason_and_keeps_both_links(self):
        bundle = shared_bundle()
        reports = bundle["reports"]
        work_priority = next(item for item in reports["M6"]["priorities"] if item["evidence_id"] == INCIDENT)
        reports["M5"]["priorities"] = [{**work_priority, "reason": "operational_change", "text": "나중에 점검표 변경"}]
        bundle["reports"] = {"M5": reports["M5"], "M6": reports["M6"]}

        priority = render_index(bundle).split('id="priority-title"', 1)[1].split('id="incident-title"', 1)[0]

        self.assertLess(priority.index(ENTRY["priority_line"]), priority.index("공식 의견 제출"))
        self.assertNotIn("나중에 점검표 변경", priority)
        self.assertIn('href="M5.html#incident-1">M5</a>', priority)
        self.assertIn('href="M6.html#incident-1">M6</a>', priority)

    def test_empty_day_shows_no_news_in_every_section(self):
        markup = render_index(generate_daily_reports(evidence_payload(section=None)))

        for code, part in sections(markup).items():
            self.assertIn("소식 없음", part, code)

        self.assertIn("새로 배정된 소식이 없습니다", markup)

    def test_index_siren_link_uses_the_frontend_template(self):
        markup = render_index(shared_bundle(), siren_url="https://app.example.test/sirens/{siren_id}")

        self.assertIn('href="https://app.example.test/sirens/example"', sections(markup)["incident"])


if __name__ == "__main__":
    unittest.main()
