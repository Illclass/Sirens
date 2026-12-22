import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pymupdf

from app.collectors.moel import client, press, state
from scripts.moel.press import collect


def collect_press_list(known_ids=None, max_pages=None):
    """보도자료 목록을 모두 모읍니다(운영 수집이 쓰는 iter_press_pages를 페이지별로 그대로 돌림)."""

    articles, failures = [], []
    for page_articles, page_failures in press.iter_press_pages(known_ids, max_pages):
        articles.extend(page_articles)
        failures.extend(page_failures)
    return articles, failures


def article(document_id="101", text="안전 수칙", views="1", link="가"):
    return {
        "external_id": document_id,
        "title": "예방 안내",
        "published_date": "2026-11-17",
        "source_url": f"https://www.moel.go.kr/enewsView.do?news_seq={document_id}",
        "body_text": text,
        "attachments": [],
        "_html": (
            f'<html><body><span>{views}</span>'
            f'<div class="b_content news_content"><a href="{link}">{text}</a></div>'
            '</body></html>'
        ),
    }


def listing(ids, next_page=None):
    rows = "".join(
        f'<tr><td>1</td><td><a href="enewsView.do?news_seq={value}">예방 안내</a></td>'
        '<td></td><td>2026.11.17</td></tr>'
        for value in ids
    )
    link = f'<a href="?pageIndex={next_page}">다음</a>' if next_page else ""
    return f"<table><tbody>{rows}</tbody></table>{link}"


class MoelCollectionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(client, "REQUEST_INTERVAL", 0))

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = self.root / "raw"
        self.attachments = self.root / "attachments"
        self.state_path = self.root / "collection/state.json"

        for name, value in {
            "ROOT": self.root,
            "RAW": self.raw,
            "ATTACHMENTS": self.attachments,
            "STATE_PATH": self.state_path,
        }.items():
            patcher = patch.object(collect, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, pages):
        with patch.object(collect, "iter_press_pages", return_value=iter(pages)):
            with contextlib.redirect_stdout(io.StringIO()):
                return collect.main([])

    def snapshot(self):
        return {
            str(path.relative_to(self.raw)): path.read_bytes()
            for path in self.raw.rglob("*") if path.is_file()
        }

    def test_same_content_and_view_count_do_not_create_revisions(self):
        self.assertEqual(collect.process_article(article())["status"], "completed")
        first = self.snapshot()
        collect.process_article(article(views="999"))
        self.assertEqual(first, self.snapshot())

        collect.process_article(article(text="변경 안내"))
        changed = self.snapshot()
        collect.process_article(article(text="변경 안내", views="1000"))
        self.assertEqual(changed, self.snapshot())
        self.assertEqual(len(list(self.raw.rglob("*.json"))), 2)

    def test_processing_revision_changes_only_when_source_changes(self):
        records = {}

        with patch('builtins.print'):
            collect.save_result(records, article())
            revision = records['101']['revision']
            self.assertIsNotNone(revision)

            collect.save_result(records, article(views='999'))
            self.assertEqual(records['101']['revision'], revision)

            collect.save_result(records, article(text='변경 본문'))
            self.assertNotEqual(records['101']['revision'], revision)

            revision = records['101']['revision']
            collect.save_result(records, article(text='변경 본문', views='1000'))
            self.assertEqual(records['101']['revision'], revision)

    def test_legacy_unchanged_collection_does_not_invalidate_completed_documents(self):
        previous = collect.process_article(article())
        records = {'101': previous}

        with patch('builtins.print'):
            collect.save_result(records, article(views='999'))

        self.assertIsNone(records['101']['revision'])

    def test_html_link_change_creates_revision_without_changing_original(self):
        collect.process_article(article())
        original = (self.raw / "101.html").read_bytes()
        collect.process_article(article(link="나"))
        self.assertEqual(original, (self.raw / "101.html").read_bytes())
        self.assertEqual(len(list(self.raw.rglob("*.html"))), 2)

    def test_original_line_endings_are_preserved_and_validation_succeeds(self):
        source = article(text="첫 번째 줄\r\n두 번째 줄\r세 번째 줄")
        expected_html = source["_html"].encode("utf-8")

        result = collect.process_article(source)

        self.assertEqual(result["status"], "completed")
        self.assertEqual((self.raw / "101.html").read_bytes(), expected_html)

        before = self.snapshot()
        self.assertEqual(collect.process_article(source)["status"], "completed")
        self.assertEqual(before, self.snapshot())

    def test_retry_after_line_ending_validation_failure_completes(self):
        source = article(text="첫 번째 줄\r\n두 번째 줄")
        saved = dict(source)
        html = saved.pop("_html")

        self.raw.mkdir()
        (self.raw / "101.json").write_text(
            json.dumps(saved, ensure_ascii=False), encoding="utf-8",
        )
        (self.raw / "101.html").write_bytes(html.encode("utf-8"))

        state.save_state(self.state_path, {
            "101": {
                "status": "failed",
                "source_url": source["source_url"],
                "errors": ["저장한 원본의 내용 검증에 실패했습니다."],
            },
        })
        before = self.snapshot()

        with patch.object(collect, "collect_press_detail", return_value=source):
            self.assertEqual(self.run_main([([source], [])]), 0)

        self.assertEqual(state.load_state(self.state_path)["101"]["status"], "completed")
        self.assertEqual(before, self.snapshot())

    def test_broken_existing_json_is_preserved_and_recovered(self):
        self.raw.mkdir()
        (self.raw / "101.json").write_text('{"끊김":', encoding="utf-8")
        result = collect.process_article(article())
        self.assertEqual(result["status"], "completed")
        self.assertEqual((self.raw / "101.json").read_text(), '{"끊김":')
        self.assertIn("revisions", result["raw_json"])
        before = self.snapshot()
        collect.process_article(article())
        self.assertEqual(before, self.snapshot())

    def test_broken_existing_html_is_preserved_and_recovered(self):
        collect.process_article(article())
        (self.raw / "101.html").write_text("<html>중단", encoding="utf-8")
        result = collect.process_article(article())
        self.assertEqual(result["status"], "completed")
        self.assertEqual((self.raw / "101.html").read_text(), "<html>중단")
        saved_html = self.root / result["raw_html"]
        self.assertTrue(saved_html.read_text().endswith("</html>"))

    def test_interruption_before_publication_leaves_no_partial_original(self):
        path = self.raw / "101.html"
        with patch.object(collect.os, "link", side_effect=OSError("저장 중단")):
            with self.assertRaises(OSError):
                collect.write_once(path, "전체 내용")
        self.assertFalse(path.exists())
        self.assertEqual(list(self.raw.iterdir()), [])
        collect.write_once(path, "전체 내용")
        self.assertEqual(path.read_text(), "전체 내용")

    def test_interruption_between_json_and_html_can_be_retried(self):
        original_write = collect.write_once

        def interrupted(path, text):
            if path.suffix == ".html":
                raise OSError("저장 중단")

            original_write(path, text)

        with patch.object(collect, "write_once", side_effect=interrupted):
            self.assertEqual(collect.process_article(article())["status"], "failed")
        self.assertEqual(collect.process_article(article())["status"], "completed")
        self.assertEqual(len(list(self.raw.rglob("*.json"))), 1)
        before = self.snapshot()
        collect.process_article(article())
        self.assertEqual(before, self.snapshot())

    def test_source_dictionary_can_be_reused(self):
        source = article()
        collect.process_article(source)
        self.assertIn("_html", source)

    def test_download_failure_retries_only_missing_file(self):
        source = article()
        source["attachments"] = [
            {
                "external_file_key": value,
                "original_filename": "안내.pdf",
                "source_url": value,
            }
            for value in ["1", "2"]
        ]
        calls = []
        with pymupdf.open() as document:
            document.new_page()
            pdf_bytes = document.tobytes()

        def download(url, **kwargs):
            calls.append(url)
            response = MagicMock()
            response.__enter__.return_value = response

            if url == "2" and calls.count("2") == 1:
                response.raise_for_status.side_effect = OSError("연결 중단")

            response.iter_content.return_value = [pdf_bytes]
            return response

        with patch.object(client.session, "get", side_effect=download):
            self.assertEqual(collect.process_article(source)["status"], "failed")
            saved = (self.attachments / "101/1.pdf").read_bytes()
            self.assertEqual(collect.process_article(source)["status"], "completed")
            self.assertEqual(saved, (self.attachments / "101/1.pdf").read_bytes())
        self.assertEqual(calls, ["1", "2", "2"])
        self.assertFalse(list(self.attachments.rglob("*.part")))

    def test_pdf_validation_rejects_truncation_and_invalid_structure(self):
        path = self.attachments / "file.pdf"
        path.parent.mkdir(parents=True)
        with pymupdf.open() as document:
            document.new_page()
            pdf_bytes = document.tobytes()

        for content in [b"%PDF-1.7\ncut off", pdf_bytes[:-20],
                        b"%PDF-1.7\ninvalid structure\n%%EOF"]:
            with self.subTest(content=content[:30]):
                path.write_bytes(content)
                self.assertFalse(client.is_valid_file(path))

        path.write_bytes(pdf_bytes)
        self.assertTrue(client.is_valid_file(path))

    def test_mislabeled_hwp_is_saved_and_reused_with_actual_extension(self):
        source = article()
        source["attachments"] = [{"external_file_key": "1", "original_filename": "안내.hwpx", "source_url": "url"}]
        response = MagicMock()
        response.__enter__.return_value = response
        content = bytes.fromhex("D0CF11E0A1B11AE1") + b"HWP fixture"
        response.iter_content.return_value = [content]
        with patch.object(client.session, "get", return_value=response) as get:
            first = collect.process_article(source)
            self.assertEqual(first["status"], "completed")
            self.assertEqual(first["files"][0]["path"], "attachments/101/1.hwp")
            self.assertEqual((self.attachments / "101/1.hwp").read_bytes(), content)
            self.assertFalse((self.attachments / "101/1.hwpx").exists())
            self.assertEqual(collect.process_article(source)["status"], "completed")
            self.assertEqual(get.call_count, 1)
        self.assertEqual(json.loads((self.raw / "101.json").read_text())["attachments"][0]["original_filename"], "안내.hwpx")

    def test_reverse_mismatch_and_interrupted_download_recover(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("mimetype", "application/hwp+zip")
        content = buffer.getvalue()
        path = self.attachments / "101/1.hwp"
        response = MagicMock()
        response.__enter__.return_value = response

        def interrupted():
            yield content[:8]
            raise OSError("연결 중단")

        response.iter_content.side_effect = [interrupted(), [content]]
        with patch.object(client.session, "get", return_value=response) as get:
            with self.assertRaises(OSError):
                client.download_file("url", path)
            self.assertFalse(list(path.parent.glob("*.part")))
            self.assertFalse(path.exists())
            self.assertEqual(client.download_file("url", path), path.with_suffix(".hwpx"))
            self.assertEqual(client.download_file("url", path), path.with_suffix(".hwpx"))
            self.assertEqual(get.call_count, 2)

    def test_html_response_is_not_accepted_as_hwp(self):
        response = MagicMock()
        response.__enter__.return_value = response
        response.iter_content.return_value = [b"<html>server error</html>"]
        path = self.attachments / "101/1.hwpx"
        with patch.object(client.session, "get", return_value=response):
            with self.assertRaises(ValueError):
                client.download_file("url", path)
        self.assertEqual(list(path.parent.iterdir()), [])

    def test_corrupt_file_is_preserved_and_download_retry_recovers(self):
        source = article()
        source["attachments"] = [{
            "external_file_key": "1",
            "original_filename": "안내.pdf",
            "source_url": "https://example.com/1.pdf",
        }]
        path = self.attachments / "101/1.pdf"
        path.parent.mkdir(parents=True)
        damaged = b"%PDF-1.7\ncut off"
        path.write_bytes(damaged)

        with pymupdf.open() as document:
            document.new_page()
            pdf_bytes = document.tobytes()

        def response(content):
            result = MagicMock()
            result.__enter__.return_value = result
            result.iter_content.return_value = [content]
            return result

        with patch.object(client.session, "get", side_effect=[
            OSError("연결 중단"), response(damaged), response(pdf_bytes),
        ]) as get:
            for _ in range(2):
                self.assertEqual(collect.process_article(source)["status"], "failed")
                self.assertFalse(path.exists())
                self.assertFalse(list(path.parent.glob("*.part")))

            self.assertEqual(collect.process_article(source)["status"], "completed")
            self.assertEqual(path.read_bytes(), pdf_bytes)
            self.assertEqual(collect.process_article(source)["status"], "completed")
            self.assertEqual(get.call_count, 3)

        backups = list(path.parent.glob("*.corrupt"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), damaged)
        self.assertFalse(list(path.parent.glob("*.part")))

    def test_old_failure_outside_list_is_retried(self):
        state.save_state(self.state_path, {
            "99": {"status": "failed", "source_url": article("99")["source_url"]},
        })
        with patch.object(
            collect, "collect_press_detail", return_value=article("99"),
        ) as retry:
            self.assertEqual(self.run_main([([article()], [])]), 0)
        retry.assert_called_once()
        self.assertEqual(state.load_state(self.state_path)["99"]["status"], "completed")

    def test_list_failure_returns_failure_and_preserves_scan_boundary(self):
        state.save_state(self.state_path, {"90": {"status": "completed"}})

        def pages(known):
            self.assertEqual(known, ["90"])
            yield [article()], []
            raise OSError("두 번째 페이지 중단")

        with patch.object(collect, "iter_press_pages", side_effect=pages):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect.main([]), 1)
        current = state.load_state(self.state_path)
        self.assertEqual(current["_scan"]["known_ids"], ["90"])
        self.assertEqual(current["101"]["status"], "completed")

        pages = iter([([article("102")], [])])

        with patch.object(collect, "iter_press_pages", return_value=pages) as scan:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(collect.main([]), 0)
        scan.assert_called_once_with(["90"])
        self.assertNotIn("_scan", state.load_state(self.state_path))

    def test_partial_failure_returns_failure(self):
        failure = {
            "external_id": "99",
            "source_url": "주소",
            "error": "상세 실패",
            "page": 1,
            "row_index": 1,
        }
        self.assertEqual(self.run_main([([article()], [failure])]), 1)

    def test_second_collector_cannot_change_state(self):
        state.save_state(self.state_path, {"90": {"status": "completed"}})
        before = self.state_path.read_bytes()
        with state.collection_lock(self.state_path.with_suffix(".lock")):
            self.assertEqual(self.run_main([([article()], [])]), 1)
        self.assertEqual(before, self.state_path.read_bytes())
        self.assertEqual(self.run_main([([article()], [])]), 0)

    def test_failed_state_replace_preserves_previous_state(self):
        state.save_state(self.state_path, {"가": 1})
        with patch.object(Path, "replace", side_effect=OSError("교체 중단")):
            with self.assertRaises(OSError):
                state.save_state(self.state_path, {"나": 2})
        self.assertEqual(state.load_state(self.state_path), {"가": 1})
        self.assertFalse(list(self.state_path.parent.glob("*.tmp")))

    def test_corrupt_state_does_not_reset_collection(self):
        self.state_path.parent.mkdir()
        self.state_path.write_text("", encoding="utf-8")
        self.assertEqual(self.run_main([]), 1)
        self.assertEqual(self.state_path.read_bytes(), b"")

    def test_new_posts_beyond_first_page_are_collected(self):
        pages = [
            listing(["107", "106"], 2),
            listing(["105", "104"], 3),
            listing(["103", "102"], 4),
            listing(["101", "100"]),
        ]

        def detail(url, title, date):
            return article(press.get_id(url, "news_seq"))

        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", side_effect=detail):
                articles, failures = collect_press_list({"101", "100"})
        self.assertEqual(len(articles), 8)
        self.assertEqual(failures, [])
        self.assertEqual(fetch.call_count, 4)

    def test_backfill_goes_back_to_the_since_date_without_refetching_known_posts(self):
        def dated(rows, next_page=None):
            body = "".join(f'<tr><td>1</td><td><a href="enewsView.do?news_seq={value}">안전 안내</a></td>'
                           f'<td></td><td>{day}</td></tr>' for value, day in rows)
            link = f'<a href="?pageIndex={next_page}">다음</a>' if next_page else ""
            return f"<table><tbody>{body}</tbody></table>{link}"

        pages = [
            dated([("105", "2026.11.17"), ("104", "2026.11.16")], 2),
            dated([("103", "2026.11.12"), ("102", "2026.11.09")], 3),
            dated([("101", "2026.11.08"), ("100", "2026.11.07")], 4),
            dated([("99", "2026.11.06")]),
        ]
        fetched = []

        def detail(url, title, date):
            fetched.append(press.get_id(url, "news_seq"))
            return article(press.get_id(url, "news_seq"))

        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", side_effect=detail):
                articles, failures = [], []
                for page_articles, page_failures in press.iter_press_pages(since="2026-11-10", skip_ids={"104"}):
                    articles += page_articles
                    failures += page_failures

        # 이미 받은 104와 기간 밖(11/09 이전) 글은 상세를 받지 않고, 모두 기간 밖인 3페이지에서 멈춥니다.
        self.assertEqual(fetched, ["105", "103"])
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(failures, [])

    def test_backfill_stops_even_when_a_page_repeats_a_post_or_lacks_a_date(self):
        def dated(rows, next_page=None):
            body = "".join(f'<tr><td>1</td><td><a href="enewsView.do?news_seq={value}">안내</a></td>'
                           f'<td></td><td>{day}</td></tr>' for value, day in rows)
            link = f'<a href="?pageIndex={next_page}">다음</a>' if next_page else ""
            return f"<table><tbody>{body}</tbody></table>{link}"

        pages = [
            dated([("105", "2026.11.17"), ("104", "2026.11.16")], 2),
            # 앞 페이지 글(104)이 다시 나오고, 등록일 없는 행이 섞였지만 새로 읽은 날짜는 모두 기간 밖입니다.
            dated([("104", "2026.11.16"), ("103", "2026.11.01"), ("102", "")], 3),
            dated([("101", "2026.10.30")]),
        ]

        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", side_effect=lambda url, title, date:
                              article(press.get_id(url, "news_seq"))):
                list(press.iter_press_pages(since="2026-11-10", skip_ids={"104"}))

        self.assertEqual(fetch.call_count, 2)

    def test_press_run_rejects_a_malformed_since_date(self):
        from scripts.moel.press import run as press_run

        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            press_run.main(["--since", "2026-13-01"])

    def test_backfill_cli_keeps_the_incremental_checkpoint(self):
        state.save_state(self.state_path, {"_scan": {"known_ids": ["104"]}, "104": {"status": "completed"}})
        pages = [listing(["106", "104"])]

        with patch.object(press, "fetch_html", side_effect=pages):
            with patch.object(press, "collect_press_detail", side_effect=lambda url, title, date:
                              article(press.get_id(url, "news_seq"))):
                with patch.object(collect, "save_result") as saved:
                    self.assertEqual(collect.main(["--since", "2026-11-01"]), 0)

        self.assertEqual([call.args[1]["external_id"] for call in saved.call_args_list], ["106"])
        self.assertEqual(state.load_state(self.state_path)["_scan"], {"known_ids": ["104"]})

    def test_bootstrap_stops_at_ten_pages(self):
        pages = [listing([str(110 - page)], page + 1) for page in range(1, 11)]
        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", return_value=article()):
                collect_press_list()
        self.assertEqual(fetch.call_count, 10)

    def test_known_first_page_still_checks_second_page(self):
        pages = [listing(["104", "103"], 2), listing(["102", "101"], 3)]
        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", return_value=article()):
                articles, failures = collect_press_list({"104", "103", "102", "101"})
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(articles), 4)
        self.assertEqual(failures, [])

    def test_new_post_on_second_page_continues_to_known_page(self):
        pages = [
            listing(["104", "103"], 2),
            listing(["102", "101"], 3),
            listing(["100", "99"], 4),
        ]
        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", return_value=article()):
                articles, failures = collect_press_list({"104", "103", "101", "100", "99"})
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(len(articles), 6)
        self.assertEqual(failures, [])

    def test_incremental_scan_can_continue_beyond_ten_pages(self):
        pages = [listing([str(200 - page)], page + 1) for page in range(1, 13)]
        with patch.object(press, "fetch_html", side_effect=pages) as fetch:
            with patch.object(press, "collect_press_detail", return_value=article()):
                collect_press_list({"188"})
        self.assertEqual(fetch.call_count, 12)

    def test_short_board_stops_at_last_available_page(self):
        with patch.object(press, "fetch_html", return_value=listing(["101"])) as fetch:
            with patch.object(press, "collect_press_detail", return_value=article()):
                collect_press_list({"101"})
        self.assertEqual(fetch.call_count, 1)

    def test_bootstrap_interruption_retries_all_ten_pages(self):
        pages = [listing([str(200 - page)], page + 1) for page in range(1, 11)]

        def detail(url, title, date):
            return article(press.get_id(url, "news_seq"))

        with patch.object(press, "collect_press_detail", side_effect=detail):
            with patch.object(press, "fetch_html", side_effect=pages[:3] + [OSError("목록 중단")]):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect.main([]), 1)
            interrupted = state.load_state(self.state_path)
            self.assertEqual(interrupted["_scan"]["known_ids"], [])
            self.assertEqual(len(list(self.raw.glob("*.json"))), 3)
            before = self.snapshot()

            with patch.object(press, "fetch_html", side_effect=pages) as fetch:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect.main([]), 0)
            self.assertEqual(fetch.call_count, 10)
            self.assertEqual(len(list(self.raw.glob("*.json"))), 10)

            for path, content in before.items():
                self.assertEqual((self.raw / path).read_bytes(), content)

            self.assertNotIn("_scan", state.load_state(self.state_path))

            with patch.object(press, "fetch_html", side_effect=pages[:2]) as fetch:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect.main([]), 0)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(len(list(self.raw.glob("*.json"))), 10)

    def test_incremental_interruption_preserves_boundary_for_retry(self):
        state.save_state(self.state_path, {"190": {"status": "completed"}})
        pages = [listing([str(200 - page)], page + 1) for page in range(1, 11)]

        def detail(url, title, date):
            return article(press.get_id(url, "news_seq"))

        with patch.object(press, "collect_press_detail", side_effect=detail):
            with patch.object(press, "fetch_html", side_effect=pages[:3] + [OSError("목록 중단")]):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect.main([]), 1)
            self.assertEqual(state.load_state(self.state_path)["_scan"]["known_ids"], ["190"])
            with patch.object(press, "fetch_html", side_effect=pages) as fetch:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(collect.main([]), 0)
            self.assertEqual(fetch.call_count, 10)
        current = state.load_state(self.state_path)
        self.assertNotIn("_scan", current)
        self.assertNotIn("_list_error", current)
        self.assertEqual(current["191"]["status"], "completed")

    def test_detail_retry_reads_title_and_date_without_list(self):
        metadata = (
            "<body><dl><dt>제목</dt><dd>상세 제목</dd>"
            "<dt>등록일</dt><dd>2026-11-17</dd></dl>"
        )
        html = article()["_html"].replace("<body>", metadata)
        with patch.object(press, "fetch_html", return_value=html):
            result = press.collect_press_detail(article()["source_url"])
        self.assertEqual(result["title"], "상세 제목")
        self.assertEqual(result["published_date"], "2026-11-17")
