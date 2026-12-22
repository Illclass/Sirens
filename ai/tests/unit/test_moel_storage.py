import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app.collectors.moel.storage import MIME_TYPES, resolve_original_keys, upload_original, validate_storage_key
from app.storage.s3_client import S3BucketSettings
from tests.unit.test_siren_images import S3, S3Error


class MoelStorageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "201.pdf"
        self.path.write_bytes(b"%PDF-original")
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.client = S3()
        self.settings = S3BucketSettings("offline-moel", "ap-northeast-2")

    def upload(self):
        return upload_original(self.path, "101", "201", self.digest,
                               settings=self.settings, client=self.client)

    def test_moel_bucket_does_not_use_siren_image_settings(self):
        with (
            patch.dict(os.environ, {
                "S3_BUCKET": "offline-moel",
                "AWS_REGION": "ap-northeast-2",
                "S3_PREFIX": "../invalid",
                "S3_PUBLIC_BASE_URL": "http://invalid",
            }),
            patch("app.storage.s3_client.load_dotenv"),
        ):
            self.assertEqual(S3BucketSettings.from_environment(), self.settings)

    def test_repeat_reuses_object_and_changed_bytes_have_new_key(self):
        before = self.path.read_bytes()
        key = self.upload()
        self.assertEqual(self.upload(), key)
        self.assertEqual(len(self.client.puts), 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(key, f"moel/press/originals/101/201/{self.digest}.pdf")
        self.path.write_bytes(before + b"changed")
        self.digest = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertNotEqual(self.upload(), key)
        self.assertEqual(len(self.client.objects), 2)

    def test_law_original_reuses_only_the_verified_board_key(self):
        item = {"external_file_key": "201", "sha256": self.digest, "mime_type": "application/pdf"}
        prepared = [(self.path.resolve(), ".pdf", item)]
        key = f"moel/instruction/originals/101/201/{self.digest}.pdf"
        result = resolve_original_keys(prepared, "101", board="instruction",
                                       settings=self.settings, client=self.client)
        self.assertEqual(result, {"201": key})
        with patch.object(self.client, "head_object", side_effect=AssertionError("storage access forbidden")):
            self.assertEqual(resolve_original_keys(prepared, "101", board="instruction",
                                                   client=self.client, verified_keys=result), result)
            with self.assertRaisesRegex(ValueError, "현재 첨부와 다릅니다"):
                resolve_original_keys(prepared, "101", board="revision", client=self.client, verified_keys=result)
        self.assertEqual(len(self.client.puts), 1)

    def test_xlsx_original_uses_the_instruction_archive(self):
        item = {"external_file_key": "201", "sha256": self.digest, "mime_type": MIME_TYPES[".xlsx"]}
        prepared = [(self.path.resolve(), ".xlsx", item)]
        key = f"moel/instruction/originals/101/201/{self.digest}.xlsx"

        self.assertEqual(resolve_original_keys(prepared, "101", board="instruction", settings=self.settings,
                                                client=self.client), {"201": key})
        self.assertEqual(validate_storage_key(key, board="instruction"), key)
        self.assertEqual(self.client.puts[0]["ContentType"], MIME_TYPES[".xlsx"])
        self.assertEqual(resolve_original_keys(prepared, "101", board="revision"), {})

    def test_lost_upload_response_recovers_without_second_put(self):
        original = self.client.put_object
        def interrupted(**kwargs):
            original(**kwargs)
            raise RuntimeError("upload response lost")
        with patch.object(self.client, "put_object", side_effect=interrupted):
            with self.assertRaises(RuntimeError):
                self.upload()
        self.upload()
        self.assertEqual(len(self.client.puts), 1)

    def test_permission_error_is_not_treated_as_missing(self):
        with patch.object(self.client, "head_object", side_effect=S3Error("403")):
            with self.assertRaises(S3Error):
                self.upload()
        self.assertEqual(self.client.puts, [])

    def test_corrupt_stored_object_is_not_overwritten(self):
        key = self.upload()
        self.client.objects[key]["ContentLength"] += 1
        with self.assertRaises(ValueError):
            self.upload()
        self.assertEqual(len(self.client.puts), 1)

    def test_concurrent_conditional_upload_is_verified(self):
        head = self.client.head_object
        calls = 0
        def raced(**kwargs):
            nonlocal calls
            calls += 1

            if calls == 1:
                self.client.put_object(Bucket=self.settings.bucket, Key=kwargs["Key"],
                    Body=self.path.read_bytes(), Metadata={"sha256": self.digest})
                raise S3Error("404")

            return head(**kwargs)
        with patch.object(self.client, "head_object", side_effect=raced):
            self.upload()
        self.assertEqual(len(self.client.objects), 1)

    def test_changed_local_file_and_local_keys_are_rejected(self):
        self.path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.upload()
        self.assertEqual(self.client.puts, [])

        for key in [str(self.path), "data/moel/file.pdf", "https://example.com/file.pdf"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_storage_key(key)
