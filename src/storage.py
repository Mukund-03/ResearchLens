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
from src.validation import validate_chunks, validate_vectors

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
        embedding_version: str = "v4_validated_index",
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
        embedding_version: str = "v4_validated_index",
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

    @staticmethod
    def _digest(payload: dict[str, Any]) -> str:
        content = {k: v for k, v in payload.items() if k != "checksum"}
        raw = json.dumps(content, sort_keys=True, ensure_ascii=False, allow_nan=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _validate_payload(self, data: Any, doc_id: str, cache_key: str, partial: bool) -> tuple[list[TextChunk], list[list[float]], dict[str, Any]]:
        if not isinstance(data, dict) or data.get("version") != "2.0":
            raise ValueError("Unsupported or malformed vector cache.")
        if data.get("doc_id") != doc_id or data.get("cache_key") != cache_key or data.get("is_partial") is not partial:
            raise ValueError("Vector cache identity mismatch.")
        if data.get("checksum") != self._digest(data):
            raise ValueError("Vector cache checksum mismatch.")
        meta = data.get("metadata")
        if not isinstance(meta, dict) or any(not isinstance(meta.get(k), str) or not meta[k] for k in ("model", "content_hash", "config_hash")):
            raise ValueError("Missing vector cache configuration metadata.")
        dimension = meta.get("dimension")
        if type(dimension) is not int or dimension <= 0 or type(data.get("dimension")) is not int or data["dimension"] != dimension or self.compute_cache_key(meta["content_hash"], meta["config_hash"], meta["model"], dimension) != cache_key:
            raise ValueError("Vector cache embedding configuration mismatch.")
        records = data.get("chunks")
        required = {"chunk_id", "document_id", "text", "page_no", "page_numbers", "element_ids", "section_heading", "metadata", "token_count"}
        if not isinstance(records, list) or any(not isinstance(r, dict) or not required.issubset(r) for r in records):
            raise ValueError("Malformed vector cache chunk records.")
        chunks = [TextChunk.from_dict(r) for r in records]
        validate_chunks(chunks, doc_id.replace(" ", "_"))
        if type(data.get("count")) is not int or data["count"] != len(chunks):
            raise ValueError("Vector cache count mismatch.")
        mapping = [{"index": i, "chunk_id": c.chunk_id} for i, c in enumerate(chunks)]
        stored_mapping = data.get("mapping")
        if not isinstance(stored_mapping, list) or any(not isinstance(r, dict) or type(r.get("index")) is not int for r in stored_mapping) or stored_mapping != mapping:
            raise ValueError("Vector cache ordered mapping mismatch.")
        vectors = data.get("vectors")
        validate_vectors(vectors, len(chunks), dimension)
        return chunks, vectors, meta

    def _save(self, doc_id: str, cache_key: str, chunks: list[TextChunk], vectors: list[list[float]], metadata: Optional[dict[str, Any]], partial: bool) -> None:
        meta = dict(metadata or {})
        payload = {
            "version": "2.0", "is_partial": partial, "doc_id": doc_id,
            "cache_key": cache_key, "saved_at": time.time(), "count": len(chunks),
            "dimension": meta.get("dimension"), "metadata": meta,
            "chunks": [c.to_dict() for c in chunks], "vectors": vectors,
            "mapping": [{"index": i, "chunk_id": c.chunk_id} for i, c in enumerate(chunks)],
        }
        payload["checksum"] = self._digest(payload)
        self._validate_payload(payload, doc_id, cache_key, partial)
        path = self._get_partial_cache_path(doc_id, cache_key) if partial else self._get_cache_path(doc_id, cache_key)
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache_dir, delete=False) as tmp:
                tmp_path = Path(tmp.name)
                json.dump(payload, tmp, ensure_ascii=False, allow_nan=False)
                tmp.flush()
                os.fsync(tmp.fileno())
            tmp_path.replace(path)
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink()

    def _load(self, doc_id: str, cache_key: str, partial: bool) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        path = self._get_partial_cache_path(doc_id, cache_key) if partial else self._get_cache_path(doc_id, cache_key)
        try:
            with path.open(encoding="utf-8") as f:
                data = json.load(f)
            return self._validate_payload(data, doc_id, cache_key, partial)
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
            logger.warning("Rejected vector cache %s: %s", path.name, exc)
            return None

    def save_partial(self, doc_id: str, cache_key: str, chunks: list[TextChunk], vectors: list[list[float]], metadata: Optional[dict[str, Any]] = None) -> None:
        """Atomically persist validated partial progress; persistence errors propagate."""
        self._save(doc_id, cache_key, chunks, vectors, metadata, partial=True)

    def load_partial(self, doc_id: str, cache_key: str) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        return self._load(doc_id, cache_key, partial=True)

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
        """Ready means a complete index passed all storage integrity checks."""
        return self.load(doc_id, cache_key) is not None

    def save(self, doc_id: str, cache_key: str, chunks: list[TextChunk], vectors: list[list[float]], metadata: Optional[dict[str, Any]] = None) -> None:
        self._save(doc_id, cache_key, chunks, vectors, metadata, partial=False)

    def load(self, doc_id: str, cache_key: str) -> Optional[tuple[list[TextChunk], list[list[float]], dict[str, Any]]]:
        return self._load(doc_id, cache_key, partial=False)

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
