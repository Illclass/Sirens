import tempfile
import unittest
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.lawmaking import BOARD_URL, collect, parse_notice
from app.collectors.moel.law_board import parse_list
from app.collectors.moel.state import read_state, write_json
from tests.unit.test_moel_revision import detail_html, list_html


class LawmakingTests(unittest.TestCase):
    def test_notice_url_kind_and_attachment_board(self):
        post = parse_list(list_html(["123"]), board_url=BOARD_URL)[0]
        self.assertEqual(post["source_url"], "https://www.moel.go.kr/info/lawinfo/lawmaking/view.do?bbs_seq=123")

        for kind in ("입법", "행정"):
            with self.subTest(kind=kind):
                detail = detail_html("123").replace(
                    "<dl><dt>제목", f"<dl><dt>유형</dt><dd>{kind}</dd></dl><dl><dt>제목",
                )
                detail = detail.replace("bbs_seq=123", "bbs_seq=123&amp;bbs_id=18")
                record = parse_notice(detail, post)
                self.assertEqual(record["notice_kind"], kind)
                self.assertEqual(record["attachments"][0]["file_id"], "123")
                with self.assertRaisesRegex(CollectionError, "invalid_notice_attachment_board"):
                    parse_notice(detail.replace("bbs_id=18", "bbs_id=17"), post)

    def test_state_from_revision_is_not_accepted_by_lawmaking(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            state = read_state(path)
            write_json(path, state)
            before = path.read_bytes()

            with self.assertRaisesRegex(CollectionError, "invalid_state_preserved"):
                read_state(path, board="lawmaking")

            self.assertEqual(path.read_bytes(), before)

    def test_incremental_collects_after_known_rows_and_refreshes_an_edited_post(self):
        class Client:
            pages = [["100", "90"]]
            revision = False

            def __init__(self):
                self.downloads = []

            def html(self, url):
                key = url.split("=")[-1]

                if "pageIndex=" in url:
                    page = int(key) - 1
                    return list_html(self.pages[page] if page < len(self.pages) else [])

                body = detail_html(key).replace(
                    "<dl><dt>제목", "<dl><dt>유형</dt><dd>행정</dd></dl><dl><dt>제목",
                ).replace(f"bbs_seq={key}", f"bbs_seq={key}&amp;bbs_id=18")
                return body.replace("둘째 줄", "정정 공고") if key == "100" and self.revision else body

            def download(self, url, target):
                self.downloads.append(url)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"fixture")

        client = Client()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(collect(root=root, client=client, baseline_size=2)["collected"], 2)
            client.pages = [["100", "101"], ["90", "102"], ["90"]]
            client.revision = True
            result = collect(root=root, client=client, verify_completed=False)

            self.assertEqual((result["discovered"], result["collected"]), (2, 3))
            self.assertIn("정정 공고", (root / "structured/100.json").read_text())
            self.assertTrue((root / "structured/102.json").exists())
            self.assertEqual(len(client.downloads), 5)

            result = collect(root=root, client=client, verify_completed=False)
            self.assertEqual((result["discovered"], result["collected"], result["skipped"]), (0, 0, 4))
            self.assertEqual(len(client.downloads), 5)
