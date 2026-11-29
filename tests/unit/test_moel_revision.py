import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import mock_open, patch

from app.collectors.moel.client import CollectionError
from app.collectors.moel.instruction import collect as collect_instruction
from app.collectors.moel.law_board import attachment_format
from app.collectors.moel.revision import collect, discover, parse_detail, parse_list
from app.collectors.moel.state import read_state

FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures' / 'moel'


def list_html(keys):
    rows = ''.join(f'<tr><td><a href="view.do?bbs_seq={key}">법령 {key}</a></td></tr>' for key in keys)
    return f'<div class="board_list"><table><tbody>{rows or "<tr><td>게시글이 없습니다</td></tr>"}</tbody></table></div>'


def detail_html(key):
    return f'''<div class="board_view_wrap"><div class="b_info">
    <dl><dt>제목</dt><dd>법령 {key}</dd></dl><dl><dt>등록일</dt><dd>2026-11-19</dd></dl>
    <div class="b_content">본문<br>둘째 줄</div></div><div class="file">
    <a href="/common/downloadFile.do?file_seq={key}&amp;bbs_seq={key}">문서.pdf</a>
    </div></div>'''


class FakeClient:
    def __init__(self, keys):
        self.keys = keys
        self.details = []
        self.pages = []
        self.fail = set()
        self.downloads = 0

    def html(self, url):
        from urllib.parse import parse_qs, urlsplit
        query = parse_qs(urlsplit(url).query)

        if 'pageIndex' in query:
            page = int(query['pageIndex'][0])
            self.pages.append(page)
            return list_html(self.keys[(page - 1) * 10:page * 10])

        key = query['bbs_seq'][0]
        self.details.append(key)

        if key in self.fail:
            raise CollectionError('network_unavailable')

        return detail_html(key)

    def download(self, url, target):
        self.downloads += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'%PDF-1.7 fixture')


