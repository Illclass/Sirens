import json
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from xml.sax.saxutils import escape

import numpy as np
from openai import OpenAIError

from app.embeddings import DIMENSIONS
from app.rag.laws.retriever import LawRetriever
from scripts.laws import chunk, collect, compare, embed, run


LAW = collect.CORE_LAWS[0]


def detail(effective, content):
    return f"""<법령 법령키="same-key">
    <기본정보><법령명_한글>{LAW}</법령명_한글><법령ID>001766</법령ID><시행일자>{effective}</시행일자></기본정보>
    <조문><조문단위><조문여부>조문</조문여부><조문번호>1</조문번호><조문내용>{escape(content)}</조문내용></조문단위></조문>
    </법령>""".encode()


class LawOriginalPipelineTests(TestCase):
    def test_full_run_builds_index_once_and_reuses_it_for_database_retry(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        effective = root / "chunked_laws" / "effective"
        effective.mkdir(parents=True)
        documents = []

        for number, law_name in enumerate(collect.CORE_LAWS, start=1):
            doc = {"law_id": str(number), "law_mst": "5", "effective_date": "20220101", "law_name": law_name}
            (effective / f"law-{number}.json").write_text(json.dumps([
                {**doc, "article_number": "제1조", "content": "내용"},
            ]))
            documents.append({**doc, "mst": doc["law_mst"]})

        connection = Mock()

        with (
            patch.object(run, "run", side_effect=lambda *args, **kwargs: {
                "documents": documents, "failed": 0, "errors": [],
            }),
            patch.object(run, "get_connection", side_effect=lambda: nullcontext(connection)),
            patch.object(embed, "embed_texts", return_value=np.ones((4, DIMENSIONS), dtype=np.float32)) as vectorize,
            patch.object(run.load, "load_versions", side_effect=[ValueError("DB 실패"), [{"chunks": 4}]]),
        ):
            first = run.run_pipeline(root)
            second = run.run_pipeline(root)

        self.assertEqual(first["errors"], [{"stage": "load", "error": "DB 실패"}])
        self.assertEqual(second["loaded"], [{"chunks": 4}])
        vectorize.assert_called_once()

    def test_chunk_cli_continues_after_corrupt_xml_and_returns_failure(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        effective = root / "laws" / "effective"
        effective.mkdir(parents=True)
        invalid = effective / f"{LAW}_001766_100000_20260101.xml"
        valid = effective / f"{LAW}_001766_291447_20261027.xml"
        invalid.write_bytes(b"<broken")
        valid.write_bytes(detail("20261027", "테스트 조문"))
        stderr = StringIO()

        with redirect_stderr(stderr), redirect_stdout(StringIO()):
            self.assertEqual(chunk.main(["--data-dir", str(root)]), 1)

        self.assertIn(invalid.name, stderr.getvalue())
        self.assertTrue((root / "chunked_laws" / "effective" / f"{valid.stem}.json").exists())

    def test_embed_cli_does_not_echo_provider_error_body(self):
        stderr = StringIO()

        with patch.object(embed, "embed_laws", side_effect=OpenAIError("provider body")), redirect_stderr(stderr):
            self.assertEqual(embed.main([]), 1)

        self.assertEqual(json.loads(stderr.getvalue()), {"error": "OpenAIError"})

    def test_current_and_later_versions_with_same_mst_have_separate_artifacts(self):
        listing = ("<LawSearch>" + "".join(
            f"<law><법령명한글>{LAW}</법령명한글><법령ID>001766</법령ID><법령일련번호>291447</법령일련번호>"
            f"<시행일자>{day}</시행일자></law>" for day in ("20270428", "20261027")
        ) + "</LawSearch>").encode()
        session = Mock()

        def fetch(_, endpoint, __, **query):
            if endpoint == "lawSearch":
                return listing

            return detail(query["efYd"], query["efYd"] + "의 조문")

        with TemporaryDirectory() as directory, patch.object(collect, "_request", side_effect=fetch):
            root = Path(directory)
            xml = root / "laws" / "effective"
            xml.mkdir(parents=True)
            legacy = xml.parent / f"{LAW}_291447.xml"
            legacy.write_bytes(b"previous snapshot")
            first = collect.collect_law(session, "offline", xml, LAW, date(2026, 11, 23))
            later = collect.collect_law(session, "offline", xml, LAW, date(2027, 4, 28))

            with patch.object(run, "collect_laws", return_value=([first, later], [])):
                result = run.run(root)

            self.assertEqual(result["failed"], 0)
            old, new = (Path(row["chunks"]) for row in result["documents"])
            self.assertEqual((first.stem[-8:], later.stem[-8:]), ("20261027", "20270428"))
            self.assertNotEqual(first, later)
            self.assertEqual(len(compare.compare_laws(old, new)), 1)
            self.assertEqual(legacy.read_bytes(), b"previous snapshot")

    def test_long_articles_and_new_search_use_the_same_1536_index(self):
        content = "한" * 4000
        row = {"law_name": LAW, "law_id": "001766", "law_mst": "291447", "article_number": "제1조",
               "effective_date": "20201027", "content": content}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            parts = root / "input"
            parts.mkdir()
            (parts / "current.json").write_text(json.dumps([row]), encoding="utf-8")
            (parts / "future.json").write_text(json.dumps([{**row, "effective_date": "99991231"}]), encoding="utf-8")

            with patch.object(embed, "embed_texts", return_value=np.ones((2, DIMENSIONS), dtype=np.float32)) as vectors:
                embed.embed_laws(parts, root / "output")

            self.assertEqual(len(vectors.call_args.args[0]), 2)
            output = root / "output"
            search = LawRetriever(output / "law_vectors.npy", output / "law_metadata.json")

            with patch("app.rag.laws.retriever.embed_texts", return_value=np.ones((1, DIMENSIONS))) as query:
                results = search.search("질의")

            query.assert_called_once_with(["질의"])
            self.assertEqual("".join(result["content"] for result in results), content)
            self.assertEqual(len({result["id"] for result in results}), 2)
