"""Offline semantic experiment contracts; mocks do not establish semantic accuracy."""
from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from src.generation import GenerationService, GenerationValidationError
from src.semantic_verification import LABELS, experiment_metrics, parse_verdict, validate_case, verify_claim
from types import SimpleNamespace as NS


def completion(content: str, finish: str = 'stop') -> NS:
    return NS(choices=[NS(index=0, message=NS(content=content, tool_calls=None, function_call=None), finish_reason=finish)], usage=None)


class TestSemanticExperiment(unittest.TestCase):
    def setUp(self) -> None:
        self.cases = json.loads((Path(__file__).resolve().parents[1] / 'benchmarks/semantic_verification/dataset.json').read_text())['cases']

    def test_dataset_labels_and_required_failure_modes(self) -> None:
        self.assertEqual(len(self.cases), 24)
        self.assertEqual({c['expected'] for c in self.cases}, LABELS)
        self.assertEqual({c['category'] for c in self.cases}, {'numerical', 'unit', 'population', 'causal', 'qualification', 'citation_binding'})
        for case in self.cases:
            validate_case(case)
            self.assertTrue(case['rationale'])

    def test_verifier_receives_only_actual_cited_evidence_and_no_labels(self) -> None:
        client = MagicMock()
        response = completion('{"label":"partial","issues":[]}')
        response.usage = NS(prompt_tokens=100, completion_tokens=20, total_tokens=120)
        client.chat.completions.create.return_value = response
        case = next(c for c in self.cases if c['id'] == 'B02')
        result = verify_claim(case, GenerationService(client=client))
        self.assertEqual(result['label'], 'partial')
        data = json.loads(client.chat.completions.create.call_args.kwargs['messages'][1]['content'])
        self.assertEqual(data['cited_evidence'], [{'evidence_id': 1, 'text': case['evidence'][0]}])
        self.assertNotIn('expected', data)
        self.assertNotIn('rationale', data)

    def test_malformed_empty_truncated_or_unbound_verification_fails(self) -> None:
        for text in ('', '{}', '[]', '{"label":"supported","issues":[],"confidence":1}',
                     '{"label":"supported","label":"unsupported","issues":[]}',
                     '{"label":"supported","issues":["invented"]}', '{"label":[],"issues":[]}'):
            with self.assertRaises(GenerationValidationError):
                parse_verdict(text)
        client = MagicMock()
        client.chat.completions.create.return_value = completion('{"label":"supported","issues":[]}', 'length')
        with self.assertRaises(GenerationValidationError):
            verify_claim(self.cases[0], GenerationService(client=client))
        for ids in ([0], [True], [2], [1, 1]):
            with self.assertRaises(ValueError):
                verify_claim({**self.cases[0], 'citation_ids': ids}, GenerationService(client=client))

    def test_false_acceptance_rejection_accuracy_latency_and_cost(self) -> None:
        cases = self.cases[:4]
        results = [{'label': 'partial', 'latency_ms': 10, 'usage': {'prompt_tokens': 100, 'completion_tokens': 20}},
                   {'label': 'supported', 'latency_ms': 20}, {'label': 'contradicted', 'latency_ms': 30},
                   {'code': 'failed', 'latency_ms': 40}]
        result = experiment_metrics(cases, results, 1, 2)
        self.assertEqual(result['false_acceptance']['rate'], 1 / 3)
        self.assertEqual(result['false_rejection']['rate'], 1)
        self.assertEqual(result['support_classification_accuracy'], .25)
        self.assertEqual(result['additional_latency_ms_mean'], 25)
        self.assertEqual(result['additional_latency_ms_p95'], 40)
        self.assertAlmostEqual(result['additional_cost_usd_estimate'], .00014)
        self.assertEqual(result['confusion_matrix']['unsupported']['failed'], 1)

