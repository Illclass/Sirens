"""에이전트 브리핑 배치(사고 보고서 묶음·통계 분석 재사용, DAILY 본문 적재)를 확인합니다."""
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from openai import APITimeoutError

from app.reports.agent import briefing as agent_briefing
from app.reports.agent.briefing import (AGENT_FILE, CASES_KIND, OVERVIEW_KIND, agent_blocks, archive_note, archive_notes,
                                        build_agent_briefing, headline_highlight, overview_key, with_highlight)
from app.reports.agent.weather import WEATHER_KIND
from app.reports.daily.store import store_daily_report
from tests.unit.test_report_sections import shared_bundle

AS_OF = date(2026, 11, 18)
STATISTICS = {"basis": {"fingerprint": "f1"}}


def siren(siren_id, kind="떨어짐", deaths="사망 1명"):
    return {"siren_id": siren_id, "title": f"사고 {siren_id}", "accident_type": kind, "accident_date": date(2026, 11, 16),
            "accident_time": None, "region": "경기", "industry": "건설업", "cause_object": None,
            "description": f"작업 중 {deaths}", "published_date": date(2026, 11, 17)}


def written(case, statistics):
    return {"report": {"title": case["title"]}, "headline_mode": "finding", "statistics": None,
            "evidence": {}, "patterns": {"big": True}}


class Briefing:
    """DB 읽기를 바꿔 끼운 실행입니다. calls에 모델을 부른 대상을 남깁니다."""

    def __init__(self, sirens=(), previous=None, statistics=STATISTICS, fail=(), timeouts=None):
        self.sirens, self.previous, self.statistics, self.fail = list(sirens), previous or {}, statistics, set(fail)
        # timeouts: {사이렌 ID: 시간 초과로 실패할 횟수}
        self.timeouts = dict(timeouts or {})
        self.calls = []
        self.weather_calls = 0

    def write_case(self, case, statistics):
        self.calls.append(case["siren_id"])
        if case["siren_id"] in self.fail:
            raise ValueError("모델 실패")
        if self.timeouts.get(case["siren_id"], 0) > 0:
            self.timeouts[case["siren_id"]] -= 1
            raise APITimeoutError(request=httpx.Request("POST", "https://api.openai.com"))
        return written(case, statistics)

    def write_weather(self, connection, as_of):
        self.weather_calls += 1
        if "weather" in self.fail:
            raise ValueError("날씨 조회 실패")
        return {"kind": WEATHER_KIND, "version": 1, "as_of": as_of.isoformat(), "season": [], "hazards": []}

    def write_overview(self, statistics):
        self.calls.append("overview")
        if "overview" in self.fail:
            raise ValueError("모델 실패")
        return {"data": {}, "analysis": {"flow": []}, "targets": [], "gaps": [], "dropped": [], "evidence": {}}

    def run(self, previous_file=None, *, stored=None):
        with patch.object(agent_briefing, "load_previous_blocks",
                          side_effect=lambda conn, as_of, same_day=False: (stored or {}) if same_day else self.previous), \
                patch.object(agent_briefing, "load_rows", return_value=[]), \
                patch.object(agent_briefing, "build_statistics", return_value=self.statistics), \
                patch.object(agent_briefing, "load_new_sirens", return_value=self.sirens):
            return build_agent_briefing(MagicMock(), as_of=AS_OF, write_case=self.write_case,
                                        write_overview=self.write_overview, previous_file=previous_file, workers=2,
                                        write_weather=self.write_weather)


