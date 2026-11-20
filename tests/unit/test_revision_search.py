import re
import unittest
from unittest.mock import patch

from app.db.moel import revision_search as search


class RevisionSearchTests(unittest.TestCase):
    def test_number_matches_only_complete_appendix_heading(self):
        pattern = search.appendix_pattern("별표 5의 2와 별표 50을 비교해줘").replace("[[:blank:]]", r"[ \t]")

        self.assertIsNotNone(re.search(pattern, "법령 제목\n[별표 5의2]\n표 s1"))
        self.assertIsNotNone(re.search(pattern, "[별표 50]"))
        self.assertIsNone(re.search(pattern, "[별표 5]"))
        self.assertIsNone(re.search(pattern, "[별표 500]"))
        self.assertIsNone(re.search(pattern, "별표 5의2를 변경한다"))

    def test_table_keywords_keep_row_names_and_map_total(self):
        query = "별표 5 고용노동부 공무원 정원표에서 개정 전후 전체 정원과 전산주사 정원은 각각 몇 명인가?"

        self.assertEqual(search.table_keywords(query), ["총계", "전산주사"])

    def test_vector_only_search_does_not_apply_appendix_or_keyword_priority(self):
        connection = object()
        vector = [0.1] * search.EMBEDDING_DIMENSIONS

        with patch.object(search, "rank_query") as rank:
            search.search_chunks(connection, "별표 5 전산주사", vector, post_id="123",
                                 keywords=["전산주사"], hybrid=False)

        self.assertEqual(rank.call_args.args[2], (search.MODEL, "123", "123"))
        self.assertEqual(rank.call_args.args[4:6], (None, []))
