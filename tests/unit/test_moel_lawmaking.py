import tempfile
import unittest
from pathlib import Path

from app.collectors.moel.client import CollectionError
from app.collectors.moel.lawmaking import BOARD_URL, parse_notice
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