class RevisionTests(unittest.TestCase):
    def test_hwpx_with_hwp_fileheader_stream_uses_hwp_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "첨부.hwpx"
            path.write_bytes(bytes.fromhex("d0cf11e0a1b11ae1"))
            with patch("app.collectors.moel.law_board.OleFileIO") as ole:
                opened = ole.return_value.__enter__.return_value
                opened.openstream.side_effect = mock_open(read_data=b"HWP Document File\0")
                self.assertEqual(attachment_format(path, path.name), ".hwp")
                opened.openstream.assert_called_once_with("FileHeader")

                opened.openstream.side_effect = OSError
                self.assertEqual(attachment_format(path, path.name), ".hwpx")

    def test_verified_html_and_attachment_deduplication(self):
        posts = parse_list((FIXTURES / 'revision_list.html').read_text())
        self.assertEqual(len(posts), 10)
        record = parse_detail((FIXTURES / 'revision_detail.html').read_text(), posts[1])
        self.assertEqual(record['law_type'], '법률')
        self.assertEqual(record['registered_at'], '2026-10-27')
        self.assertIn('시행 : 2026.10.27.', record['body'])
        self.assertEqual(len(record['attachments']), 1)
        self.assertEqual(record['attachments'][0]['file_id'], '20261001503')
        self.assertEqual(record['attachment_manifest'], ['20261001503'])

    def test_attachment_row_without_download_link_fails_manifest(self):
        posts = parse_list((FIXTURES / 'revision_list.html').read_text())
        html = (FIXTURES / 'revision_detail.html').read_text().replace(
            '<ul class="list">', '<ul class="list"><li>다운로드 링크 누락</li>',
        )
        with self.assertRaisesRegex(CollectionError, 'incomplete_attachment_manifest'):
            parse_detail(html, posts[1])

    def test_default_100_then_new_only_and_repeat(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = FakeClient([str(i) for i in range(150, 0, -1)])
            result = collect(root=root, client=client)
            self.assertEqual(result['collected'], 100)
            self.assertTrue(result['baseline_complete'])
            self.assertNotIn('50', client.details)
            client.keys = ['152', '151'] + client.keys
            client.details.clear()
            result = collect(root=root, client=client)
            self.assertEqual(result['collected'], 2)
            self.assertEqual(set(client.details), {'152', '151', *(str(i) for i in range(133, 151))})
            self.assertEqual(client.downloads, 102)
            result = collect(root=root, client=client)
            self.assertEqual(result['collected'], 0)
            self.assertEqual(result['total_complete'], 102)

    def test_instruction_small_baseline_does_not_backfill_old_pages(self):
        class InstructionClient(FakeClient):
            def html(self, url):
                return super().html(url).replace('&amp;bbs_seq=', '&amp;bbs_id=19&amp;bbs_seq=')

        for baseline_size, removed in ((10, None), (20, '39')):
            with self.subTest(baseline=baseline_size), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                keys = [str(i) for i in range(40, 0, -1)]
                client = InstructionClient(keys)
                self.assertEqual(collect_instruction(root=root, client=client, baseline_size=baseline_size)['collected'],
                                 baseline_size)

                if removed:
                    client.keys.remove(removed)

                client.pages.clear()
                client.details.clear()
                report = collect_instruction(root=root, client=client, baseline_size=baseline_size)
                state = read_state(root / 'collection/state.json', board='instruction')
                self.assertEqual((report['discovered'], report['collected']), (0, 0))
                self.assertEqual(client.pages, [1, 2])
                self.assertEqual(len(state['posts']), baseline_size)
                self.assertTrue(set(client.details) <= set(state['baseline_ids']))

                client.keys.insert(0, '41')
                client.pages.clear()
                report = collect_instruction(root=root, client=client, baseline_size=baseline_size)
                state = read_state(root / 'collection/state.json', board='instruction')
                self.assertEqual((report['discovered'], report['collected']), (1, 1))
                self.assertLessEqual(len(client.pages), 3)
                self.assertEqual(set(state['posts']), {*state['baseline_ids'], '41'})

    def test_failure_keeps_original_baseline_and_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            client = FakeClient(['3', '2', '1'])
            client.fail = {'2'}
            result = collect(root=root, client=client, baseline_size=2)
            self.assertEqual(result['failed'], 1)
            self.assertFalse(result['baseline_complete'])
            client.keys.insert(0, '4')
            client.fail.clear()
            result = collect(root=root, client=client)
            state = read_state(root / 'collection/state.json')
            self.assertEqual(state['baseline_ids'], ['3', '2'])
            self.assertTrue(result['baseline_complete'])
            self.assertEqual(result['collected'], 2)
            self.assertEqual(state['posts']['2']['status'], 'complete')
            self.assertNotIn('1', state['posts'])

    def test_missing_and_corrupt_attachment_are_repaired(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, client = Path(tmp), FakeClient(['1'])
            collect(root=root, client=client)
            record = json.loads((root / 'structured/1.json').read_text())
            attachment = root / record['attachments'][0]['local_path']
            attachment.unlink()
            self.assertEqual(collect(root=root, client=client)['collected'], 1)
            attachment.write_bytes(b'corrupt')
            self.assertEqual(collect(root=root, client=client)['collected'], 1)

    def test_page_limit_does_not_commit_partial_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, client = Path(tmp), FakeClient([str(i) for i in range(50, 0, -1)])
            with self.assertRaisesRegex(CollectionError, 'page_limit'):
                collect(root=root, client=client, max_pages=1)
            self.assertFalse((root / 'collection/state.json').exists())

    def test_repeated_page_and_changed_layout_fail(self):
        client = FakeClient(['1'])
        client.html = lambda url: list_html(['1'])
        with self.assertRaisesRegex(CollectionError, 'pagination_repeated'):
            discover(client, set())
        with self.assertRaises(CollectionError):
            parse_list('<html>maintenance</html>')
        with self.assertRaises(CollectionError):
            parse_detail('<html>maintenance</html>', {'post_id': '1'})

    def test_invalid_state_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'state.json'
            path.write_text('{broken')
            with self.assertRaisesRegex(CollectionError, 'invalid_state_preserved'):
                read_state(path)
            self.assertEqual(path.read_text(), '{broken')

    def test_foreign_post_attachment_is_rejected(self):
        with self.assertRaisesRegex(CollectionError, 'invalid_attachment_identity'):
            parse_detail(detail_html('1'), {'post_id': '2'})
