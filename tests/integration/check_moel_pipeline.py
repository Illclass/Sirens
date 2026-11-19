"""실제 WITCC HTML/PDF와 저장 벡터로 전체 경로를 검증하고 DB는 롤백합니다.

HTTP·임베딩 응답만 대체하고 수집·PDF 추출·청킹·임베딩 저장·DB 적재는 실제 코드를 실행합니다.
"""
from contextlib import ExitStack, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from dotenv import load_dotenv
import psycopg
from psycopg import sql
from pgvector.psycopg import register_vector

from app.collectors.moel import client, press
from app.db.moel import press as moel
from app.paths import PROJECT_ROOT, ENV_FILE
from scripts.moel.press import collect, structure, chunk, embed, load, run
from tests.integration.check_moel_db import snapshot


def main():
    load_dotenv(ENV_FILE)
    original = PROJECT_ROOT / 'data/moel/press'
    raw = json.loads((original / 'raw/20266.json').read_text())
    html = (original / 'raw/20266.html').read_text()
    saved_vectors = json.loads((original / 'embeddings/20266/20261101187.json').read_text())
    vector_by_text = {item['text']: item['embedding'] for item in saved_vectors['embeddings']}
    pdf = (original / 'attachments/20266/20261101187.pdf').read_bytes()
    hwpx = (original / 'attachments/20266/20261101186.hwpx').read_bytes()
    originals = {p: p.read_bytes() for p in [original / 'raw/20266.json', original / 'raw/20266.html',
                 original / 'attachments/20266/20261101187.pdf', original / 'embeddings/20266/20261101187.json']}
    schema = 'test_moel_pipeline_' + uuid4().hex
    report = {}
    with tempfile.TemporaryDirectory() as directory, \
         psycopg.connect(os.environ['DATABASE_URL'], connect_timeout=5) as connection:
        register_vector(connection)
        schemas = [row[0] for row in connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname='public' OR nspname LIKE 'legacy_v1_%'"
        )]
        before = snapshot(connection, schemas)
        sequences = connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall()
        connection.rollback()
        try:
            connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
            connection.execute(sql.SQL('SET LOCAL search_path TO {}, public').format(sql.Identifier(schema)))
            tables = ('source_feed', 'content', 'source_document', 'content_document',
                      'document_attachment', 'content_attachment', 'document_chunks')
            for table in tables:
                connection.execute(sql.SQL('CREATE TABLE {} (LIKE public.{} INCLUDING ALL)').format(
                    sql.Identifier(table), sql.Identifier(table),
                ))
            for table in tables:
                for name, definition in connection.execute(
                    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conrelid=%s::regclass AND contype='f'", ('public.' + table,),
                ).fetchall():
                    connection.execute(sql.SQL('ALTER TABLE {} ADD CONSTRAINT {} {}').format(
                        sql.Identifier(table), sql.Identifier(name),
                        sql.SQL(definition.replace('REFERENCES public.', 'REFERENCES ')),
                    ))
            root = Path(directory).resolve()
            data = root / 'data/moel/press'
            listing = ('<table><tbody><tr><td>1</td><td><a href="enewsView.do?news_seq=20266">'
                       + raw['title'] + '</a></td><td></td><td>' + raw['published_date']
                       + '</td></tr></tbody></table>')

            def download(url, **kwargs):
                result = MagicMock()
                result.__enter__.return_value = result
                content = pdf if 'file_seq=20261101187' in url else hwpx
                result.iter_content.return_value = [content]
                return result

            def embeddings(**kwargs):
                assert kwargs['model'] == saved_vectors['model']
                assert kwargs['dimensions'] == saved_vectors['dimensions']
                # 실제 저장된 텍스트·벡터에 없는 새 입력은 허용하지 않습니다.
                return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=vector_by_text[text])
                                             for i, text in enumerate(kwargs['input'])],
                                       usage=SimpleNamespace(total_tokens=saved_vectors['usage']['total_tokens']))

            with ExitStack() as stack:
                for module, name, value in [
                    (collect, 'ROOT', root), (collect, 'DATA', data), (collect, 'RAW', data / 'raw'),
                    (collect, 'ATTACHMENTS', data / 'attachments'),
                    (collect, 'STATE_PATH', data / 'collection/state.json'),
                    (structure, 'DATA_DIR', data), (structure, 'ATTACHMENTS_DIR', data / 'attachments'),
                    (chunk, 'DATA_DIR', data), (load, 'ROOT', root), (load, 'DATA_DIR', data),
                    (run, 'STATE_PATH', data / 'pipeline/state.json'), (run, 'LOCK_PATH', data / 'pipeline/state.lock'),
                ]:
                    stack.enter_context(patch.object(module, name, value))
                stack.enter_context(redirect_stdout(StringIO()))
                stack.enter_context(patch.dict('os.environ', {'OPENAI_API_KEY': 'offline-test-only'}))
                fetch = stack.enter_context(patch.object(press, 'fetch_html', side_effect=lambda url: listing if 'enewsList' in url else html))
                http = stack.enter_context(patch.object(client.session, 'get', side_effect=download))
                api = stack.enter_context(patch.object(embed, 'OpenAI')).return_value.embeddings.create
                api.side_effect = embeddings

                def pipeline(**kwargs):
                    return run.run_pipeline(article_id='20266', connection=connection, **kwargs)

                paused = pipeline(max_embeddings=0)
                assert paused['pending'] == 1 and paused['embedding_calls'] == 0
                assert api.call_count == 0
                assert connection.execute('SELECT count(*) FROM source_document').fetchone()[0] == 0
                report['collection_structure_chunk'] = 'real HTML/PDF parsed; 6 chunks saved; budget=0 paused before embedding'
                structured_path = data / 'structured/20266/20261101187.json'
                chunk_path = data / 'chunks/20266/20261101187.json'
                structure_bytes, chunk_bytes = structured_path.read_bytes(), chunk_path.read_bytes()
                assert len(json.loads(chunk_bytes)['chunks']) == 6
                assert http.call_count == 2

                api.side_effect = RuntimeError('simulated embedding failure')
                failed = pipeline()
                assert failed['failed'] == 1 and failed['documents'][0]['stage'] == 'embedding'
                assert connection.execute('SELECT count(*) FROM source_document').fetchone()[0] == 0
                api.side_effect = embeddings
                success = pipeline()
                assert success['status'] == 'success' and success['completed'] == 1
                assert success['embedding_calls'] == 1
                assert structure_bytes == structured_path.read_bytes() and chunk_bytes == chunk_path.read_bytes()
                assert http.call_count == 2
                assert connection.execute('SELECT count(*) FROM document_chunks WHERE is_current').fetchone()[0] == 6
                assert connection.execute('SELECT processing_status FROM source_document').fetchone()[0] == 'processed'
                assert connection.execute("SELECT processing_status FROM document_attachment WHERE external_file_key='20261101186'").fetchone()[0] == 'skipped'
                report['embedding_failure_recovery'] = 'existing files reused; 1 document/2 attachments/6 chunks loaded'
                stable = snapshot(connection, [schema])
                calls = api.call_count
                repeated = pipeline(max_embeddings=0)
                assert repeated['status'] == 'success' and repeated['embedding_calls'] == 0
                assert api.call_count == calls
                assert snapshot(connection, [schema]) == stable
                report['repeat'] = 'no extra downloads, embedding calls or duplicate database records'

                original_chunks = moel.upsert_chunks

                def interrupt(cur, *args):
                    original_chunks(cur, *args)
                    if args[-1].get('chunks') is not None:
                        cur.execute('SELECT 1 / 0')

                with patch.object(moel, 'upsert_chunks', side_effect=interrupt):
                    failed = pipeline()
                    assert failed['failed'] == 1 and failed['documents'][0]['stage'] == 'database'
                assert snapshot(connection, [schema]) == stable
                assert json.loads(run.STATE_PATH.read_text())['20266']['stage'] == 'database'
                assert pipeline()['status'] == 'success'
                assert api.call_count == calls
                assert snapshot(connection, [schema]) == stable
                report['database_failure_recovery'] = 'SQL failure rolled back; retry reused embeddings and restored completed state'

                structured_path.write_text('{interrupted')
                assert pipeline()['status'] == 'success'
                assert structure_bytes == structured_path.read_bytes()
                assert api.call_count == calls
                report['corrupt_structure_recovery'] = 're-extracted real PDF; existing vectors reused'

                with patch.object(collect, 'main', return_value=1):
                    partial = pipeline()
                assert partial['status'] == 'partial' and partial['completed'] == 1
                assert snapshot(connection, [schema]) == stable
                report['collection_failure_recovery'] = 'existing pending files processed despite list failure'
                assert all(path.read_bytes() == content for path, content in originals.items())
                report['original_files'] = 'unchanged'
                report['http_requests'] = http.call_count
                report['live_openai_requests'] = 0
                report['actual_collection_parser_requests'] = fetch.call_count
        finally:
            connection.rollback()
        assert snapshot(connection, schemas) == before
        assert connection.execute(
            "SELECT schemaname, sequencename, last_value FROM pg_sequences "
            "WHERE schemaname = ANY(%s) ORDER BY 1, 2", (schemas,),
        ).fetchall() == sequences
        assert not connection.execute('SELECT 1 FROM pg_namespace WHERE nspname=%s', (schema,)).fetchone()
        report['existing_database'] = 'public/legacy row hashes and sequences unchanged'
        report['cleanup'] = 'test schema and data rolled back'
        connection.rollback()
    output = original / 'reports/20261118/pipeline/report.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print('REPORT:', output)


if __name__ == '__main__':
    main()
