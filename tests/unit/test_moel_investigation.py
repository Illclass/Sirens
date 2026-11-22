from unittest import TestCase

from app.collectors.moel.client import CollectionError
from app.collectors.moel.investigation import LIST_URL, parse_detail, parse_list
from app.documents.chunkers.investigation import chunk_document
from app.documents.pdf.moel.investigation import VERSION, _date_evidence, _sections


def page(number, *texts):
    return {
        "page_number": number,
        "blocks": [
            {"block_id": i, "lines": [{"text": text, "bbox": [10, i * 15, 100, i * 15 + 10]}]}
            for i, text in enumerate(texts, start=1)
        ],
    }


class InvestigationTests(TestCase):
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
