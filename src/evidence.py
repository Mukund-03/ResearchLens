"""Deterministic evidence selection. Scores are rankings, never support probabilities."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import json
import math
import re
from typing import Sequence
from src.models import RetrievedPassage

MAX_QUESTION_CHARS = 4000
MAX_PARTS = 4


def _separated_question_parts(question: str) -> list[str]:
    """Split top-level separators while preserving formulas and quotations."""
    parts: list[str] = []
    stack: list[str] = []
    quote: str | None = None
    escaped = False
    start = 0
    brackets = {"(": ")", "[": "]", "{": "}"}
    quotes = {'"': '"', "'": "'", "“": "”", "‘": "’"}
    for index, char in enumerate(question):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if quote:
            if char == quote:
                quote = None
            continue
        if char in quotes:
            # Apostrophes and primes within words/numbers are not quotations.
            if char == "'" and index and question[index - 1].isalnum():
                continue
            quote = quotes[char]
        elif char in brackets:
            stack.append(brackets[char])
        elif char in brackets.values():
            if not stack or stack.pop() != char:
                return [question]
        elif not stack and (char == ";" or char == "?" and index + 1 < len(question) and question[index + 1].isspace()):
            end = index if char == ";" else index + 1
            if part := question[start:end].strip():
                parts.append(part)
            start = index + 1
    if stack or quote:
        return [question]
    if part := question[start:].strip():
        parts.append(part)
    return parts


def question_parts(question: str) -> list[str]:
    """Only explicit lists/separated questions; ambiguous prose keeps single retrieval."""
    question = question.strip()
    if not question or len(question) > MAX_QUESTION_CHARS:
        raise ValueError("Question must contain 1–4000 characters")
    numbered = re.split(r"(?:^|\n|\s)(?:\d{1,2}[.)])\s+", question)
    bulleted = re.split(r"(?:^|\n)\s*[-*]\s+", question)
    if len(numbered) >= 3 and not numbered[0].strip():
        parts = [p.strip() for p in numbered[1:] if p.strip()]
    elif len(bulleted) >= 3 and not bulleted[0].strip():
        parts = [p.strip() for p in bulleted[1:] if p.strip()]
    elif ";" in question or question.count("?") > 1:
        parts = _separated_question_parts(question)
    else:
        # A closed, explicit complexity/limitations list; not a free decomposition.
        match = re.fullmatch(r"(Explain|Describe|Compare)\s+(.+?)\s+(time complexity),\s*(space complexity),?\s+and\s+(limitations)\.?", question, re.I)
        parts = [f"{match[1]} {match[2]} {match[i]}" for i in (3, 4, 5)] if match else [question]
    return parts if 2 <= len(parts) <= MAX_PARTS else [question]


def diverse_passages(passages: Sequence[RetrievedPassage], limit: int) -> list[RetrievedPassage]:
    """Exact identity/content only. Punctuation, numbers, units and conditions stay intact."""
    result: list[RetrievedPassage] = []
    ids: dict[str, RetrievedPassage] = {}
    texts: dict[tuple[str, str, str], int] = {}
    document = passages[0].document_id if passages else None
    for p in passages:
        if p.document_id != document:
            raise ValueError("Evidence crosses document binding")
        if p.chunk_id in ids:
            if p.text != ids[p.chunk_id].text:
                raise ValueError("Conflicting duplicate evidence identity")
            continue
        ids[p.chunk_id] = p
        key = (p.document_id, p.section_heading or "", p.text.strip())
        if key in texts:
            index = texts[key]
            existing = result[index]
            result[index] = replace(existing, metadata={**existing.metadata,
                "part_ids": sorted(set(existing.metadata.get("part_ids", []) + p.metadata.get("part_ids", []))),
                "duplicate_chunk_ids": list(dict.fromkeys(existing.metadata.get("duplicate_chunk_ids", []) + [p.chunk_id]))[:32]})
            continue
        if len(result) < limit:
            texts[key] = len(result)
            result.append(p)
    return result


def usable_for_synthesis(p: RetrievedPassage) -> bool:
    for value in (p.similarity_score, p.raw_similarity, p.ranking_score):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid evidence score")
    if not -1.000001 <= p.raw_similarity <= 1.000001:
        raise ValueError("Invalid cosine similarity")
    # Nonpositive dot product is a structural no-signal gate, not calibrated relevance.
    return bool(p.text.strip()) and p.raw_similarity > 0 and not p.metadata.get("quarantined", False)


def possible_conflicts(passages: Sequence[RetrievedPassage]) -> list[dict]:
    """Flag matching condition/metric templates with differing measured values only.

    Units and all surrounding text remain part of the key. These are review hints,
    not scientific contradiction judgments or numerical verification (G23).
    """
    groups: dict[str, list[RetrievedPassage]] = {}
    pattern = r"(?<![\w.])-?\d+(?:\.\d+)?(?=\s*(?:%|ms\b|seconds?\b|MB/s\b|kg\b|cm\b))"
    for p in passages:
        key = re.sub(pattern, "<measurement>", p.text)
        if key != p.text:
            groups.setdefault(key, []).append(p)
    return [{"code": "possible_measurement_disagreement", "chunk_ids": [p.chunk_id for p in group]}
            for group in groups.values() if len({p.text for p in group}) > 1][:20]


def evidence_records(passages: Sequence[RetrievedPassage]) -> list[dict]:
    return [{"evidence_id": i, "citation_marker": f"[{i}]", "chunk_id": p.chunk_id,
             "document_id": p.document_id, "pages": p.page_numbers or [p.page_no],
             "section": p.section_heading, "text": p.text,
             "part_ids": p.metadata.get("part_ids", []),
             "injection_risk": p.metadata.get("injection_risk", "unassessed")}
            for i, p in enumerate(passages, 1)]


@dataclass
class EvidencePlan:
    passages: list[RetrievedPassage]
    parts: list[dict] = field(default_factory=list)
    excluded_ids: list[str] = field(default_factory=list)
    diagnostic_passages: list[RetrievedPassage] = field(default_factory=list)
    retrieval_diagnostics: dict = field(default_factory=dict)

    def diagnostics(self) -> dict:
        result = {"parts": self.parts, "excluded_chunk_ids": self.excluded_ids,
                "sufficiency": "uncalibrated", "possible_conflicts": possible_conflicts(self.passages)}
        if self.retrieval_diagnostics:
            result["retrieval"] = self.retrieval_diagnostics
        return result


def plan_evidence(question: str, results: Sequence[Sequence[RetrievedPassage]], limit: int) -> EvidencePlan:
    parts = question_parts(question)
    if len(results) != len(parts):
        raise ValueError("Multipart retrieval count mismatch")
    by_id: dict[str, RetrievedPassage] = {}
    ordered: list[RetrievedPassage] = []
    excluded: list[str] = []
    statuses: list[dict] = []
    candidates: list[list[RetrievedPassage]] = []
    for i, (part, passages) in enumerate(zip(parts, results), 1):
        accepted = []
        for p in passages:
            if usable_for_synthesis(p):
                accepted.append(p)
                existing = by_id.get(p.chunk_id)
                if existing and existing.text != p.text:
                    raise ValueError("Multipart evidence identity mismatch")
                if existing:
                    existing.metadata["part_ids"] = sorted(set(existing.metadata["part_ids"] + [i]))
                else:
                    by_id[p.chunk_id] = replace(p, metadata={**p.metadata, "part_ids": [i]})
            else:
                excluded.append(p.chunk_id)
        candidates.append(accepted)
        statuses.append({"part_id": i, "question": part, "status": "unassessed" if accepted else "no_evidence",
                         "support": "not_judged", "chunk_ids": []})
    # Round-robin priority protects identifiable parts; order within each list stays unchanged.
    for position in range(max((len(c) for c in candidates), default=0)):
        for group in candidates:
            if position < len(group):
                ordered.append(by_id[group[position].chunk_id])
    selected = diverse_passages(ordered, limit)
    for status in statuses:
        status["chunk_ids"] = [p.chunk_id for p in selected if status["part_id"] in p.metadata["part_ids"]]
        if status["status"] == "unassessed" and not status["chunk_ids"]:
            status["status"] = "budget_excluded"
    diagnostic = diverse_passages([p for group in results for p in group if not p.metadata.get("quarantined", False)], limit)
    return EvidencePlan(selected, statuses, list(dict.fromkeys(excluded)), diagnostic)


def serialized_prompt(question: str, passages: Sequence[RetrievedPassage], parts: Sequence[dict] = ()) -> str:
    return json.dumps({"question": question, "question_parts": list(parts),
                       "evidence": evidence_records(passages)}, ensure_ascii=True, allow_nan=False)


def budget_evidence(question: str, plan: EvidencePlan, system: str, output_tokens: int,
                    context_tokens: int = 16384) -> tuple[EvidencePlan, str, int]:
    """Use UTF-8 byte count as a conservative token upper bound, with message reserve.

    Drop whole records. Never remove characters, captions, units or qualifiers.
    """
    question_parts(question)  # enforce the direct-service question boundary too
    kept = list(plan.passages)
    statuses = [dict(p) for p in plan.parts]
    removed: list[str] = []
    competing_groups = {chunk_id: set(hint["chunk_ids"])
                        for hint in possible_conflicts(kept) for chunk_id in hint["chunk_ids"]}

    def preserves_part_coverage(passage: RetrievedPassage) -> bool:
        group = competing_groups.get(passage.chunk_id, {passage.chunk_id})
        removed_parts = {part for p in kept if p.chunk_id in group for part in p.metadata.get("part_ids", [])}
        retained_parts = {part for p in kept if p.chunk_id not in group for part in p.metadata.get("part_ids", [])}
        return removed_parts.issubset(retained_parts)

    while True:
        for status in statuses:
            status["chunk_ids"] = [p.chunk_id for p in kept if status["part_id"] in p.metadata.get("part_ids", [])]
            if status["status"] == "unassessed" and not status["chunk_ids"]:
                status["status"] = "budget_excluded"
        prompt = serialized_prompt(question, kept, statuses)
        estimate = len(system.encode("utf-8")) + len(prompt.encode("utf-8")) + 256
        if estimate + output_tokens <= context_tokens:
            return EvidencePlan(kept, statuses, plan.excluded_ids + removed, plan.diagnostic_passages,
                                plan.retrieval_diagnostics), prompt, estimate
        if not kept:
            raise ValueError("Question and instructions exceed prompt budget")
        # Prefer redundant coverage. Competing measurements are one budget unit:
        # retain all of them or withhold the group, rather than imply a consensus.
        index = next((i for i in range(len(kept)-1, -1, -1)
                      if preserves_part_coverage(kept[i])), len(kept)-1)
        group = competing_groups.get(kept[index].chunk_id, {kept[index].chunk_id})
        removed.extend(p.chunk_id for p in kept if p.chunk_id in group)
        kept = [p for p in kept if p.chunk_id not in group]
