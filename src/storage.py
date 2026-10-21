"""Local vector storage and caching service for document embeddings.

Persists vectors locally alongside original text and metadata without hosted databases.
Provides deterministic cache invalidation on content, chunking, or model configuration changes.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Optional, Union

from src.models import TextChunk

logger = logging.getLogger(__name__)


def sanitize_identifier(identifier: str) -> str:
    """Sanitize document identifier for safe filesystem usage."""
    # Strip directory paths if present
    base = Path(identifier).name
    # Replace non-alphanumeric characters (except dots, underscores, dashes)
    sanitized = re.sub(r"[^\w\.\-]", "_", base)
    return sanitized or "document"


class VectorStore(ABC):
    """Abstract interface for local vector storage and caching."""

    @abstractmethod
    def compute_cache_key(
        self,
        doc_content_hash: str,
        chunk_config_hash: str,
        model_name: str,
        dimension: int,
        embedding_version: str = "v3_split_metadata",
    ) -> str:
        """Compute deterministic composite cache key."""
        pass

    @abstractmethod
    def save(
        self,
        doc_id: str,
        cache_key: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Persist document chunks and their embedding vectors."""
        pass

    @abstractmethod
    def load(
        self,
        doc_id: str,
        cache_key: str,
    ) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        """Load cached chunks and vectors if cache is valid, or None on miss."""
        pass

    @abstractmethod
    def has_cache(self, doc_id: str, cache_key: str) -> bool:
        """Check if valid cached embeddings exist for document and key."""
        pass

    @abstractmethod
    def save_partial(
        self,
        doc_id: str,
        cache_key: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Persist partial batches of document chunks and embeddings for resumption."""
        pass

    @abstractmethod
    def load_partial(
        self,
        doc_id: str,
        cache_key: str,
    ) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        """Load partially cached chunks and vectors if valid, or None."""
        pass

    @abstractmethod
    def delete_partial(self, doc_id: str, cache_key: str) -> bool:
        """Remove partial cache file for a document and cache key."""
        pass

    @abstractmethod
    def delete(self, doc_id: str) -> bool:
        """Remove cached data for a document."""
        pass


class LocalVectorStore(VectorStore):
    """Local JSON-based vector store and cache.

    Stores embeddings and original text chunks locally in a dedicated directory.
    Enforces cache invalidation whenever:
    1. Document content changes (doc_content_hash)
    2. Chunking configuration changes (chunk_config_hash)
    3. Embedding model changes (model_name)
    4. Vector dimension changes (dimension)
    """

    def __init__(self, cache_dir: Union[str, Path] = Path(".cache/embeddings")) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("LocalVectorStore initialized at: %s", self.cache_dir.resolve())

    def compute_cache_key(
        self,
        doc_content_hash: str,
        chunk_config_hash: str,
        model_name: str,
        dimension: int,
        embedding_version: str = "v3_split_metadata",
    ) -> str:
        """Compute a SHA-256 composite cache key.

        ``embedding_version`` also covers chunker output changes that alter chunk
        boundaries or content, so stale vectors are not reused after such fixes.
        """
        composite = f"{doc_content_hash}::{chunk_config_hash}::{model_name}::{dimension}::{embedding_version}"
        return hashlib.sha256(composite.encode("utf-8")).hexdigest()

    def _get_cache_path(self, doc_id: str, cache_key: str) -> Path:
        """Generate predictable cache file path."""
        safe_id = sanitize_identifier(doc_id)
        # Use first 16 characters of cache_key for readable filename
        filename = f"{safe_id}_{cache_key[:16]}.json"
        return self.cache_dir / filename

    def _get_partial_cache_path(self, doc_id: str, cache_key: str) -> Path:
        """Generate predictable partial cache file path."""
        safe_id = sanitize_identifier(doc_id)
        filename = f"{safe_id}_{cache_key[:16]}_partial.json"
        return self.cache_dir / filename

    def save_partial(
        self,
        doc_id: str,
        cache_key: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Persist partial batches of document chunks and embeddings for resumption."""
        if len(chunks) != len(vectors):
            raise ValueError(
                f"Mismatch: received {len(chunks)} chunks and {len(vectors)} vectors."
            )

        partial_path = self._get_partial_cache_path(doc_id, cache_key)
        payload = {
            "version": "1.0",
            "is_partial": True,
            "doc_id": doc_id,
            "cache_key": cache_key,
            "saved_at": time.time(),
            "count": len(chunks),
            "metadata": metadata or {},
            "chunks": [c.to_dict() for c in chunks],
            "vectors": vectors,
        }

        temp_dir = self.cache_dir
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(temp_dir),
            delete=False,
        ) as tmp_file:
            json.dump(payload, tmp_file)
            tmp_path = Path(tmp_file.name)

        try:
            tmp_path.replace(partial_path)
            logger.debug(
                "Persisted partial cache (%d chunks) for '%s' at: %s",
                len(chunks),
                doc_id,
                partial_path.name,
            )
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            logger.error("Failed to persist partial vector cache: %s", exc)

    def load_partial(
        self,
        doc_id: str,
        cache_key: str,
    ) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        """Load partially cached chunks and vectors if valid, or None."""
        partial_path = self._get_partial_cache_path(doc_id, cache_key)
        if not partial_path.exists():
            return None

        try:
            with open(partial_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if data.get("cache_key") != cache_key or not data.get("is_partial"):
                return None

            chunks_data = data.get("chunks", [])
            vectors = data.get("vectors", [])
            meta = data.get("metadata", {})
            chunks = [TextChunk.from_dict(cd) for cd in chunks_data]
            logger.info(
                "Loaded partial cache: %d completed chunks for document '%s'",
                len(chunks),
                doc_id,
            )
            return chunks, vectors, meta
        except Exception as exc:
            logger.warning("Error reading partial cache %s (%s).", partial_path.name, exc)
            return None

    def delete_partial(self, doc_id: str, cache_key: str) -> bool:
        """Remove partial cache file for document and key."""
        partial_path = self._get_partial_cache_path(doc_id, cache_key)
        if partial_path.exists():
            try:
                partial_path.unlink()
                return True
            except Exception as exc:
                logger.warning("Failed to delete partial cache %s: %s", partial_path.name, exc)
        return False

    def has_cache(self, doc_id: str, cache_key: str) -> bool:
        """Check if valid cache exists for doc_id and cache_key."""
        cache_path = self._get_cache_path(doc_id, cache_key)
        if not cache_path.exists():
            return False

        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                header = json.load(f)
            return header.get("cache_key") == cache_key
        except Exception:
            return False

    def save(
        self,
        doc_id: str,
        cache_key: str,
        chunks: list[TextChunk],
        vectors: list[list[float]],
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """Atomically persist chunks and vectors to local cache."""
        if len(chunks) != len(vectors):
            raise ValueError(
                f"Mismatch: received {len(chunks)} chunks and {len(vectors)} vectors."
            )

        cache_path = self._get_cache_path(doc_id, cache_key)
        payload = {
            "version": "1.0",
            "doc_id": doc_id,
            "cache_key": cache_key,
            "saved_at": time.time(),
            "count": len(chunks),
            "dimension": len(vectors[0]) if vectors else 0,
            "metadata": metadata or {},
            "chunks": [c.to_dict() for c in chunks],
            "vectors": vectors,
        }

        # Atomic write via temporary file
        temp_dir = self.cache_dir
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(temp_dir),
            delete=False,
        ) as tmp_file:
            json.dump(payload, tmp_file)
            tmp_path = Path(tmp_file.name)

        try:
            tmp_path.replace(cache_path)
            logger.info(
                "Cached %d embeddings for document '%s' at: %s",
                len(chunks),
                doc_id,
                cache_path.name,
            )
        except Exception as exc:
            if tmp_path.exists():
                tmp_path.unlink()
            logger.error("Failed to persist vector cache: %s", exc)
            raise

    def load(
        self,
        doc_id: str,
        cache_key: str,
    ) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        """Load chunks, vectors, and metadata from cache. Returns None on cache miss."""
        cache_path = self._get_cache_path(doc_id, cache_key)
        if not cache_path.exists():
            return None

        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            if data.get("cache_key") != cache_key:
                logger.info("Cache key mismatch for '%s'. Invalidating cache.", doc_id)
                return None

            chunks_data = data.get("chunks", [])
            vectors = data.get("vectors", [])
            meta = data.get("metadata", {})

            chunks = [TextChunk.from_dict(cd) for cd in chunks_data]

            logger.info(
                "Cache HIT: Loaded %d embeddings for document '%s'",
                len(chunks),
                doc_id,
            )
            return chunks, vectors, meta

        except Exception as exc:
            logger.warning(
                "Error reading cache file %s (%s). Falling back to fresh embed.",
                cache_path.name,
                exc,
            )
            return None

    def delete(self, doc_id: str) -> bool:
        """Remove all cache files associated with a given document identifier."""
        safe_id = sanitize_identifier(doc_id)
        deleted = False
        for p in self.cache_dir.glob(f"{safe_id}_*.json"):
            try:
                p.unlink()
                deleted = True
            except Exception as exc:
                logger.warning("Failed to delete cache file %s: %s", p, exc)
        return deleted

    def clear_all(self) -> int:
        """Remove all cached files in the vector store directory."""
        count = 0
        for p in self.cache_dir.glob("*.json"):
            try:
                p.unlink()
                count += 1
            except Exception:
                pass
        return count
