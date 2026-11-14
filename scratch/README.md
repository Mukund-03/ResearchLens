# Research scratch tooling

These scripts retain local parser, chunking and evaluation experiments. The supported application runs through React, FastAPI and the durable Supabase ingestion worker.

`evaluation_after_chunking_fix.csv` preserves 20 historical evaluation rows, including their original questions, passages, provenance and scores. Its embedding label is `retired-baseline`; these scores are not measurements of the current Jina model and must not be presented as current retrieval acceptance results.

`run_evaluation_pipeline.py` now uses Jina `jina-embeddings-v5-text-small` at 1024 dimensions. It contains a local PDF path and makes embedding requests when explicitly run; it is excluded from the offline cleanup checks. Review its input and output paths before a new experiment.
