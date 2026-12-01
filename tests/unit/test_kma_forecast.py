"""기상청 단기예보 조회(격자 변환·발표 시각·하루 값 묶기)를 확인합니다. 실제 API는 부르지 않습니다."""
import unittest
from datetime import date, datetime

import requests

from app.collectors.kma.forecast import (KST, PROVINCE_POINTS, base_time, daily_values, grid, precipitation_mm,
                                         today_forecast)

TODAY = date(2026, 12, 1)


def item(category, value, day="20261201", hour="0900"):
    return {"category": category, "fcstValue": value, "fcstDate": day, "fcstTime": hour}


class ForecastTests(unittest.TestCase):
    def test_grid_matches_the_kma_grid_table(self):
        # 기상청 격자표의 대표 값입니다.
        self.assertEqual(grid(*PROVINCE_POINTS["서울"][1:]), (60, 127))
        self.assertEqual(grid(*PROVINCE_POINTS["부산"][1:]), (98, 76))
        self.assertEqual(grid(*PROVINCE_POINTS["대전"][1:]), (67, 100))
        self.assertEqual(len(PROVINCE_POINTS), 17)

    def test_base_time_uses_the_morning_release_only_after_it_is_published(self):
        self.assertEqual(base_time(datetime(2026, 12, 1, 6, 0, tzinfo=KST)), (TODAY, "0500"))
        self.assertEqual(base_time(datetime(2026, 12, 1, 4, 30, tzinfo=KST)), (date(2026, 11, 30), "2300"))

    def test_precipitation_text_is_read_as_millimetres(self):
        self.assertEqual([precipitation_mm(value) for value in ("강수없음", "1mm 미만", "3.0mm", "30.0~50.0mm", "50.0mm 이상")],
                         [0.0, 0.5, 3.0, 30.0, 50.0])

    def test_daily_values_combine_todays_hours_only(self):
        items = [item("PCP", "20.0mm"), item("PCP", "15.0mm", hour="1200"), item("PTY", "1"), item("PTY", "3", hour="2100"),
                 item("TMN", "-13.0", hour="0600"), item("TMX", "2.0", hour="1500"), item("TMP", "-5"), item("WSD", "9.5"),
                 item("WSD", "14.2", hour="1500"), item("PCP", "80.0mm", day="20261202")]

        self.assertEqual(daily_values(items, TODAY), {"precipitation_mm": 35.0, "precipitation_type": "눈",
                                                      "max_temperature_c": 2.0, "min_temperature_c": -13.0,
                                                      "wind_speed_ms": 14.2})
        self.assertIsNone(daily_values(items, date(2026, 12, 3)))

    def test_without_tmx_tmn_hourly_temperatures_are_used(self):
        items = [item("TMP", "31"), item("TMP", "34", hour="1500"), item("PTY", "0")]

        values = daily_values(items, TODAY)

        self.assertEqual((values["max_temperature_c"], values["min_temperature_c"], values["precipitation_type"]),
                         (34.0, 31.0, None))

    def test_today_forecast_needs_a_key_and_todays_date(self):
        now = datetime(2026, 12, 1, 6, 0, tzinfo=KST)
        calls = []

        def fetch(key, nx, ny, base_date, base_hour):
            calls.append((nx, ny, base_date, base_hour))
            if (nx, ny) == (60, 127):
                raise requests.Timeout("느림")
            return [item("TMN", "-12.5", hour="0600"), item("TMX", "1.0", hour="1500")]

        self.assertIsNone(today_forecast(TODAY, now=now, key=None, fetch=fetch))
        self.assertIsNone(today_forecast(date(2026, 11, 18), now=now, key="k", fetch=fetch))
        self.assertEqual(calls, [])

        result = today_forecast(TODAY, now=now, key="k", fetch=fetch)

        self.assertEqual((result["date"], result["base"]), ("2026-12-01", "2026-12-01 05:00"))
        self.assertEqual(len(calls), 17)
        self.assertEqual(result["errors"], {"서울": "Timeout"})
        self.assertEqual(len(result["provinces"]), 16)
        self.assertEqual(result["provinces"][0]["values"]["min_temperature_c"], -12.5)

    def test_morning_release_takes_todays_low_from_the_two_oclock_release(self):
        now = datetime(2026, 12, 1, 6, 0, tzinfo=KST)
        calls = []

        def fetch(key, nx, ny, base_date, base_hour):
            calls.append(base_hour)
            if base_hour == "0500":
                # 05시 발표분은 06시부터라 오늘 TMN이 없고, 06시 이후 기온 최저는 -9℃입니다.
                return [item("TMP", "-9", hour="0600"), item("TMX", "1.0", hour="1500")]
            return [item("TMN", "-13.0", hour="0600")]

        result = today_forecast(TODAY, now=now, key="k", fetch=fetch)

        self.assertEqual(result["provinces"][0]["values"]["min_temperature_c"], -13.0)
        self.assertEqual(calls.count("0200"), 17)


if __name__ == "__main__":
    unittest.main()
