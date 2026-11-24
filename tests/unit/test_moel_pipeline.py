from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from app.collectors.moel.state import collection_lock
from app.db.moel.schema import REQUIRED_COLUMNS
from scripts.moel.press import run, load, structure, chunk, embed


class MoelPipelineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.data = self.root / 'data/moel/press'

        for module, name, value in [
            (load, 'ROOT', self.root), (load, 'DATA_DIR', self.data),
            (structure, 'DATA_DIR', self.data), (structure, 'ATTACHMENTS_DIR', self.data / 'attachments'),
            (chunk, 'DATA_DIR', self.data), (run, 'STATE_PATH', self.data / 'pipeline/state.json'),
            (run, 'LOCK_PATH', self.data / 'pipeline/state.lock'),
        ]:
            self.enterContext(patch.object(module, name, value))

        self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(patch.dict('os.environ', {'OPENAI_API_KEY': 'offline-test'}))
        self.enterContext(patch.object(run, 'check_database'))
        self.enterContext(patch.object(load, 'is_valid_file', return_value=True))
        self.upload = self.enterContext(patch.object(load, 'upload_original', side_effect=lambda p, d, f, h:
            f"moel/press/originals/{d}/{f}/{h}{p.suffix.lower()}"))
        self.collection = self.enterContext(patch.object(run.collect, 'main', return_value=0))
        self.save = self.enterContext(patch.object(load, 'save_moel_document', return_value={
            'chunk_count': 1, 'document_id': 1, 'content_id': 1, 'chunk_ids': {},
        }))
        self.api = self.enterContext(patch.object(embed, 'OpenAI')).return_value.embeddings.create
        self.api.return_value = SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0.1] * 1536)],
                                                usage=SimpleNamespace(total_tokens=1))
        self.raw = dict(external_id='101', title='제목', published_date='2026-11-18', body_text='본문',
                        source_url='https://example.com/101', attachments=[dict(
                            external_file_key='201', original_filename='test.pdf', source_url='url')])
        source = self.data / 'attachments/101/201.pdf'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'%PDF-fixture')
        self.structured = dict(source_file=str(source), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                               external_id='101', attachment_file_id='201', pages=[dict(page_number=1, elements=[
                                   dict(type='paragraph', element_id='p1', text='본문')])])
        self.write('raw/101.json', self.raw)
        self.write('structured/101/201.json', self.structured)

    def write(self, path, value):
        path = self.data / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False))
        return path

    def pipeline(self, **kwargs):
        return run.run_pipeline(connection=object(), **kwargs)

    def test_budget_pause_then_resume_and_cached_repeat(self):
        first = self.pipeline(max_embeddings=0)
        self.assertEqual(first['pending'], 1)
        self.api.assert_not_called()
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.pipeline()['embedding_calls'], 0)
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(self.collection.call_count, 3)

    def test_embedding_failure_resumes_from_existing_chunk(self):
        self.api.side_effect = RuntimeError('transient')
        first = self.pipeline()
        self.assertEqual(first['documents'][0]['stage'], 'embedding')
        saved = (self.data / 'chunks/101/201.json').read_bytes()
        self.api.side_effect = None
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual((self.data / 'chunks/101/201.json').read_bytes(), saved)

    def test_database_failure_retries_without_embedding_again(self):
        self.save.side_effect = [RuntimeError('database unavailable'), dict(chunk_count=1)]
        self.assertEqual(self.pipeline()['documents'][0]['stage'], 'database')
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.api.call_count, 1)

    def test_upload_failure_retries_without_embedding_again(self):
        self.upload.side_effect = RuntimeError('upload failed')
        first = self.pipeline()
        self.assertEqual((first['failed'], first['documents'][0]['stage']), (1, 'database'))
        self.save.assert_not_called()
        self.upload.side_effect = lambda p, d, f, h: f'moel/press/originals/{d}/{f}/{h}{p.suffix.lower()}'
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.api.call_count, 1)

    def test_body_only_and_hwp_only_complete_without_embedding(self):
        for attachments in ([], [dict(external_file_key='202', original_filename='file.hwp', source_url='url')]):
            with self.subTest(attachments=attachments):
                self.raw['attachments'] = attachments
                self.write('raw/101.json', self.raw)
                self.save.return_value = dict(chunk_count=0)
                self.assertEqual(self.pipeline()['status'], 'success')
                repeated = self.pipeline()
                self.assertEqual((repeated['completed'], repeated['skipped']), (0, 1))

        self.api.assert_not_called()
        self.upload.assert_not_called()

    def test_changed_text_preserves_previous_chunks_and_embeddings(self):
        self.pipeline()
        old_embedding = (self.data / 'embeddings/101/201.json').read_bytes()
        self.raw['title'] = '수정 제목'
        self.write('raw/101.json', self.raw)
        self.write('collection/state.json', {'101': {'revision': 'updated-title'}})
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.api.call_count, 2)
        archived = list((self.data / 'embeddings/101/revisions/201').glob('*.json'))
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_bytes(), old_embedding)

    def test_collection_failure_does_not_block_existing_pending_files(self):
        self.collection.return_value = 1
        result = self.pipeline()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['completed'], 1)

    def test_one_document_failure_does_not_block_next_document(self):
        second = deepcopy(self.raw)
        second['external_id'] = '102'
        self.write('raw/102.json', second)
        source = self.data / 'attachments/102/201.pdf'
        source.parent.mkdir(parents=True)
        source.write_bytes(b'%PDF-fixture')
        structured = deepcopy(self.structured)
        structured.update(external_id='102', source_file=str(source))
        self.write('structured/102/201.json', structured)
        self.save.side_effect = [RuntimeError('first document failed'), dict(chunk_count=1)]
        result = self.pipeline()
        self.assertEqual((result['failed'], result['completed']), (1, 1))
        self.assertEqual([d['external_id'] for d in result['documents']], ['101', '102'])

    def test_second_pipeline_cannot_modify_state(self):
        with collection_lock(run.LOCK_PATH):
            with self.assertRaises(RuntimeError):
                self.pipeline()
        self.collection.assert_not_called()
        self.api.assert_not_called()
        self.assertFalse(run.STATE_PATH.exists())

    def test_corrupt_embedding_is_archived_and_rebuilt(self):
        self.pipeline()
        path = self.data / 'embeddings/101/201.json'
        path.write_text('{broken')
        self.assertEqual(self.pipeline(force=True)['completed'], 1)
        self.assertEqual(self.api.call_count, 2)
        self.assertEqual(len(list(path.parent.glob('revisions/201/*.json'))), 1)

    def test_completed_document_does_not_read_or_validate_files_or_write_database(self):
        self.pipeline()
        state_before = run.STATE_PATH.read_bytes()
        (self.data / 'raw/101.json').write_text('{broken')
        self.api.reset_mock()
        self.save.reset_mock()
        self.upload.reset_mock()

        with patch.object(load, 'read_json', side_effect=AssertionError('원문 읽기 금지')) as read, \
             patch.object(load, 'is_valid_file', side_effect=AssertionError('PDF 검증 금지')) as validate, \
             patch.object(structure, 'process_pdf', side_effect=AssertionError('구조화 금지')) as extract, \
             patch.object(chunk, 'process_document', side_effect=AssertionError('청킹 금지')) as chunks:
            result = self.pipeline()

        self.assertEqual((result['status'], result['completed'], result['skipped']), ('success', 0, 1))

        for call in (read, validate, extract, chunks, self.api, self.save, self.upload):
            call.assert_not_called()

        self.assertEqual(run.STATE_PATH.read_bytes(), state_before)

    def test_legacy_completed_state_without_revision_is_skipped(self):
        self.write('pipeline/state.json', {'101': {'status': 'completed'}})

        with patch.object(load, 'read_json', side_effect=AssertionError('기존 완료 건 재검증 금지')):
            self.assertEqual(self.pipeline()['skipped'], 1)

        self.save.assert_not_called()
        self.upload.assert_not_called()
        self.api.assert_not_called()

    def test_collection_change_failure_retries_then_skips(self):
        self.pipeline()
        self.write('collection/state.json', {'101': {'revision': 'changed-source'}})
        self.save.side_effect = [RuntimeError('temporary database failure'), {'chunk_count': 1}]

        self.assertEqual(self.pipeline()['failed'], 1)
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.pipeline()['skipped'], 1)
        self.assertEqual(self.api.call_count, 1)

    def test_missing_collection_revision_does_not_invalidate_completed(self):
        self.write('pipeline/state.json', {'101': {'status': 'completed', 'revision': 'known-revision'}})

        with patch.object(load, 'read_json', side_effect=AssertionError('확인된 변경 없음')):
            self.assertEqual(self.pipeline()['skipped'], 1)

        self.save.assert_not_called()

    def test_force_reprocesses_completed_and_failed_force_is_retried(self):
        self.pipeline()
        self.save.side_effect = [RuntimeError('temporary database failure'), {'chunk_count': 1}]

        self.assertEqual(self.pipeline(force=True)['failed'], 1)
        self.assertEqual(self.pipeline()['completed'], 1)
        self.assertEqual(self.pipeline()['skipped'], 1)
        self.assertEqual(self.api.call_count, 1)


