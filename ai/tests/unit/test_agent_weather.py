"""날씨별 주의 사고·대비·관련 사고(agent_weather)를 확인합니다."""
import re
import unittest
from datetime import date
from unittest.mock import MagicMock

from app.reports.agent.weather import (HAZARDS, WEATHER_KIND, build_weather_guide, forecast_hazards, load_weather_news,
                                        hazard_groups, load_weather_sirens, province_message,
                                        upcoming_hazards)

AS_OF = date(2026, 12, 1)


def hazard(code):
    return next(item for item in HAZARDS if item["code"] == code)


def connection_returning(rows):
    connection = MagicMock()
    connection.execute.return_value.fetchall.return_value = rows
    return connection


class WeatherPatternTests(unittest.TestCase):
    def test_siren_patterns_catch_weather_causes_but_not_lookalike_words(self):
        snow = hazard("heavy_snow")["siren"]
        self.assertTrue(re.search(snow, "적설로 인해 창고 가설건축물이 무너지며"))
        self.assertTrue(re.search(snow, "지붕 위 제설 작업 중 떨어져"))
        # '정제설비', '비계'처럼 날씨 단어가 낱말 안에 든 경우는 잡지 않습니다.
        self.assertIsNone(re.search(snow, "정제설비 내부에서 플랜지를 해체하자"))
        self.assertIsNone(re.search(hazard("heavy_rain")["siren"], "비계 위에서 자재를 옮기다 떨어져"))
        self.assertTrue(re.search(hazard("heavy_rain")["siren"], "지게차 운행 중 빗길에 미끄러지면서"))
        self.assertTrue(re.search(hazard("wind")["siren"], "벌도목이 바람에 의해 쓰러지면서"))

    def test_every_hazard_has_risks_advice_and_patterns(self):
        for item in HAZARDS:
            self.assertTrue(item["risks"] and item["advice"] and item["siren"] and item["news"], item["code"])
            # 대비 문구는 화면에 그대로 나가므로 존댓말로 끝납니다.
            self.assertTrue(all(text.endswith("니다.") for text in item["advice"]), item["code"])


class ForecastTests(unittest.TestCase):
    def test_forecast_values_pick_the_matching_hazards(self):
        self.assertEqual(forecast_hazards({"min_temperature_c": -13, "precipitation_type": "눈"}), ["heavy_snow", "cold"])
        self.assertEqual(forecast_hazards({"max_temperature_c": 34, "precipitation_mm": 40}), ["heavy_rain", "heat"])
        self.assertEqual(forecast_hazards({"wind_speed_ms": 14}), ["wind"])
        # 문턱 아래이거나 값이 없으면 고르지 않습니다.
        self.assertEqual(forecast_hazards({"min_temperature_c": -5, "precipitation_mm": 10, "precipitation_type": "비"}), [])
        self.assertEqual(forecast_hazards({}), [])

    def test_hazards_without_forecast_are_left_to_warnings_or_season(self):
        self.assertEqual({item["code"] for item in HAZARDS if not item["forecast"]}, {"typhoon", "thaw", "dry_fire"})


