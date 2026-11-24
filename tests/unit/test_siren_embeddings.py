"""1536차원 생성·검증·검색을 실제 API·DB 연결 없이 확인합니다."""
import unittest
from unittest.mock import Mock, patch

import numpy as np

from app import embeddings as common_embeddings
from app.db.sirens.schema import REQUIRED_TABLES, require_schema_ready
from app.sirens import embeddings
from app.rag.sirens.vector_retriever import SirensVectorRetriever
from app.sirens.embeddings import embed_new_accidents


def response(*indices, dimensions=1536, value=0.1):
    return Mock(data=[Mock(index=i, embedding=[value] * dimensions) for i in indices])


class EmbeddingTests(unittest.TestCase):
    def test_real_embedding_wrapper_uses_small_model_1536_and_restores_input_order(self):
        client = Mock()
        client.embeddings.create.return_value = Mock(data=[
            Mock(index=1, embedding=[0.2] * 1536), Mock(index=0, embedding=[0.1] * 1536),
        ])
        with patch.object(common_embeddings, "OpenAI", return_value=client), \
             patch.object(common_embeddings, "load_dotenv"):
            result = embed_new_accidents([
                {"재해유형": "떨어짐", "내용": "첫 사고"}, {"재해유형": "끼임", "내용": "두 번째 사고"},
            ])
        client.embeddings.create.assert_called_once_with(
            model="text-embedding-3-small", dimensions=1536,
            input=["재해유형: 떨어짐\n사고내용: 첫 사고", "재해유형: 끼임\n사고내용: 두 번째 사고"],
            encoding_format="float",
        )
        self.assertEqual(result.shape, (2, 1536))
        self.assertEqual(result.dtype, np.float32)
        self.assertAlmostEqual(float(result[0, 0]), 0.1)
        self.assertAlmostEqual(float(result[1, 0]), 0.2)

    def test_empty_input_does_not_create_client_or_read_configuration(self):
        with patch.object(common_embeddings, "OpenAI") as client, patch.object(common_embeddings, "load_dotenv") as load:
            self.assertEqual(embed_new_accidents([]).shape, (0, 1536))
        client.assert_not_called()
        load.assert_not_called()

    def test_invalid_input_is_rejected_before_client_creation(self):
        for texts in [[""], [" "], [None], ["가" * 3000]]:
            with self.subTest(texts_type=type(texts[0]).__name__), patch.object(common_embeddings, "OpenAI") as client:
                with self.assertRaises(ValueError):
                    embeddings.embed_texts(texts)
                client.assert_not_called()

    def test_invalid_count_index_dimension_and_nonfinite_response_is_rejected(self):
        for invalid in [response(), response(1), response(0, 0), response(0, dimensions=1024),
                        response(0, value=float("nan")), response(0, value=float("inf"))]:
            client = Mock()
            client.embeddings.create.return_value = invalid
            with self.subTest(response=invalid), self.assertRaises(ValueError):
                embeddings.embed_texts(["사고"], client=client)

    def test_request_batches_preserve_all_text_without_truncation(self):
        client = Mock()
        client.embeddings.create.side_effect = [response(0, 1), response(0)]
        texts = ["첫째", "둘째", "셋째"]
        with patch.object(common_embeddings, "MAX_BATCH_INPUTS", 2):
            result = embeddings.embed_texts(texts, client=client)
        self.assertEqual(result.shape, (3, 1536))
        actual = [text for call in client.embeddings.create.call_args_list for text in call.kwargs["input"]]
        self.assertEqual(actual, texts)

    def test_api_failure_propagates_to_record_failure_handler(self):
        client = Mock()
        client.embeddings.create.side_effect = RuntimeError("offline test")
        with self.assertRaises(RuntimeError):
            embeddings.embed_texts(["사고"], client=client)

    def test_query_uses_same_model_and_passes_1536_vector_to_mock_database(self):
        client = Mock()
        client.embeddings.create.return_value = response(0)
        connection = Mock()
        connection.execute.return_value.fetchall.return_value = []
        retriever = SirensVectorRetriever.__new__(SirensVectorRetriever)
        retriever.database_url = "offline-test"
        with patch.object(common_embeddings, "OpenAI", return_value=client), \
             patch.object(common_embeddings, "load_dotenv"), \
             patch("app.rag.sirens.vector_retriever.psycopg.connect") as connect, \
             patch("app.rag.sirens.vector_retriever.register_vector"):
            connect.return_value.__enter__.return_value = connection
            self.assertEqual(retriever.search("추락 사고"), [])
        self.assertEqual(client.embeddings.create.call_args.kwargs["model"], embeddings.MODEL)
        self.assertEqual(connection.execute.call_args.args[1][0].shape, (1536,))


class SchemaTests(unittest.TestCase):
    def connection(self, sirens="vector(1536)", chunks="vector(1536)", content_required=True):
        connection = Mock()
        connection.execute.side_effect = [
            Mock(fetchall=Mock(return_value=[(table,) for table in REQUIRED_TABLES])),
            Mock(fetchall=Mock(return_value=[
                ("content_id", "bigint", content_required), ("embedding", sirens, False),
                ("image_key", "text", False), ("region", "character varying(100)", False), ("cause_object", "character varying(200)", False),
            ])),
            Mock(fetchone=Mock(return_value=(chunks,))),
            Mock(fetchone=Mock(return_value=("storage_key",))),
        ]
        return connection

    def test_1536_schema_is_accepted_using_only_read_queries(self):
        connection = self.connection()
        require_schema_ready(connection)
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in connection.execute.call_args_list))

    def test_1024_or_untyped_vectors_are_rejected_without_changing_schema(self):
        for kwargs in [{"sirens": "vector(1024)"}, {"chunks": "vector(1024)"},
                       {"sirens": "vector"}, {"content_required": False}]:
            connection = self.connection(**kwargs)
            with self.subTest(kwargs=kwargs), self.assertRaisesRegex(ValueError, "1536"):
                require_schema_ready(connection)
            self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in connection.execute.call_args_list))

    def test_old_image_column_name_is_rejected_before_embedding_work(self):
        connection = self.connection()
        responses = list(connection.execute.side_effect)
        columns = responses[1].fetchall.return_value
        responses[1].fetchall.return_value = [
            ("image_url", kind, required) if name == "image_key" else (name, kind, required)
            for name, kind, required in columns
        ]
        connection.execute.side_effect = responses
        with self.assertRaisesRegex(ValueError, "sirens.image_key"):
            require_schema_ready(connection)
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in connection.execute.call_args_list))

    def test_old_attachment_storage_column_name_is_rejected(self):
        connection = self.connection()
        responses = list(connection.execute.side_effect)
        responses[3].fetchone.return_value = None
        connection.execute.side_effect = responses
        with self.assertRaisesRegex(ValueError, "storage_key"):
            require_schema_ready(connection)
        self.assertTrue(all(call.args[0].lstrip().startswith("SELECT") for call in connection.execute.call_args_list))

    def test_missing_tables_does_not_suggest_legacy_1024_migration(self):
        connection = Mock()
        connection.execute.return_value.fetchall.return_value = []
        with self.assertRaises(ValueError) as error:
            require_schema_ready(connection)
        self.assertNotIn("migrate --apply", str(error.exception))


if __name__ == "__main__":
    unittest.main()
