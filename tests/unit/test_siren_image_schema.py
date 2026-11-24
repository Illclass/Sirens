import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from app.db.sirens.image_schema import REQUIRED_COLUMNS, image_schema_report, require_image_schema
from app.sirens.images import process_images
from app.sirens.processing import RecordError
from scripts.sirens import check_schema, upload_images


def connection(*, legacy=False):
    rows = [(table, column) for table, columns in REQUIRED_COLUMNS.items() for column in sorted(columns)]

    if legacy:
        rows = [(table, {"image_key": "image_url", "storage_key": "storage_url"}.get(column, column))
                for table, column in rows]

    result = Mock()
    result.execute.return_value.fetchall.return_value = rows
    result.__enter__ = Mock(return_value=result)
    result.__exit__ = Mock(return_value=False)
    return result


class ImageSchemaTests(unittest.TestCase):
    def test_missing_columns_are_reported_with_actual_column_names(self):
        report = image_schema_report(connection(legacy=True))
        self.assertEqual(report["missing"], ["sirens.image_key", "document_attachment.storage_key"])
        self.assertIn("image_url", report["columns"]["sirens"])
        with self.assertRaisesRegex(RecordError, "sirens.image_key.*document_attachment.storage_key"):
            require_image_schema(connection(legacy=True))

    def test_ready_schema_is_checked_with_select_only(self):
        database = connection()
        self.assertEqual(require_image_schema(database)["status"], "ready")
        self.assertTrue(database.execute.call_args.args[0].lstrip().startswith("SELECT"))

    def test_invalid_schema_stops_before_upload_json_or_database_write(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "all_accidents.json"
            path.write_text('[{"사고이미지":"keep-until-checked"}]')
            before = path.read_bytes()
            store = Mock()
            database = connection(legacy=True)
            with self.assertRaises(RecordError):
                process_images(directory=directory, apply=True, store=store, connection=database)
            store.upload.assert_not_called()
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(database.execute.call_count, 1)

    def test_check_command_uses_read_only_connection_and_outputs_no_credentials(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy), patch.dict("os.environ", {"DATABASE_URL": "secret-test-dsn"}), \
                 patch.object(check_schema, "load_dotenv"), \
                 patch.object(check_schema.psycopg, "connect", return_value=connection(legacy=legacy)) as connect:
                output = io.StringIO()
                with redirect_stdout(output):
                    code = check_schema.main()
                self.assertEqual(code, 1 if legacy else 0)
                self.assertEqual(connect.call_args.kwargs["options"], "-c default_transaction_read_only=on")
                self.assertNotIn("secret-test-dsn", output.getvalue())
                self.assertEqual(json.loads(output.getvalue())["status"], "missing_columns" if legacy else "ready")

    def test_upload_command_prints_missing_column_once_without_exception_details(self):
        output = io.StringIO()
        with patch.object(upload_images, "pipeline_lock"), \
             patch.object(upload_images, "process_images", side_effect=RecordError("sirens.image_key")), \
             redirect_stdout(output):
            self.assertEqual(upload_images.main(["--apply"]), 1)
        self.assertEqual(output.getvalue().count("sirens.image_key"), 1)


if __name__ == "__main__":
    unittest.main()
