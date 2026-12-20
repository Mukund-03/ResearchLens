# ResearchLens ingestion regression - 2026-11-13

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

The exact failure was **`ValueError: Persisted chunk parity mismatch`**, raised by `Worker._ingest` at the strict comparison of persisted chunks with chunks reconstructed from the persisted document. Both actual source PDFs reproduce it offline. It is corrected locally and regression-tested; neither live document has been retried or published by this work.

## Evidence and reproduction

The supplied logs are the primary evidence: initial PDF downloads and all asset uploads succeeded, followed by asset downloads and a stage 3 validation failure. Retries downloaded existing assets without another PDF download or upload. This indicates persisted-checkpoint recovery, not repeated parsing on every retry.

Read-only owner-scoped inspection confirmed the affected documents were failed after three attempts. The Sensors PDF was downloaded once for offline reproduction and verified against its stored SHA-256. The matching mental-health PDF already existed locally and its complete SHA-256 matched the cloud record. Both ran through the actual isolated, offline Docling parser. No Jina or Groq requests were made.

| Source PDF | Document ID | Pages / chunks / assets | Extracted tables | Type-only chunk differences |
| --- | --- | --- | --- | --- |
| `sensors-23-03919.pdf` | `d3c56a63-b1bb-400b-954f-2fbb83bebc53` | 21 / 91 / 24 | Six; `elem_0071` has duplicate headers and 9 x 4 cells | 475 |
| `Mental_Health_and_Well-Being_in_the_Modern_Era_A_C.pdf` | `63b38e90-3b89-4903-98d8-67b2eb74d9bf` | 16 / 74 / 17 | None | 152 |

Every difference was a persisted **list** versus a reconstructed **tuple** at `metadata.source_locations.<element_id>[...].charspan`. Document hashes matched, and canonical JSON chunk digests matched. Repeating the actual unmodified worker checkpoint path with these real parser outputs and mocked database/Storage reproduced the precise ValueError for both papers, before any embedding request.

The restricted API role intentionally cannot read unfinished revision contents outside the leased worker path. No RLS rules or leases were changed to obtain them. Reproduction used the verified source PDFs and actual Docling outputs, with simulated PostgreSQL JSON checkpoints; it does not claim inspection of the full live building revisions or hosted READY.

## Root cause and stage meaning

`ProvenanceInfo.charspan` is a tuple internally. Its old `to_dict()` returned that tuple. The parser subprocess JSON and PostgreSQL JSONB necessarily stored arrays/lists. `decode_document()` correctly rebuilt domain tuples, and Phase 3 chunking reused `ProvenanceInfo.to_dict()` to create chunk source locations. The worker then compared the Python dictionaries directly, treating identical spans as unequal solely because their container types differed.

The original exception was at `src/cloud/worker.py:110` before this change. The operation is now identified as `validate_checkpoint_chunk_parity`.

| Stage | Operation |
| --- | --- |
| 1 | Initial checkpoint lookup and source download when no checkpoint exists |
| 2 | Docling parsing, chunking, serialization and pre-persistence validation |
| 3 | Document checkpoint persistence, assets, recovery, document/chunk validation and parity |
| 4 | Jina embeddings, only for chunks missing vectors, then vector checkpoints |
| 5 | Final validation and publication as READY |

Initial post-persistence failures retained stage 3. On retry the old worker initialized stage 1 and never updated it before checkpoint validation. The same parity failure therefore appeared at stage 1. Recovery now reports stage 3 and its actual name/operation.

The failure belongs to Phase 3 checkpoint provenance comparison. The preceding cleanup did not modify the chunker/worker/codec or executable parser/model logic. Provider cleanup cannot explain a failure reproducible without an embedding call.

## Duplicate-column warning

The warning was a **separate defect, not this ingestion blocker**. The mental-health paper fails identically without any extracted tables. Cloud tables already stored all cells positionally, including duplicate headers; the warning came from the domain/API serializer and historical hash representation, which used label-keyed row dictionaries.

Actual domain/API and cloud serialization now preserve every ordered cell. `ordered-v2` cloud table payloads include explicit column/index axes, names and multi-level flags. Missing cells remain blank at their original positions; duplicate, repeated and blank labels are retained. Original captions, units, source IDs, Markdown and page/bounding-box provenance remain unchanged.

Changing table hash material in place would invalidate immutable revisions. New parses therefore record `ordered-tables-v2` as their content hash policy in the existing runtime fingerprint and cover every cell. Unmarked checkpoints retain their exact original `legacy-v1` hashes. Legacy label-keyed material is used only to reproduce those old hashes, never to return or persist tables. Both old and new cloud cell formats remain readable. Missing-asset recovery validates a reparse using the stored hash policy before restoring matching assets. No database schema migration is necessary.

## Changes