class AgentBriefingTests(unittest.TestCase):
    def test_every_new_siren_gets_a_report_in_type_order(self):
        result = Briefing([siren("a"), siren("b", "끼임"), siren("c")]).run()
        cases = result["blocks"]["cases"]

        self.assertEqual(cases["kind"], CASES_KIND)
        self.assertEqual((cases["target_date"], cases["source_date"]), ("2026-11-17", "2026-11-17"))
        self.assertEqual([[case["siren_id"] for case in group["cases"]] for group in cases["groups"]], [["a", "c"], ["b"]])
        self.assertEqual(cases["groups"][0]["cases"][0]["accident_date"], "2026-11-16")
        # 패턴 계산 원본은 화면값에 싣지 않습니다.
        self.assertNotIn("patterns", cases["groups"][0]["cases"][0])
        self.assertEqual(result["sources"], {"overview": "new", "weather": "new", "cases": "new"})
        self.assertEqual(result["new_cases"], 3)

    def test_day_without_new_sirens_repeats_the_previous_bundle(self):
        previous = {CASES_KIND: {"kind": CASES_KIND, "version": 1, "target_date": "2026-11-13",
                                 "source_date": "2026-11-13", "groups": [{"cases": [{"siren_id": "old"}]}]}}
        result = Briefing([], previous).run()

        self.assertEqual(result["blocks"]["cases"]["source_date"], "2026-11-13")
        self.assertEqual(result["blocks"]["cases"]["target_date"], "2026-11-17")
        self.assertEqual(result["sources"]["cases"], "previous")

    def test_reused_previous_bundle_gets_illustrations_under_the_current_address(self):
        made_before = {"siren_id": "old", "accident_type": "떨어짐", "illustration": None,
                       "report": {"title": "거제 선박 제조 비계 자재 유도 중 추락",
                                  "summary": [{"text": "비계 발판 위에서 자재를 유도하던 중 떨어졌습니다."}]}}
        picked = {"siren_id": "kept", "accident_type": "부딪힘", "report": {"title": "지게차"},
                  "illustration": {"code": "forklift_tipover", "name": "지게차 넘어짐", "url": "https://old.test/forklift_tipover-v1.webp",
                                   "matched_by": "cause_object"}}
        previous = {CASES_KIND: {"kind": CASES_KIND, "version": 1, "target_date": "2026-11-13", "source_date": "2026-11-13",
                                 "groups": [{"cases": [made_before, picked]}]}}

        with patch.dict("os.environ", {"ILLUSTRATION_BASE_URL": "https://cdn.example.test/"}):
            cases = Briefing([], previous).run()["blocks"]["cases"]["groups"][0]["cases"]

        # 주소 설정 전에 만든 항목은 보고서 제목·개요로 고르고, 이미 고른 그림은 그대로 두고 주소만 바꿉니다.
        self.assertEqual(cases[0]["illustration"]["url"], "https://cdn.example.test/scaffold-v1.webp")
        self.assertEqual(cases[1]["illustration"]["url"], "https://cdn.example.test/forklift_tipover-v1.webp")
        self.assertEqual(cases[1]["illustration"]["matched_by"], "cause_object")
        self.assertIsNone(previous[CASES_KIND]["groups"][0]["cases"][0]["illustration"])

    def test_previous_bundle_restores_the_first_chosen_illustration_after_address_is_restored(self):
        # 실제 사이렌 제목은 카드 파일 이름이라 장비 단어가 없습니다. 처음 고른 그림은 illustration_code로 되살립니다.
        original_case = {**siren("old"), "cause_object": "이동식비계", "title": "(261113)중대재해 발생 알림(1)_건설001"}
        written_report = {"title": "작업 중 떨어짐", "summary": [{"text": "작업자가 떨어졌습니다."}]}
        with patch.dict("os.environ", {"ILLUSTRATION_BASE_URL": "https://old.test"}):
            original = agent_briefing.case_entry(original_case, {**written(original_case, None), "report": written_report})
        previous = {CASES_KIND: {"kind": CASES_KIND, "version": 1, "target_date": "2026-11-13",
                                 "source_date": "2026-11-13", "groups": [{"cases": [original]}]}}

        with patch.dict("os.environ", {"ILLUSTRATION_BASE_URL": ""}):
            hidden = Briefing([], previous).run()["blocks"]["cases"]
        self.assertIsNone(hidden["groups"][0]["cases"][0]["illustration"])
        self.assertEqual(hidden["groups"][0]["cases"][0]["illustration_code"], "mobile_scaffold")

        with patch.dict("os.environ", {"ILLUSTRATION_BASE_URL": "https://new.test"}):
            briefing = Briefing([], {CASES_KIND: json.loads(json.dumps(hidden))})
            result = briefing.run()
        restored = result["blocks"]["cases"]["groups"][0]["cases"][0]
        self.assertEqual(original["illustration"]["code"], "mobile_scaffold")
        self.assertEqual(restored["illustration"]["code"], original["illustration"]["code"])
        self.assertEqual(restored["illustration"]["url"], "https://new.test/mobile_scaffold-v1.webp")
        self.assertEqual(restored["report"], written_report)
        self.assertEqual(briefing.calls, ["overview"])

    def test_previous_bundle_is_reused_for_seven_days_then_dropped(self):
        def previous(source_date):
            return {CASES_KIND: {"kind": CASES_KIND, "version": 1, "target_date": source_date,
                                 "source_date": source_date, "groups": [{"cases": [{"siren_id": "old"}]}]}}

        # 보고 대상일 11/17 기준: 11/10은 7일 전이라 싣고, 11/09는 8일 전이라 싣지 않습니다.
        kept = Briefing([], previous("2026-11-10")).run()
        dropped = Briefing([], previous("2026-11-09")).run()
        broken = Briefing([], previous("날짜 아님")).run()

        self.assertEqual((kept["blocks"]["cases"]["source_date"], kept["sources"]["cases"]), ("2026-11-10", "previous"))
        self.assertEqual((dropped["blocks"]["cases"], dropped["sources"]["cases"]), (None, "expired"))
        self.assertIsNone(broken["blocks"]["cases"])

    def test_partial_failure_keeps_the_successes_and_rerun_retries_only_failures(self):
        first = Briefing([siren("a"), siren("b")], fail={"b"})
        result = first.run()

        self.assertEqual([case["siren_id"] for case in result["blocks"]["cases"]["groups"][0]["cases"]], ["a"])
        self.assertIn("b", result["errors"])

        again = Briefing([siren("a"), siren("b")])
        rerun = again.run(json.loads(json.dumps(result)))

        self.assertEqual(again.calls, ["b"])
        self.assertEqual([case["siren_id"] for case in rerun["blocks"]["cases"]["groups"][0]["cases"]], ["a", "b"])
        self.assertEqual(rerun["errors"], {})

    def test_rerun_without_local_file_reuses_same_day_db_blocks(self):
        first = Briefing([siren("a"), siren("b")], fail={"b"}).run()
        stored = {block["kind"]: block for block in first["blocks"].values()}
        again = Briefing([siren("a"), siren("b")])

        result = again.run(stored=stored)

        self.assertEqual(again.calls, ["b"])
        self.assertEqual(result["sources"]["overview"], "same_day")
        self.assertEqual([case["siren_id"] for case in result["blocks"]["cases"]["groups"][0]["cases"]], ["a", "b"])

    def test_same_day_reuse_refreshes_illustration_without_rewriting_report(self):
        case = siren("a")
        with patch.dict("os.environ", {"ILLUSTRATION_BASE_URL": ""}):
            first = Briefing([case]).run()
        cached = first["blocks"]["cases"]["groups"][0]["cases"][0]
        cached.pop("illustration")
        stored = {block["kind"]: block for block in first["blocks"].values()}

        for source in ("file", "db"):
            with self.subTest(source=source), patch.dict(
                    "os.environ", {"ILLUSTRATION_BASE_URL": "https://cdn.example.test"}):
                again = Briefing([case])
                result = again.run(first) if source == "file" else again.run(stored=stored)
                entry = result["blocks"]["cases"]["groups"][0]["cases"][0]
                self.assertEqual(entry["illustration"]["url"], "https://cdn.example.test/fall-v1.webp")
                self.assertEqual(entry["report"], cached["report"])
                self.assertNotIn("illustration", cached)
                self.assertEqual(result["sources"]["cases"], "same_day")
                self.assertEqual(again.calls, [])

    def test_timeout_is_retried_once_but_other_errors_are_not(self):
        briefing = Briefing([siren("a"), siren("b"), siren("c")], fail={"c"}, timeouts={"b": 1})
        result = briefing.run()

        self.assertEqual(sorted(call for call in briefing.calls if call != "overview"), ["a", "b", "b", "c"])
        self.assertEqual([case["siren_id"] for case in result["blocks"]["cases"]["groups"][0]["cases"]], ["a", "b"])
        self.assertEqual(list(result["errors"]), ["c"])

    def test_timeout_that_repeats_stays_an_error(self):
        briefing = Briefing([siren("a")], timeouts={"a": 2})
        result = briefing.run()

        self.assertEqual([call for call in briefing.calls if call != "overview"], ["a", "a"])
        self.assertTrue(result["errors"]["a"].startswith("APITimeoutError"))

    def test_all_new_cases_failing_falls_back_to_the_previous_bundle(self):
        previous = {CASES_KIND: {"kind": CASES_KIND, "version": 1, "target_date": "2026-11-13",
                                 "source_date": "2026-11-13", "groups": [{"cases": [{"siren_id": "old"}]}]}}
        result = Briefing([siren("a")], previous, fail={"a"}).run()

        self.assertEqual(result["blocks"]["cases"]["source_date"], "2026-11-13")
        self.assertIn("a", result["errors"])

    def test_overview_is_rewritten_only_when_statistics_or_quarter_change(self):
        key = overview_key(STATISTICS, AS_OF)
        saved = {OVERVIEW_KIND: {"kind": OVERVIEW_KIND, "version": 1, **key, "analysis": {"flow": ["old"]}}}

        same = Briefing([], saved)
        self.assertEqual(same.run()["sources"]["overview"], "previous")
        self.assertEqual(same.calls, [])

        changed = Briefing([], saved, statistics={"basis": {"fingerprint": "f2"}})
        result = changed.run()
        self.assertEqual(changed.calls, ["overview"])
        self.assertEqual(result["blocks"]["overview"]["fingerprint"], "f2")

        next_quarter = Briefing([], {OVERVIEW_KIND: {**saved[OVERVIEW_KIND], "quarter": "2026-Q3"}})
        next_quarter.run()
        self.assertEqual(next_quarter.calls, ["overview"])

        # 작성 방식 버전이 없거나 다른 이전 블록(예: 반말로 쓴 분석)은 통계·분기가 같아도 한 번 새로 씁니다.
        old_writer = {key: value for key, value in saved[OVERVIEW_KIND].items() if key != "writer"}
        rewritten = Briefing([], {OVERVIEW_KIND: old_writer})
        self.assertEqual(rewritten.run()["sources"]["overview"], "new")
        self.assertEqual(rewritten.calls, ["overview"])

    def test_overview_failure_keeps_the_previous_analysis(self):
        saved = {OVERVIEW_KIND: {"kind": OVERVIEW_KIND, "version": 1, "fingerprint": "old", "quarter": "2026-Q3"}}
        result = Briefing([], saved, fail={"overview"}).run()

        self.assertEqual(result["blocks"]["overview"]["fingerprint"], "old")
        self.assertIn("overview", result["errors"])

    def test_weather_guide_is_rebuilt_daily_without_the_model(self):
        briefing = Briefing([], {OVERVIEW_KIND: {"kind": OVERVIEW_KIND, "version": 1, **overview_key(STATISTICS, AS_OF)}})
        result = briefing.run()

        self.assertEqual(briefing.weather_calls, 1)
        self.assertEqual(briefing.calls, [])
        self.assertEqual((result["blocks"]["weather"]["kind"], result["sources"]["weather"]), (WEATHER_KIND, "new"))

    def test_weather_failure_keeps_the_previous_guide(self):
        old = {"kind": WEATHER_KIND, "version": 1, "as_of": "2026-11-17", "season": [], "hazards": []}
        result = Briefing([], {WEATHER_KIND: old}, fail={"weather"}).run()

        self.assertEqual(result["blocks"]["weather"], old)
        self.assertEqual(result["sources"]["weather"], "previous")
        self.assertIn("weather", result["errors"])

    def test_blocks_are_attached_only_for_the_same_target_date(self):
        result = Briefing([siren("a")]).run()

        self.assertEqual([block["kind"] for block in agent_blocks(result, "2026-11-17")], [CASES_KIND, OVERVIEW_KIND, WEATHER_KIND])
        self.assertEqual(agent_blocks(result, "2026-11-16"), [])
        self.assertEqual(agent_blocks(None, "2026-11-17"), [])

    def test_batch_step_reports_failures_without_stopping_the_run(self):
        from contextlib import nullcontext
        from scripts.reports import run_daily

        with tempfile.TemporaryDirectory() as name, \
                patch.object(run_daily, "connect_read_only", return_value=nullcontext(MagicMock())), \
                patch.object(run_daily, "build_agent_briefing", side_effect=TypeError("버그")):
            status, detail = run_daily.write_agent_briefing(Path(name), AS_OF, "m", 2, "postgresql://test")

        # 예상하지 못한 오류도 실패로 남기고 PDF·적재 단계로 넘어갑니다.
        self.assertEqual((status, detail), ("failed", {"error": "TypeError: 버그"}))

        result = {"target_date": "2026-11-17", "as_of": "2026-11-18", "new_cases": 2,
                  "blocks": {"cases": None, "overview": None, "weather": None},
                  "sources": {"cases": "none", "overview": "previous", "weather": "new"},
                  "errors": {"siren-uuid-1": "APITimeoutError: Request timed out.", "overview": "ValueError: 없음"}}

        with tempfile.TemporaryDirectory() as name, \
                patch.object(run_daily, "connect_read_only", return_value=nullcontext(MagicMock())), \
                patch.object(run_daily, "build_agent_briefing", return_value=result):
            status, detail = run_daily.write_agent_briefing(Path(name), AS_OF, "m", 2, "postgresql://test")

        self.assertEqual(status, "failed")
        self.assertEqual((detail["errors"], detail["error_types"]), (2, ["APITimeoutError", "ValueError"]))
        self.assertEqual(detail["error_details"], result["errors"])

    def test_archive_note_lists_counts_causes_and_laws_without_report_sentences(self):
        law = "산업안전보건기준에 관한 규칙"
        written = {
            "report": {"legal": [{"text": "제57조에 따라 …", "evidence_ids": ["law:57"]},
                                 {"text": "제42조·제44조에 따라 …", "evidence_ids": ["law:42", "law:44", "case:1"]}]},
            "evidence": {"law:57": {"kind": "law_article", "title": f"{law} 제57조(비계 등의 조립ㆍ해체 및 변경)"},
                         "law:42": {"kind": "law_article", "title": f"{law} 제42조(추락의 방지)"},
                         "law:44": {"kind": "law_article", "title": f"{law} 제44조(안전대의 부착설비 등)"},
                         "case:1": {"kind": "investigation_case", "title": "재해조사보고서"}},
            "patterns": {"sirens": {"work_keyword": "비계", "same_work": 18},
                         "cases": {"work_keyword": "비계", "same_work": 18, "factor_basis": "same_work",
                                   "enough_for_factors": True,
                                   "cause_factors": [["개인보호구", 14], ["작업발판·안전난간", 12], ["추락방호망", 11]]}},
        }

        note = archive_note({"accident_type": "떨어짐"}, written)

        self.assertEqual(note.splitlines(), [
            "같은 작업 사고 — 최근 1년 공개 사이렌 비계 관련 떨어짐 사고 18건",
            "재해조사 반복 원인 — 비계 사례 18건 중 개인보호구 14건, 작업발판·안전난간 12건",
            f"관련 법령 — {law} 제57조(비계 등의 조립ㆍ해체 및 변경), 제42조(추락의 방지), 제44조(안전대의 부착설비 등)",
        ])
        self.assertNotIn("제57조에 따라", note)

    def test_archive_note_drops_lines_without_grounds(self):
        written = {"report": {"legal": []}, "evidence": {},
                   "patterns": {"sirens": {"work_keyword": None, "same_work": 0},
                                "cases": {"factor_basis": "type", "enough_for_factors": False,
                                          "cause_factors": [["개인보호구", 28]]}}}

        self.assertIsNone(archive_note({"accident_type": "떨어짐"}, written))

    def test_archive_notes_come_only_from_reports_written_that_day(self):
        result = Briefing([siren("a")]).run()
        result["blocks"]["cases"]["groups"][0]["cases"][0]["archive"] = "관련 법령 — 제42조"

        self.assertEqual(archive_notes(result, "2026-11-17"), [("a", "관련 법령 — 제42조")])
        self.assertEqual(archive_notes(result, "2026-11-16"), [])

        reused = {**result, "blocks": {**result["blocks"], "cases": {**result["blocks"]["cases"], "source_date": "2026-11-13"}}}
        self.assertEqual(archive_notes(reused, "2026-11-17"), [])

    def test_previous_blocks_are_read_one_per_kind_from_the_recent_window(self):
        from app.reports.agent.briefing import LOOKBACK_DAYS, load_previous_blocks

        connection = MagicMock()
        connection.execute.return_value.fetchall.return_value = [({"kind": CASES_KIND, "source_date": "2026-11-13"},)]

        found = load_previous_blocks(connection, AS_OF)

        sql, params = connection.execute.call_args.args
        self.assertIn("DISTINCT ON (p.value->>'kind')", sql)
        self.assertEqual(params[3], date(2026, 11, 18) - timedelta(days=LOOKBACK_DAYS))
        self.assertEqual(found, {CASES_KIND: {"kind": CASES_KIND, "source_date": "2026-11-13"}})

    def test_forecast_is_fetched_before_the_db_connection_and_weather_counts_as_work(self):
        from contextlib import contextmanager
        from scripts.reports import run_daily

        order = []

        @contextmanager
        def connect(url):
            order.append("db")
            yield MagicMock()

        def forecast(as_of):
            order.append("forecast")
            return None

        def build(connection, **options):
            options["write_weather"](connection, AS_OF)
            return {"target_date": "2026-11-17", "as_of": "2026-11-18", "new_cases": 0, "errors": {},
                    "blocks": {"cases": None, "overview": None, "weather": None},
                    "sources": {"cases": "previous", "overview": "previous", "weather": "new"}}

        with tempfile.TemporaryDirectory() as name, patch.object(run_daily, "connect_read_only", connect), \
                patch.object(run_daily, "build_agent_briefing", side_effect=build), \
                patch.object(run_daily, "build_weather_guide", return_value={}):
            status, _ = run_daily.write_agent_briefing(Path(name), AS_OF, "m", 2, "postgresql://test",
                                                       forecast_fetcher=forecast)

        self.assertEqual(order, ["forecast", "db"])
        self.assertEqual(status, "done")

    def test_weather_log_summarises_todays_forecast_without_raw_text(self):
        from scripts.reports.run_daily import weather_log

        ok = {"today": {"checked": 17, "provinces": [{"province": "강원", "hazards": ["heavy_snow", "cold"]},
                                                       {"province": "경북", "hazards": ["cold"]}]}}

        self.assertEqual(weather_log(ok), {"weather_today": "ok", "weather_checked": 17, "weather_flagged": 2,
                                           "weather_hazards": ["cold", "heavy_snow"]})
        self.assertEqual(weather_log({"today": None, "today_error": "기상청 예보를 한 시도도 받지 못했습니다(Timeout)."}),
                         {"weather_today": "failed", "weather_error": "기상청 예보를 한 시도도 받지 못했습니다(Timeout)."})
        self.assertEqual(weather_log({"today": None}), {"weather_today": "skipped"})
        self.assertEqual(weather_log({}), {"weather_today": "none"})
        # 날씨 블록을 못 만들어 직전 블록을 다시 실은 날은 그 안의 today를 오늘 결과로 세지 않습니다.
        self.assertEqual(weather_log(ok, "previous"), {"weather_today": "previous"})

    def test_store_puts_agent_blocks_in_the_daily_report_only(self):
        bundle = shared_bundle()

        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / "report").mkdir()
            (folder / "report" / "reports.json").write_text(json.dumps(bundle), encoding="utf-8")
            (folder / "evidence.json").write_text(json.dumps(bundle), encoding="utf-8")
            block = {"kind": CASES_KIND, "version": 1, "source_date": bundle["period"]["end"],
                     "groups": [{"cases": [{"siren_id": "11111111-1111-1111-1111-111111111111", "archive": "관련 법령 — 제42조"}]}]}
            agent = {"target_date": bundle["period"]["end"], "blocks": {"cases": block, "overview": None}}
            (folder / AGENT_FILE).write_text(json.dumps(agent), encoding="utf-8")
            connection = MagicMock()
            connection.execute.side_effect = lambda sql, params=(): MagicMock(
                fetchone=MagicMock(return_value=None if "FOR UPDATE" in sql else (1,)), rowcount=0)
            stored = store_daily_report(connection, folder)
            self.assertIn("archive_notes", stored)
            saved = {(call.args[1][0], call.args[1][2]): json.loads(call.args[1][6])
                     for call in connection.execute.call_args_list if "INSERT INTO public.report (" in call.args[0]}
            archive = [call.args[1] for call in connection.execute.call_args_list
                       if "FROM public.sirens s" in call.args[0] and "SET analysis" in call.args[0]]
            self.assertEqual(archive, [("관련 법령 — 제42조", "11111111-1111-1111-1111-111111111111")])

            for invalid in ("{", '{"blocks": []}'):
                with self.subTest(invalid=invalid):
                    (folder / AGENT_FILE).write_text(invalid, encoding="utf-8")
                    connection.execute.reset_mock()
                    store_daily_report(connection, folder)
                    daily, = [json.loads(call.args[1][6]) for call in connection.execute.call_args_list
                              if "INSERT INTO public.report (" in call.args[0] and call.args[1][0] == "DAILY"]
                    self.assertNotIn(CASES_KIND, {item.get("kind") for item in daily})

        self.assertIn(block, saved["DAILY", None])
        self.assertTrue(all(item.get("kind") != CASES_KIND
                            for (kind, _), blocks in saved.items() if kind == "CUSTOM" for item in blocks))


