from copy import deepcopy
from datetime import datetime
import unittest
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from app.db.moel import law, press as moel
from app.db.moel.source import validate_attachment


def attachment():
    return {
        "external_file_key": "1", "source_url": "https://example.com/file.pdf",
        "embedding_model": "text-embedding-3-small",
        "chunks": [{"chunk_id": str(uuid4()), "chunk_index": 0,
                    "chunk_version": "v1", "input_hash": "hash", "text": "본문",
                    "page_start": 1, "page_end": 1, "embedding": [0.1] * 1536}],
    }


class LawDatabaseTests(unittest.TestCase):
    def test_invalid_document_is_rejected_before_transaction(self):
        feed = {"code": "MOEL_REVISION", "organization": "MOEL", "name": "법령",
                "dataset_type": "LAW", "list_url": "https://example.com"}
        article = {"external_id": "12", "source_url": "https://example.com/12",
                   "title": "법령", "published_date": "2026-11-20"}
        digest = "a" * 64
        item = {**attachment(), "sha256": digest, "storage_key": f"moel/revision/originals/12/1/{digest}.pdf"}
        duplicate = {**item, "external_file_key": "2", "storage_key": f"moel/revision/originals/12/2/{digest}.pdf"}
        connection = Mock()

        cases = [
            ({**feed, "code": ""}, article, [item], "code"),
            (feed, {**article, "source_url": ""}, [item], "source_url"),
            (feed, {**article, "title": "가" * 501}, [item], "길이"),
            (feed, article, [item, duplicate], "청크 UUID"),
            (feed, article, [{**item, "storage_key": None}], "원본 S3 키"),
            (feed, article, [{**item, "storage_key": "/tmp/file.pdf"}], "원본 S3 키"),
            (feed, article, [{**item, "storage_key": item["storage_key"].replace("revision", "lawmaking")}], "원본 S3 키"),
            (feed, article, [{**item, "storage_key": item["storage_key"].replace("/12/", "/13/")}], "게시물 ID"),
            (feed, article, [{**item, "storage_key": item["storage_key"].replace("/1/", "/2/")}], "첨부 ID"),
            (feed, article, [{**item, "sha256": "b" * 64}], "SHA-256"),
        ]

        for source, post, attachments, error in cases:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                law.save_law_document(source, post, attachments, connection)

        connection.transaction.assert_not_called()


class MoelDatabaseTests(unittest.TestCase):
    def test_document_maps_department_and_phone_from_metadata(self):
        cur = MagicMock()
        article = {"external_id": "1", "source_url": "https://example.com/1", "title": "법령"}
        moel.upsert_document(cur, 1, {
            **article, "metadata": {"department": "  담당부서 ", "contact_phone": " 044-000-0000 "},
        })
        query, values = cur.execute.call_args.args
        self.assertEqual(values[5:7], ("담당부서", "044-000-0000"))
        self.assertIn("COALESCE(EXCLUDED.department_name, source_document.department_name)", query)
        self.assertIn("COALESCE(EXCLUDED.contact_phone, source_document.contact_phone)", query)

        moel.upsert_document(cur, 1, {**article, "metadata": {"department": " ", "contact_phone": "1" * 101}})
        self.assertEqual(cur.execute.call_args.args[1][5:7], (None, None))

    def test_attachment_uses_final_schema_storage_key(self):
        cur = MagicMock()
        cur.fetchone.return_value = (7,)
        item = {**attachment(), "storage_key": f"moel/press/originals/1/1/{'a' * 64}.pdf"}
        self.assertEqual(moel.upsert_attachment(cur, 1, 2, item), 7)
        query, values = cur.execute.call_args_list[0].args
        self.assertIn("source_url, storage_key, mime_type", query)
        self.assertNotIn("storage_url", query)
        self.assertEqual(values[4], item["storage_key"])

    def test_hwp_and_hwpx_are_skipped_without_chunks(self):
        for filename in ("자료.hwp", "자료.HWPX"):
            with self.subTest(filename=filename):
                cur = MagicMock()
                result = moel.upsert_chunks(cur, 1, 2, 3, {"original_filename": filename})
                self.assertEqual(result, {})
                cur.execute.assert_called_once()
                self.assertIn("processing_status = 'skipped'", cur.execute.call_args.args[0])
                self.assertEqual(cur.execute.call_args.args[1], (3,))

    def test_unprocessed_pdf_is_not_skipped(self):
        cur = MagicMock()
        self.assertEqual(moel.upsert_chunks(cur, 1, 2, 3, {"original_filename": "자료.pdf"}), {})
        cur.execute.assert_not_called()

    def test_valid_attachment_and_unprocessed_metadata(self):
        validate_attachment(attachment())
        validate_attachment({"external_file_key": "1", "source_url": "url"})

    def test_local_storage_path_is_rejected_before_database(self):
        for key in ["/tmp/file.pdf", "data/moel/file.pdf", "https://example.com/file.pdf"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_attachment({**attachment(), "storage_key": key})

    def test_rejects_empty_chunks_and_unknown_model(self):
        for field, value in [("chunks", []), ("embedding_model", "other-model"),
                             ("embedding_model", "text-embedding-3-large")]:
            item = attachment()
            item[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_attachment(item)

    def test_rejects_invalid_vectors_and_whitespace(self):
        for vector in [[0.1] * 1024, [float("nan")] * 1536,
                       [float("inf")] * 1536, [True] * 1536, ["0.1"] * 1536]:
            item = attachment()
            item["chunks"][0]["embedding"] = vector
            with self.subTest(value=vector[0]), self.assertRaises(ValueError):
                validate_attachment(item)

        item = attachment()
        item["chunks"][0]["text"] = " \n "
        with self.assertRaises(ValueError):
            validate_attachment(item)

    def test_rejects_duplicate_ids_indices_and_mixed_versions(self):
        item = attachment()
        second = deepcopy(item["chunks"][0])
        second["chunk_index"] = 1
        item["chunks"].append(second)
        with self.assertRaisesRegex(ValueError, "UUID"):
            validate_attachment(item)
        second["chunk_id"] = str(uuid4())
        second["chunk_index"] = 0
        with self.assertRaisesRegex(ValueError, "인덱스"):
            validate_attachment(item)
        second["chunk_index"] = 1
        second["input_hash"] = "another"
        with self.assertRaisesRegex(ValueError, "버전"):
            validate_attachment(item)

    def test_rejects_invalid_pages(self):
        for start, end in [(0, 1), (2, 1), (True, 1)]:
            item = attachment()
            item["chunks"][0].update(page_start=start, page_end=end)
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                validate_attachment(item)

    def test_published_time_and_timezone_are_kept(self):
        value = moel.get_content_date({"published_date": "2026-11-18", "published_time": "13:30:00"})
        self.assertEqual(value.isoformat(), "2026-11-18T13:30:00+09:00")
        aware = datetime.fromisoformat("2026-11-18T03:00:00+00:00")
        self.assertEqual(moel.get_content_date({"content_date": aware}), aware)

    def test_invalid_data_does_not_open_database(self):
        feed = dict(code="test", organization="MOEL", name="test", dataset_type="MOEL", list_url="url")
        article = dict(external_id="1", source_url="url", title="test", published_date="2026-11-18")
        item = attachment()
        item["chunks"] = []
        with patch.object(moel, "get_connection") as connect:
            with self.assertRaises(ValueError):
                moel.save_moel_document(feed, article, [item])
        connect.assert_not_called()
