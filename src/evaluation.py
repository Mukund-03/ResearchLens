"""Evaluation results storage and export service for scientific paper retrieval.

Provides local persistence, duplicate prevention, relevance labeling (0/1/2),
and CSV export/import for retrieval quality evaluation.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import threading
from typing import Any, Optional, Union

from src.models import RetrievedPassage

logger = logging.getLogger(__name__)

CSV_FIELDNAMES = [
    "run_id",
    "record_id",
    "timestamp",
    "document_id",
    "document_filename",
    "query_text",
    "query_intent",
    "rank",
    "chunk_id",
    "passage_text",
    "section_heading",
    "section_type",
    "page_numbers",
    "raw_similarity",
    "ranking_score",
    "relevance_label",
    "retrieval_config",
]


def parse_relevance_label(val: Any) -> Optional[int]:
    """Parse relevance label into canonical Optional[int] (0, 1, 2, or None)."""
    if val is None:
        return None
    val_str = str(val).strip()
    if val_str in ("", "None", "null", "nan", "-", "Unlabeled"):
        return None
    try:
        # Handle float strings like '2.0' or '1'
        label_int = int(float(val_str))
        if label_int in (0, 1, 2):
            return label_int
    except (ValueError, TypeError):
        pass
    return None


@dataclass
class EvaluationRecord:
    """A discrete evaluation record representing one retrieved passage in an evaluation run."""

    run_id: str
    record_id: str
    timestamp: str
    document_id: str
    document_filename: str
    query_text: str
    query_intent: str
    rank: int
    chunk_id: str
    passage_text: str  # Complete passage text, not just preview
    section_heading: str
    section_type: str
    page_numbers: str
    raw_similarity: Optional[float]
    ranking_score: float
    relevance_label: Optional[int] = None  # 2: directly relevant, 1: partially relevant, 0: irrelevant
    retrieval_config: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize record to dictionary."""
        return {
            "run_id": self.run_id,
            "record_id": self.record_id,
            "timestamp": self.timestamp,
            "document_id": self.document_id,
            "document_filename": self.document_filename,
            "query_text": self.query_text,
            "query_intent": self.query_intent or "",
            "rank": self.rank,
            "chunk_id": self.chunk_id,
            "passage_text": self.passage_text,
            "section_heading": self.section_heading or "",
            "section_type": self.section_type or "",
            "page_numbers": self.page_numbers or "",
            "raw_similarity": self.raw_similarity,
            "ranking_score": self.ranking_score,
            "relevance_label": self.relevance_label,
            "retrieval_config": self.retrieval_config or "",
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvaluationRecord:
        """Instantiate an EvaluationRecord from a dictionary."""
        raw_sim = data.get("raw_similarity")
        if raw_sim is not None and raw_sim != "":
            try:
                raw_sim = float(raw_sim)
            except (ValueError, TypeError):
                raw_sim = None
        else:
            raw_sim = None

        rank_val = data.get("rank", 1)
        try:
            rank_int = int(rank_val)
        except (ValueError, TypeError):
            rank_int = 1

        score_val = data.get("ranking_score", 0.0)
        try:
            score_float = float(score_val)
        except (ValueError, TypeError):
            score_float = 0.0

        return cls(
            run_id=str(data.get("run_id", "")),
            record_id=str(data.get("record_id", "")),
            timestamp=str(data.get("timestamp", "")),
            document_id=str(data.get("document_id", "")),
            document_filename=str(data.get("document_filename", "")),
            query_text=str(data.get("query_text", "")),
            query_intent=str(data.get("query_intent", "")),
            rank=rank_int,
            chunk_id=str(data.get("chunk_id", "")),
            passage_text=str(data.get("passage_text", "")),
            section_heading=str(data.get("section_heading", "")),
            section_type=str(data.get("section_type", "")),
            page_numbers=str(data.get("page_numbers", "")),
            raw_similarity=raw_sim,
            ranking_score=score_float,
            relevance_label=parse_relevance_label(data.get("relevance_label")),
            retrieval_config=str(data.get("retrieval_config", "")),
        )

    def to_csv_row(self) -> dict[str, Any]:
        """Format as a dictionary matching CSV_FIELDNAMES."""
        return {
            "run_id": self.run_id,
            "record_id": self.record_id,
            "timestamp": self.timestamp,
            "document_id": self.document_id,
            "document_filename": self.document_filename,
            "query_text": self.query_text,
            "query_intent": self.query_intent or "",
            "rank": self.rank,
            "chunk_id": self.chunk_id,
            "passage_text": self.passage_text,
            "section_heading": self.section_heading or "",
            "section_type": self.section_type or "",
            "page_numbers": self.page_numbers or "",
            "raw_similarity": f"{self.raw_similarity:.6f}" if self.raw_similarity is not None else "",
            "ranking_score": f"{self.ranking_score:.6f}",
            "relevance_label": str(self.relevance_label) if self.relevance_label is not None else "",
            "retrieval_config": self.retrieval_config or "",
        }


@dataclass
class EvaluationRun:
    """An evaluation query run grouping the top-k retrieved passage records for a single query."""

    run_id: str
    timestamp: str
    document_id: str
    document_filename: str
    query_text: str
    query_signature: str
    query_intent: str
    retrieval_config: str
    records: list[EvaluationRecord] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize run to dictionary."""
        return {
            "run_id": self.run_id,
            "timestamp": self.timestamp,
            "document_id": self.document_id,
            "document_filename": self.document_filename,
            "query_text": self.query_text,
            "query_signature": self.query_signature,
            "query_intent": self.query_intent or "",
            "retrieval_config": self.retrieval_config or "",
            "records": [r.to_dict() for r in self.records],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvaluationRun:
        """Instantiate an EvaluationRun from a dictionary."""
        raw_recs = data.get("records", [])
        return cls(
            run_id=str(data.get("run_id", "")),
            timestamp=str(data.get("timestamp", "")),
            document_id=str(data.get("document_id", "")),
            document_filename=str(data.get("document_filename", "")),
            query_text=str(data.get("query_text", "")),
            query_signature=str(data.get("query_signature", "")),
            query_intent=str(data.get("query_intent", "")),
            retrieval_config=str(data.get("retrieval_config", "")),
            records=[EvaluationRecord.from_dict(r) for r in raw_recs],
        )


class EvaluationStore:
    """Thread-safe persistent local storage for retrieval evaluation results."""

    def __init__(self, storage_dir: Optional[Union[str, Path]] = None) -> None:
        self.storage_dir = Path(storage_dir or "data/evaluation")
        self.storage_file = self.storage_dir / "evaluations.json"
        self._lock = threading.Lock()
        self._ensure_storage()

    def _ensure_storage(self) -> None:
        """Ensure storage directory exists."""
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        if not self.storage_file.exists():
            with self._lock:
                self._save_runs_locked([])

    def compute_signature(
        self, document_id: str, query_text: str, chunk_ids: list[str]
    ) -> str:
        """Compute a deterministic hash signature for a query run to prevent duplicates."""
        norm_q = query_text.strip().lower()
        key = f"{document_id}::{norm_q}::{'|'.join(chunk_ids)}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]

    def _save_runs_locked(self, runs: list[EvaluationRun]) -> None:
        """Persist evaluation runs atomically to disk."""
        data = {
            "version": "1.0",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "runs": [r.to_dict() for r in runs],
        }
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=str(self.storage_dir), prefix="eval_", suffix=".tmp"
        )
        try:
            with os.fdopen(tmp_fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, str(self.storage_file))
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    def _load_runs_locked(self) -> list[EvaluationRun]:
        """Load evaluation runs from disk."""
        if not self.storage_file.exists():
            return []
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_runs = data.get("runs", [])
            return [EvaluationRun.from_dict(r) for r in raw_runs]
        except Exception as exc:
            logger.error("Failed to load evaluations from %s: %s", self.storage_file, exc)
            return []

    def get_all_runs(self) -> list[EvaluationRun]:
        """Return all saved evaluation runs (thread-safe)."""
        with self._lock:
            return self._load_runs_locked()

    def get_run(self, run_id: str) -> Optional[EvaluationRun]:
        """Get a single run by run_id."""
        with self._lock:
            runs = self._load_runs_locked()
            for r in runs:
                if r.run_id == run_id:
                    return r
            return None

    def has_run_signature(self, signature: str) -> bool:
        """Check if an evaluation run with the given signature already exists."""
        with self._lock:
            runs = self._load_runs_locked()
            return any(r.query_signature == signature for r in runs)

    def add_run(
        self,
        document_id: str,
        document_filename: str,
        query_text: str,
        passages: list[RetrievedPassage],
        retrieval_config: str = "voyage-4-large, 1024-dim, section-aware",
        query_intent: Optional[str] = None,
    ) -> tuple[EvaluationRun, bool]:
        """Add an evaluation run with its retrieved passages.

        Returns:
            (EvaluationRun, is_new): where is_new is False if an identical run
            already existed in storage (preventing duplicates).
        """
        if not query_text or not query_text.strip() or not passages:
            raise ValueError("Query text and retrieved passages must not be empty.")

        with self._lock:
            runs = self._load_runs_locked()
            chunk_ids = [p.chunk_id for p in passages]
            signature = self.compute_signature(document_id, query_text, chunk_ids)

            # Check for existing run with identical signature
            for existing in runs:
                if existing.query_signature == signature:
                    logger.info("Evaluation run already exists for signature %s", signature)
                    return existing, False

            # Create new run
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            run_id = f"eval_{now_dt.strftime('%Y%m%d_%H%M%S')}_{signature[:8]}"

            detected_intent = query_intent or (passages[0].query_intent if passages else "")

            records: list[EvaluationRecord] = []
            for rank_idx, p in enumerate(passages, start=1):
                rec_id = f"{run_id}_p{rank_idx:02d}"

                pages_str = ""
                if p.page_numbers:
                    pages_str = ", ".join(str(pg) for pg in p.page_numbers)
                elif p.page_no is not None:
                    pages_str = str(p.page_no)

                rec = EvaluationRecord(
                    run_id=run_id,
                    record_id=rec_id,
                    timestamp=now_iso,
                    document_id=document_id,
                    document_filename=document_filename,
                    query_text=query_text.strip(),
                    query_intent=detected_intent or p.query_intent or "",
                    rank=rank_idx,
                    chunk_id=p.chunk_id,
                    passage_text=p.text,  # Complete text preserved
                    section_heading=p.section_heading or "",
                    section_type=p.section_type or "",
                    page_numbers=pages_str,
                    raw_similarity=p.raw_similarity,
                    ranking_score=p.similarity_score,
                    relevance_label=None,
                    retrieval_config=retrieval_config,
                )
                records.append(rec)

            new_run = EvaluationRun(
                run_id=run_id,
                timestamp=now_iso,
                document_id=document_id,
                document_filename=document_filename,
                query_text=query_text.strip(),
                query_signature=signature,
                query_intent=detected_intent or "",
                retrieval_config=retrieval_config,
                records=records,
            )

            # Prepend so latest runs appear first
            runs.insert(0, new_run)
            self._save_runs_locked(runs)
            return new_run, True

    def update_record_label(
        self, run_id: str, record_id: str, label: Optional[int]
    ) -> bool:
        """Update the relevance label (0, 1, 2, or None) for a specific record."""
        valid_label = parse_relevance_label(label) if label is not None else None
        with self._lock:
            runs = self._load_runs_locked()
            updated = False
            for run in runs:
                if run.run_id == run_id:
                    for rec in run.records:
                        if rec.record_id == record_id:
                            rec.relevance_label = valid_label
                            updated = True
                            break
                    if updated:
                        break
            if updated:
                self._save_runs_locked(runs)
            return updated

    def remove_run(self, run_id: str) -> bool:
        """Remove a single evaluation run by run_id."""
        with self._lock:
            runs = self._load_runs_locked()
            init_len = len(runs)
            runs = [r for r in runs if r.run_id != run_id]
            if len(runs) < init_len:
                self._save_runs_locked(runs)
                return True
            return False

    def clear_all(self) -> None:
        """Delete all evaluation runs."""
        with self._lock:
            self._save_runs_locked([])

    def export_to_csv(self) -> str:
        """Export all evaluation records as a CSV string with standard headers."""
        with self._lock:
            runs = self._load_runs_locked()
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for run in runs:
                for rec in run.records:
                    writer.writerow(rec.to_csv_row())
            return output.getvalue()

    def import_from_csv(self, csv_content: str) -> tuple[int, int]:
        """Import or update records from a CSV string.

        Safely matches records by `record_id` and updates `relevance_label`.
        If new records are present, reconstructs their evaluation runs.

        Returns:
            (updated_labels_count, new_records_count)
        """
        if not csv_content or not csv_content.strip():
            return 0, 0

        reader = csv.DictReader(io.StringIO(csv_content))
        with self._lock:
            runs = self._load_runs_locked()
            runs_by_id: dict[str, EvaluationRun] = {r.run_id: r for r in runs}
            records_by_id: dict[str, EvaluationRecord] = {}
            for r in runs:
                for rec in r.records:
                    records_by_id[rec.record_id] = rec

            updated_count = 0
            new_records_count = 0

            for row in reader:
                rec_id = row.get("record_id", "").strip()
                run_id = row.get("run_id", "").strip()
                label = parse_relevance_label(row.get("relevance_label"))

                if rec_id and rec_id in records_by_id:
                    # Update label if changed
                    existing_rec = records_by_id[rec_id]
                    if existing_rec.relevance_label != label:
                        existing_rec.relevance_label = label
                        updated_count += 1
                elif run_id and rec_id:
                    # New record from CSV
                    new_rec = EvaluationRecord.from_dict(row)
                    if run_id in runs_by_id:
                        runs_by_id[run_id].records.append(new_rec)
                    else:
                        new_run = EvaluationRun(
                            run_id=run_id,
                            timestamp=new_rec.timestamp,
                            document_id=new_rec.document_id,
                            document_filename=new_rec.document_filename,
                            query_text=new_rec.query_text,
                            query_signature=f"csv_import_{run_id}",
                            query_intent=new_rec.query_intent,
                            retrieval_config=new_rec.retrieval_config,
                            records=[new_rec],
                        )
                        runs.append(new_run)
                        runs_by_id[run_id] = new_run
                    records_by_id[rec_id] = new_rec
                    new_records_count += 1

            if updated_count > 0 or new_records_count > 0:
                self._save_runs_locked(runs)

            return updated_count, new_records_count
