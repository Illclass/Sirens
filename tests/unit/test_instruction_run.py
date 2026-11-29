import json
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from zipfile import ZipFile

import httpx
from openai import APIStatusError

from app.collectors.moel.state import write_json
from app.collectors.moel.storage import validate_storage_key
from app.storage.s3_client import error_code
from scripts.moel.instruction import chunk, embed, load, run, structure
from scripts.moel.law_common import load_post


class InstructionRunTests(TestCase):
    def test_legacy_attachments_reach_the_verified_load_path(self):
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        post = {"post_id": "123", "source_url": "https://example.test/123", "title": "정원배정표",
                "registered_at": "2026-11-01", "attachments": []}
        samples = (("456", "hwp", "제1조 정원 기준"), ("457", "xlsx", "A1: 안전보건과 | B1: 2"))

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()

            for file_id, suffix, _ in samples:
                path = root / "attachments" / "123" / f"{file_id}_원문.{suffix}"
                path.parent.mkdir(parents=True, exist_ok=True)

                if suffix == "hwp":
                    path.write_bytes(b"HWP test payload")
                else:
                    with ZipFile(path, "w") as workbook:
                        workbook.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="정원" r:id="rId1"/></sheets></workbook>')
                        workbook.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
                        workbook.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>안전보건과</t></is></c><c r="B1"><v>2</v></c></row></sheetData></worksheet>')

                post["attachments"].append({"file_id": file_id, "filename": f"원문.{suffix}",
                                             "local_path": str(path.relative_to(root)),
                                             "source_url": f"https://example.test/{file_id}",
                                             "sha256": sha256(path.read_bytes()).hexdigest()})

            write_json(root / "structured" / "123.json", post)

            with patch("app.documents.instruction_legacy.read_hwp_paragraphs", return_value=["제1조 정원 기준"]):
                structured = structure.run_structure(root, "123", restore_missing=False)

            self.assertEqual((structured["processed"], structured["skipped"], structured["failed"]), (2, 0, 0))
            self.assertEqual(chunk.run_chunk(root, "123")["processed"], 2)

            for (file_id, suffix, expected_text), attachment in zip(samples, post["attachments"], strict=True):
                path = root / "chunks" / "123" / f"{file_id}.json"
                document = json.loads(path.read_bytes())
                self.assertIn(expected_text, document["chunks"][0]["text"])
                self.assertEqual(document["source_format"], suffix)

                with patch.object(load_post, "read_saved", return_value={"embeddings": [{"embedding": [0.5] * 1536}]}):
                    _, saved_suffix, record = load_post.prepare_attachment(
                        root, post, attachment, lambda data, item: load.expected_chunks(data, item, post=post),
                        board="instruction", archive_originals=False,
                    )

                self.assertEqual(saved_suffix, f".{suffix}")
                self.assertEqual(len(record["chunks"][0]["embedding"]), 1536)
                self.assertEqual(record["chunks"][0]["text"], document["chunks"][0]["text"])

    def test_url_based_load_validates_attachments_without_resolving_s3(self):
        post = {"post_id": "123", "attachments": [{"file_id": "456"}]}
        record = {"external_file_key": "456", "source_url": "https://example.test/456", "sha256": "a" * 64}

        with (
            patch.object(load_post, "read_state", return_value={"posts": {}}),
            patch.object(load_post, "validate_collection_manifest", return_value=True),
            patch.object(load_post, "prepare_attachment", return_value=(None, ".pdf", record)),
            patch.object(load_post, "validate_document") as validate,
            patch.object(load_post, "resolve_original_keys") as resolve,
            patch.object(load_post, "save_law_document") as save,
        ):
            load_post.load_document(
                Path("/tmp"), post, {"payload_hash": "hash"}, load.FEED, Mock(),
                board="instruction", expected_chunks=Mock(), archive_originals=False,
            )

        validate.assert_called_once()
        resolve.assert_not_called()
        self.assertIsNone(save.call_args.args[2][0]["storage_key"])
        self.assertFalse(save.call_args.kwargs["archive_originals"])
        self.assertNotEqual(run.source_version(post), run.source_version(post, archive_originals=False))

    def test_load_uses_own_feed_and_preserves_administrative_rule_number(self):
        data = {"post_id": "123", "source_url": "https://example.test/123", "title": "관리 규정",
                "law_type": "훈령", "rule_number": "제3호", "registered_at": "2026-11-01", "attachments": []}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            record = root / "123.json"
            record.write_text(json.dumps(data), encoding="utf-8")
            with patch.object(load, "load_document") as save:
                load.load_article(root, record, Mock(), pipeline_version="version")
        _, _, article, feed, _ = save.call_args.args
        self.assertEqual(feed["code"], "MOEL_INSTRUCTION")
        self.assertEqual(save.call_args.kwargs["board"], "instruction")
        self.assertEqual(article["document_kind"], "law_instruction")
        self.assertEqual(article["source_category"], "훈령")
        self.assertEqual(article["metadata"]["rule_number"], "제3호")
        self.assertEqual(article["metadata"]["pipeline_version"], "version")
        key = "moel/instruction/originals/123/456/" + "a" * 64 + ".pdf"
        self.assertEqual(validate_storage_key(key, board="instruction"), key)
        with self.assertRaises(ValueError):
            validate_storage_key(key, board="revision")

    def test_pipeline_honors_budget_and_redacts_api_status_failure(self):
        post = {"post_id": "123", "title": "관리 규정", "attachments": [{"filename": "전문.pdf"}]}
        request = httpx.Request("POST", "https://example.test/embeddings")
        failure = APIStatusError("must not appear", response=httpx.Response(429, request=request), body=None)

        def embed(_source, _output, *, before_request):
            before_request()
            raise failure

        with TemporaryDirectory() as directory, patch.multiple(
            run, database_lock=Mock(return_value=nullcontext()), check_database=Mock(),
            read_post=Mock(return_value=(post, b"{}")), completed_versions=Mock(return_value={}),
            attachment_path=Mock(return_value=Path("/tmp/example.pdf")), attachment_format=Mock(return_value=".pdf"),
            embed_chunks=Mock(side_effect=embed), store_originals=Mock(return_value={"456": "key"}),
        ), patch.object(
            run.structure, "process_attachment", return_value=(Path("/tmp/456.json"), False),
        ), patch.object(
            run.chunk, "process_document", return_value=(Path("/tmp/456.json"), False),
        ), patch.object(run.load, "load_article") as save:
            root = Path(directory)
            pending = run.run_pipeline(root=root, post_id="123", skip_collection=True,
                                       max_embeddings=0, connection=Mock())
            self.assertEqual(pending["pending"], 1)
            run.store_originals.assert_not_called()
            result = run.run_pipeline(root=root, post_id="123", skip_collection=True,
                                      max_embeddings=1, connection=Mock())
            run.store_originals.assert_called_once_with(root.resolve(), post, board="instruction")
            save.assert_not_called()
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["documents"][0]["stage"], "embedding")
        self.assertEqual(result["documents"][0]["error"], "APIStatusError (HTTP 429)")
        self.assertEqual(error_code(failure), "")

    def test_bad_collection_manifest_is_repaired_and_missing_failed_post_is_reported(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            post = {"post_id": "123", "title": "관리 규정", "source_url": "https://example.test/123",
                    "attachments": [], "attachment_manifest": []}
            write_json(root / "structured" / "123.json", post)
            write_json(root / "collection" / "state.json", {
                "version": 1, "board": "instruction", "baseline_ids": ["123", "456"],
                "posts": {"123": {"status": "complete", "record_sha256": "old"},
                          "456": {"status": "failed"}},
            })
            with patch.multiple(
                run, database_lock=Mock(return_value=nullcontext()), check_database=Mock(),
                collect=Mock(return_value={"failed": 0}), completed_versions=Mock(return_value={}),
                embed_chunks=Mock(), store_originals=Mock(),
            ), patch.object(run.load, "load_article") as save:
                result = run.run_pipeline(root=root, skip_collection=True, connection=Mock())
                self.assertEqual(result["failed"], 2)
                self.assertEqual([r["post_id"] for r in result["documents"]], ["123", "456"])
                self.assertTrue(result["documents"][0]["repair_attachment"])
                run.run_pipeline(root=root, connection=Mock())
                self.assertEqual(run.collect.call_args.kwargs["repair_ids"], {"123"})
                self.assertFalse(run.collect.call_args.kwargs["verify_completed"])
                run.embed_chunks.assert_not_called()
                run.store_originals.assert_not_called()
                save.assert_not_called()

    def test_standalone_embed_rejects_orphaned_chunk_before_api(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_json(root / "structured" / "123.json", {
                "post_id": "123", "title": "관리 규정", "source_url": "https://example.test/123",
                "attachments": [],
            })
            write_json(root / "chunks" / "123" / "456.json", {"chunks": [{"text": "삭제된 첨부"}]})
            with patch("scripts.moel.embed_chunks.embed_chunks") as request:
                result = embed.run_embed(root, "123")
        self.assertEqual(result["failed"], 1)
        request.assert_not_called()

    def test_load_rejects_different_snapshot_and_stale_document_title(self):
        post = {"post_id": "123", "source_url": "https://example.test/123", "title": "새 제목",
                "registered_at": "2026-11-01", "attachments": []}
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            record = root / "123.json"
            write_json(record, post)
            with patch.object(load, "load_document") as save:
                with self.assertRaisesRegex(ValueError, "처리 중.*변경"):
                    load.load_article(root, record, Mock(), expected_post_sha256="old")
            save.assert_not_called()
        with self.assertRaisesRegex(ValueError, "현재 수집 기록"):
            load.expected_chunks({"source_format": "pdf", "title": "이전 제목"},
                                 {"filename": "규정.pdf"}, post=post)
