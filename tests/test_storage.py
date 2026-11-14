"""Unit tests for local vector storage and caching (src/storage.py)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.models import TextChunk
from src.storage import LocalVectorStore, sanitize_identifier


class TestLocalVectorStore(unittest.TestCase):
    """Test suite verifying persistence, cache hit/miss, and invalidation rules."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = LocalVectorStore(cache_dir=self.temp_dir.name)

        self.doc_id = "aes_paper.pdf"
        self.doc_hash = "hash_content_v1"
        self.config_hash = "hash_cfg_500_tokens"
        self.model = "jina-embeddings-v5-text-small"
        self.dim = 1024

        self.cache_key = self.store.compute_cache_key(
            doc_content_hash=self.doc_hash,
            chunk_config_hash=self.config_hash,
            model_name=self.model,
            dimension=self.dim,
        )

        self.metadata = {"model": self.model, "dimension": self.dim, "content_hash": self.doc_hash, "config_hash": self.config_hash}

        self.chunks = [
            TextChunk(
                chunk_id="chunk_0000",
                document_id=self.doc_id,
                text="First passage on AES-256 implementation.",
                page_no=1,
                page_numbers=[1],
                section_heading="1. Introduction",
            ),
            TextChunk(
                chunk_id="chunk_0001",
                document_id=self.doc_id,
                text="Second passage on RSA-4096 key exchange.",
                page_no=2,
                page_numbers=[2],
                section_heading="2. Methodology",
            ),
        ]
        self.vectors = [
            [0.1] * 1024,
            [0.2] * 1024,
        ]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_save_and_load_cache(self) -> None:
        """Vectors and original text chunks must be persisted and restored accurately."""
        self.assertFalse(self.store.has_cache(self.doc_id, self.cache_key))

        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata={**self.metadata, "title": "AES/RSA Paper"},
        )

        self.assertTrue(self.store.has_cache(self.doc_id, self.cache_key))

        loaded = self.store.load(self.doc_id, self.cache_key)
        self.assertIsNotNone(loaded)
        loaded_chunks, loaded_vectors, meta = loaded

        self.assertEqual(len(loaded_chunks), 2)
        self.assertEqual(loaded_chunks[0].chunk_id, "chunk_0000")
        self.assertEqual(
            loaded_chunks[0].text, "First passage on AES-256 implementation."
        )
        self.assertEqual(loaded_chunks[0].section_heading, "1. Introduction")
        self.assertEqual(len(loaded_vectors), 2)
        self.assertEqual(loaded_vectors[0], [0.1] * 1024)
        self.assertEqual(meta.get("title"), "AES/RSA Paper")

    def test_cache_invalidation_when_content_changes(self) -> None:
        """When document content changes, compute_cache_key must produce a new key causing a cache miss."""
        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata=self.metadata,
        )

        new_doc_hash = "hash_content_v2_updated"
        new_key = self.store.compute_cache_key(
            doc_content_hash=new_doc_hash,
            chunk_config_hash=self.config_hash,
            model_name=self.model,
            dimension=self.dim,
        )

        self.assertNotEqual(self.cache_key, new_key)
        self.assertFalse(self.store.has_cache(self.doc_id, new_key))
        self.assertIsNone(self.store.load(self.doc_id, new_key))

    def test_cache_invalidation_when_chunk_config_changes(self) -> None:
        """When chunking config changes, cache must miss."""
        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata=self.metadata,
        )

        new_cfg_hash = "hash_cfg_800_tokens"
        new_key = self.store.compute_cache_key(
            doc_content_hash=self.doc_hash,
            chunk_config_hash=new_cfg_hash,
            model_name=self.model,
            dimension=self.dim,
        )

        self.assertNotEqual(self.cache_key, new_key)
        self.assertIsNone(self.store.load(self.doc_id, new_key))

    def test_cache_invalidation_when_model_changes(self) -> None:
        """When model name or dimension changes, cache must miss."""
        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata=self.metadata,
        )

        new_key = self.store.compute_cache_key(
            doc_content_hash=self.doc_hash,
            chunk_config_hash=self.config_hash,
            model_name="incompatible-model-fixture",
            dimension=self.dim,
        )

        self.assertNotEqual(self.cache_key, new_key)
        self.assertIsNone(self.store.load(self.doc_id, new_key))

    def test_mismatched_chunks_and_vectors_raises(self) -> None:
        """Saving mismatched counts of chunks and vectors must raise ValueError."""
        with self.assertRaises(ValueError):
            self.store.save(
                doc_id=self.doc_id,
                cache_key=self.cache_key,
                chunks=self.chunks,
                vectors=[[0.1] * 1024],  # Only 1 vector for 2 chunks
            )

    def test_delete_cache(self) -> None:
        """Deleting cache for a document removes its files."""
        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata=self.metadata,
        )
        self.assertTrue(self.store.has_cache(self.doc_id, self.cache_key))

        deleted = self.store.delete(self.doc_id)
        self.assertTrue(deleted)
        self.assertFalse(self.store.has_cache(self.doc_id, self.cache_key))

    def test_sanitize_identifier(self) -> None:
        """Ensure strange filenames are sanitized safely."""
        self.assertEqual(sanitize_identifier("my paper.pdf"), "my_paper.pdf")
        self.assertEqual(
            sanitize_identifier("C:/path/to/special:chars#1.pdf"), "special_chars_1.pdf"
        )

    def test_partial_cache_lifecycle(self) -> None:
        """Partial cache must store incomplete progress, be ignored by has_cache, and be loadable."""
        # Save partial progress with only 1 chunk
        partial_chunk = [self.chunks[0]]
        partial_vector = [self.vectors[0]]

        self.store.save_partial(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=partial_chunk,
            vectors=partial_vector,
            metadata={**self.metadata, "batch": 1},
        )

        # 1. Full cache check must be False (not ready)
        self.assertFalse(self.store.has_cache(self.doc_id, self.cache_key))
        self.assertIsNone(self.store.load(self.doc_id, self.cache_key))

        # 2. Partial cache check must be loadable
        loaded_partial = self.store.load_partial(self.doc_id, self.cache_key)
        self.assertIsNotNone(loaded_partial)
        assert loaded_partial is not None
        p_chunks, p_vectors, p_meta = loaded_partial
        self.assertEqual(len(p_chunks), 1)
        self.assertEqual(p_chunks[0].chunk_id, "chunk_0000")
        self.assertEqual(len(p_vectors), 1)
        self.assertEqual(p_meta.get("batch"), 1)

        # 3. Delete partial cache
        deleted = self.store.delete_partial(self.doc_id, self.cache_key)
        self.assertTrue(deleted)
        self.assertIsNone(self.store.load_partial(self.doc_id, self.cache_key))

    def test_delete_cleans_both_full_and_partial_cache(self) -> None:
        """Deleting a document identifier must clean up both full and partial cache files."""
        self.store.save_partial(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=[self.chunks[0]],
            vectors=[self.vectors[0]],
            metadata=self.metadata,
        )
        self.store.save(
            doc_id=self.doc_id,
            cache_key=self.cache_key,
            chunks=self.chunks,
            vectors=self.vectors,
            metadata=self.metadata,
        )

        self.assertTrue(self.store.has_cache(self.doc_id, self.cache_key))
        self.assertIsNotNone(self.store.load_partial(self.doc_id, self.cache_key))

        self.store.delete(self.doc_id)
        self.assertFalse(self.store.has_cache(self.doc_id, self.cache_key))
        self.assertIsNone(self.store.load_partial(self.doc_id, self.cache_key))


if __name__ == "__main__":
    unittest.main()
