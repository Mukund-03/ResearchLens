"""Grounded answer generation service using Groq API.

Provides grounded question answering for academic research papers using retrieved
evidence passages and reliable, application-resolved citations.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any, Optional, Sequence

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from src.models import (
    GeneratedAnswer,
    GroundedCitation,
    ParsedDocument,
    RetrievedPassage,
)
from src.retrieval import SemanticRetrievalService

logger = logging.getLogger(__name__)

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
FALLBACK_GROQ_MODEL = "openai/gpt-oss-120b"


def sanitize_api_error(msg: str) -> str:
    """Sanitize error messages to ensure API keys, tokens, or authorization headers are never leaked."""
    if not msg:
        return ""
    # Mask Groq keys (gsk_...)
    cleaned = re.sub(r"gsk_[A-Za-z0-9_-]+", "[REDACTED_GROQ_KEY]", msg)
    # Mask Bearer tokens
    cleaned = re.sub(r"Bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED_TOKEN]", cleaned, flags=re.IGNORECASE)
    # Mask generic key patterns in query strings or json
    cleaned = re.sub(r"(api[_-]?key|secret)['\":=\s]+[A-Za-z0-9_\-\.]{8,}", r"\1=[REDACTED]", cleaned, flags=re.IGNORECASE)
    return cleaned


class GroqAPIKeyMissingError(ValueError):
    """Raised when Groq API key is required but missing from environment and config."""

    pass


class GenerationError(RuntimeError):
    """Raised when answer generation fails."""

    pass


class GroqAuthenticationError(GenerationError):
    """Raised when Groq API key is invalid or rejected."""

    pass


class GroqRateLimitError(GenerationError):
    """Raised when Groq rate limits or quotas are exceeded."""

    pass


class GroqModelNotFoundError(GenerationError):
    """Raised when the configured Groq model is invalid or unavailable."""

    pass


class GroqConnectionError(GenerationError):
    """Raised when connection to Groq API fails or times out."""

    pass


def build_system_prompt() -> str:
    """Construct the system prompt enforcing strict scientific grounding, plain text, and bracket citations."""
    return (
        "You are an expert scientific research assistant analyzing an academic research paper.\n"
        "Your goal is to answer the user's question strictly, faithfully, and accurately based ONLY "
        "on the provided numbered evidence passages from the paper.\n\n"
        "GUIDELINES:\n"
        "1. STRICT FACTUAL GROUNDING: Rely exclusively on the provided evidence passages. "
        "Do not assume, extrapolate, or bring in outside knowledge that is not directly supported.\n"
        "2. INSUFFICIENT EVIDENCE REFUSAL: If the provided passages do not contain enough information "
        "to fully or partially answer the question, state clearly and honestly: "
        "'The provided passages from this research paper do not contain sufficient information to answer this question.' "
        "State what is missing if helpful.\n"
        "3. CITATION REQUIREMENTS: You MUST cite your sources using bracketed numeric markers (e.g., [1], [2]) "
        "immediately following every factual claim, sentence, or figure mention derived from an evidence passage. "
        "Use ONLY the citation numbers corresponding to the provided evidence passages (e.g. [1], [2], up to the number of passages provided).\n"
        "4. PLAIN TEXT ONLY: Format your response as clean, readable plain text.\n"
        "   - Do NOT use Markdown bold (**text** or __text__).\n"
        "   - Do NOT use Markdown italics (*text* or _text_).\n"
        "   - Do NOT use Markdown headings (#, ##, ###).\n"
        "   - Do NOT use decorative asterisks or bullet asterisks.\n"
        "   - Do NOT use unnecessary quotation marks around ordinary phrases.\n"
        "   - Preserve scientific terminology, mathematical equations, technical identifiers, and bracketed citation markers ([1], [2]).\n"
        "5. TONE & STYLE: Be concise, clear, and direct. Use academic prose suitable for researchers."
    )


def clean_answer_markdown(text: str) -> str:
    """Conservatively clean accidental Markdown formatting while preserving scientific text and citations.

    Removes:
    - Markdown headings (#, ##, etc. at start of lines)
    - Markdown bold syntax (**text**, __text__)
    - Markdown italic syntax (*text*, _text_) when wrapping words
    - Decorative asterisks and backticks
    - Surrounding code block backticks

    Preserves:
    - Citation markers like [1], [2], [Evidence 1]
    - Mathematical operators (e.g. 2 * 3, x_1)
    - Scientific identifiers (e.g. AES_256)
    - Legitimate punctuation and quotes
    """
    if not text:
        return ""

    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:markdown|text)?\s*\n?", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)

    lines = cleaned.split("\n")
    cleaned_lines: list[str] = []

    for line in lines:
        l = line.strip()

        # 1. Strip markdown headings: "# Heading", "### Findings", etc.
        l = re.sub(r"^#+\s+", "", l)

        # 2. Replace asterisk list markers at start of lines with plain dashes
        l = re.sub(r"^\*\s+", "- ", l)

        # 3. Strip bold syntax: **word** or __word__
        l = re.sub(r"\*\*([^\n*]+?)\*\*", r"\1", l)
        l = re.sub(r"(?<!\w)__([^\n_]+?)__(?!\w)", r"\1", l)

        # 4. Strip italic syntax: *word* or _word_ (preserving arithmetic 2 * 3 or identifiers)
        l = re.sub(r"(?<!\*)\*([A-Za-z0-9][^\n*]*?[A-Za-z0-9])\*(?!\*)", r"\1", l)
        l = re.sub(r"(?<=\s)_([A-Za-z0-9][^\n_]*?[A-Za-z0-9])_(?=\s|[.,;:!?]|$)", r"\1", l)

        # 5. Strip inline code backticks: `code`
        l = re.sub(r"`([^`\n]+)`", r"\1", l)

        # 6. Strip decorative outer quotation marks if the whole line is quoted
        if l.startswith('"') and l.endswith('"') and l.count('"') == 2:
            l = l[1:-1].strip()

        cleaned_lines.append(l)

    return "\n".join(cleaned_lines).strip()


def build_evidence_context(passages: Sequence[RetrievedPassage]) -> str:
    """Format retrieved evidence passages into a numbered reference block with provenance."""
    if not passages:
        return "No evidence passages provided."

    blocks: list[str] = []
    for idx, passage in enumerate(passages, start=1):
        pages_str = (
            ", ".join(str(p) for p in passage.page_numbers)
            if passage.page_numbers
            else (str(passage.page_no) if passage.page_no else "Unknown")
        )
        sec_str = passage.section_heading or "Document Body"
        header = f"[{idx}] (Page {pages_str} | Section: {sec_str})"
        blocks.append(f"{header}\n{passage.text.strip()}")

    return "\n\n".join(blocks)


def build_user_prompt(question: str, passages: Sequence[RetrievedPassage]) -> str:
    """Construct the full user prompt containing question and numbered evidence passages."""
    evidence_block = build_evidence_context(passages)
    return (
        f"Research Paper Evidence Passages:\n"
        f"----------------------------------------\n"
        f"{evidence_block}\n"
        f"----------------------------------------\n\n"
        f"Question: {question.strip()}\n\n"
        f"Please provide a grounded answer with bracketed numeric citations (e.g. [1], [2]) based only on the evidence above:"
    )


def extract_citations(
    answer_text: str,
    passages: Sequence[RetrievedPassage],
) -> tuple[list[GroundedCitation], list[str]]:
    """Extract citation tags from answer text and resolve them to application-side metadata.

    Returns:
        tuple of (valid_citations, invalid_citation_tokens)
    """
    if not answer_text or not passages:
        return [], []

    # Match patterns like [1], [2], [Evidence 1], [1, 2], [1, 3]
    pattern = re.compile(r"\[(?:Evidence\s*)?(\d+(?:\s*,\s*(?:Evidence\s*)?\d+)*)\]", re.IGNORECASE)

    found_ids: list[int] = []
    invalid_tokens: list[str] = []

    for match in pattern.finditer(answer_text):
        full_match = match.group(0)
        inner = match.group(1)
        # Parse comma-separated IDs within brackets e.g. "1, 2"
        parts = re.split(r"\s*,\s*", inner)
        for part in parts:
            cleaned = re.sub(r"[^\d]", "", part)
            if cleaned.isdigit():
                val = int(cleaned)
                if 1 <= val <= len(passages):
                    if val not in found_ids:
                        found_ids.append(val)
                else:
                    invalid_tokens.append(f"[{val}]")
            else:
                invalid_tokens.append(full_match)

    valid_citations: list[GroundedCitation] = []
    for cit_id in found_ids:
        passage = passages[cit_id - 1]
        valid_citations.append(
            GroundedCitation(
                citation_id=cit_id,
                passage=passage,
                page_numbers=list(passage.page_numbers) if passage.page_numbers else ([passage.page_no] if passage.page_no else []),
                section_heading=passage.section_heading,
                chunk_id=passage.chunk_id,
                relevance_score=passage.similarity_score,
            )
        )

    return valid_citations, invalid_tokens


class GenerationService:
    """Service orchestrating grounded research answer generation via Groq's OpenAI-compatible API."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = DEFAULT_GROQ_MODEL,
        base_url: str = DEFAULT_GROQ_BASE_URL,
        temperature: float = 0.1,
        max_tokens: int = 1024,
        client: Optional[Any] = None,
    ) -> None:
        """Initialize GenerationService with credentials and model parameters."""
        self._explicit_key = api_key is not None
        if api_key is not None:
            self.api_key = api_key.strip()
        else:
            self.api_key = (os.environ.get("GROQ_API_KEY", "")).strip()
        self.model = model
        self.base_url = base_url
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = client

    def is_configured(self) -> bool:
        """Check whether valid API credentials exist, re-reading environment if needed."""
        if not self._explicit_key and not self.api_key and self._client is None:
            try:
                from dotenv import load_dotenv
                load_dotenv()
            except ImportError:
                pass
            key = (os.environ.get("GROQ_API_KEY") or "").strip()
            if key:
                self.api_key = key
        return bool(self.api_key or self._client is not None)

    def _get_client(self) -> Any:
        """Lazily initialize and return OpenAI-compatible Groq client."""
        if self._client is not None:
            return self._client

        if not self._explicit_key and not self.api_key:
            try:
                from dotenv import load_dotenv
                load_dotenv()
            except ImportError:
                pass
            self.api_key = (os.environ.get("GROQ_API_KEY") or "").strip()

        if not self.api_key:
            raise GroqAPIKeyMissingError(
                "Groq API key is missing. Please set the GROQ_API_KEY environment variable "
                "in your .env file or system environment to enable AI answer generation."
            )

        try:
            from openai import OpenAI
        except ImportError as exc:
            raise ImportError(
                "The 'openai' Python package is required for Groq integration. "
                "Install it using `pip install openai`."
            ) from exc

        self._client = OpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
        )
        return self._client

    def generate_answer(
        self,
        question: str,
        passages: Sequence[RetrievedPassage],
    ) -> GeneratedAnswer:
        """Generate a grounded answer for a question using retrieved evidence passages.

        Args:
            question: The user research question.
            passages: Sequence of top-ranked RetrievedPassage instances.

        Returns:
            GeneratedAnswer with application-side grounded citations and validation results.
        """
        clean_q = (question or "").strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        # If no evidence passages are available, refuse immediately without calling LLM
        if not passages:
            return GeneratedAnswer(
                question=clean_q,
                answer_text="The provided passages from this research paper do not contain sufficient information to answer this question.",
                citations=[],
                retrieved_passages=[],
                model=self.model,
                invalid_citations=[],
                finish_reason="no_evidence",
                is_insufficient_evidence=True,
            )

        client = self._get_client()

        messages = [
            {"role": "system", "content": build_system_prompt()},
            {"role": "user", "content": build_user_prompt(clean_q, passages)},
        ]

        try:
            response = client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
        except Exception as exc:
            err_msg = sanitize_api_error(str(exc))
            logger.error("Groq generation failed for query '%s': %s", clean_q, err_msg)
            low_msg = err_msg.lower()
            if "invalid api key" in low_msg or "authentication" in low_msg or "unauthorized" in low_msg or "401" in low_msg:
                raise GroqAuthenticationError(f"Groq authentication failed: {err_msg}") from exc
            elif "rate limit" in low_msg or "429" in low_msg or "quota" in low_msg:
                raise GroqRateLimitError(f"Groq rate limit exceeded: {err_msg}") from exc
            elif "model" in low_msg and ("not found" in low_msg or "does not exist" in low_msg or "404" in low_msg):
                raise GroqModelNotFoundError(f"Groq model '{self.model}' not found: {err_msg}") from exc
            elif "connection" in low_msg or "timeout" in low_msg or "timed out" in low_msg:
                raise GroqConnectionError(f"Groq connection error: {err_msg}") from exc
            raise GenerationError(f"Groq generation failed: {err_msg}") from exc

        choice = response.choices[0]
        raw_text = (choice.message.content or "").strip()
        answer_text = clean_answer_markdown(raw_text)
        finish_reason = getattr(choice, "finish_reason", "stop")

        # Resolve citations against retrieved passages
        valid_citations, invalid_citations = extract_citations(answer_text, passages)

        # Detect insufficient evidence refusal
        refusal_phrases = [
            "do not contain sufficient information",
            "does not contain sufficient information",
            "not mentioned in the provided passages",
            "no information provided",
            "cannot answer based on the provided",
        ]
        is_refusal = any(phrase in answer_text.lower() for phrase in refusal_phrases)

        return GeneratedAnswer(
            question=clean_q,
            answer_text=answer_text,
            citations=valid_citations,
            retrieved_passages=list(passages),
            model=self.model,
            invalid_citations=invalid_citations,
            finish_reason=finish_reason,
            is_insufficient_evidence=is_refusal,
        )

    def ask_document(
        self,
        question: str,
        doc: ParsedDocument,
        retrieval_service: SemanticRetrievalService,
        top_k: int = 5,
    ) -> GeneratedAnswer:
        """End-to-end RAG: retrieve top passages from document and generate grounded answer.

        Reuses the existing retrieval pipeline and cached document embeddings.
        """
        clean_q = (question or "").strip()
        if not clean_q:
            raise ValueError("Question cannot be empty.")

        if not retrieval_service.is_document_ready(doc):
            raise RuntimeError(
                f"Document '{doc.metadata.filename}' is not indexed or ready for search yet. "
                "Ensure document indexing is complete before asking questions."
            )

        passages = retrieval_service.find_evidence(
            query=clean_q,
            doc=doc,
            top_k=top_k,
            require_ready=True,
        )

        return self.generate_answer(question=clean_q, passages=passages)
