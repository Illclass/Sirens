import re
import unittest
from unittest.mock import MagicMock, patch

from psycopg import sql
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

    def test_unscoped_appendix_requires_selection_when_versions_overlap(self):
        connection = object()
        vector = [0.1] * search.EMBEDDING_DIMENSIONS
        versions = [{"post_id": "100"}, {"post_id": "200"}]

        with patch.object(search, "appendix_documents", return_value=versions), \
             patch.object(search, "rank_query") as rank:
            with self.assertRaises(search.AmbiguousAppendix) as raised:
                search.search_chunks(connection, "별표 5 전산주사", vector)

            self.assertEqual(raised.exception.candidates, versions)
            rank.assert_not_called()

            search.search_chunks(connection, "별표 5 전산주사", vector, post_id="100")
            self.assertEqual(rank.call_args.args[2], (search.MODEL, "100", "100"))

    def test_unscoped_appendix_with_one_document_uses_only_that_document(self):
        connection = object()
        vector = [0.1] * search.EMBEDDING_DIMENSIONS

        with patch.object(search, "appendix_documents", return_value=[{"post_id": "100"}]), \
             patch.object(search, "rank_query") as rank:
            search.search_chunks(connection, "별표 5 전산주사", vector)

        self.assertEqual(rank.call_args.args[2], (search.MODEL, "100", "100"))

    def test_rank_query_bounds_both_pools_and_escapes_literal_keywords(self):
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        vector = object()

        search.rank_query(connection, sql.SQL("SELECT 1"), (), vector, None, [r"a_b%\c"], 5)

        _, args = cursor.execute.call_args.args
        self.assertEqual(args[3:8], (20, [r"%a\_b\%\\c%"], [r"a_b%\c"], vector, 20))
        self.assertEqual(args[-1], 5)
