import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app.db.evidence import EvidenceIndex
from app.db.links import content_date
from app.db.transform import transform_siren
from app.ocr.structure import SirenData
from scripts.sirens.migrate import ensure_vector_dimensions, verify_preserved
from tests.unit.test_siren_pipeline import accident


class EvidenceTests(unittest.TestCase):
    def test_actual_posts_file_hash_and_original_ocr_note_are_retained(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "sirens"

            for folder in ("collection", "downloaded_cards", "raw_local"):
                (directory / folder).mkdir(parents=True)

            source = (
                "https://portal.kosha.or.kr/api/portal24/bizA/p/files/"
                "downloadAtchFile?atcflNo=TEST_FILE&atcflSeq=2"
            )
            state = {
                "images": {"file": {
                    "source_image_url": source,
                    "post_ids": ["12", "13"],
                    "source_filename": "카드.png",
                }},
                "posts": {
                    "12": {"title": "게시물 12", "source_post": {"actual_id": 12}},
                    "13": {"title": "게시물 13"},
                },
            }
            (directory / "collection/state.json").write_text(json.dumps(state))
            (directory / "downloaded_cards/카드.png").write_bytes(b"original image")
            raw = {"engine": "local", "images": [{"fields": [
                {"inferText": "사고 본문"}, {"inferText": "영역 밖 용어 설명"},
            ]}]}
            (directory / "raw_local/카드.json").write_text(json.dumps(raw))
            evidence = EvidenceIndex(root).resolve({
                "id": "existing-uuid", "title": "카드", "source_image_url": source,
            })

        self.assertEqual(
            [document["external_id"] for document in evidence["documents"]],
            ["post:12", "post:13"],
        )
        self.assertEqual(evidence["file_key"], "TEST_FILE:2")
        self.assertEqual(evidence["sha256"], hashlib.sha256(b"original image").hexdigest())
        self.assertIn("영역 밖 용어 설명", evidence["extracted_text"])

    def test_unknown_post_uses_attachment_identity_without_inventing_post_number(self):
        with tempfile.TemporaryDirectory() as temporary:
            evidence = EvidenceIndex(Path(temporary)).resolve({
                "id": "existing-uuid", "title": "(261001)카드", "description": "본문",
                "source_image_url": "https://example.test/card.png",
            })

        self.assertIsNone(evidence["documents"][0]["post_id"])
        self.assertEqual(evidence["documents"][0]["external_id"], "attachment:legacy:existing-uuid")
        self.assertEqual(evidence["source_url"], "https://example.test/card.png")

    def test_missing_source_is_explicitly_marked_without_changing_siren_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            evidence = EvidenceIndex(Path(temporary)).resolve({
                "id": "existing-uuid", "title": "카드", "source_image_url": None,
            })

        self.assertTrue(evidence["source_url_missing"])
        self.assertEqual(evidence["source_url"], "urn:sirens:existing-uuid")


class PreservationTests(unittest.TestCase):
    def test_existing_vector_or_description_change_rejects_migration(self):
        before = {"original-id": {"embedding": "[1,0]", "description": "원문"}}

        for after in [
            {"original-id": {"embedding": "[0,1]", "description": "원문"}},
            {"original-id": {"embedding": "[1,0]", "description": "변경"}},
            {},
        ]:
            with self.subTest(after=after):
                with patch("scripts.sirens.migrate.snapshot", return_value=after):
                    with self.assertRaises(ValueError):
                        verify_preserved(Mock(), before)

    def test_non_1024_existing_vector_is_not_truncated(self):
        connection = Mock()
        definition = Mock()
        definition.fetchone.return_value = ("vector(1536)",)
        invalid = Mock()
        invalid.fetchone.return_value = (1,)
        connection.execute.side_effect = [definition, invalid]

        with self.assertRaisesRegex(ValueError, "자르거나 삭제하지"):
            ensure_vector_dimensions(connection, "sirens")

        self.assertEqual(connection.execute.call_count, 2)

    def test_region_cause_and_legacy_optional_fields_are_mapped(self):
        data = {**accident(), "지역": "충북 청주시", "기인물": "고소작업대"}
        SirenData.model_validate(data)
        mapped = transform_siren(data)

        self.assertEqual(mapped["region"], "충북 청주시")
        self.assertEqual(mapped["cause_object"], "고소작업대")
        self.assertEqual(mapped["id"], data["id"])
        self.assertIsNone(transform_siren(accident())["region"])

    def test_content_timestamp_uses_publication_and_marks_missing_legacy_dates(self):
        timestamp, source = content_date({
            "published_date": "2026-11-05", "published_time": "17:00",
            "accident_date": "2026-11-04", "accident_time": "14:24",
        })
        self.assertEqual(timestamp.isoformat(), "2026-11-05T17:00:00+09:00")
        self.assertEqual(source, "published")

        _, source = content_date({})
        self.assertEqual(source, "migration_time")


if __name__ == "__main__":
    unittest.main()
