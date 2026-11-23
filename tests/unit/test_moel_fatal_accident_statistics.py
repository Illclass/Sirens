from unittest import TestCase
from unittest.mock import patch

from app.collectors.moel.fatal_accident_statistics import Period, TABLES, collect


def source_response(construction_count, employee_count):
    def row(code, name, count):
        return {
            "sttcClsCd": code,
            "sttcClsNm": name,
            "thisYearIcdnCnt": count,
            "thisYearDcsdCnt": count,
        }

    national = construction_count + 4

    def request(session, period, group):
        counts = {
            "construction": construction_count,
            "construction_contract_amount": construction_count,
            "construction_employee_count": employee_count,
            "manufacturing": 2,
            "manufacturing_employee_count": 2,
            "other": 2,
            "other_employee_count": 2,
        }
        payload = {"totList": [row(None, None, national)]}

        for key, _, scope in TABLES[group]:
            count = counts.get(scope, national)
            payload[key] = [row("00", "총계", count), row("01", "예시", count)]

        return payload, "a" * 64

    return request


class FatalAccidentStatisticsTests(TestCase):
    period = Period("provisional", 2022, 1)

    def test_omits_unavailable_construction_employee_table(self):
        with patch("app.collectors.moel.fatal_accident_statistics._request", side_effect=source_response(3, 0)):
            dataset = collect(self.period)

        scopes = {row.scope for row in dataset.rows}
        self.assertIn("construction_contract_amount", scopes)
        self.assertNotIn("construction_employee_count", scopes)

    def test_keeps_construction_employee_table_with_real_zero_total(self):
        with patch("app.collectors.moel.fatal_accident_statistics._request", side_effect=source_response(0, 0)):
            dataset = collect(self.period)

        self.assertIn("construction_employee_count", {row.scope for row in dataset.rows})

    def test_rejects_nonzero_inconsistent_construction_employee_table(self):
        with patch("app.collectors.moel.fatal_accident_statistics._request", side_effect=source_response(3, 2)):
            with self.assertRaisesRegex(ValueError, "건설업 유형·근로자 수"):
                collect(self.period)
