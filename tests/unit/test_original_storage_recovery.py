from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from app.storage.originals import (
    OriginalIntegrityError, remember_original, remove_local_original, restore_original,
)
from app.storage.s3_client import S3BucketSettings


class OriginalStorageRecoveryTests(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())).resolve() / "original.pdf"
        self.raw = b"%PDF-test original"
        self.digest = sha256(self.raw).hexdigest()
        self.key = f"test/{self.digest}.pdf"
        self.options = {"client": Mock(), "settings": S3BucketSettings("offline-originals", "ap-northeast-2")}
        self.get_object = self.options["client"].get_object

    def test_hash_mismatch_never_publishes_a_partial_file(self):
        body = BytesIO(b"damaged copy")
        self.get_object.return_value = {"Body": body}

        with self.assertRaises(OriginalIntegrityError):
            restore_original(self.path, self.key, self.digest, **self.options)

        self.assertEqual(list(self.path.parent.iterdir()), [])
        self.assertTrue(body.closed)

    def test_delete_checks_archive_bytes_and_restores_only_missing_local_file(self):
        self.path.write_bytes(self.raw)
        remember_original(self.path, self.key, self.digest)
        self.get_object.side_effect = [{"Body": BytesIO(raw)} for raw in (b"damaged", self.raw, self.raw)]

        with self.assertRaises(OriginalIntegrityError):
            remove_local_original(self.path, self.key, self.digest, **self.options)

        self.assertEqual(self.path.read_bytes(), self.raw)
        remove_local_original(self.path, self.key, self.digest, **self.options)
        self.assertFalse(self.path.exists())

        restore_original(self.path, self.key, self.digest, **self.options)
        restore_original(self.path, self.key, self.digest, **self.options)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(self.get_object.call_count, 3)
