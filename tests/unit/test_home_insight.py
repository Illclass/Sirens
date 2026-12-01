"""홈 '오늘의 인사이트' 한 줄(후보 계산·문턱·우선순위)과 이슈 설명의 당부 차단을 확인합니다."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.reports import home_insight as insight
from app.reports.home_generation import GeneratedHome, HomeSummaryError, validate_home

TARGET, AS_OF = date(2026, 11, 17), date(2026, 11, 18)


def siren(key, kind, description, region="경기 김포시"):
    return key, {"feed": "KOSHA_SIRENS", "published_date": "2026-11-17", "accident_type": kind, "title": "",
                 "description": description, "region": region}


def connection_returning(rows):
    connection = MagicMock()
    connection.execute.return_value.fetchall.return_value = rows
    return connection


class InsightTests(unittest.TestCase):
    def test_weekly_rise_needs_three_and_one_and_a_half_times_the_weekly_average(self):
        rows = [("떨어짐", 8, 14), ("끼임", 2, 0), ("맞음", 3, 12)]

        found = insight.weekly_rise(connection_returning(rows), TARGET)

        # 떨어짐: 주 평균 3.5 → 8(통과), 끼임: 3건 미만, 맞음: 주 평균 3 → 3(1.5배 미만)
        self.assertEqual(found["text"], "떨어짐 공개 사이렌이 이번 주 8건으로, 직전 4주 주 평균 3.5건(총 14건)보다 늘었습니다.")
        self.assertEqual(insight.weekly_rise(connection_returning([("끼임", 6, 8)]), TARGET)["text"],
                         "끼임 공개 사이렌이 이번 주 6건으로, 직전 4주 주 평균 2건(총 8건)보다 늘었습니다.")
        self.assertIsNone(insight.weekly_rise(connection_returning([("맞음", 3, 12)]), TARGET))

    def test_cluster_reports_a_type_and_its_shared_work(self):
        sirens = [dict([siren(str(i), "떨어짐", "비계 해체 중 떨어짐")])[str(i)] for i in range(2)]
        sirens += [dict([siren("2", "떨어짐", "사다리에서 떨어짐")])["2"], dict([siren("3", "끼임", "롤러에 끼임")])["3"]]

        self.assertEqual(insight.cluster(sirens)["text"], "오늘 사이렌 4건 중 3건이 떨어짐이고, 그중 2건이 비계 작업이었습니다.")
        self.assertEqual(insight.cluster(sirens[2:] + sirens[2:3])["text"], "오늘 사이렌 3건 중 2건이 사다리 작업 중 사고였습니다.")
        self.assertIsNone(insight.cluster(sirens[2:]))

    def test_cluster_uses_the_right_copula(self):
        sirens = [dict([siren(str(i), "끼임", "기계에 끼임")])[str(i)] for i in range(3)]

        self.assertEqual(insight.cluster(sirens)["text"], "오늘 사이렌 3건 중 3건이 끼임이었습니다.")

    def test_link_matches_a_press_release_with_todays_accident_type(self):
        evidence = dict([siren("s1", "떨어짐", "지붕에서 떨어짐")])
        evidence["d1"] = {"feed": "MOEL_PRESS", "published_date": "2026-11-17", "title": "겨울철 지붕 추락 사고 예방 집중 점검"}
        evidence["d2"] = {"feed": "MOEL_PRESS", "published_date": "2026-11-17", "title": "AI 훈련 경진대회 개최"}

        self.assertEqual(insight.link(evidence, TARGET)["text"],
                         "고용노동부가 '겨울철 지붕 추락 사고 예방 집중 점검' 보도자료를 낸 날, 떨어짐 사고 소식도 1건 들어왔습니다.")
        del evidence["d1"]
        self.assertIsNone(insight.link(evidence, TARGET))

    def test_link_ignores_press_titles_without_accident_context(self):
        evidence = dict([siren("s1", "부딪힘", "후진 차량에 부딪힘")])
        evidence["d1"] = {"feed": "MOEL_PRESS", "published_date": "2026-11-17", "title": "노사 충돌 최소화를 위한 대화 지원"}

        self.assertIsNone(insight.link(evidence, TARGET))

    def test_penalty_trend_needs_a_court_verdict_today_and_enough_history(self):
        today = {"v1": {"feed": "NEWS_VERDICT", "published_date": "2026-11-17",
                        "verdict_news": {"stage": "1심", "defendants": [{"outcome": "징역 1년"}]}}}
        history = [({"stage": "1심", "defendants": [{"outcome": "징역 1년"}]},)] * 2
        history += [({"stage": "1심", "defendants": [{"outcome": "징역 1년, 집행유예 2년"}]},)] * 4

        found = insight.penalty_trend(connection_returning(history), today, TARGET)

        self.assertEqual(found["text"], "오늘 1심 이상 판결이 1건 나왔습니다. 최근 90일 1심 이상 판결 6건 중 실형은 2건입니다.")
        self.assertIsNone(insight.penalty_trend(connection_returning(history[:4]), today, TARGET))
        self.assertIsNone(insight.penalty_trend(connection_returning(history), {}, TARGET))

    def test_season_finds_todays_items_for_this_months_hazards(self):
        evidence = {"d1": {"feed": "MOEL_PRESS", "published_date": "2026-12-01", "title": "한파 대비 노동자 건강보호 대책"}}

        found = insight.season(evidence, date(2026, 12, 1), date(2026, 12, 2))

        self.assertEqual(found["text"], "한파 시기에 관련 소식이 1건 들어왔습니다(한파 대비 노동자 건강보호 대책).")
        self.assertIsNone(insight.season(evidence, date(2026, 12, 1), date(2026, 5, 2)))

    def test_only_the_first_candidate_in_priority_order_is_kept(self):
        evidence = dict(siren(str(i), "떨어짐", "비계 해체 중 떨어짐") for i in range(3))
        connection = connection_returning([("끼임", 4, 4)])

        self.assertEqual(insight.home_insight(evidence, TARGET, AS_OF, connection)["kind"], "weekly_rise")
        # DB가 없으면 DB 후보를 건너뛰고 다음 후보로 갑니다.
        self.assertEqual(insight.home_insight(evidence, TARGET, AS_OF)["kind"], "cluster")
        self.assertIsNone(insight.home_insight({}, TARGET, AS_OF))


class DigestTests(unittest.TestCase):
    """인사이트가 없는 날 에이전트 화면에 쓸 한 줄(digest)입니다."""

    COUNTS = [{"key": "news", "label": "중대재해 뉴스", "count": 2}, {"key": "siren", "label": "사이렌", "count": 0},
              {"key": "law", "label": "법령", "count": 2}, {"key": "moel", "label": "고용노동부 소식", "count": 1}]

    def test_weekly_focus_names_the_top_type_its_work_and_what_to_check(self):
        rows = [("떨어짐", "", "지붕 위 작업 중 떨어짐"), ("떨어짐", "", "지붕 보수 중 떨어짐"), ("떨어짐", "", "사다리에서 떨어짐"),
                ("끼임", "", "컨베이어에 끼임"), ("맞음", "", "인양물에 맞음")]
        found = insight.weekly_focus(connection_returning(rows), TARGET)

        self.assertEqual(found["text"], "이번 주 공개 사이렌 5건 중 떨어짐이 3건으로 가장 많고, 그중 2건이 지붕 작업이었습니다. "
                                        "높이 2m 이상 작업 전 작업발판·안전난간과 안전대 부착설비를 확인하세요.")
        # 같은 작업이 2건 미만이면 작업 문장 없이 씁니다.
        self.assertTrue(insight.weekly_focus(connection_returning(rows[1:] + [("떨어짐", "", "")]), TARGET)["text"]
                        .startswith("이번 주 공개 사이렌 5건 중 떨어짐이 3건으로 가장 많습니다. 높이 2m"))

    def test_weekly_focus_counts_unclassified_sirens_only_in_total(self):
        unknown = (None, "", "")
        fall = ("떨어짐", "", "")
        for rows, total in (([fall, fall, unknown], 3), ([fall, fall, unknown, unknown, unknown], 5)):
            with self.subTest(total=total):
                found = insight.weekly_focus(connection_returning(rows), TARGET)
                self.assertEqual((found["facts"]["sirens"], found["facts"]["count"]), (total, 2))
                self.assertEqual(found["facts"]["accident_type"], "떨어짐")
        self.assertIsNone(insight.weekly_focus(connection_returning([unknown] * 3), TARGET))

    def test_weekly_focus_needs_enough_sirens_and_a_single_top_type(self):
        self.assertIsNone(insight.weekly_focus(connection_returning([("떨어짐", "", ""), ("떨어짐", "", "")]), TARGET))
        # 1위가 1건뿐이거나 공동 1위면 '가장 많다'고 쓰지 않습니다.
        self.assertIsNone(insight.weekly_focus(connection_returning([("떨어짐", "", ""), ("끼임", "", ""), ("맞음", "", "")]), TARGET))
        self.assertIsNone(insight.weekly_focus(connection_returning(
            [("떨어짐", "", ""), ("떨어짐", "", ""), ("끼임", "", ""), ("끼임", "", "")]), TARGET))
        # 받침 없는 유형은 '가'를 붙이고, 확인할 것이 없는 유형은 사실 문장만 씁니다.
        fire = insight.weekly_focus(connection_returning([("화재", "", ""), ("화재", "", ""), ("끼임", "", "")]), TARGET)
        self.assertTrue(fire["text"].startswith("이번 주 공개 사이렌 3건 중 화재가 2건으로 가장 많습니다. 화기 작업 전"))
        other = insight.weekly_focus(connection_returning([("기타", "", ""), ("기타", "", ""), ("끼임", "", "")]), TARGET)
        self.assertEqual(other["text"], "이번 주 공개 사이렌 3건 중 기타가 2건으로 가장 많습니다.")

    def test_digest_prefers_insight_then_week_then_counts_then_empty(self):
        found = {"kind": "cluster", "text": "오늘 사이렌 3건 중 3건이 끼임이었습니다.", "facts": {}}
        week = {"kind": "week", "text": "이번 주 …", "facts": {}}

        self.assertEqual(insight.home_digest(found, week, 5, self.COUNTS), {"kind": "insight", "text": found["text"]})
        self.assertEqual(insight.home_digest(None, week, 5, self.COUNTS), {"kind": "week", "text": "이번 주 …"})
        self.assertEqual(insight.home_digest(None, None, 5, self.COUNTS),
                         {"kind": "counts", "text": "어제 소식 5건: 뉴스 2 · 법령 2 · 고용노동부 1"})
        self.assertEqual(insight.home_digest(None, None, 0, self.COUNTS), {"kind": "empty", "text": "어제 수집된 소식이 없습니다"})

class IssueAdviceTests(unittest.TestCase):
    def test_issue_summary_ending_with_advice_is_rejected(self):
        source = {"target_date": "2026-11-26", "as_of": "2026-11-27",
                  "issues": [{"evidence_id": "d:1", "title": "공장 화재로 1명 사망", "text": "공장 화재 1명 사망",
                              "highlight": "사망 1명"}]}

        def parsed(summary):
            return GeneratedHome.model_validate({"issues": [{"evidence_id": "d:1", "title": "공장 화재 사망 사고",
                                                             "summary": summary}]})

        with self.assertRaisesRegex(HomeSummaryError, "당부"):
            validate_home(parsed("공장 화재로 근로자가 숨져 화재 대응을 살펴야 합니다."), source)

        self.assertEqual(validate_home(parsed("공장 화재 현장에서 근로자가 숨진 채 발견됐습니다."), source)[0]["summary"],
                         "공장 화재 현장에서 근로자가 숨진 채 발견됐습니다.")


if __name__ == "__main__":
    unittest.main()
