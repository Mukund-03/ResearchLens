import os
import sys
import csv
from datetime import datetime, timezone
from pathlib import Path

# Ensure project root is on sys.path
sys.path.insert(0, ".")

from src.parser import DoclingParser
from src.chunker import LayoutAwareChunker
from src.embeddings import JinaEmbeddingService
from src.storage import LocalVectorStore
from src.retrieval import SemanticRetrievalService, SemanticRetriever
from src.evaluation import EvaluationRecord, EvaluationRun, CSV_FIELDNAMES

pdf_path = r"C:\Users\ASUS\.gemini\antigravity-ide\brain\1f17e277-ac34-4271-aebc-8a7978de7232\.user_uploaded\media_1792414403138.pdf"
doc_filename = "ReasearchPaper2doc.pdf"

print("1. Parsing document...")
parser = DoclingParser()
res = parser.parse(pdf_path)
if not res.success or not res.document:
    print("Parsing failed:", res.error_message)
    sys.exit(1)

doc = res.document
doc.metadata.filename = doc_filename

print(f"Parsed {len(doc.elements)} elements across {doc.metadata.num_pages} pages.")

print("2. Chunking document with updated LayoutAwareChunker...")
chunker = LayoutAwareChunker()
chunks = chunker.chunk(doc)
print(f"Generated {len(chunks)} chunks.")
for i, c in enumerate(chunks):
    print(f"  Chunk {i:02d}: {c.chunk_id} p={c.page_numbers} sec={repr(c.section_heading)} len={len(c.text)}")

print("3. Indexing with Jina AI...")
embed_service = JinaEmbeddingService()
vector_store = LocalVectorStore()
retrieval_service = SemanticRetrievalService(
    embedding_service=embed_service,
    vector_store=vector_store,
    chunker=chunker,
)

chunks, vectors = retrieval_service.index_document(doc)
print(f"Indexed {len(chunks)} chunks with {len(vectors)} vectors.")

retriever = SemanticRetriever(embedding_service=embed_service)

queries = [
    ("What limitations or challenges does the paper identify?", "limitations"),
    ("How did the authors implement or evaluate their proposed approach?", "methodology"),
    ("What sensors are used in this research papers?", "general"),
    ("What is the main problem this paper addresses?", "general"),
]

timestamp_str = datetime.now(timezone.utc).isoformat()
run_records = []

print("\n4. Running retrieval queries...")
for q_idx, (q_text, expected_intent) in enumerate(queries, 1):
    run_id = f"eval_after_fix_q{q_idx}_{datetime.now(timezone.utc).strftime('%H%M%S')}"
    passages = retriever.retrieve(
        query=q_text,
        chunks=chunks,
        vectors=vectors,
        top_k=5,
        source_identifier=doc_filename,
    )
    print(f"\n=======================================================")
    print(f"QUERY {q_idx}: {q_text}")
    print(f"=======================================================")
    for rank, p in enumerate(passages, 1):
        rec_id = f"{run_id}_p{rank:02d}"
        page_str = ", ".join(str(pn) for pn in p.page_numbers) if p.page_numbers else str(p.page_no or "")
        rec = EvaluationRecord(
            run_id=run_id,
            record_id=rec_id,
            timestamp=timestamp_str,
            document_id=doc_filename,
            document_filename=doc_filename,
            query_text=q_text,
            query_intent=p.query_intent or expected_intent,
            rank=rank,
            chunk_id=p.chunk_id,
            passage_text=p.text,
            section_heading=p.section_heading or "",
            section_type=p.section_type or "",
            page_numbers=page_str,
            raw_similarity=p.raw_similarity,
            ranking_score=p.ranking_score or p.similarity_score,
            retrieval_config=f"{embed_service.get_model_name()}, {embed_service.get_output_dimension()}-dim, section-aware-v2",
        )
        run_records.append(rec)
        print(f"Rank {rank}: [{p.chunk_id}] (Score: {rec.ranking_score:.4f}, Raw: {rec.raw_similarity:.4f})")
        preview = p.text.replace("\n", " ")[:120]
        safe_preview = preview.encode("ascii", errors="replace").decode("ascii")
        print(f"  Text: {safe_preview}...")

# Export to CSV
out_csv = Path("scratch/evaluation_after_chunking_fix.csv")
out_csv.parent.mkdir(parents=True, exist_ok=True)
with open(out_csv, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES)
    writer.writeheader()
    for r in run_records:
        writer.writerow(r.to_csv_row())

print(f"\nSaved evaluation CSV to: {out_csv.resolve()}")
