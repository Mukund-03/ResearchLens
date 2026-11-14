"""Deterministically bind source-inspected templates to frozen evidence, before retrieval."""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from typing import Any
from common import BASE, file_hash, load_validated_snapshot, read_json, utc_now, write_new
from src.evidence import MAX_QUESTION_CHARS, question_parts


def normalized(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def generate() -> dict[str, Any]:
    specs = read_json(BASE / "question_specs.json")
    manifest = read_json(BASE / "corpus_manifest.json")
    corpus = {}
    for paper in manifest["documents"]:
        path = BASE / paper["snapshot"]
        if file_hash(path) != paper["snapshot_sha256"]:
            raise ValueError("Snapshot changed")
        _, chunks, _ = load_validated_snapshot(path)
        corpus[paper["document_id"]] = chunks
    questions = []
    for spec in specs["questions"]:
        paper = manifest["documents"][spec["paper"]]
        chunks = corpus[paper["document_id"]]
        question = spec["question"].strip()
        if not 0 < len(question) <= MAX_QUESTION_CHARS or question_parts(question) != [question]:
            raise ValueError("Question outside production single-query bounds")
        evidence = []
        labels = {}
        for ref in [dict(spec, grade=2)] + spec.get("context", []):
            chunk = chunks[ref["position"]]
            start = chunk.text.index(ref["anchor"])
            excerpt = chunk.text[start:start + ref["evidence_chars"]]
            if len(excerpt) < 40:
                raise ValueError("Insufficient evidence")
            evidence.append({"chunk_id": chunk.chunk_id, "position": ref["position"],
                "page_no": chunk.page_no, "page_numbers": chunk.page_numbers,
                "section_heading": chunk.section_heading, "element_ids": chunk.element_ids,
                "start_char": start, "end_char": start + len(excerpt), "passage": excerpt,
                "grade": ref["grade"], "status": "provisional_automated"})
            # Additional exact repeated supporting excerpts receive the same provisional grade.
            for other in chunks:
                if normalized(excerpt) in normalized(other.text):
                    labels[other.chunk_id] = max(labels.get(other.chunk_id, 0), ref["grade"])
        groups = {}
        for chunk in chunks:
            if chunk.chunk_id not in labels:
                continue
            # Same identity/content equivalence as production diverse_passages.
            group_key = hashlib.sha256(((chunk.section_heading or "") + "\0" + chunk.text.strip()).encode()).hexdigest()
            group = groups.setdefault(group_key, {"group_id": group_key, "chunk_ids": [], "grade": 0})
            group["chunk_ids"].append(chunk.chunk_id)
            group["grade"] = max(group["grade"], labels[chunk.chunk_id])
        questions.append({"question_id": spec["id"], "question": question,
            "category": spec["category"], "document_id": paper["document_id"],
            "revision_id": paper["revision_id"], "source_filename": paper["filename"],
            "index_key": paper["index_key"], "chunk_manifest_hash": paper["chunk_manifest_hash"],
            "vector_checksum": paper["vector_checksum"], "snapshot_sha256": paper["snapshot_sha256"],
            "relevant_chunk_ids": sorted(labels), "relevance_labels": labels,
            "relevance_groups": list(groups.values()), "evidence": evidence,
            "generation": {"question_method": specs["method"], "label_method":
                "Seed supporting span=2; source-inspected partial context=1; whitespace-normalized exact repeated spans inherit grade. Unlisted chunks are unjudged, scored as 0 only for provisional metrics.",
                "human_verified": False, "gold_complete": False, "retrieval_used_for_labeling": False}})
    if len({q["question_id"] for q in questions}) != len(questions):
        raise ValueError("Duplicate question identity")
    return {"schema_version": 1, "dataset_version": specs["version"], "generated_at": utc_now(),
        "specs_sha256": file_hash(BASE / "question_specs.json"),
        "corpus_manifest_sha256": file_hash(BASE / "corpus_manifest.json"),
        "label_status": "provisional_automated_not_independently_human_verified",
        "category_counts": dict(Counter(q["category"] for q in questions)), "questions": questions}


if __name__ == "__main__":
    dataset = generate()
    write_new(BASE / "dataset.json", dataset)
    print({"questions": len(dataset["questions"]), "categories": dataset["category_counts"]})
