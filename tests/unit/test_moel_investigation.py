import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import psycopg

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import (
    DETAIL_URL,
    LIST_URL,
    collect,
    parse_detail,
    parse_list,
)
from app.collectors.moel.state import write_json
from app.documents.chunkers.investigation import chunk_document
from app.documents.pdf.moel.investigation import VERSION, _date_evidence, _sections
from scripts.moel.investigation import run
from scripts.moel.investigation.run import process


def page(number, *texts):
    return {
        "page_number": number,
        "blocks": [
            {"block_id": i, "lines": [{"text": text, "bbox": [10, i * 15, 100, i * 15 + 10]}]}
            for i, text in enumerate(texts, start=1)
        ],
    }


def list_page(ids, *, total, pages):
    rows = []

    for post_id in ids:
        rows.append(
            '<tr><td aria-label="재해발생일자">2024-05-29</td>'
            '<td aria-label="등록일자">2026-05-26</td>'
            f'<td aria-label="재해개요"><a href="view.do?bbs_seq={post_id}">보고서</a></td></tr>'
        )

    return (
        f'<span class="total"><b>{total}</b></span><span class="page-total">/ {pages}</span>'
        f'<div class="board_list"><table><tbody>{"".join(rows)}</tbody></table></div>'
    )


class InvestigationTests(TestCase):
    def test_pipeline_resumes_failed_load_after_collector_already_marked_post_current(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_json(root / "collection" / "sync.json", {
                "version": 2, "baseline_ids": ["1"], "excluded_ids": ["2"],
                "seen_ids": ["1", "2", "3"], "pending": {},
            })
            collect_result = {"failed": 0, "completed_post_ids": []}
            connection = Mock(closed=False)

            with (
                patch.object(run, "collect", return_value=collect_result),
                patch.object(run, "read_post", return_value={"post_id": "3"}) as read,
                patch.object(run, "process", return_value={"failed": 0}) as process_post,
                patch.object(run.embed, "run_embed", return_value={"failed": 0}) as embed_post,
                patch.object(run.load, "check_investigation_database"),
                patch.object(run.load, "load_post", side_effect=[
                    psycopg.OperationalError(), {"chunk_count": 1},
                ]) as load_post,
                patch.object(run.load, "get_connection") as connect,
            ):
                first = run.run_pipeline(root, connection=connection)
                self.assertEqual(first["failed"], 1)
                self.assertEqual(first["errors"][0]["stage"], "load")
                state = json.loads((root / "pipeline" / "state.json").read_text())
                self.assertEqual(state["3"]["stage"], "load")

                second = run.run_pipeline(root, connection=connection)
                self.assertEqual(second["documents"], [{"post_id": "3", "chunk_count": 1}])
                third = run.run_pipeline(root)
                self.assertEqual((third["completed"], third["skipped"], third["failed"]), (0, 1, 0))

            self.assertEqual([args for args, _ in read.call_args_list], [(root, "3")] * 3)
            self.assertEqual([args for args, _ in process_post.call_args_list], [
                (root, "structure", ["3"]), (root, "chunk", ["3"]),
            ])
            embed_post.assert_called_once_with(root, "3", restore_missing=True)
            self.assertEqual(load_post.call_count, 2)
            connect.assert_not_called()

    def test_pipeline_restarts_outdated_pending_stage_without_reprocessing_completed_posts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            write_json(root / "collection" / "sync.json", {
                "version": 2, "baseline_ids": ["1"], "excluded_ids": [],
                "seen_ids": ["1", "2", "3"], "pending": {},
            })
            state_path = root / "pipeline" / "state.json"
            write_json(state_path, {
                key: {"source_hash": sha256(json.dumps({"post_id": key}).encode()).hexdigest(),
                      "stage": stage, "processor_version": "old"}
                for key, stage in (("2", "load"), ("3", "completed"))
            })
            with (
                patch.object(run, "collect", return_value={"failed": 0}),
                patch.object(run, "read_post", side_effect=lambda _, key: {"post_id": key}),
                patch.object(run, "process", return_value={"failed": 0}) as process_post,
                patch.object(run.embed, "run_embed", return_value={"failed": 1, "errors": [{}]}),
                patch.object(run.load, "load_post") as load_post,
            ):
                result = run.run_pipeline(root)

            self.assertEqual((result["skipped"], result["failed"]), (1, 1))
            self.assertEqual(result["errors"][0]["stage"], "embed")
            self.assertEqual([args for args, _ in process_post.call_args_list], [
                (root, "structure", ["2"]), (root, "chunk", ["2"]),
            ])
            self.assertEqual(json.loads(state_path.read_text())["2"]["stage"], "embed")
            load_post.assert_not_called()

    def test_incremental_caps_baseline_retries_failures_and_finds_new_ids(self):
        pdf = b"local acquisition fixture"
        attempted = []

        def save_report(client, root, entry):
            post_id = entry["post_id"]
            attempted.append(post_id)

            if post_id == "3" and attempted.count("3") == 1:
                raise CollectionError("invalid_investigation_pdf")

            path = root / "attachments" / post_id / "100.pdf"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(pdf)
            write_json(root / "raw" / f"{post_id}.json", {
                **entry,
                "title": "보고서",
                "attachments": [{"file_id": "100", "sha256": sha256(pdf).hexdigest()}],
            })

        initial = [list_page(["4", "3"], total=3, pages=2), list_page(["2"], total=3, pages=2)]
        changed = [
            list_page(["4", "3"], total=4, pages=2),
            list_page(["2", "5"], total=4, pages=2),
        ]
        client = Mock()
        client.html.side_effect = initial + changed + changed
        with (
            TemporaryDirectory() as directory,
            patch("app.collectors.moel.investigation._collect_post", side_effect=save_report),
        ):
            root = Path(directory)
            first = collect(root, baseline_size=2, client=client)
            second = collect(root, baseline_size=1, client=client)
            third = collect(root, client=client)

        self.assertEqual((first["mode"], first["processed"], first["failed"]), ("baseline", 1, 1))
        self.assertEqual(second["completed_post_ids"], ["3", "5"])
        self.assertEqual((third["processed"], third["skipped"], third["failed"]), (0, 3, 0))
        self.assertEqual(attempted, ["4", "3", "3", "5"])

    def test_incremental_does_not_set_baseline_when_list_count_is_inconsistent(self):
        client = Mock()
        client.html.side_effect = [
            list_page(["4", "3"], total=3, pages=2),
            list_page(["4"], total=3, pages=2),
        ]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaisesRegex(CollectionError, "investigation_list_repeated_id"):
                collect(root, client=client)
            self.assertFalse((root / "collection" / "sync.json").exists())

    def test_incremental_stops_at_overlap_after_large_batch(self):
        initial = [list_page([str(key)], total=5, pages=5) for key in range(5, 0, -1)]
        changed = [list_page([str(key)], total=9, pages=9) for key in range(9, 0, -1)]
        client = Mock()

        with (
            TemporaryDirectory() as directory,
            patch("app.collectors.moel.investigation._current_report") as current,
            patch("app.collectors.moel.investigation._collect_post") as download,
        ):
            client.html.side_effect = initial
            current.return_value = True
            first = collect(directory, baseline_size=3, client=client)
            self.assertEqual((first["pages"], first["skipped"]), (3, 3))

            client.html.side_effect = changed
            current.side_effect = lambda root, key, entry: int(key) <= 5
            second = collect(directory, client=client)
            self.assertEqual(second["pages"], 5)
            self.assertEqual(second["completed_post_ids"], ["9", "8", "7", "6"])
            self.assertEqual(download.call_count, 4)

            client.html.side_effect = changed
            current.side_effect = None
            third = collect(directory, client=client)
            self.assertEqual((third["pages"], third["processed"]), (3, 0))
            self.assertEqual(download.call_count, 4)

    def test_manual_post_id_search_stops_after_finding_post(self):
        client = Mock()
        client.html.side_effect = [
            list_page(["4"], total=3, pages=3),
            list_page(["3"], total=3, pages=3),
        ]
        with (
            TemporaryDirectory() as directory,
            patch("app.collectors.moel.investigation._collect_post") as download,
        ):
            result = collect(directory, post_ids=["3"], client=client)
            self.assertFalse((Path(directory) / "collection" / "sync.json").exists())

        self.assertEqual(result["completed_post_ids"], ["3"])
        self.assertEqual(client.html.call_count, 2)
        self.assertEqual(download.call_count, 1)

    def test_board_dates_are_independent_and_attachment_belongs_to_post(self):
        entry, = parse_list(
            '<div class="board_list"><table><tbody><tr>'
            '<td aria-label="재해발생일자">2024-05-29</td>'
            '<td aria-label="재해개요"><a href="view.do?bbs_seq=123">제목</a></td>'
            '<td aria-label="등록일자">2026.05.26</td></tr></tbody></table></div>',
            LIST_URL,
        )
        self.assertEqual((entry["accident_date"], entry["published_date"]), ("2024-05-29", "2026-05-26"))
        detail = (
            '<div class="board_view_wrap"><div class="b_info">'
            '<dl><dt>제목</dt><dd>제목</dd></dl><dl><dt>재해발생일자</dt><dd>2024-05-29</dd></dl></div>'
            '<a href="/common/downloadFile.do?bbs_id=63&amp;bbs_seq=123&amp;file_seq=12&amp;file_ext=pdf">사례.pdf</a>'
            '<a href="/common/downloadFile.do?bbs_id=63&amp;bbs_seq=123&amp;file_seq=12&amp;file_ext=pdf">다운로드</a>'
            '</div>'
        )
        result = parse_detail(detail, entry)
        self.assertEqual(len(result["attachments"]), 1)
        self.assertEqual(result["attachments"][0]["file_id"], "12")
        with self.assertRaises(CollectionError):
            parse_detail(detail.replace("bbs_seq=123", "bbs_seq=456"), entry)
        with self.assertRaises(CollectionError):
            parse_detail(detail.replace("2024-05-29", "2024-05-30"), entry)

    def test_numbered_opinion_sections_and_source_labels(self):
        sections = _sections([
            page(3, "3. 재해발생 경위", "2024년 5월 29일 오전 사고 발생"),
            page(4, "4. 사고조사 내용", "4-5. 재해발생 과정", "❍ CCTV에서 작업 확인"),
            page(5, "4-6. 사고 원인분석(추정)", "❍ 시험에서 압력을 측정함", "❍ 가능성이 높은 것으로",
                 "추정됨", "5. 조사자 의견", "5-1. 재해발생 원인", "① 점검 미흡", "❍ 확인 기록 없음",
                 "5-2. 재해예방 대책", "① 사전 점검 실시"),
            page(6, "점검 결과를 기록할 것", "제도 개선 대책(안)", "검사기준 보완 검토"),
        ], {})
        date_check = _date_evidence(sections, "2024-05-29")
        self.assertEqual(date_check["status"], "match")
        self.assertEqual(date_check["line_refs"][0]["page"], 3)
        self.assertEqual(_date_evidence(sections, "2024-05-30")["status"], "mismatch")
        result = chunk_document({
            "post": {"title": "사례", "source_url": "https://example.test/123", "published_date": "2026-05-26"},
            "attachment": {"file_id": "12", "sha256": "a" * 64},
            "version": VERSION, "visual_pages": [], "sections": sections,
            "page_count": 6, "accident_date_check": date_check, "warnings": [],
        })
        hypothesis, = [c for c in result["chunks"] if "inferred" in c["heading_labels"]]
        self.assertEqual(hypothesis["evidence"][0]["labels"], ["inspection"])
        self.assertIn("inferred", hypothesis["evidence"][1]["labels"])
        cause, = [c for c in result["chunks"] if c["kind"] == "cause"]
        self.assertEqual(cause["page_start"], 5)
        self.assertIn("확인 기록 없음", cause["chunk_text"])
        prevention, = [c for c in result["chunks"] if c["kind"] == "prevention"]
        self.assertEqual((prevention["page_start"], prevention["page_end"]), (5, 6))
        self.assertNotIn("검사기준", prevention["chunk_text"])
        self.assertEqual(result["post"]["published_date"], "2026-05-26")

    def test_shifted_outline_preserves_estimates_and_short_accident_dates(self):
        for prefix in ("", "‵", "’"):
            with self.subTest(prefix=prefix):
                sections = _sections([
                    page(3, "2. 재해발생 경위", f"❍ {prefix}23. 4. 29.(토) 10:30경 사고"),
                    page(4, "4. 재해조사 개요", "다. 재해발생 과정 [04.29.(토)]", "작업 시작",
                         "5. 사고조사 내용", "가. 현장 상태", "장비 확인"),
                    page(6, "6. 조사자 의견", "6-1 재해발생 추정원인", "❍ 고정 상태 불량",
                         "나. 재해발생 방지대책", "❍ 고정 상태 확인"),
                ], {})
                date_check = _date_evidence(sections, "2023-04-29")
                self.assertEqual(date_check["status"], "match")
                self.assertEqual(date_check["line_refs"][0]["page"], 3)

                output = chunk_document({
                    "post": {"title": "사례", "source_url": "https://example.test/123"},
                    "attachment": {"file_id": "12", "sha256": "a" * 64},
                    "version": VERSION, "visual_pages": [], "sections": sections,
                    "page_count": 6, "accident_date_check": date_check, "warnings": [],
                })
                chronology, = [chunk for chunk in output["chunks"] if chunk["kind"] == "chronology"]
                cause, = [chunk for chunk in output["chunks"] if chunk["kind"] == "cause"]
                prevention, = [chunk for chunk in output["chunks"] if chunk["kind"] == "prevention"]
                self.assertEqual(chronology["page_start"], 4)
                self.assertEqual(cause["labels"], ["inferred"])
                self.assertEqual(cause["heading_ref"]["page"], 6)
                self.assertNotIn("고정 상태 확인", cause["chunk_text"])
                self.assertEqual(prevention["labels"], [])

    def test_collection_reports_post_failure_and_continues(self):
        entries = [{"post_id": "123"}, {"post_id": "456"}]

        with (
            TemporaryDirectory() as directory,
            patch("app.collectors.moel.investigation.parse_list", return_value=entries),
            patch(
                "app.collectors.moel.investigation._collect_post",
                side_effect=[CollectionError("invalid_investigation_pdf"), {}],
            ) as download,
        ):
            result = collect(directory, pages=(1,), client=Mock())

        self.assertEqual(result["completed_post_ids"], ["456"])
        self.assertEqual(result["post_ids"], ["123", "456"])
        self.assertEqual(result["errors"], [{"post_id": "123", "error": "invalid_investigation_pdf"}])
        self.assertEqual(download.call_count, 2)

    def test_failed_manifest_does_not_block_cached_valid_report(self):
        pdf = b"test PDF fixture bytes"
        post = {
            "post_id": "456",
            "title": "사례",
            "source_url": f"{DETAIL_URL}?bbs_seq=456",
            "list_url": f"{LIST_URL}?pageIndex=2",
            "accident_date": "2024-05-29",
            "published_date": "2026-05-26",
            "attachments": [{"file_id": "12", "sha256": sha256(pdf).hexdigest()}],
        }

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            (root / "raw").mkdir()
            (root / "raw" / "123.json").write_text("[invalid", encoding="utf-8")
            (root / "raw" / "456.json").write_text(json.dumps(post), encoding="utf-8")
            (root / "attachments" / "456").mkdir(parents=True)
            (root / "attachments" / "456" / "12.pdf").write_bytes(pdf)

            with (
                patch("scripts.moel.investigation.structure.structure_pdf", return_value={"warnings": []}),
                patch("scripts.moel.investigation.chunk.process_document", return_value={"chunks": [{}]}),
            ):
                result = process(root, "run", ["123"], failed_pages=[post["list_url"]])

        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["chunk_count"], 1)
        self.assertEqual(result["documents"][0]["post_id"], "456")
        self.assertEqual(result["errors"][0]["stage"], "manifest")
