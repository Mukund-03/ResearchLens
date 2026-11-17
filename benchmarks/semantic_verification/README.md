# Optional claim support experiment (G22/G23)

This is isolated evaluation tooling. The API never imports or runs it. It uses the existing Groq `openai/gpt-oss-20b` client, bounded transport, completion validation, deadlines and retry policy. Only explicitly cited evidence is submitted. Verdicts cannot change source pages, citations, answers or persisted documents. No new provider or model is installed.

The 24 hand-authored controlled cases cover supported, partial, contradicted and unsupported claims; numerical arithmetic, units, population, causal language, conditions and binding to cited evidence. Every label has an inspected rationale, but **human review is pending**. These are neither real answer outputs nor a held-out scientific benchmark. The original 36-question hybrid benchmark and dense baseline are unchanged.

Review `dataset.json` against the rubric in `REVIEW.md`. Record reviewer/date and corrections in a new dataset version; retain this original. Do not train/tune on results and then report them as held-out quality. JSON schema and citation tests establish transport correctness, not semantic accuracy.

From the repository root:

```powershell
.venv/Scripts/python.exe -B benchmarks/semantic_verification/run_experiment.py
.venv/Scripts/python.exe -B -m unittest tests.test_semantic_verification
# Existing Groq credentials only; 24 sequential calls, up to one retry per case.
.venv/Scripts/python.exe -B benchmarks/semantic_verification/run_experiment.py --live
```

The default only validates data and calls no provider. `--live` takes roughly four minutes plus slow calls/backoff, limits pacing to six cases/minute, and creates an exclusive timestamped `runs/` folder. Failures are retained as failures, not silently excluded. Prices can be supplied with `--input-price-per-million` and `--output-price-per-million` using current operator-confirmed USD rates; without them, monetary cost is unknown. Reported tokens exclude unrecoverable usage on failed/retried attempts. Cost is an estimate, not invoice spend. No question/document content is logged; local datasets/results still need private handling.

Metrics include the full four-way confusion matrix, classification accuracy, false acceptance among partial/contradicted/unsupported claims, false rejection among supported claims (including transport failures), extra mean/p95 verification latency, tokens and estimated cost. A structurally valid citation-only control accepts all these claim records by construction; it is not a comparison of two generated-answer pipelines. A small synthetic set cannot establish calibrated answerability or general factuality.

Current decision: **keep verification offline**. Live semantic metrics were not collected in this session because automatic approval review could not execute the provider command. No evidence supports introducing selective synchronous verification yet. Human review and repeated evaluation on actual claim/citation outputs are recommended research work, safe to defer for the private beta.