class HeadlineHighlightTests(unittest.TestCase):
    def test_highlight_is_the_phrase_after_the_dash_or_last_comma(self):
        # 화면이 큰 제목에서 빨갛게 강조할 구절입니다. 제목 안의 부분 문자열만 돌려줍니다.
        self.assertEqual(headline_highlight("공개 사이렌에서 반복된 비계 관련 떨어짐, 이번 사고는 해체 작업 중 발생"),
                         "이번 사고는 해체 작업 중 발생")
        self.assertEqual(headline_highlight("세라믹 판넬 전도 — 고정·지지와 운반순서 설정"), "고정·지지와 운반순서 설정")
        self.assertEqual(headline_highlight("사고사망 1,500명 중 건설업 66%, 이번 사고는 제조업"), "이번 사고는 제조업")
        self.assertIsNone(headline_highlight("나눌 곳이 없는 제목"))
        self.assertIsNone(headline_highlight(""))

    def test_highlight_is_added_to_saved_entries_too(self):
        entry = {"report": {"headline": [{"text": "비계 추락 17건은 모두 건설업, 이번 사고는 제조업", "evidence_ids": ["a"]}]}}

        self.assertEqual(with_highlight(entry)["report"]["headline"][0],
                         {"text": "비계 추락 17건은 모두 건설업, 이번 사고는 제조업", "evidence_ids": ["a"],
                          "highlight": "이번 사고는 제조업"})
        self.assertEqual(with_highlight({"report": {"headline": []}}), {"report": {"headline": []}})


if __name__ == "__main__":
    unittest.main()