| File | Change |
| --- | --- |
| `src/models.py` | Canonical span lists; complete table rows/axes; versioned document hash compatibility |
| `src/table_serialization.py` (new) | Ordered table encoding/decoding, duplicate/multi-level axes, blank normalization, explicit historical hash material |
| `src/cloud/codec.py` | Read both table formats and select the immutable revision's content hash policy |
| `src/cloud/parse_job.py` | Include the parser's hash policy in its output |
| `src/cloud/worker.py` | Retain the hash policy, validate legacy asset recovery, correct recovery stages and log safe operation/checkpoint context |
| `src/observability.py` | Controlled exception messages, source functions, safe OS/HTTP error codes and bounded checkpoint counts |
| `tests/test_ingestion_regression.py` (new) | 30 ingestion, table and diagnostic regressions |
| `tests/test_cloud_persistence.py`, `tests/test_phase3.py` | Explicit current/legacy hash policy in existing fixtures |
| `ARCHITECTURE.md`, `DECISIONS.md`, `PROGRESS.md` | Current behavior, immutable compatibility and verification milestone |

No files were deleted for this ingestion correction. Dependency manifests, environment examples, frontend source, Docling configuration, Jina model/tasks/quotas, Groq, retrieval/generation code, pgvector/Supabase, authentication/RLS and lifecycle SQL remain unchanged. Earlier uncommitted cleanup changes are preserved. No new dependency was installed.

Worker failure events include stage name/number, error code/class, controlled message, operation/source function, job/document/revision IDs, retry count and checkpoint/asset/vector counts. Arbitrary exception bodies are withheld because credential redaction alone cannot remove extracted PDF text. End users retain `analysis_failed`; raw stack traces are not exposed.

## Verification

- Full backend: **394 run, 393 passed, one Linux kernel isolation test skipped on Windows**. The disposable loopback PostgreSQL/RLS/lifecycle tests ran and passed; their existing fixture substitutes the unavailable pgvector type/norm and does not connect to production database URLs.
- New regressions cover duplicate/repeated/blank column labels, multi-level headers and missing levels, empty cells, ordered round trips, mixed numeric cells, original split-table data, every-cell new hashes, exact span parity, initial READY, failed ingestion retry, existing/missing assets, legacy hashes/chunk policies, partial vectors, immutable source recovery, invalid documents/provenance and safe logging.
- Real paper payloads with fake database, Storage and embeddings: **both initial-ingestion and checkpoint-retry cases reach READY**. The Sensors retry checks 24 existing assets and the mental-health retry 17; each performs **zero reparses and zero uploads**. Original content hashes and existing revision IDs remain unchanged.
- Frontend tests: **43 passed**, including structured reader/table rendering. Explicit TypeScript checking and production build passed. Lint passed with **30 pre-existing warnings**; the existing production bundle-size warning remains.
- `git diff --check`: passed.

Backend temporary-directory tests and Node subprocess checks required execution outside the Windows sandbox. Those sandbox failures were rerun successfully; no runtime dependency or project setting was changed to work around them.

Safe reproduction summaries and the frozen local Docling payloads remain in ignored `.cache/ingestion-regression/`. The summaries record counts/types/hashes, not extracted text. The raw local payloads are private reproduction data and should not be pasted into public logs.

## Safe live retry procedure

1. Review the uncommitted changes, then restart the FastAPI process and worker using this code so both understand the table/hash format. No deployment or restart was performed here.
2. Sign in as the document owner. In **Library**, use **Retry** on the existing Sensors entry. After it reaches READY, retry the existing mental-health entry. Restarting a worker alone does not requeue records already failed after three attempts. The existing owner-authenticated endpoint is `POST /api/documents/{document_id}/retry` and returns HTTP 202.
3. Verify the new `ingestion_checkpoint_loaded` event reports `checkpoint=existing`, stage 3 and the original revision. With intact assets, expect asset verification without another PDF download or asset upload. Stage 4 generates only missing Jina vectors, followed by `ingestion_finished ... stage=5 outcome=ready`.
4. Confirm the existing revisions become active: Sensors **`03ce980f-950e-428d-8d83-7f5cbebba2d1`**, mental-health **`2ed7ef71-b359-46e6-ab74-721b714b0702`**. Inspect the existing document reader, tables and figures after READY. If validation fails, retain the records/assets and inspect the new sanitized failure event before further retries.

For an operator's read-only SQL Editor verification, this query returns metadata/counts only:

```sql
select d.id as document_id, d.ingestion_status,
       d.progress_stage, d.progress_stage_name, d.active_revision_id,
       r.id as revision_id, r.state as revision_state,
       r.embedding_model, r.embedding_dimensions, r.total_chunks,
       count(c.chunk_id) as persisted_chunks,
       count(c.embedding) as persisted_vectors
from researchlens.documents d
left join researchlens.document_revisions r
  on r.document_id = d.id
 and r.id in ('03ce980f-950e-428d-8d83-7f5cbebba2d1'::uuid,
              '2ed7ef71-b359-46e6-ab74-721b714b0702'::uuid)
left join researchlens.document_chunks c on c.revision_id = r.id
where d.id in ('d3c56a63-b1bb-400b-954f-2fbb83bebc53'::uuid,
               '63b38e90-3b89-4903-98d8-67b2eb74d9bf'::uuid)
group by d.id, r.id;
```

Successful live verification requires both document/revision states to be READY, the existing revision active, and vector/chunk counts to agree with `total_chunks` at 1024 dimensions using `jina-embeddings-v5-text-small`. This query does not change data. Live retries will use the configured Jina service for missing vectors; all verification performed during this correction used fake embeddings and made no paid provider calls.

No documents, revisions or Storage assets were deleted. No production database migration, live retry, commit, push or deployment was performed.
