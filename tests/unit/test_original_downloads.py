from unittest import TestCase
from unittest.mock import Mock

from app.storage.downloads import issue_original_download
from app.storage.s3_client import S3BucketSettings


class OriginalDownloadTests(TestCase):
    def setUp(self):
        self.db = Mock()
        self.row = self.db.execute.return_value.fetchone
        self.client = Mock()
        self.client.generate_presigned_url.return_value = "https://download.invalid/signed"
        self.user = object()
        self.can_read = Mock(return_value=True)
        self.digest = "a" * 64
        self.settings = S3BucketSettings("offline-originals", "ap-northeast-2")

    def issue(self, *, attachment_id=None):
        return issue_original_download(self.db, 17, principal=self.user, can_read=self.can_read,
                                       attachment_id=attachment_id, settings=self.settings, client=self.client)

    def test_user_and_permission_are_required_before_any_lookup_or_signing(self):
        auth = self.user
        self.user = None

        with self.assertRaises(PermissionError):
            self.issue(attachment_id=31)

        self.can_read.assert_not_called()
        self.user = auth
        self.can_read.return_value = False

        with self.assertRaises(PermissionError):
            self.issue()

        self.can_read.assert_called_once_with(self.user, 17)
        self.db.execute.assert_not_called()
        self.client.generate_presigned_url.assert_not_called()

    def test_matches_report_to_attachment_and_signs_get_for_two_minutes(self):
        key = f"moel/investigation/originals/12/34/{self.digest}.pdf"
        self.row.return_value = (key, "12", "34", self.digest)

        self.assertEqual(self.issue(attachment_id=31), {"url": "https://download.invalid/signed", "expires_in": 120})
        self.assertEqual(self.db.execute.call_args.args[1], (17, 31))
        self.client.generate_presigned_url.assert_called_once_with(
            "get_object", Params={"Bucket": self.settings.bucket, "Key": key,
                                  "ResponseContentDisposition": "attachment", "ResponseContentType": "application/pdf"},
            ExpiresIn=120, HttpMethod="GET",
        )

    def test_signs_only_the_xml_matching_the_published_version_and_hash(self):
        key = f"laws/originals/001766/291447/2026-10-27/{self.digest}.xml"
        self.row.return_value = (key, "001766:291447:20261027", self.digest)
        self.issue()
        self.assertEqual(self.client.generate_presigned_url.call_args.kwargs["Params"]["Key"], key)
        self.assertEqual(self.client.generate_presigned_url.call_args.kwargs["Params"]["ResponseContentType"],
                         "application/xml")

        self.client.reset_mock()
        self.row.return_value = (key, "001766:291447:20270428", self.digest)

        with self.assertRaises(ValueError):
            self.issue()

        self.client.generate_presigned_url.assert_not_called()

    def test_missing_attachment_or_inconsistent_pdf_key_cannot_be_signed(self):
        self.row.return_value = None

        with self.assertRaises(FileNotFoundError):
            self.issue(attachment_id=31)

        self.row.return_value = (f"moel/investigation/originals/99/34/{self.digest}.pdf", "12", "34", self.digest)

        with self.assertRaises(ValueError):
            self.issue(attachment_id=31)

        self.client.generate_presigned_url.assert_not_called()
