import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from bs4 import BeautifulSoup

from app.collectors.html import body_from_snapshot, body_text


class CollectorHtmlTests(unittest.TestCase):
    def test_preserves_blocks_and_breaks_without_breaking_inline_text(self):
        content = BeautifulSoup(
            "<main><div><p>고용<strong>노동부</strong>가 <span>발표했다</span>.</p>"
            "<p>첫 줄<br>둘째 줄<br><br>넷째 줄</p></div>"
            "<ul><li>첫 항목</li><li>둘째 항목</li></ul>"
            "<!-- 메모 --><script>실행 코드</script><style>스타일</style></main>",
            "html.parser",
        ).main

        self.assertEqual(
            body_text(content),
            "고용노동부가 발표했다.\n첫 줄\n둘째 줄\n\n넷째 줄\n첫 항목\n둘째 항목",
        )

    def test_keeps_inline_whitespace_and_separates_table_rows(self):
        content = BeautifulSoup(
            "<article><p><span>개정</span>\n <a>안내</a></p>"
            "<table><tr><th>항목</th><th>내용</th></tr><tr><td>일자</td><td>오늘</td></tr></table></article>",
            "html.parser",
        ).article

        self.assertEqual(body_text(content), "개정 안내\n항목 내용\n일자 오늘")

    def test_snapshot_only_reformats_the_same_body(self):
        with TemporaryDirectory() as directory:
            path = Path(directory).resolve() / "notice.html"
            path.write_text("<article><p>첫 문단</p><p>다음 문단</p></article>", encoding="utf-8")

            self.assertEqual(
                body_from_snapshot(path, "article", "첫 문단 다음 문단", legacy_separator=" "),
                "첫 문단\n다음 문단",
            )
            self.assertEqual(
                body_from_snapshot(path, "article", "이전 게시물", legacy_separator=" "),
                "이전 게시물",
            )
