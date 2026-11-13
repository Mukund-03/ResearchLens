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
import re
from typing import Any, Optional, Union

from src.models import RetrievedPassage, TextChunk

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
    "origin",
    "expected_chunk_id",
    "revision_id",
]


def spreadsheet_cell(value: Any) -> Any:
    """Formula-safe export, separate from canonical unmodified machine CSV."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r", "\n")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def validated_csv_rows(content: str) -> list[dict[str, str]]:
    if len(content.encode("utf-8")) > 1_000_000:
        raise ValueError("CSV exceeds 1 MB")
    if not content.strip():
        return []
    try:
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
        fields = reader.fieldnames
        if not fields or len(fields) != len(set(fields)) or not {"record_id", "relevance_label"}.issubset(fields) or set(fields) - set(CSV_FIELDNAMES):
            raise ValueError("Invalid CSV columns")
        rows = []
        seen = set()
        for row in reader:
            if len(rows) >= 5000:
                raise ValueError("CSV row limit exceeded")
            if None in row or any(v is None or len(v) > 32000 or "\x00" in v for v in row.values()):
                raise ValueError("CSV row or field is malformed or too long")
            key = row["record_id"]
            if not key or key in seen:
                raise ValueError("Missing or duplicate CSV record identity")
            seen.add(key)
            if row['relevance_label'].strip() not in ('', '0', '1', '2'):
                raise ValueError('Invalid CSV relevance label')
            parse_relevance_label(row["relevance_label"])
            rows.append(row)
        return rows
    except csv.Error:
        raise ValueError("Malformed evaluation CSV") from None


def validate_csv_reference(row: dict, record: EvaluationRecord) -> None:
    """CSV is a label synchronization boundary, never an authority for research references."""
    for key in ("run_id", "document_id", "revision_id", "chunk_id", "expected_chunk_id"):
        if key in row and row[key] != (getattr(record, key) or ""):
            raise ValueError("CSV evaluation reference mismatch")


def parse_relevance_label(val: Any) -> Optional[int]:
    """Parse relevance label into canonical Optional[int] (0, 1, 2, or None)."""
    if val is None:
        return None
    val_str = str(val).strip()
    if val_str in ("", "None", "null", "nan", "-", "Unlabeled"):
        return None
    if type(val) is bool or val_str not in ("0", "1", "2", "0.0", "1.0", "2.0"):
        raise ValueError("Relevance label must be 0, 1, 2 or unlabeled")
    return int(float(val_str))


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
    origin: str = "manual"  # "manual" vs "synthetic_draft"
    expected_chunk_id: Optional[str] = None  # For synthetic evaluation cases
    revision_id: str = ""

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
            "cosine_similarity": self.raw_similarity,
            "ranking_score": self.ranking_score,
            "score": self.ranking_score,
            "relevance_label": self.relevance_label,
            "retrieval_config": self.retrieval_config or "",
            "origin": self.origin or "manual",
            "expected_chunk_id": self.expected_chunk_id or "",
            "revision_id": self.revision_id,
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

        rank_val = data.get("rank")
        if isinstance(rank_val, str) and re.fullmatch(r"[1-9][0-9]*", rank_val.strip()):
            rank_int = int(rank_val.strip())
        elif type(rank_val) is int and rank_val > 0:
            rank_int = rank_val
        else:
            raise ValueError("Evaluation rank must be a positive integer")

        score_val = data.get("ranking_score", 0.0)
        try:
            score_float = float(score_val)
        except (ValueError, TypeError):
            score_float = 0.0

        exp_chunk = data.get("expected_chunk_id")
        exp_chunk_str = str(exp_chunk).strip() if exp_chunk is not None and str(exp_chunk).strip() != "" else None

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
            origin=str(data.get("origin", "manual")),
            expected_chunk_id=exp_chunk_str,
            revision_id=str(data.get("revision_id") or ""),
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
            "origin": self.origin or "manual",
            "expected_chunk_id": self.expected_chunk_id or "",
            "revision_id": self.revision_id,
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
    origin: str = "manual"  # "manual" vs "synthetic_draft"
    expected_chunk_id: Optional[str] = None  # Expected chunk ID when auto-generated
    revision_id: str = ""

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
            "origin": self.origin or "manual",
            "expected_chunk_id": self.expected_chunk_id or "",
            "revision_id": self.revision_id,
            "records": [r.to_dict() for r in self.records],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvaluationRun:
        """Instantiate an EvaluationRun from a dictionary."""
        raw_recs = data.get("records", [])
        exp_chunk = data.get("expected_chunk_id")
        exp_chunk_str = str(exp_chunk).strip() if exp_chunk is not None and str(exp_chunk).strip() != "" else None
        return cls(
            run_id=str(data.get("run_id", "")),
            timestamp=str(data.get("timestamp", "")),
            document_id=str(data.get("document_id", "")),
            document_filename=str(data.get("document_filename", "")),
            query_text=str(data.get("query_text", "")),
            query_signature=str(data.get("query_signature", "")),
            query_intent=str(data.get("query_intent", "")),
            retrieval_config=str(data.get("retrieval_config", "")),
            origin=str(data.get("origin", "manual")),
            expected_chunk_id=exp_chunk_str,
            records=[EvaluationRecord.from_dict(r) for r in raw_recs],
            revision_id=str(data.get("revision_id") or ""),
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
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data,dict) or not isinstance(data.get('runs'),list):
                raise ValueError('Invalid evaluation store')
            raw_runs = data['runs']
            if any(not isinstance(r,dict) or not {'run_id','query_text','records'}.issubset(r) or not isinstance(r['records'],list) for r in raw_runs):
                raise ValueError('Invalid evaluation records')
            return [EvaluationRun.from_dict(r) for r in raw_runs]
        except Exception as exc:
            from src.observability import TelemetryStoreError
            logger.error('Evaluation persistence unavailable or corrupt')
            raise TelemetryStoreError() from None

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
        retrieval_config: str = "jina-embeddings-v5-text-small, 1024-dim, section-aware",
        query_intent: Optional[str] = None,
        origin: str = "manual",
        expected_chunk_id: Optional[str] = None,
    ) -> tuple[EvaluationRun, bool]:
        """Add an evaluation run with its retrieved passages.

        Returns:
            (EvaluationRun, is_new): where is_new is False if an identical run
            already existed in storage (preventing duplicates).
        """
        if not query_text or not query_text.strip() or not passages:
            raise ValueError("Query text and retrieved passages must not be empty.")
        if len(query_text) > 4000 or len(passages) > 50 or len({p.chunk_id for p in passages}) != len(passages):
            raise ValueError("Evaluation query, count or chunk identity is invalid")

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
                    origin=origin or "manual",
                    expected_chunk_id=expected_chunk_id,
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
                origin=origin or "manual",
                expected_chunk_id=expected_chunk_id,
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

    def update_record_label_direct(self, record_id: str, label: Optional[int]) -> bool:
        """Update the relevance label finding the record across all runs by record_id."""
        valid_label = parse_relevance_label(label) if label is not None else None
        with self._lock:
            runs = self._load_runs_locked()
            updated = False
            for run in runs:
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

    def remove_draft_runs(self, document_id: Optional[str] = None) -> int:
        """Remove all synthetic draft evaluation runs (optionally filtered by document_id)."""
        with self._lock:
            runs = self._load_runs_locked()
            init_len = len(runs)
            if document_id:
                runs = [r for r in runs if not (r.origin == "synthetic_draft" and r.document_id == document_id)]
            else:
                runs = [r for r in runs if r.origin != "synthetic_draft"]
            removed = init_len - len(runs)
            if removed > 0:
                self._save_runs_locked(runs)
            return removed

    def clear_all(self) -> None:
        """Delete all evaluation runs."""
        with self._lock:
            self._save_runs_locked([])

    def export_to_csv(self, spreadsheet_safe: bool = False) -> str:
        """Export all evaluation records as a CSV string with standard headers."""
        with self._lock:
            runs = self._load_runs_locked()
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=CSV_FIELDNAMES)
            writer.writeheader()
            for run in runs:
                for rec in run.records:
                    row = rec.to_csv_row()
                    writer.writerow({k: spreadsheet_cell(v) for k, v in row.items()} if spreadsheet_safe else row)
            return output.getvalue()

    def import_from_csv(self, csv_content: str) -> tuple[int, int]:
        """Import or update records from a CSV string.

        Safely matches records by `record_id` and updates `relevance_label`.
        Unknown records are rejected before any labels are persisted.

        Returns:
            (updated_labels_count, new_records_count)
        """
        if not csv_content or not csv_content.strip():
            return 0, 0

        rows = validated_csv_rows(csv_content)
        with self._lock:
            runs = self._load_runs_locked()
            records_by_id: dict[str, EvaluationRecord] = {}
            for r in runs:
                for rec in r.records:
                    records_by_id[rec.record_id] = rec

            updated_count = 0
            new_records_count = 0

            for row in rows:
                rec_id = row.get("record_id", "").strip()
                label = parse_relevance_label(row.get("relevance_label"))

                if rec_id and rec_id in records_by_id:
                    # Update label if changed
                    existing_rec = records_by_id[rec_id]
                    validate_csv_reference(row, existing_rec)
                    if existing_rec.relevance_label != label:
                        existing_rec.relevance_label = label
                        updated_count += 1
                else:
                    raise ValueError("CSV can only label existing evaluation records; create runs through validated retrieval")

            if updated_count > 0 or new_records_count > 0:
                self._save_runs_locked(runs)

            return updated_count, new_records_count


@dataclass
class DraftEvaluationCase:
    """A draft evaluation test case automatically generated from an indexed research chunk."""

    document_id: str
    document_filename: str
    expected_chunk_id: str
    query_text: str
    query_intent: str
    section_heading: str
    section_type: str
    page_numbers: str
    seed_passage_text: str
    generation_method: str = "section_grounded_local_heuristic"


def generate_draft_evaluation_dataset(
    chunks: list[TextChunk],
    document_id: str,
    document_filename: str,
    max_cases: int = 10,
) -> list[DraftEvaluationCase]:
    """Generate a draft evaluation dataset from already indexed research paper chunks.

    Generates queries grounded in actual section headings, key noun phrases, and
    scientific content without calling any external APIs or incurring cost.

    Each case is explicitly marked with origin="synthetic_draft" and retains
    `expected_chunk_id` for empirical top-k retrieval evaluation.
    """
    if not chunks:
        return []

    from src.retrieval import classify_section_type, SectionType

    cases: list[DraftEvaluationCase] = []
    seen_queries: set[str] = set()

    # Skip reference lists, headers, and very short boilerplate chunks
    filtered_chunks: list[TextChunk] = []
    for c in chunks:
        sec_type = classify_section_type(c.section_heading, c.text)
        # Avoid references and very short fragments
        if sec_type == SectionType.REFERENCES:
            continue
        cleaned = c.text.strip()
        if len(cleaned) < 120:
            continue
        # Avoid pure author/affiliation blocks
        if re.search(r"\b(author[s']?|department of|university|faculty|college of)\b", cleaned[:150], re.IGNORECASE):
            continue
        filtered_chunks.append(c)

    for chunk in filtered_chunks:
        if len(cases) >= max_cases:
            break

        sec_heading = (chunk.section_heading or "").strip()
        sec_type = classify_section_type(chunk.section_heading, chunk.text)
        text = chunk.text.strip()

        # Clean section heading for query phrasing
        # E.g. "III. METHODOLOGY AND HARDWARE SETUP" -> "METHODOLOGY AND HARDWARE SETUP"
        cleaned_heading = re.sub(r"^(\d+\.|\b[IVXLCDM]+\.|\b[A-Z]\.)\s*", "", sec_heading, flags=re.IGNORECASE).strip()

        pages_str = ", ".join(str(p) for p in chunk.page_numbers) if chunk.page_numbers else (str(chunk.page_no) if chunk.page_no else "")

        # Extract sentences from the chunk
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 30]

        query = ""
        intent = "general"

        if sec_type == SectionType.ABSTRACT:
            query = "What is the primary contribution and objective of this research paper?"
            intent = "overview"

        elif sec_type == SectionType.CONCLUSION:
            query = "What are the main findings and conclusions presented by the authors?"
            intent = "overview"

        elif sec_type == SectionType.RESULTS:
            # Look for specific measurement, experiment or findings
            if cleaned_heading and len(cleaned_heading) > 4 and not re.match(r"^(results?|experiments?)$", cleaned_heading, re.IGNORECASE):
                query = f"What were the experimental results and findings regarding {cleaned_heading}?"
            else:
                query = "What performance metrics and evaluation results were observed?"
            intent = "results"

        elif sec_type == SectionType.LIMITATIONS:
            query = "What limitations, challenges, or future scope does the paper identify?"
            intent = "limitations"

        elif sec_type == SectionType.METHODOLOGY:
            # Use specific component/methodology heading if informative
            if cleaned_heading and len(cleaned_heading) > 4 and not re.match(r"^(methodology|system model|methods?)$", cleaned_heading, re.IGNORECASE):
                query = f"How is {cleaned_heading} designed or implemented in the proposed system?"
            else:
                # Find an active verb or sentence subject
                first_sent = sentences[0] if sentences else ""
                match = re.search(r"\b(proposed|utilizes?|employs?|consists of|uses?|implements?)\s+([A-Za-z0-9_\-\s]{10,40})\b", first_sent, re.IGNORECASE)
                if match:
                    subject = match.group(2).strip().rstrip(".,")
                    query = f"How does the system implement {subject}?"
                else:
                    query = "How is the proposed approach designed and implemented?"
            intent = "methodology"

        elif sec_type == SectionType.INTRODUCTION:
            # Look for problem statement or motivation
            query = "What problem or background motivation does this study address?"
            intent = "overview"

        else:
            # Section type OTHER, but informative heading
            if cleaned_heading and len(cleaned_heading) > 4:
                query = f"What does the paper explain about {cleaned_heading}?"
                intent = "general"
            elif sentences:
                # Extract first meaningful subject
                first_sent = sentences[0]
                match = re.search(r"\b([A-Z][a-z]+(?:\s+[a-z]+){1,3})\s+(is|are|was|were|can be|has been)\b", first_sent)
                if match:
                    topic = match.group(1)
                    query = f"What role does {topic} play in the study?"
                    intent = "general"

        if not query or query in seen_queries:
            continue

        seen_queries.add(query)
        cases.append(
            DraftEvaluationCase(
                document_id=document_id,
                document_filename=document_filename,
                expected_chunk_id=chunk.chunk_id,
                query_text=query,
                query_intent=intent,
                section_heading=sec_heading,
                section_type=sec_type.value if hasattr(sec_type, "value") else str(sec_type),
                page_numbers=pages_str,
                seed_passage_text=text,
                generation_method="section_grounded_local_heuristic",
            )
        )

    return cases
