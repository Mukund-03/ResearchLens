"""Shared isolated benchmark I/O; production code is imported, never edited."""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path: Path, value: Any) -> None:
    """Refuse overwrite and refuse any output outside this benchmark directory."""
    path = path.resolve()
    if not path.is_relative_to(BASE):
        raise ValueError("Benchmark output must stay inside its directory")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False, allow_nan=False, default=str)
        stream.write("\n")


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_validated_snapshot(path: Path) -> tuple[Any, list[Any], list[list[float]]]:
    from src.cloud.codec import decode_document, decode_index
    from src.chunker import chunker_for_revision
    from src.storage import LocalVectorStore

    data = read_json(path)
    revision = data["revision"]
    document = decode_document(revision, data["elements"])
    chunks, vectors, _ = decode_index(revision, data["chunks"])
    expected = chunker_for_revision(revision).chunk(document)
    if [c.to_dict() for c in chunks] != [c.to_dict() for c in expected]:
        raise ValueError("Persisted chunk parity mismatch")
    key = LocalVectorStore.compute_cache_key(
        None, document.compute_content_hash(), revision["chunk_config_hash"],
        revision["embedding_model"], revision["embedding_dimensions"],
    )
    if key != revision["index_key"]:
        raise ValueError("Revision cache key mismatch")
    return document, chunks, vectors
