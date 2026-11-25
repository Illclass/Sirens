import unittest
from urllib.parse import unquote, urlsplit

from app.reports.evidence import load_routing
from app.reports.law_references import _article_url, law_mentions


class ReportLawReferencesTests(unittest.TestCase):
    def setUp(self):
        self.policy = load_routing()["law_reference_policy"]

    def test_statute_cited_in_source_precedes_related_equipment_rule(self):
        source = {
            "title": "고소작업대 과부하방지장치 개조 적발",
            "body_text": "「산업안전보건법」 제87조제1항제2호를 위반한 행위가 확인됐다.",
        }

        self.assertEqual(list(law_mentions(source, [], self.policy).items()), [
            (("산업안전보건법", "제87조"), "source_citation"),
            (("산업안전보건기준에 관한 규칙", "제186조"), "related_work"),
        ])

    def test_related_topic_does_not_combine_mentions_from_separate_chunks(self):
        chunks = [{"chunk_text": "공장 컨베이어 설치"}, {"chunk_text": "다른 시설의 안전검사 결과"}]

        self.assertEqual(law_mentions({}, chunks, self.policy), {})

    def test_article_link_uses_the_official_hangul_address_with_article_branch(self):
        url = _article_url("산업안전보건기준에 관한 규칙", "제186조의2")

        self.assertEqual(unquote(urlsplit(url).path), "/법령/산업안전보건기준에관한규칙/제186조의2")