class WeatherGuideTests(unittest.TestCase):
    def test_sirens_keep_the_weather_phrase_and_a_readable_excerpt(self):
        description = "'24년 11월 28일(목) 11:53경 경기 안성시 소재 공장에서 적설로 인해 자재창고 지붕이 무너지며 깔려 사망"
        rows = [("s1", "무너짐", "경기 안성시", "제조업", date(2024, 11, 28), description)]

        found = load_weather_sirens(connection_returning(rows), hazard("heavy_snow")["siren"], AS_OF)

        self.assertEqual(found[0]["weather_phrase"], "적설")
        self.assertEqual(found[0]["accident_date"], "2024-11-28")
        self.assertEqual(found[0]["deaths"], 1)
        self.assertTrue(found[0]["excerpt"].startswith("'24년 11월 28일"))

    def test_court_news_is_not_used_as_a_weather_accident(self):
        rows = [(1, "NAVER_NEWS", date(2026, 9, 4), "강풍에 쓰러졌나…바지선 크레인 전도 1명 사망", "https://example.com/1"),
                (2, "NAVER_NEWS", date(2026, 9, 1), "폭염 속 숨진 노동자 사건 대표 징역형 선고", "https://example.com/2")]

        found = load_weather_news(connection_returning(rows), hazard("wind")["news"], AS_OF, ("NAVER_NEWS",))

        self.assertEqual([item["document_id"] for item in found], [1])

    def test_guide_lists_every_hazard_and_marks_this_months_season(self):
        guide = build_weather_guide(connection_returning([]), AS_OF)

        self.assertEqual(guide["kind"], WEATHER_KIND)
        self.assertEqual([item["code"] for item in guide["hazards"]], [item["code"] for item in HAZARDS])
        self.assertEqual(guide["season"], ["heavy_snow", "cold", "dry_fire"])
        self.assertIsNone(guide["upcoming"])
        self.assertEqual(build_weather_guide(connection_returning([]), date(2026, 7, 10))["season"], ["heavy_rain", "heat"])
        self.assertEqual(build_weather_guide(connection_returning([]), date(2026, 4, 10))["season"], ["wind", "dry_fire"])
        self.assertEqual(guide["hazards"][0]["warnings"], ["호우주의보", "호우경보"])
        self.assertEqual(guide["hazards"][0]["forecast"], {"precipitation_mm": {"gte": 30}})

    def test_upcoming_is_only_next_months_season_and_hidden_otherwise(self):
        # 10월은 계절 항목이 없어 11월에 시작하는 건조기 화재를 미리 보여줍니다.
        october = build_weather_guide(connection_returning([]), date(2026, 10, 5))
        self.assertEqual((october["season"], october["upcoming"]), ([], {"month": 11, "codes": ["dry_fire"]}))
        # 다음 달에도 시작하는 항목이 없으면 None(날씨 칸 숨김)입니다.
        self.assertIsNone(upcoming_hazards(date(2026, 10, 5), hazards=[{"code": "heat", "months": [7]}]))


    def test_today_lists_each_provinces_hazards_from_the_forecast(self):
        def forecast(as_of):
            return {"date": as_of.isoformat(), "base": "2026-12-01 05:00", "source": "기상청 단기예보", "errors": {},
                    "provinces": [{"province": "강원", "point": "춘천",
                                   "values": {"min_temperature_c": -13.0, "precipitation_type": "눈"}},
                                  {"province": "부산", "point": "부산", "values": {"min_temperature_c": 4.0}}]}

        guide = build_weather_guide(connection_returning([]), AS_OF, forecast=forecast)

        # 대비 항목이 있는 도만 남기고, 받은 도 수는 checked로 남깁니다.
        self.assertEqual([(item["province"], item["hazards"]) for item in guide["today"]["provinces"]],
                         [("강원", ["heavy_snow", "cold"])])
        self.assertEqual(guide["today"]["provinces"][0]["message"],
                         "강원은 오늘 눈 예보로 대설 대비 대상, 최저기온 -13℃로 한파 기준(-12℃ 이하)에 해당합니다. "
                         "쌓인 눈의 무게로 창고·가설건축물 지붕 무너짐, 결빙된 통로·계단 미끄러짐에 주의하세요.")
        self.assertEqual(guide["today"]["checked"], 2)
        self.assertEqual([group["hazard"] for group in guide["today"]["groups"]], ["heavy_snow", "cold"])
        self.assertNotIn("today_error", guide)

    def test_province_message_names_the_value_the_threshold_and_the_risks(self):
        self.assertEqual(province_message("서울", {"max_temperature_c": 34.0}, ["heat"]),
                         "서울은 오늘 최고기온 34℃로 폭염 기준(33℃ 이상)에 해당합니다. "
                         "옥외·고온 작업 중 온열질환(열사병·열탈진), 혼자 작업하다 쓰러진 뒤 늦게 발견에 주의하세요.")
        self.assertTrue(province_message("부산", {"wind_speed_ms": 15.2}, ["wind"])
                        .startswith("부산은 오늘 최대 풍속 15.2m/s로 강풍 기준(14m/s 이상)에 해당합니다."))
        self.assertTrue(province_message("경기", {"precipitation_mm": 45.0}, ["heavy_rain"])
                        .startswith("경기는 오늘 일 강수량 45mm로 호우·장마 기준(30mm 이상)에 해당합니다."))

    def test_groups_bundle_provinces_by_hazard_with_the_most_severe_first(self):
        def province(name, **values):
            return {"province": name, "values": values, "hazards": forecast_hazards(values)}

        provinces = [province("충북", min_temperature_c=-12.5), province("강원", min_temperature_c=-15.0, precipitation_type="눈"),
                     province("경북", min_temperature_c=-13.0), province("경기", min_temperature_c=-12.0),
                     province("전북", precipitation_type="눈")]
        groups = hazard_groups(provinces)

        # 걸린 도가 많은 항목부터, 도는 값이 심한 순입니다.
        self.assertEqual([(group["hazard"], group["count"], group["provinces"]) for group in groups],
                         [("cold", 4, ["강원", "경북", "충북", "경기"]), ("heavy_snow", 2, ["강원", "전북"])])
        self.assertEqual(groups[0]["message"],
                         "오늘 강원·경북·충북 등 4개 시도의 최저기온이 -12℃ 이하로 한파 기준에 해당합니다(가장 낮은 곳 강원 -15℃). "
                         "결빙된 통로·계단 미끄러짐, 콘크리트 보온용 갈탄·난로 사용 공간의 일산화탄소 중독에 주의하세요.")
        self.assertTrue(groups[1]["message"].startswith("오늘 강원·전북에 눈 예보가 있어 대설 대비 대상입니다."))

    def test_snow_group_uses_the_forecast_types_actually_seen(self):
        def snow(name, kind):
            return {"province": name, "values": {"precipitation_type": kind}, "hazards": ["heavy_snow"]}

        mixed = hazard_groups([snow("강원", "비/눈"), snow("경기", "비/눈")])
        self.assertTrue(mixed[0]["message"].startswith("오늘 강원·경기에 비/눈 예보가 있어 대설 대비 대상입니다."))
        both = hazard_groups([snow("강원", "눈"), snow("경기", "비/눈")])
        self.assertTrue(both[0]["message"].startswith("오늘 강원·경기에 눈·비/눈 예보가 있어"))

    def test_group_of_one_province_reads_like_its_own_message_and_many_read_as_nationwide(self):
        one = hazard_groups([{"province": "서울", "values": {"max_temperature_c": 34.0}, "hazards": ["heat"]}])
        self.assertEqual(one[0]["message"], province_message("서울", {"max_temperature_c": 34.0}, ["heat"]))

        many = hazard_groups([{"province": f"도{index}", "values": {"max_temperature_c": 33.0 + index}, "hazards": ["heat"]}
                              for index in range(12)])
        self.assertTrue(many[0]["message"].startswith("오늘 전국 대부분(12개 시도)의 최고기온이 33℃ 이상으로"))

    def test_every_province_failing_is_not_shown_as_a_calm_day(self):
        def all_failed(as_of):
            return {"date": as_of.isoformat(), "base": "2026-12-01 05:00", "source": "기상청 단기예보", "provinces": [],
                    "errors": {"서울": "JSONDecodeError", "부산": "JSONDecodeError"}}

        guide = build_weather_guide(connection_returning([]), AS_OF, forecast=all_failed)

        self.assertIsNone(guide["today"])
        self.assertIn("JSONDecodeError", guide["today_error"])

    def test_forecast_failure_leaves_today_empty_but_keeps_the_guide(self):
        def broken(as_of):
            raise RuntimeError("기상청 점검")

        guide = build_weather_guide(connection_returning([]), AS_OF, forecast=broken)

        self.assertIsNone(guide["today"])
        self.assertEqual(guide["today_error"], "RuntimeError: 기상청 점검")
        self.assertEqual(len(guide["hazards"]), len(HAZARDS))
        self.assertIsNone(build_weather_guide(connection_returning([]), AS_OF, forecast=lambda as_of: None)["today"])


if __name__ == "__main__":
    unittest.main()
