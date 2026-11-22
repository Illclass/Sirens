import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from app.collectors.moel.investigation import DETAIL_URL
from app.collectors.moel.state import write_json
from app.documents.chunkers.investigation import chunk_document
from app.documents.pdf.moel.investigation import VERSION
from scripts.moel.investigation.embed import run_embed
from scripts.moel.law_common import embed_chunks


class InvestigationEmbedTests(TestCase):
    def test_vectors_follow_chunk_order_and_modified_input_is_rejected(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            input_path, output = self.prepare_report(root)
            document = json.loads(input_path.read_text())

            with patch.object(embed_chunks, "OpenAI") as client:
                create = client.return_value.__enter__.return_value.embeddings.create
                create.return_value = SimpleNamespace(
                    data=[
                        SimpleNamespace(index=index, embedding=[float(index + 1)] * embed_chunks.DIMENSIONS)
                        for index in (1, 0)
                    ],
                    usage=SimpleNamespace(total_tokens=5),
                )

                self.assertEqual(run_embed(root, "123")["processed"], 1)
                rows = json.loads(output.read_text())["embeddings"]
                expected = [chunk["chunk_id"] for chunk in document["chunks"]]
                self.assertEqual([(row["chunk_id"], row["embedding"][0]) for row in rows],
                                 list(zip(expected, [1.0, 2.0])))
                self.assertTrue(all(len(row["embedding"]) == embed_chunks.DIMENSIONS for row in rows))
                self.assertEqual(create.call_args.kwargs["input"],
                                 [chunk["chunk_text"] for chunk in document["chunks"]])

                client.reset_mock()
                self.assertEqual(run_embed(root, "123")["reused"], 1)
                client.assert_not_called()

                document["chunks"][0]["chunk_id"] = "modified"
                write_json(input_path, document)
                self.assertEqual(run_embed(root, "123")["failed"], 1)
                self.assertEqual(json.loads(output.read_text())["embeddings"], rows)
                client.assert_not_called()

    @staticmethod
    def prepare_report(root):
        pdf = b"local PDF bytes"
        attachment = {"file_id": "12", "sha256": hashlib.sha256(pdf).hexdigest()}
        post = {
            "post_id": "123",
            "source_url": f"{DETAIL_URL}?bbs_seq=123",
            "title": "조사 사례",
            "accident_date": "2024-05-29",
            "published_date": "2026-05-26",
        }
        source = root / "attachments" / "123" / "12.pdf"
        source.parent.mkdir(parents=True)
        source.write_bytes(pdf)
        write_json(root / "raw" / "123.json", {**post, "attachments": [attachment]})

        sections = []
        for index, (kind, text) in enumerate((("cause", "원인"), ("prevention", "예방대책")), start=1):
            line = {"line": 0, "page": index, "bbox": [0, 0, 10, 10], "text": text}
            sections.append({
                "kind": kind,
                "heading": line,
                "heading_labels": [],
                "elements": [{"kind": "paragraph", "text": text, "labels": [], "line_refs": [line]}],
            })

        structured = {
            "version": VERSION,
            "post": post,
            "attachment": attachment,
            "page_count": 2,
            "accident_date_check": {"status": "match"},
            "warnings": [],
            "visual_pages": [],
            "sections": sections,
        }
        input_path = root / "chunks" / "123" / "12.json"
        write_json(root / "structured" / "123" / "12.json", structured)
        write_json(input_path, chunk_document(structured))
        return input_path, root / "embeddings" / "123" / "12.json"
