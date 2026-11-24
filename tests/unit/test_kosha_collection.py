import copy
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch
from zoneinfo import ZoneInfo

import requests
from PIL import Image

from app.collectors.kosha.collector import collect_sirens, get_downloaded_images, resolve_filename
from app.collectors.kosha.client import CollectionError, KoshaClient
from app.collectors.kosha.existing import attachment_key, read_db_snapshot
from app.collectors.kosha.state import locked_state, read_state
from app.paths import PROJECT_ROOT

FIXTURES = PROJECT_ROOT / 'tests/fixtures/kosha'
POST = json.loads((FIXTURES/'list.json').read_text())['payload']['imprtnDsstrSirnList'][0]
FILE = json.loads((FIXTURES/'new-files.json').read_text())['payload'][0]
NOW = datetime(2026, 11, 4, 12, tzinfo=ZoneInfo('Asia/Seoul'))


def png():
    out = io.BytesIO()
    Image.new('RGB', (2, 2), 'white').save(out, format='PNG')
    return out.getvalue()


class FakeKosha:
    def __init__(self, posts=None, attachments=None):
        self.posts = copy.deepcopy([POST] if posts is None else posts)
        file = copy.deepcopy(FILE)
        file['atcflSz'] = len(png())
        self.files = copy.deepcopy({FILE['atcflNo']: [file]} if attachments is None else attachments)
        self.download_calls = []
        self.file_calls = []
        self.ranges = []
        self.requests_made = 0
        self.fail_download = False
        self.fail_lookup = False
        self.bytes = png()

    def list_posts(self, page, since, until):
        self.ranges.append((since, until))
        self.requests_made += 1
        rows = [r for r in self.posts if since.isoformat() <= r['frstRegDt'].replace('.', '-') <= until.isoformat()]
        return copy.deepcopy(rows[(page-1)*8:page*8]), len(rows)

    def list_files(self, group):
        self.file_calls.append(group)
        self.requests_made += 1

        if self.fail_lookup:
            raise CollectionError('network_unavailable')

        return copy.deepcopy(self.files[group])

    def download(self, url, target):
        self.download_calls.append(url)
        self.requests_made += 1
        target.write_bytes(self.bytes)

        if self.fail_download:
            raise CollectionError('download_interrupted')


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.images = self.root/'images'
        self.state = self.root/'collection/state.json'
        self.existing = self.root/'all_accidents.json'
        self.existing.write_text(json.dumps([{'id':'existing-uuid', '제목':'old',
                                            '배포날짜':'2026-10-27'}]))
        self.client = FakeKosha()

    def collect(self, **kwargs):
        return collect_sirens(client=self.client, image_dir=self.images,
                              state_path=self.state, existing_json=self.existing,
                              db_reader=kwargs.pop('db_reader', lambda: []), now=kwargs.pop('now', lambda: NOW), **kwargs)

    def test_source_filename_is_authoritative_and_stable(self):
        result = self.collect()
        self.assertEqual(result.status, 'success')
        self.assertEqual(len(result.downloaded), 1)
        record = result.downloaded[0]
        self.assertEqual(record['filename'], FILE['orgnlAtchFileNm'])
        self.assertEqual(record['title'], Path(record['filename']).stem)
        self.assertEqual(record['post_id'], str(POST['imprtnDsstrSirnNo']))
        self.assertEqual(record['collected_at'], NOW.isoformat())
        self.assertEqual(attachment_key(record['source_image_url']), record['attachment_id'])
        self.assertEqual(Path(record['local_image_path']).read_bytes(), png())
        again = self.collect()
        self.assertEqual(again.status, 'no_new_data')
        self.assertEqual(len(self.client.download_calls), 1)
        self.assertEqual(len(self.client.file_calls), 1)
        self.assertEqual(len(get_downloaded_images(self.state)), 1)

    def test_no_new_posts_is_normal_and_first_run_is_bounded_by_existing_date(self):
        self.client.posts = []
        result = self.collect()
        self.assertEqual(result.status, 'no_new_data')
        self.assertEqual(str(self.client.ranges[0][0]), '2026-10-27')
        self.assertEqual(self.client.download_calls, [])
        self.existing.write_text('[]')
        self.state.unlink()
        self.collect()
        self.assertEqual(self.client.ranges[-1][0], NOW.date())

    def test_resume_uses_saved_local_watermark(self):
        self.assertEqual(len(self.collect().downloaded), 1)
        self.assertEqual(read_state(self.state)['watermark_date'], '2026-11-04')

        self.client = FakeKosha()
        next_run = NOW.replace(day=5)
        result = self.collect(now=lambda: next_run)

        self.assertEqual(result.status, 'no_new_data')
        self.assertEqual(len(self.client.ranges), 1)
        self.assertEqual(self.client.ranges[0], (NOW.replace(day=2).date(), next_run.date()))
        self.assertEqual(self.client.download_calls, [])
        self.assertEqual(read_state(self.state)['watermark_date'], '2026-11-05')

    def test_existing_json_or_db_identity_is_skipped_even_with_different_query_order(self):
        source = f'https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile?atcflSeq=1&isDirect=N&atcflNo={FILE["atcflNo"]}'
        result = self.collect(db_reader=lambda: [{'source_image_url':source, 'title':'old'}])
        self.assertEqual(result.existing_count, 1)
        self.assertEqual(self.client.download_calls, [])
        self.assertEqual(result.status, 'no_new_data')

    def test_unknown_name_or_sequence_is_held_without_guessing(self):
        self.client.files[FILE['atcflNo']][0]['orgnlAtchFileNm'] = '(261030)중대재해 발생 알림(3).png'
        result = self.collect()
        self.assertEqual(result.status, 'deferred')
        self.assertEqual(result.held[0]['reason'], 'unverified_filename_rule')
        self.assertEqual(self.client.download_calls, [])

        for bad in ['../'+FILE['orgnlAtchFileNm'], '(261031)중대재해 발생 알림(3)_건설001.png']:
            with self.assertRaises(CollectionError):
                resolve_filename(bad, POST['imprtnDsstrSirnNm'])

    def test_unowned_local_file_is_never_overwritten(self):
        self.images.mkdir()
        path = self.images/FILE['orgnlAtchFileNm']
        path.write_bytes(b'protected-existing-data')
        result = self.collect()
        self.assertEqual(result.status, 'deferred')
        self.assertEqual(path.read_bytes(), b'protected-existing-data')
        self.assertEqual(self.client.download_calls, [])

    def test_failure_preserves_old_data_and_retries_after_cursor_advances(self):
        original = self.existing.read_bytes()
        self.client.fail_download = True
        result = self.collect()
        self.assertEqual(result.status, 'failed')
        self.assertEqual(len(result.failed), 1)
        self.assertFalse((self.images/FILE['orgnlAtchFileNm']).exists())
        self.assertEqual(list(self.images.iterdir()), [])
        self.assertEqual(self.existing.read_bytes(), original)
        self.client.fail_download = False
        result = self.collect(now=lambda: NOW.replace(day=9))
        self.assertEqual(len(result.downloaded), 1)
        self.assertEqual(len(self.client.download_calls), 2)

    def test_lookup_failure_retries_even_when_post_is_outside_date_window(self):
        self.client.fail_lookup = True
        self.assertEqual(self.collect().status, 'failed')
        self.client.fail_lookup = False
        result = self.collect(now=lambda: NOW.replace(day=9))
        self.assertEqual(len(result.downloaded), 1)
        self.assertTrue(read_state(self.state)['posts'][str(POST['imprtnDsstrSirnNo'])]['lookup_complete'])

    def test_db_failure_blocks_download_but_pending_survives(self):
        def unavailable():
            raise CollectionError('db_unavailable')
        result = self.collect(db_reader=unavailable)
        self.assertEqual(result.status, 'failed')
        self.assertEqual(result.held[0]['status'], 'blocked')
        self.assertEqual(self.client.download_calls, [])
        self.assertEqual(len(self.collect(now=lambda: NOW.replace(day=9)).downloaded), 1)

    def test_multiple_attachments_preserve_post_relation_and_budget(self):
        second = copy.deepcopy(self.client.files[FILE['atcflNo']][0])
        second.update(atcflSeq=2, orgnlAtchFileNm='(261030)중대재해 발생 알림(3)_제조001.png')
        self.client.files[FILE['atcflNo']].append(second)
        first = self.collect(max_downloads=1)
        self.assertEqual(len(first.downloaded), 1)
        self.assertEqual(len(first.held), 1)
        second_result = self.collect(max_downloads=1)
        self.assertEqual(len(second_result.downloaded), 1)
        self.assertEqual(len(self.client.download_calls), 2)
        records = get_downloaded_images(self.state)
        self.assertEqual(len(records), 2)
        self.assertTrue(all(r['post_id'] == str(POST['imprtnDsstrSirnNo']) for r in records))

    def test_same_attachment_on_two_posts_is_downloaded_once_with_both_relations(self):
        second = copy.deepcopy(POST)
        second['imprtnDsstrSirnNo'] = 919
        self.client.posts.append(second)
        self.collect()
        records = get_downloaded_images(self.state)
        self.assertEqual(len(self.client.download_calls), 1)
        self.assertEqual(set(records[0]['post_ids']), {'918', '919'})

    def test_two_distinct_ids_cannot_claim_same_filename(self):
        second = copy.deepcopy(self.client.files[FILE['atcflNo']][0])
        second['atcflSeq'] = 2
        self.client.files[FILE['atcflNo']].append(second)
        result = self.collect()
        self.assertEqual(len(result.downloaded), 1)
        self.assertEqual(result.held[0]['reason'], 'filename_collision')
        self.assertEqual(len(self.client.download_calls), 1)

    def test_invalid_image_never_becomes_final_file(self):
        self.client.bytes = b'<html>not an image</html>'
        result = self.collect()
        self.assertEqual(result.status, 'failed')
        self.assertEqual(list(self.images.iterdir()), [])

    def test_changed_completed_image_is_preserved_and_not_downloaded_again(self):
        self.collect()
        target = self.images/FILE['orgnlAtchFileNm']
        target.write_bytes(b'local change must be preserved')
        result = self.collect()
        self.assertEqual(result.status, 'deferred')
        self.assertEqual(target.read_bytes(), b'local change must be preserved')
        self.assertEqual(len(self.client.download_calls), 1)
        self.assertEqual(get_downloaded_images(self.state), [])

    def test_title_alone_never_merges_distinct_attachment_ids(self):
        title = Path(FILE['orgnlAtchFileNm']).stem
        result = self.collect(db_reader=lambda: [{'title':title, 'source_image_url':'https://different.invalid/file'}])
        self.assertEqual(result.status, 'deferred')
        self.assertEqual(result.held[0]['reason'], 'ambiguous_existing_title')
        self.assertFalse(self.client.download_calls)

    def test_corrupt_state_fails_closed_without_resetting_records(self):
        self.state.parent.mkdir()
        self.state.write_bytes(b'broken journal')
        result = self.collect()
        self.assertEqual(result.status, 'failed')
        self.assertEqual(self.state.read_bytes(), b'broken journal')
        self.assertEqual(self.client.requests_made, 0)

    def test_valid_json_with_invalid_journal_schema_is_also_preserved(self):
        self.state.parent.mkdir()

        for payload in [[], {'version':1,'posts':{},'images':{'bad':None}}]:
            self.state.write_text(json.dumps(payload))
            before = self.state.read_bytes()
            self.assertEqual(self.collect().status, 'failed')
            self.assertEqual(self.state.read_bytes(), before)

        self.assertEqual(self.client.requests_made, 0)

    def test_interruption_after_image_publish_recovers_without_redownload(self):
        from app.collectors.kosha import collector as kosha
        original_save = kosha.save_state
        def interrupted(path, state):
            if any(r['status']=='downloaded' for r in state['images'].values()):
                raise OSError('simulated interrupted metadata commit')

            original_save(path, state)
        with patch.object(kosha, 'save_state', side_effect=interrupted):
            self.assertEqual(self.collect().status, 'failed')
        self.assertEqual(next(iter(read_state(self.state)['images'].values()))['status'], 'staged')
        self.assertTrue((self.images/FILE['orgnlAtchFileNm']).exists())
        self.assertEqual(len(self.collect().downloaded), 1)
        self.assertEqual(len(self.client.download_calls), 1)

    def test_atomic_metadata_failure_preserves_previous_json_and_writer_lock(self):
        self.collect()
        before = self.state.read_bytes()
        with patch('app.collectors.kosha.state.os.replace', side_effect=OSError('disk failure')):
            result = self.collect()
        self.assertEqual(result.status, 'failed')
        self.assertEqual(before, self.state.read_bytes())
        with locked_state(self.state):
            self.assertEqual(self.collect().status, 'failed')
        self.assertEqual(before, self.state.read_bytes())

    def test_page_budget_is_explicit_and_does_not_advance_cursor(self):
        self.client.posts = [dict(POST, imprtnDsstrSirnNo=1000+i) for i in range(9)]
        result = self.collect(max_pages=1, max_downloads=0)
        self.assertTrue(result.has_more)
        self.assertNotIn('watermark_date', read_state(self.state))
        self.assertEqual(self.client.download_calls, [])

    def test_default_collects_over_ten_images_within_page_limit(self):
        self.client.posts = []
        self.client.files = {}

        for index in range(13):
            group = f'TEST_GROUP_{index}'
            self.client.posts.append(dict(
                POST, imprtnDsstrSirnNo=1000 + index, thmbAtcflNo=group, atcflNo=None,
            ))
            self.client.files[group] = [dict(
                FILE, atcflNo=group, atcflSz=len(self.client.bytes),
                orgnlAtchFileNm=f'(261030)중대재해 발생 알림(3)_건설{index + 1:03}.png',
            )]

        result = self.collect()
        self.assertEqual(result.status, 'success')
        self.assertEqual(result.discovered_posts, 13)
        self.assertEqual(len(self.client.ranges), 2)
        self.assertEqual(len(result.downloaded), 13)
        self.assertFalse(result.has_more)
        self.assertEqual(result.held, [])
        self.assertEqual(read_state(self.state)['watermark_date'], NOW.date().isoformat())
        self.assertEqual(len(self.collect().downloaded), 0)
        self.assertEqual(len(self.client.download_calls), 13)

    def test_default_scan_stops_after_three_pages(self):
        self.client.posts = [dict(POST, imprtnDsstrSirnNo=1000 + i) for i in range(26)]
        result = self.collect(max_downloads=0)
        self.assertEqual(len(self.client.ranges), 3)
        self.assertEqual(result.discovered_posts, 24)
        self.assertTrue(result.has_more)
        self.assertNotIn('watermark_date', read_state(self.state))

    def test_unlimited_scan_stops_if_the_server_repeats_a_page(self):
        self.client.list_posts = Mock(return_value=([POST], 2))
        result = self.collect(max_downloads=0, max_pages=None)
        self.assertIn({'code': 'incomplete_post_page'}, result.errors)
        self.assertEqual(self.client.list_posts.call_count, 2)
        self.assertNotIn('watermark_date', read_state(self.state))


