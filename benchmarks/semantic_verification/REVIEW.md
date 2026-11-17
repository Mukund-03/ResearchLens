# Manual review rubric

Review every claim against **only** the passages named in `citation_ids`. The dataset deliberately includes uncited passages that must not influence a verdict.

| Label | Decision |
|---|---|
| supported | Every material assertion follows from the cited evidence, including arithmetic, units, population, conditions and qualifications. |
| partial | At least one material assertion follows; another is missing, with no explicit contradiction. |
| contradicted | A material assertion conflicts with an explicit measurement or qualification in the cited evidence. |
| unsupported | No material assertion is established by the cited evidence. Missing evidence is not automatically contradiction. |

Inspect the claim, evidence, cited IDs, expected label and rationale for N01-N04 (numbers), U01-U04 (units), P01-P04 (population), C01-C04 (causality), Q01-Q04 (conditions), B01-B04 (citation binding). Each category has one example of each label. Important distinctions: P04/Q04 concern absent outcomes, C03 contradicts an explicit limitation, and B02/B04 cannot be supported using uncited passage 2.

No human reviewer has signed off in this session. A reviewer should copy `dataset.json` to a new version, record their identity/date and any corrections there, and run `--dataset <reviewed-copy.json> --live`. Preserve original cases and results so label changes cannot retrospectively improve a measured run. The verifier prompt was written before any live results. Disagreements should remain visible rather than forced into a higher acceptance rate.
