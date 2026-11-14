"""Offline correctness checks for this provisional benchmark, using no providers."""
from __future__ import annotations

import math
import unittest
from copy import deepcopy
from common import BASE, file_hash, read_json, write_new
from generate_dataset import generate
from metrics import aggregate, per_question, percentile
from run_baseline import validate_bindings


class MetricTests(unittest.TestCase):
    def test_hand_calculated_graded_metrics_and_short_precision(self) -> None:
        q = {"relevance_groups": [{"group_id": "a", "chunk_ids": ["a", "alias"], "grade": 2},
                                   {"group_id": "b", "chunk_ids": ["b"], "grade": 1}]}
        ranking = [{"chunk_id": "x"}, {"chunk_id": "alias"}, {"chunk_id": "b"}]
        got = per_question(q, ranking)
        self.assertEqual(got["recall@5"], 1)
        self.assertEqual(got["hit_rate@5"], 1)
        self.assertEqual(got["precision@5"], .4)
        self.assertEqual(got["mrr@20"], .5)
        expected = (3 / math.log2(3) + 1 / math.log2(4)) / (3 + 1 / math.log2(3))
        self.assertAlmostEqual(got["ndcg@5"], expected)
        self.assertEqual(per_question(q, [])["mrr@20"], 0)

    def test_production_duplicate_alias_credited_once(self) -> None:
        q = {"relevance_groups": [{"group_id": "g", "chunk_ids": ["seed", "duplicate"], "grade": 2}]}
        ranked = [{"chunk_id": "unlabeled_exact_copy", "metadata": {"duplicate_chunk_ids": ["seed"]}},
                  {"chunk_id": "duplicate"}]
        metrics = per_question(q, ranked)
        self.assertEqual(metrics["recall@5"], 1)
        self.assertEqual(metrics["precision@5"], .2)
        self.assertEqual(metrics["ndcg@5"], 1)
        with self.assertRaises(ValueError):
            per_question(q, [{"chunk_id": "seed"}, {"chunk_id": "seed"}])

    def test_p95_interpolation(self) -> None:
        self.assertAlmostEqual(percentile([1., 2., 3., 4.], .95), 3.85)


class FrozenCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = read_json(BASE / "dataset.json")
        cls.manifest = read_json(BASE / "corpus_manifest.json")
        cls.baseline = read_json(BASE / "baseline.json")
        cls.run_path = BASE / cls.baseline["run_directory"]

    def test_questions_and_labels_reproduce_before_any_retrieval(self) -> None:
        rebuilt = generate()
        self.assertEqual(rebuilt["questions"], self.dataset["questions"])
        self.assertEqual(len(rebuilt["questions"]), 36)
        self.assertTrue(all(not q["generation"]["human_verified"] and not q["generation"]["retrieval_used_for_labeling"] for q in rebuilt["questions"]))

    def test_binding_and_evidence_mismatch_fails(self) -> None:
        broken = deepcopy(self.dataset)
        broken["questions"][0]["revision_id"] = "superseded-revision"
        with self.assertRaises(ValueError):
            validate_bindings(broken, self.manifest)
        broken = deepcopy(self.dataset)
        broken["questions"][0]["evidence"][0]["passage"] = "fabricated evidence"
        with self.assertRaises(ValueError):
            validate_bindings(broken, self.manifest)

    def test_metrics_recompute_and_artifacts_are_unchanged(self) -> None:
        results = read_json(self.run_path / "ranked_results.json")
        self.assertEqual(aggregate(self.dataset, results), read_json(self.run_path / "metrics.json"))
        with self.assertRaises(ValueError):
            aggregate(self.dataset, results[:-1])
        artifact_path = self.run_path / "artifact_manifest.json"
        self.assertEqual(file_hash(artifact_path), self.baseline["artifact_manifest_sha256"])
        for name, digest in read_json(artifact_path)["files"].items():
            self.assertEqual(file_hash(self.run_path / name), digest)
        self.assertEqual(file_hash(BASE / "query_embeddings.json"), read_json(self.run_path / "execution.json")["query_embedding_sha256"])

    def test_output_refuses_overwrite_and_paths_outside_benchmark(self) -> None:
        path = BASE / "baseline.json"
        before = file_hash(path)
        with self.assertRaises(FileExistsError):
            write_new(path, {"overwrite": True})
        self.assertEqual(file_hash(path), before)
        with self.assertRaises(ValueError):
            write_new(BASE.parent / "forbidden_benchmark_output.json", {})


if __name__ == "__main__":
    unittest.main()
