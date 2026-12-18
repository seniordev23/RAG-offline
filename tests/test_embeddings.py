import unittest
from unittest.mock import Mock, patch

import httpx

from ingestion import embedder, local_embeddings
from ingestion.chunker import TextChunk
from ingestion.config import settings


class EmbeddingTests(unittest.TestCase):
    def test_worker_disconnect_retries_once(self):
        broken = Mock()
        broken.embed.side_effect = httpx.ReadError("reset")
        with (
            patch.object(local_embeddings, "_worker", broken),
            patch.object(local_embeddings, "_Worker") as replacement,
        ):
            replacement.return_value.embed.return_value = [[0.5]]
            self.assertEqual(local_embeddings.embed(["sample"]), [[0.5]])
            broken.close.assert_called_once()
            replacement.assert_called_once()

    def test_worker_preserves_order_and_rejects_missing_vectors(self):
        worker = object.__new__(local_embeddings._Worker)
        worker.client = Mock()
        response = worker.client.post.return_value
        data = [{"index": 1, "embedding": [2]}, {"index": 0, "embedding": [1]}]
        response.json.return_value = {"data": data}
        with patch.object(settings, "embed_dim", 1):
            self.assertEqual(worker.embed(["a", "b"]), [[1], [2]])
            data.pop()
            with self.assertRaises(ValueError):
                worker.embed(["a", "b"])

    def test_local_queries_and_documents_share_model(self):
        vector = [0.0] * 1024
        with (
            patch.object(settings, "embed_backend", "local"),
            patch.object(settings, "embed_dim", 1024),
            patch.object(local_embeddings, "_worker") as worker,
            patch.object(embedder, "post_json") as post,
        ):
            worker.embed.return_value = [vector]
            chunk = TextChunk("example", "sample.txt", 0, 1)
            self.assertEqual(embedder.embed_chunks([chunk]), [vector])
            self.assertEqual(embedder.embed_query("example"), vector)
            post.assert_not_called()
            self.assertEqual(worker.embed.call_count, 2)

    def test_invalid_dimension_does_not_switch_backends(self):
        with (
            patch.object(settings, "embed_backend", "local"),
            patch.object(settings, "embed_dim", 768),
            patch.object(embedder, "post_json") as post,
        ):
            with self.assertRaises(ValueError):
                embedder.embed_query("query")
            post.assert_not_called()

    def test_ollama_honors_retry_count(self):
        with (
            patch.object(settings, "embed_backend", "ollama"),
            patch.object(embedder, "post_json", side_effect=[
                httpx.ReadError("reset"), httpx.ReadError("reset"), {"embeddings": [[1.0]]}
            ]) as post,
            patch.object(embedder, "reset_ollama_client"),
            patch.object(embedder.time, "sleep"),
        ):
            self.assertEqual(embedder.embed_query("query"), [1.0])
            self.assertEqual(post.call_count, 3)
