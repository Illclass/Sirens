import json
from hashlib import sha256
from unittest import TestCase
from unittest.mock import patch

from app.collectors.moel.fatal_accident_statistics import Period, TABLES, collect
from app.storage.s3_client import S3BucketSettings
from scripts.moel.fatal_accident_statistics.run import archive_responses
from tests.unit.test_siren_images import S3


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

        return payload, json.dumps(payload, ensure_ascii=False).encode()

    return request


class FatalAccidentStatisticsTests(TestCase):
    period = Period("provisional", 2022, 1)

    def test_archives_exact_responses_with_same_hashes_as_statistics_rows(self):
        with patch("app.collectors.moel.fatal_accident_statistics._request", side_effect=source_response(3, 3)):
            dataset = collect(self.period)

        client = S3()
        settings = S3BucketSettings("offline-moel", "ap-northeast-2")
        keys = archive_responses(dataset, settings=settings, client=client)
        self.assertEqual(archive_responses(dataset, settings=settings, client=client), keys)
        self.assertEqual(len(client.puts), len(TABLES))

        for group, raw in dataset.responses:
            digest = sha256(raw).hexdigest()
            self.assertEqual(keys[group], f"moel/statistics/originals/provisional/2022-01-01/2022-03-31/{group}/{digest}.json")
            scopes = {scope for _, _, scope in TABLES[group]}
            self.assertEqual({row.response_sha256 for row in dataset.rows if row.scope in scopes}, {digest})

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