class MoelSchemaTests(unittest.TestCase):
    def database(self, missing=None, dimensions=1536):
        def execute(query, parameters=()):
            if query.startswith('SELECT to_regclass'):
                return Mock(fetchone=Mock(return_value=('exists',)))

            if query.startswith('SELECT attname'):
                table = parameters[0]
                return Mock(fetchall=Mock(return_value=[(c,) for c in REQUIRED_COLUMNS[table]
                                                        if (table, c) != missing]))

            return Mock(fetchone=Mock(return_value=(f'vector({dimensions})',)))
        return Mock(execute=Mock(side_effect=execute))

    def test_ready_schema_uses_read_queries_only(self):
        connection = self.database()
        run.check_database(connection)
        self.assertTrue(all(call.args[0].startswith('SELECT') for call in connection.execute.call_args_list))

    def test_missing_required_columns_and_wrong_dimensions_are_rejected(self):
        for table, columns in REQUIRED_COLUMNS.items():
            for column in columns:
                with self.subTest(table=table, column=column), self.assertRaisesRegex(ValueError, column):
                    run.check_database(self.database((table, column)))

        with self.assertRaises(ValueError):
            run.check_database(self.database(dimensions=1024))

    def test_schema_failure_stops_before_collection_and_embedding(self):
        with patch.object(run, 'collection_lock'), patch.object(run.collect, 'main') as collect, \
             patch.object(run.embed, 'embed_chunks') as embed:
            with self.assertRaises(ValueError):
                run.run_pipeline(connection=self.database(('document_attachment', 'storage_key')))
        collect.assert_not_called()
        embed.assert_not_called()
