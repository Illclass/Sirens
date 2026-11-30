"""에이전트 브리핑 공식 통계 계산(분기 값·증감·전망·계절성·연관성)을 확인합니다."""
import unittest
from datetime import date, datetime, timezone

from app.reports.agent_statistics import build_statistics

QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}
COLLECTED = datetime(2026, 11, 22, tzinfo=timezone.utc)


def row(year, quarter, name, fatalities, *, kind="provisional", dimension="accident_type", scope="all",
        total=False, accidents=None):
    month, day = QUARTER_END[quarter]
    return {"statistics_kind": kind, "period_start": date(year, 1, 1), "period_end": date(year, month, day),
            "dimension": dimension, "scope": scope, "category_name": name, "is_total": total,
            "accident_count": fatalities if accidents is None else accidents, "fatality_count": fatalities,
            "source_url": "https://example.test/stats", "collected_at": COLLECTED}


def cumulative(name, quarters_by_year, **options):
    """{연도: [분기 값...]}를 연초부터의 누적 행으로 바꿉니다."""

    rows = []

    for year, values in quarters_by_year.items():
        running = 0

        for quarter, value in enumerate(values, 1):
            running += value
            rows.append(row(year, quarter, name, running, **options))

    return rows


def dataset():
    """2022~2025년은 4개 분기, 2026년은 3분기까지 있는 통계입니다."""

    years = {2022: [40, 50, 60, 50], 2023: [40, 50, 60, 50], 2024: [40, 50, 60, 50], 2025: [40, 50, 60, 50],
             2026: [30, 40, 50]}
    falls = {2022: [20, 25, 30, 25], 2023: [20, 25, 30, 25], 2024: [20, 25, 30, 25], 2025: [20, 25, 30, 25],
             2026: [10, 15, 20]}
    # 끼임은 떨어짐과 같은 계절 흐름(3분기에 많음)이라 분기 값이 함께 움직이고, 2026년 누적은 늘었습니다.
    caught = {2022: [10, 13, 16, 13], 2023: [10, 13, 16, 13], 2024: [10, 13, 16, 13], 2025: [8, 11, 14, 11],
              2026: [10, 13, 16]}
    rows = cumulative("합계", years, total=True) + cumulative("떨어짐", falls) + cumulative("끼임", caught)
    # 확정치는 연간만 있습니다. 2022년은 잠정(200)과 다른 확정치(210)를 둡니다.
    rows.append(row(2022, 4, "합계", 210, kind="final", total=True))
    return rows


class AgentStatisticsTests(unittest.TestCase):
    def test_quarterly_values_come_from_cumulative_and_final_wins_for_annual(self):
        result = build_statistics(dataset())
        overall = result["overall"]

        self.assertEqual([(point["year"], point["quarter"], point["fatalities"]) for point in overall["quarterly"][:4]],
                         [(2022, 1, 40), (2022, 2, 50), (2022, 3, 60), (2022, 4, 50)])
        self.assertEqual(overall["annual"][0], {"year": 2022, "accidents": 210, "fatalities": 210, "kind": "final"})
        self.assertEqual(overall["annual"][-1]["kind"], "provisional")
        self.assertEqual((result["basis"]["year"], result["basis"]["quarter"]), (2026, 3))

    def test_year_to_date_compares_same_period_last_year(self):
        overall = build_statistics(dataset())["overall"]

        # 2026년 1~3분기 120명, 2025년 같은 기간 150명.
        self.assertEqual({key: overall["year_to_date"][key] for key in ("current", "previous", "change", "rate")},
                         {"current": 120, "previous": 150, "change": -30, "rate": -20.0})

    def test_this_year_forecast_scales_year_to_date_by_past_ratios(self):
        forecast = build_statistics(dataset())["overall"]["forecast"]

        # 지난해들 모두 연간 200 ÷ 3분기 누적 150 = 1.333… 이므로 120 × 1.333 = 160.
        self.assertEqual(forecast["this_year"], {"low": 160, "mid": 160, "high": 160, "basis_years": 4,
                                                 "year_to_date": 120})
        self.assertIsNotNone(forecast["next_year"])

    def test_small_categories_get_no_rate_or_forecast(self):
        rows = dataset() + cumulative("감전", {2025: [1, 1, 1, 1], 2026: [2, 2, 2]})
        shock = next(item for item in build_statistics(rows)["accident_types"]["all"] if item["name"] == "감전")

        self.assertEqual(shock["year_to_date"]["change"], 3)
        self.assertIsNone(shock["year_to_date"]["rate"])
        self.assertIsNone(shock["forecast"]["this_year"])

    def test_revised_cumulative_never_gives_negative_quarter_or_low_forecast(self):
        rows = dataset()
        # 2025년 4분기 누적이 3분기보다 1 작게 고쳐진 소수 유형입니다.
        rows += [row(2025, 1, "넘어짐", 10), row(2025, 2, "넘어짐", 20), row(2025, 3, "넘어짐", 31),
                 row(2025, 4, "넘어짐", 30)]
        slip = next(item for item in build_statistics(rows)["accident_types"]["all"] if item["name"] == "넘어짐")
        fourth = slip["quarterly"][-1]

        self.assertEqual((fourth["fatalities"], fourth.get("adjusted")), (0, True))

    def test_seasonality_and_rankings(self):
        result = build_statistics(dataset())
        falls = next(item for item in result["accident_types"]["all"] if item["name"] == "떨어짐")

        self.assertEqual(falls["seasonality"]["peak_quarter"], 3)
        self.assertAlmostEqual(sum(falls["seasonality"]["shares"]), 100, delta=0.5)
        self.assertEqual(result["rankings"]["accident_types"]["rising"][0]["name"], "끼임")
        self.assertEqual(result["rankings"]["accident_types"]["falling"][0]["name"], "떨어짐")

    def test_correlation_lists_types_that_move_together(self):
        result = build_statistics(dataset())

        self.assertEqual([(pair["a"], pair["b"]) for pair in result["correlations"]], [("끼임", "떨어짐")])
        self.assertEqual(len(result["correlations"][0]["points"]), result["correlations"][0]["n"])

    def test_fingerprint_follows_values_not_collection_time(self):
        rows = dataset()
        recollected = [{**item, "collected_at": datetime(2026, 12, 1, tzinfo=timezone.utc)} for item in rows]
        revised = [{**item, "fatality_count": item["fatality_count"] + 1} if item["category_name"] == "끼임" else item
                   for item in rows]

        fingerprint = build_statistics(rows)["basis"]["fingerprint"]
        self.assertEqual(build_statistics(recollected)["basis"]["fingerprint"], fingerprint)
        self.assertNotEqual(build_statistics(revised)["basis"]["fingerprint"], fingerprint)

    def test_requires_provisional_total(self):
        with self.assertRaisesRegex(ValueError, "잠정 통계"):
            build_statistics([row(2024, 4, "합계", 100, kind="final", total=True)])


if __name__ == "__main__":
    unittest.main()
