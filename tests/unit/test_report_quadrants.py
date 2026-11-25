import unittest

from app.reports.drafting import generate_daily_reports
from app.reports.render import check_siren_url_template, render_daily_report
from tests.unit.test_report_drafting import ENTRY, INCIDENT, evidence_payload, model_client


def quadrants(markup):
    """4분할 칸별 HTML을 순서대로 나눕니다."""

    parts = {}
    rest = markup.split('id="incident-title"', 1)[1]

    for current, following in (("incident", "law"), ("law", "policy"), ("policy", "news")):
        parts[current], rest = rest.split(f'id="{following}-title"', 1)

    parts["news"] = rest
    return parts


def siren(base, key, accident_date, accident_time, title):
    return key, {**base, "title": title, "accident_date": accident_date, "accident_time": accident_time}


class QuadrantLayoutTests(unittest.TestCase):
    def test_empty_day_marks_every_quadrant_as_no_news(self):
        bundle = generate_daily_reports(evidence_payload(section=None))
        parts = quadrants(render_daily_report(bundle, "M6"))

        for code, part in parts.items():
            self.assertIn("소식 없음", part, code)

    def test_items_are_split_by_source_and_deadlines_move_to_the_law_quadrant(self):
        bundle = generate_daily_reports(evidence_payload(reminder=True), client=model_client(ENTRY))
        parts = quadrants(render_daily_report(bundle, "M6"))

        self.assertIn(ENTRY["title"], parts["incident"])
        self.assertIn("주 담당", parts["incident"])
        self.assertIn('id="deadline-1"', parts["law"])
        self.assertNotIn("소식 없음", parts["law"])
        self.assertIn("소식 없음", parts["policy"])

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
        incident = quadrants(render_daily_report(bundle, "M6"))["incident"]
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
        parts = quadrants(render_daily_report(bundle, "M6", siren_url=template))

        self.assertIn('href="https://app.example.test/sirens/example"', parts["incident"])
        self.assertIn('href="https://example.test/kosha"', parts["incident"])
        self.assertIn('href="#incident-1"', parts["news"])
        self.assertIn('href="https://example.test/news"', parts["news"])
        self.assertIn('href="https://app.example.test/sirens/11111111-1111-1111-1111-111111111111"', parts["news"])

        default = quadrants(render_daily_report(bundle, "M6"))
        self.assertNotIn("app.example.test", "".join(default.values()))
        self.assertIn('href="https://example.test/old-kosha"', default["news"])

    def test_invalid_siren_url_template_is_rejected(self):
        self.assertIsNone(check_siren_url_template(""))

        for template in ("https://app.example.test/sirens", "javascript:alert({siren_id})", "/sirens/{siren_id}"):
            with self.assertRaises(ValueError):
                check_siren_url_template(template)


if __name__ == "__main__":
    unittest.main()
