"""Unit tests for retrieval evaluation results persistence and export (src/evaluation.py)."""

from __future__ import annotations

import csv
import io
import tempfile
import unittest

from src.evaluation import (
    CSV_FIELDNAMES,
    DraftEvaluationCase,
    EvaluationRecord,
    EvaluationRun,
    EvaluationStore,
    generate_draft_evaluation_dataset,
    parse_relevance_label,
)
from src.models import RetrievedPassage, TextChunk


class TestEvaluationStore(unittest.TestCase):
    """Test suite for EvaluationStore persistence, duplicate prevention, and CSV handling."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = EvaluationStore(storage_dir=self.temp_dir.name)

        # Create mock passages
        self.passages = [
            RetrievedPassage(
                chunk_id="chunk_001",
                document_id="paper.pdf",
                text="Complete text of passage 1 regarding AES-256.",
                similarity_score=0.85,
                raw_similarity=0.82,
                ranking_score=0.85,
                section_type="abstract",
                query_intent="overview",
                page_no=1,
                page_numbers=[1],
                section_heading="Abstract",
                source_identifier="paper.pdf",
            ),
            RetrievedPassage(
                chunk_id="chunk_002",
                document_id="paper.pdf",
                text="Complete text of passage 2 regarding RSA key exchange.",
                similarity_score=0.78,
                raw_similarity=0.75,
                ranking_score=0.78,
                section_type="methodology",
                query_intent="overview",
                page_no=2,
                page_numbers=[2, 3],
                section_heading="II. METHODOLOGY",
                source_identifier="paper.pdf",
            ),
        ]

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_add_run_and_persistence_across_instances(self) -> None:
        """Runs and individual passage records are persisted and loadable in fresh instances."""
        run, is_new = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="what is this paper about?",
            passages=self.passages,
            retrieval_config="voyage-4-large, 1024-dim",
        )

        self.assertTrue(is_new)
        self.assertEqual(len(run.records), 2)
        self.assertEqual(run.records[0].rank, 1)
        self.assertEqual(run.records[0].passage_text, "Complete text of passage 1 regarding AES-256.")
        self.assertEqual(run.records[0].raw_similarity, 0.82)
        self.assertEqual(run.records[0].ranking_score, 0.85)
        self.assertEqual(run.records[0].relevance_label, None)

        # Open completely fresh store instance on same directory
        store2 = EvaluationStore(storage_dir=self.temp_dir.name)
        loaded_runs = store2.get_all_runs()
        self.assertEqual(len(loaded_runs), 1)
        self.assertEqual(loaded_runs[0].run_id, run.run_id)
        self.assertEqual(len(loaded_runs[0].records), 2)
        self.assertEqual(loaded_runs[0].records[0].record_id, run.records[0].record_id)
        self.assertEqual(loaded_runs[0].records[0].passage_text, run.records[0].passage_text)

    def test_duplicate_prevention(self) -> None:
        """Adding identical query and passages does not create duplicate runs or records."""
        run1, is_new1 = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="what is this paper about?",
            passages=self.passages,
        )
        self.assertTrue(is_new1)

        # Repeat addition with same or differently-cased/padded query
        run2, is_new2 = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="  what is this paper about?  ",
            passages=self.passages,
        )
        self.assertFalse(is_new2)
        self.assertEqual(run1.run_id, run2.run_id)

        # Check total runs in store is still 1
        all_runs = self.store.get_all_runs()
        self.assertEqual(len(all_runs), 1)
        self.assertEqual(len(all_runs[0].records), 2)

    def test_relevance_label_updating_and_preservation(self) -> None:
        """Relevance labels (0, 1, 2) can be updated and persist across restarts."""
        run, _ = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="encryption algorithms",
            passages=self.passages,
        )

        rec0_id = run.records[0].record_id
        rec1_id = run.records[1].record_id

        # Update rec0 to 2 (directly relevant) and rec1 to 0 (irrelevant)
        ok0 = self.store.update_record_label(run.run_id, rec0_id, 2)
        ok1 = self.store.update_record_label(run.run_id, rec1_id, 0)
        self.assertTrue(ok0)
        self.assertTrue(ok1)

        # Reload in new instance
        store2 = EvaluationStore(storage_dir=self.temp_dir.name)
        reloaded = store2.get_all_runs()[0]
        self.assertEqual(reloaded.records[0].relevance_label, 2)
        self.assertEqual(reloaded.records[1].relevance_label, 0)

        # Reset rec0 to None
        self.store.update_record_label(run.run_id, rec0_id, None)
        reloaded2 = EvaluationStore(storage_dir=self.temp_dir.name).get_all_runs()[0]
        self.assertIsNone(reloaded2.records[0].relevance_label)

    def test_csv_export_format_and_complete_text(self) -> None:
        """Exported CSV contains all required headers, complete passage text, and formatted columns."""
        run, _ = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="what is this paper about?",
            passages=self.passages,
        )
        self.store.update_record_label(run.run_id, run.records[0].record_id, 2)

        csv_text = self.store.export_to_csv()
        reader = csv.DictReader(io.StringIO(csv_text))

        self.assertEqual(reader.fieldnames, CSV_FIELDNAMES)
        rows = list(reader)
        self.assertEqual(len(rows), 2)

        row0 = rows[0]
        self.assertEqual(row0["run_id"], run.run_id)
        self.assertEqual(row0["query_text"], "what is this paper about?")
        self.assertEqual(row0["rank"], "1")
        self.assertEqual(row0["chunk_id"], "chunk_001")
        self.assertEqual(row0["passage_text"], "Complete text of passage 1 regarding AES-256.")
        self.assertEqual(row0["relevance_label"], "2")
        self.assertIn("0.82", row0["raw_similarity"])
        self.assertIn("0.85", row0["ranking_score"])

        # Row 1 has no label -> should be empty string
        row1 = rows[1]
        self.assertEqual(row1["relevance_label"], "")

    def test_csv_import_updates_labels(self) -> None:
        """Importing an externally edited CSV safely updates relevance labels."""
        run, _ = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="what is this paper about?",
            passages=self.passages,
        )

        csv_text = self.store.export_to_csv()
        # Simulate user editing the CSV to label row 1 as '1' (partially relevant) and row 0 as '2'
        lines = csv_text.splitlines()
        header = lines[0]
        row0_parts = lines[1].split(",")
        # Instead of naive split which fails on commas, parse with DictReader & Writer
        reader = csv.DictReader(io.StringIO(csv_text))
        rows = list(reader)
        rows[0]["relevance_label"] = "2"
        rows[1]["relevance_label"] = "1"

        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)
        edited_csv = out.getvalue()

        # Import edited CSV
        updated_count, new_count = self.store.import_from_csv(edited_csv)
        self.assertEqual(updated_count, 2)
        self.assertEqual(new_count, 0)

        # Verify labels in storage
        reloaded = self.store.get_all_runs()[0]
        self.assertEqual(reloaded.records[0].relevance_label, 2)
        self.assertEqual(reloaded.records[1].relevance_label, 1)

    def test_missing_optional_metadata(self) -> None:
        """Records with missing section heading, raw similarity, or page numbers handle cleanly."""
        minimal_passage = RetrievedPassage(
            chunk_id="chunk_minimal",
            document_id="doc_minimal.pdf",
            text="Minimal passage text.",
            similarity_score=0.50,
            raw_similarity=None,
            ranking_score=None,
            section_type=None,
            query_intent=None,
            page_no=None,
            page_numbers=[],
            section_heading=None,
        )

        run, is_new = self.store.add_run(
            document_id="doc_minimal.pdf",
            document_filename="doc_minimal.pdf",
            query_text="minimal query",
            passages=[minimal_passage],
        )

        self.assertTrue(is_new)
        rec = run.records[0]
        self.assertEqual(rec.section_heading, "")
        self.assertEqual(rec.section_type, "")
        self.assertEqual(rec.page_numbers, "")
        # RetrievedPassage defaults raw_similarity to similarity_score if omitted
        self.assertEqual(rec.raw_similarity, 0.50)
        self.assertEqual(rec.ranking_score, 0.50)

        # Directly test EvaluationRecord with explicit None raw_similarity
        none_raw_rec = EvaluationRecord.from_dict({
            "run_id": "run_test",
            "record_id": "rec_test",
            "timestamp": "2026-10-19T00:00:00Z",
            "document_id": "doc.pdf",
            "document_filename": "doc.pdf",
            "query_text": "q",
            "rank": 1,
            "chunk_id": "c1",
            "passage_text": "text",
            "raw_similarity": None,
            "ranking_score": 0.5,
        })
        self.assertIsNone(none_raw_rec.raw_similarity)

        # Test CSV export handles it without crashing
        csv_text = self.store.export_to_csv()
        self.assertIn("chunk_minimal", csv_text)


    def test_remove_run_and_clear_all(self) -> None:
        """Individual runs can be removed and clear_all empties the store."""
        run1, _ = self.store.add_run(
            document_id="p1.pdf",
            document_filename="p1.pdf",
            query_text="query 1",
            passages=self.passages,
        )
        other_passages = [
            RetrievedPassage(
                chunk_id="chunk_other",
                document_id="p2.pdf",
                text="Other passage",
                similarity_score=0.9,
            )
        ]
        run2, _ = self.store.add_run(
            document_id="p2.pdf",
            document_filename="p2.pdf",
            query_text="query 2",
            passages=other_passages,
        )

        self.assertEqual(len(self.store.get_all_runs()), 2)

        # Remove run 1
        removed = self.store.remove_run(run1.run_id)
        self.assertTrue(removed)
        remaining = self.store.get_all_runs()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].run_id, run2.run_id)

        # Clear all
        self.store.clear_all()
        self.assertEqual(len(self.store.get_all_runs()), 0)

    def test_parse_relevance_label_helper(self) -> None:
        """parse_relevance_label handles diverse inputs cleanly."""
        self.assertEqual(parse_relevance_label(0), 0)
        self.assertEqual(parse_relevance_label(1), 1)
        self.assertEqual(parse_relevance_label(2), 2)
        self.assertEqual(parse_relevance_label("0"), 0)
        self.assertEqual(parse_relevance_label("1"), 1)
        self.assertEqual(parse_relevance_label("2"), 2)
        self.assertEqual(parse_relevance_label(" 2 "), 2)
        self.assertEqual(parse_relevance_label("2.0"), 2)
        self.assertIsNone(parse_relevance_label(None))
        self.assertIsNone(parse_relevance_label(""))
        self.assertIsNone(parse_relevance_label("nan"))
        self.assertIsNone(parse_relevance_label("invalid"))
        self.assertIsNone(parse_relevance_label(3))
        self.assertIsNone(parse_relevance_label(-1))

    def test_complete_passage_text_with_newlines_and_quotes(self) -> None:
        """Passage text containing quotes, newlines, and commas is preserved exactly in CSV export/import."""
        complex_text = (
            'Line 1 with "quotes", commas, and symbols: [1] <AES & RSA>.\n\n'
            'Line 2: "Security is vital," said the author.\n'
            'Line 3: 99.8% precision; 100% recall.'
        )
        complex_passage = RetrievedPassage(
            chunk_id="chunk_complex",
            document_id="complex.pdf",
            text=complex_text,
            similarity_score=0.91,
            raw_similarity=0.88,
            section_heading='IV. "Discussion & Findings"',
            section_type="results",
        )

        run, _ = self.store.add_run(
            document_id="complex.pdf",
            document_filename="complex.pdf",
            query_text='What about "AES" and, or "RSA"?',
            passages=[complex_passage],
        )

        # Export to CSV
        csv_text = self.store.export_to_csv()

        # Re-import into a new store
        store_target = EvaluationStore(storage_dir=tempfile.mkdtemp())
        up, new_recs = store_target.import_from_csv(csv_text)
        self.assertEqual(new_recs, 1)

        loaded_run = store_target.get_all_runs()[0]
        self.assertEqual(loaded_run.records[0].passage_text, complex_text)
        self.assertEqual(loaded_run.records[0].section_heading, 'IV. "Discussion & Findings"')

    def test_empty_or_whitespace_csv_import_safe(self) -> None:
        """Empty or whitespace CSV content returns (0, 0) safely without error."""
        up, new_recs = self.store.import_from_csv("")
        self.assertEqual((up, new_recs), (0, 0))
        up2, new_recs2 = self.store.import_from_csv("   \n\n  ")
        self.assertEqual((up2, new_recs2), (0, 0))

    def test_empty_query_or_passages_raises_error(self) -> None:
        """Calling add_run with empty query or empty passages raises ValueError."""
        with self.assertRaises(ValueError):
            self.store.add_run("doc.pdf", "doc.pdf", "", self.passages)
        with self.assertRaises(ValueError):
            self.store.add_run("doc.pdf", "doc.pdf", "query", [])

    def test_label_persistence_and_restoration_across_store_restarts(self) -> None:
        """Labels saved to EvaluationStore persist immediately to disk and survive restarts without data loss."""
        run, _ = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="what is this paper about?",
            passages=self.passages,
        )

        rec1_id = run.records[0].record_id
        rec2_id = run.records[1].record_id

        # Update labels in current store
        self.store.update_record_label(run.run_id, rec1_id, 2)
        self.store.update_record_label_direct(rec2_id, 1)

        # Simulate fresh app startup / store instance reading from same storage directory
        fresh_store = EvaluationStore(storage_dir=self.temp_dir.name)
        fresh_runs = fresh_store.get_all_runs()

        self.assertEqual(len(fresh_runs), 1)
        fresh_run = fresh_runs[0]
        self.assertEqual(fresh_run.records[0].relevance_label, 2)
        self.assertEqual(fresh_run.records[1].relevance_label, 1)

        # Verify updating to 0 and None also persists immediately
        fresh_store.update_record_label(fresh_run.run_id, rec1_id, 0)
        third_store = EvaluationStore(storage_dir=self.temp_dir.name)
        self.assertEqual(third_store.get_all_runs()[0].records[0].relevance_label, 0)

    def test_synthetic_draft_run_provenance_and_removal(self) -> None:
        """Synthetic draft runs correctly record origin, expected_chunk_id, and support selective removal."""
        run, is_new = self.store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="How is AES-256 configured?",
            passages=self.passages,
            origin="synthetic_draft",
            expected_chunk_id="chunk_001",
        )
        self.assertTrue(is_new)
        self.assertEqual(run.origin, "synthetic_draft")
        self.assertEqual(run.expected_chunk_id, "chunk_001")
        self.assertEqual(run.records[0].origin, "synthetic_draft")
        self.assertEqual(run.records[0].expected_chunk_id, "chunk_001")

        # Verify persisted to disk and reloadable
        fresh_store = EvaluationStore(storage_dir=self.temp_dir.name)
        loaded = fresh_store.get_run(run.run_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.origin, "synthetic_draft")
        self.assertEqual(loaded.expected_chunk_id, "chunk_001")

        # Also add a manual run
        fresh_store.add_run(
            document_id="paper.pdf",
            document_filename="paper.pdf",
            query_text="What are the limitations?",
            passages=self.passages,
            origin="manual",
        )
        self.assertEqual(len(fresh_store.get_all_runs()), 2)

        # Remove only draft runs
        removed_count = fresh_store.remove_draft_runs()
        self.assertEqual(removed_count, 1)
        remaining = fresh_store.get_all_runs()
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0].origin, "manual")

    def test_generate_draft_evaluation_dataset(self) -> None:
        """generate_draft_evaluation_dataset produces grounded test cases with expected chunk IDs without external APIs."""
        chunks = [
            TextChunk(
                chunk_id="c_abs",
                document_id="iot.pdf",
                text="Abstract — In this research, an IoT-based real-time water quality monitoring system using ESP32 is proposed to measure pH, turbidity, and TDS parameters.",
                page_no=1,
                section_heading="ABSTRACT",
            ),
            TextChunk(
                chunk_id="c_sens",
                document_id="iot.pdf",
                text="The turbidity sensor module is utilized for measuring the cloudiness of water. It consists of an optical transmitter and receiver operating at 5V.",
                page_no=2,
                section_heading="III. TURBIDITY SENSOR MODULE",
            ),
            TextChunk(
                chunk_id="c_res",
                document_id="iot.pdf",
                text="The experimental results demonstrate that the ESP32 successfully reads sensor data every 2 seconds with an average accuracy of 98.4%.",
                page_no=3,
                section_heading="IV. RESULTS AND DISCUSSION",
            ),
            TextChunk(
                chunk_id="c_ref",
                document_id="iot.pdf",
                text="[1] J. Smith, 'Water Quality Sensors', IEEE Trans., 2020.",
                page_no=4,
                section_heading="REFERENCES",
            ),
        ]

        draft_cases = generate_draft_evaluation_dataset(
            chunks=chunks,
            document_id="iot.pdf",
            document_filename="iot.pdf",
            max_cases=5,
        )

        self.assertGreater(len(draft_cases), 0)
        # References should be excluded from seed evaluation cases
        expected_ids = [case.expected_chunk_id for case in draft_cases]
        self.assertNotIn("c_ref", expected_ids)

        # Grounded questions should be associated with expected seed chunks
        for case in draft_cases:
            self.assertEqual(case.document_id, "iot.pdf")
            self.assertIn(case.expected_chunk_id, ("c_abs", "c_sens", "c_res"))
            self.assertTrue(len(case.query_text) > 10)
            self.assertTrue(case.query_text.endswith("?"))
            self.assertEqual(case.generation_method, "section_grounded_local_heuristic")

    def test_draft_evaluation_generation_resumption_and_deduplication(self) -> None:
        """When draft cases are partially saved, resuming should only process pending cases without duplicates."""
        chunks = [
            TextChunk(
                chunk_id="c_abs",
                document_id="iot.pdf",
                text="Abstract — In this research, an IoT-based real-time water quality monitoring system using ESP32 is proposed to measure pH, turbidity, and TDS parameters.",
                page_no=1,
                section_heading="ABSTRACT",
            ),
            TextChunk(
                chunk_id="c_sens",
                document_id="iot.pdf",
                text="The turbidity sensor module is utilized for measuring the cloudiness of water. It consists of an optical transmitter and receiver operating at 5V.",
                page_no=2,
                section_heading="III. TURBIDITY SENSOR MODULE",
            ),
        ]

        draft_cases = generate_draft_evaluation_dataset(
            chunks=chunks,
            document_id="iot.pdf",
            document_filename="iot.pdf",
            max_cases=2,
        )
        self.assertEqual(len(draft_cases), 2)

        # Pre-save case 0
        p1 = [
            RetrievedPassage(
                chunk_id="c_abs",
                document_id="iot.pdf",
                text="Passage text",
                similarity_score=0.9,
                ranking_score=0.9,
                section_type="abstract",
                query_intent="overview",
                page_no=1,
            )
        ]
        self.store.add_run(
            document_id="iot.pdf",
            document_filename="iot.pdf",
            query_text=draft_cases[0].query_text,
            passages=p1,
            origin="synthetic_draft",
            expected_chunk_id=draft_cases[0].expected_chunk_id,
        )

        # Simulate resumption filter: pending cases are only those not already saved
        saved_queries = {
            r.query_text.strip().lower()
            for r in self.store.get_all_runs()
            if r.document_id == "iot.pdf"
        }
        pending = [c for c in draft_cases if c.query_text.strip().lower() not in saved_queries]

        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].query_text, draft_cases[1].query_text)


if __name__ == "__main__":
    unittest.main()