class ClientTests(unittest.TestCase):
    def response(self, status=200, payload=None):
        response = Mock(status_code=status)
        response.headers = {'Content-Type':'application/json'}
        response.json.return_value = payload
        return response

    def test_verified_api_payload_and_retry_after_throttling(self):
        session = Mock()
        session.headers = {}
        rate = self.response(429)
        rate.headers['Retry-After'] = '2'
        good = self.response(payload=json.loads((FIXTURES/'list.json').read_text()))
        session.request.side_effect = [rate, good]
        sleep = Mock()
        client = KoshaClient(session=session, sleep=sleep)
        posts, total = client.list_posts(1, NOW.date(), NOW.date())
        self.assertEqual(len(posts), 8)
        self.assertEqual(total, 909)
        self.assertEqual(client.requests_made, 2)
        request = session.request.call_args
        self.assertTrue(request.args[1].endswith('/selectImprtnDsstrSirnList'))
        self.assertEqual(request.kwargs['json']['crtrDate'], ['2026-11-04','2026-11-04'])
        self.assertFalse(request.kwargs['allow_redirects'])
        self.assertNotIn('imgSrc', posts[0])
        sleep.assert_any_call(2.)

    def test_network_retries_are_bounded_and_untrusted_urls_are_rejected(self):
        session = Mock()
        session.headers = {}
        session.request.side_effect = requests.Timeout('offline')
        client = KoshaClient(session=session, sleep=Mock())
        with self.assertRaises(CollectionError):
            client.list_files('id')
        self.assertEqual(client.requests_made, 3)
        with self.assertRaises(CollectionError):
            client._request('GET', 'https://untrusted.invalid/image.png')
        self.assertEqual(client.requests_made, 3)

    def test_stream_failures_share_the_same_three_request_budget(self):
        session = Mock()
        session.headers = {}
        rate = self.response(503)
        stream = self.response()
        stream.headers = {'Content-Type':'image/png'}
        stream.iter_content.side_effect = requests.exceptions.ChunkedEncodingError('offline')
        session.request.side_effect = [rate, stream, stream]
        client = KoshaClient(session=session, sleep=Mock())
        with tempfile.TemporaryDirectory() as td, self.assertRaises(CollectionError):
            client.download('https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile', Path(td)/'image.part')
        self.assertEqual(client.requests_made, 3)

    def test_json_error_document_is_not_written_as_image(self):
        session = Mock()
        session.headers = {}
        session.request.return_value = self.response()
        client = KoshaClient(session=session, sleep=Mock())
        with tempfile.TemporaryDirectory() as td:
            target = Path(td)/'image.part'
            with self.assertRaises(CollectionError):
                client.download('https://portal.kosha.or.kr/api/portal24/bizA/p/files/downloadAtchFile', target)
            self.assertFalse(target.exists())

    def test_db_adapter_uses_read_only_and_never_exposes_driver_error(self):
        import sys
        driver = MagicMock()
        cursor = driver.connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = []
        with patch.dict(sys.modules, {'psycopg':driver}), patch.dict('os.environ', {'DATABASE_URL':'postgresql://offline'}), \
             patch('dotenv.load_dotenv',return_value=False):
            self.assertEqual(read_db_snapshot(), [])
            self.assertIn('default_transaction_read_only=on', driver.connect.call_args.kwargs['options'])
            self.assertEqual(cursor.execute.call_args.args[0].split()[0], 'SELECT')
            driver.connect.side_effect = RuntimeError('do-not-expose-sensitive-DSN')
            with self.assertRaises(CollectionError) as caught:
                read_db_snapshot()
            self.assertEqual(str(caught.exception), 'db_unavailable')
