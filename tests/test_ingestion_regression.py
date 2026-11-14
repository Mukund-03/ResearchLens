"""JSON checkpoint parity, complete tables and fenced offline ingestion recovery."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import logging
import os
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from fastapi import HTTPException
from PIL import Image

from src.chunker import ChunkBoundaryError, LayoutAwareChunker, LegacyLayoutAwareChunker, chunker_for_revision
from src.cloud.codec import decode_chunks, decode_document, digest, encode_chunks, encode_element
from src.cloud.settings import Settings
from src.cloud.worker import Worker
from src.models import (BoundingBox, ChunkingConfig, DocumentElement, DocumentMetadata,
                        ElementType, PageInfo, ParsedDocument, ProvenanceInfo)
from src.observability import exception_operation, ingestion_checkpoint_context, ingestion_error_message, safe_event
from src.provider_policy import ProviderError
from src.table_serialization import decode_table, encode_table

OWNER = '12345678-1234-1234-1234-123456789abc'
DOC = '22345678-1234-1234-1234-123456789abc'
REV = '32345678-1234-1234-1234-123456789abc'
TASK = '42345678-1234-1234-1234-123456789abc'


def json_roundtrip(value: object) -> object:
    return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))


def paper(frame: pd.DataFrame | None = None, images: bool = False) -> ParsedDocument:
    text = 'Measured latency is reported with complete scientific source locations.'
    doc = ParsedDocument(DocumentMetadata('paper.pdf', 100, num_pages=1), pages={1: PageInfo(1)},
                         full_markdown='Measurements with page provenance.')
    doc.elements.append(DocumentElement('elem_0001', ElementType.PARAGRAPH, 'text', text, 1,
                        provenance=[ProvenanceInfo(1, BoundingBox(1, 2, 30, 40), (0, len(text)))]))
    if frame is not None:
        doc.elements.append(DocumentElement('elem_0002', ElementType.TABLE, 'table', 'Measurements', 1,
                            provenance=[ProvenanceInfo(1, BoundingBox(3, 4, 50, 60), (0, 12))],
                            table_data=frame, caption='Measured latency in ms',
                            table_markdown='| Metric | Value (ms) | Value (ms) |\n|---|---|---|\n| A | 10 | 20 |',
                            metadata={'units': ['ms'], 'source_element_ids': ['elem_0002']},
                            image=Image.new('RGB', (2, 2), 'white') if images else None))
    if images:
        doc.elements.append(DocumentElement('elem_0003', ElementType.PICTURE, 'picture', 'Latency figure', 1,
                            caption='Figure 1: Measured latency in ms.', provenance=[ProvenanceInfo(1, charspan=(0, 14))],
                            image=Image.new('RGB', (2, 2), 'blue')))
    return doc


def parsed_payload(doc: ParsedDocument) -> dict:
    chunker = LayoutAwareChunker()
    chunks = chunker.chunk(doc)
    return json_roundtrip({'parse_metadata': doc.metadata.to_dict(), 'pages': {'1': doc.pages[1].to_dict()},
                           'full_markdown': doc.full_markdown, 'content_hash': doc.compute_content_hash(),
                           'content_hash_policy': doc.content_hash_policy,
                           'elements': [encode_element(e, i) for i, e in enumerate(doc.elements)],
                           'chunks': encode_chunks(chunks), 'chunking_diagnostics': chunker.diagnostics})


def checkpoint(doc: ParsedDocument, old_hash: bool = False, old_chunks: bool = False) -> dict:
    cfg = ChunkingConfig(policy_version='legacy-v1' if old_chunks else 'phase3-v2')
    chunker = LegacyLayoutAwareChunker(cfg) if old_chunks else LayoutAwareChunker(cfg)
    payload = parsed_payload(doc)
    fingerprint = {} if old_chunks else {'chunk_policy': 'phase3-v2'}
    if not old_hash:
        fingerprint['content_hash_policy'] = doc.content_hash_policy
    else:
        # Original cloud tables contained these three positional fields only.
        for row in payload['elements']:
            if row['table_data'] is not None:
                row['table_data'] = {k: row['table_data'][k] for k in ('columns', 'index', 'data')}
    revision = {k: payload[k] for k in ('parse_metadata', 'pages', 'full_markdown')}
    revision.update(id=REV, state='building', runtime_fingerprint=fingerprint,
                    content_hash=doc.compute_content_hash(policy='legacy-v1' if old_hash else doc.content_hash_policy),
                    chunk_config_hash=cfg.compute_config_hash())
    chunks = [{**c, 'domain_document_id': c['document_id'], 'embedding': None,
               'embedding_input_hash': hashlib.sha256(chunk.get_embedding_text().encode()).hexdigest()}
              for c, chunk in zip(encode_chunks(chunker.chunk(doc)), chunker.chunk(doc))]
    return json_roundtrip({'revision': revision, 'elements': payload['elements'], 'chunks': chunks})


class IngestionHarness:
    """In-memory SQL/Storage checkpoints with real JSON boundaries and no providers."""
    def __init__(self, doc: ParsedDocument) -> None:
        with patch('src.cloud.worker.Database'), patch('src.cloud.worker.Storage'), patch('src.cloud.worker.JinaEmbeddingService'):
            self.worker = Worker(Settings('https://project.supabase.co', 'public', '',
                                         'postgresql://researchlens_worker:unused@localhost:5432/postgres', 'secret'))
        self.doc, self.snapshot, self.state = doc, None, 'queued'
        self.source = b'%PDF-offline-fixture-with-mocked-parser'
        self.job = {'id': DOC, 'lease_token': REV, 'owner_id': OWNER, 'ingestion_task_id': TASK, 'attempt_count': 1,
                    'original_filename': 'paper.pdf', 'source_bucket': 'research-pdfs',
                    'source_key': f'{OWNER}/{DOC}/source.pdf', 'size_bytes': len(self.source),
                    'sha256': hashlib.sha256(self.source).hexdigest()}
        self.blobs = {('research-pdfs', self.job['source_key']): self.source}
        self.images = {}
        for element in doc.elements:
            if element.image is not None:
                output = io.BytesIO(); element.image.save(output, format='PNG')
                self.images[element.id] = output.getvalue()
        self.embedding_failures, self.upload_failures = 0, 0
        self.worker.embeddings.get_model_name.return_value = 'jina-embeddings-v5-text-small'
        self.worker.embeddings.embed_documents.side_effect = self.embed
        self.worker.storage.get.side_effect = self.get
        self.worker.storage.put.side_effect = self.put
        self.worker.db.rpc.side_effect = self.rpc

    def get(self, bucket: str, key: str) -> bytes:
        if (bucket, key) not in self.blobs:
            raise HTTPException(404, 'Storage object unavailable')
        return self.blobs[bucket, key]

    def put(self, bucket: str, key: str, data: bytes, mime: str) -> None:
        if self.upload_failures:
            self.upload_failures -= 1
            raise HTTPException(503, 'Storage operation failed')
        self.blobs[bucket, key] = data

    def embed(self, inputs: list[str]) -> list[list[float]]:
        if self.embedding_failures:
            self.embedding_failures -= 1
            raise ProviderError('upstream_unavailable')
        return [[1.0, 0.5] + [0.0] * 1022 for _ in inputs]

    def parse(self, directory: Path, filename: str, settings: Settings, cancelled: object) -> dict:
        payload = parsed_payload(self.doc)
        for row in payload['elements']:
            if row['element_id'] in self.images:
                name = row['element_id'] + '.png'
                (directory / name).write_bytes(self.images[row['element_id']])
                row['asset_file'] = name
        return payload

    def rpc(self, name: str, args: tuple = ()) -> dict | None:
        if name == 'job_snapshot':
            return json_roundtrip(self.snapshot)
        if name == 'job_parse':
            if self.snapshot is not None:
                raise AssertionError('An immutable checkpoint must not be replaced')
            saved = json_roundtrip(args[2].obj)
            revision = {k: saved[k] for k in ('id', 'parse_metadata', 'pages', 'full_markdown', 'content_hash',
                                            'runtime_fingerprint', 'chunk_config_hash', 'index_key')}
            self.snapshot = {'revision': {**revision, 'state': 'building'}, 'elements': saved['elements'],
                             'chunks': [{**c, 'domain_document_id': c['document_id'], 'embedding': None}
                                        for c in saved['chunks']]}
        if name == 'job_vectors':
            assert args[2] == self.snapshot['revision']['id']
            for item in args[3].obj:
                row = next(c for c in self.snapshot['chunks'] if c['chunk_id'] == item['chunk_id'])
                assert row['embedding'] is None
                row['embedding'] = item['vector']
        if name == 'job_publish':
            rows = self.snapshot['chunks']
            assert rows and all(c['embedding'] is not None for c in rows)
            ids = {e['element_id'] for e in self.snapshot['elements']}
            assert all(set(c['element_ids']) <= ids for c in rows)
            assert args[3] == digest([c.to_dict() for c in decode_chunks(rows)])
            assert args[4] == digest([json.loads(c['embedding']) for c in rows])
            self.state = 'ready'; self.snapshot['revision']['state'] = 'ready'
        if name == 'job_fail':
            self.state = 'failed'
        return None

    def run(self) -> object:
        with patch('src.cloud.worker.parse_isolated', side_effect=self.parse) as parser:
            self.worker.ingest(self.job)
        return parser


class TestCompleteTableSerialization(unittest.TestCase):
    def assert_roundtrip(self, frame: pd.DataFrame) -> None:
        doc = paper(frame)
        with warnings.catch_warnings(record=True) as emitted:
            payload = parsed_payload(doc)
            restored = decode_document({**payload, 'runtime_fingerprint': {}}, payload['elements'])
        self.assertEqual(emitted, [])
        expected = frame.astype(object).where(frame.notna(), '')
        pd.testing.assert_frame_equal(restored.get_tables()[0].table_data, expected,
                                      check_index_type=False, check_column_type=False)
        self.assertEqual(doc.compute_content_hash(), restored.compute_content_hash())
        self.assertEqual(doc.get_tables()[0].to_dict(), restored.get_tables()[0].to_dict())
        self.assertEqual(restored.get_tables()[0].provenance, doc.get_tables()[0].provenance)
        self.assertEqual(restored.get_tables()[0].caption, 'Measured latency in ms')
        self.assertEqual(restored.get_tables()[0].metadata, {'units': ['ms'], 'source_element_ids': ['elem_0002']})

    def test_duplicate_column_labels_preserve_each_value_in_domain_and_cloud(self) -> None:
        frame = pd.DataFrame([['A', '10 ms', '20 ms'], ['B', '30 ms', '40 ms']], columns=['Metric', 'Value', 'Value'])
        table = paper(frame).get_tables()[0].to_dict()['table_data']
        self.assertEqual(table['columns'], ['Metric', 'Value', 'Value'])
        self.assertEqual(table['rows'], frame.values.tolist())
        self.assert_roundtrip(frame)

    def test_multilevel_headers_and_row_axes_preserve_levels_names_and_duplicate_labels(self) -> None:
        columns = pd.MultiIndex.from_tuples([('Metric', 'name'), ('Latency', 'ms'), ('Latency', 'ms')], names=['measure', 'unit'])
        index = pd.MultiIndex.from_tuples([('experiment', 1), ('experiment', 1)], names=['group', 'run'])
        self.assert_roundtrip(pd.DataFrame([['A', 10, 20], ['B', 30, 40]], columns=columns, index=index))

    def test_single_level_tuple_labels_remain_tuple_labels(self) -> None:
        columns = pd.Index([('Latency', 'mean'), ('Latency', 'std')], name='header', tupleize_cols=False)
        self.assert_roundtrip(pd.DataFrame([[10, 20]], columns=columns))

    def test_multilevel_headers_with_missing_levels_roundtrip_without_nan_json(self) -> None:
        columns = pd.MultiIndex.from_tuples([('Latency', None), ('Latency', 'ms'), ('Latency', 'ms')], names=['measure', 'unit'])
        self.assert_roundtrip(pd.DataFrame([[10, 20, 30]], columns=columns))

    def test_missing_single_level_headers_display_as_blank_without_losing_cells(self) -> None:
        doc = paper(pd.DataFrame([[10, 20]], columns=[None, None]))
        payload = parsed_payload(doc)
        restored = decode_document(payload, payload['elements'])
        self.assertEqual(doc.get_tables()[0].to_dict()['table_data']['columns'], ['', ''])
        self.assertEqual(doc.compute_content_hash(), restored.compute_content_hash())
        self.assertEqual(restored.get_tables()[0].table_data.values.tolist(), [[10, 20]])

    def test_missing_and_empty_cells_remain_in_their_original_positions(self) -> None:
        self.assert_roundtrip(pd.DataFrame([['', None, pd.NA, float('nan'), pd.NaT, 0]],
                                          columns=['Value'] * 6, dtype=object))

    def test_repeated_row_labels_and_blank_column_headers_remain_ordered(self) -> None:
        self.assert_roundtrip(pd.DataFrame([[1, 2], [3, 4]], columns=['', ''], index=['same', 'same']))

    def test_mixed_integer_and_float_cells_are_not_coerced_by_reconstruction(self) -> None:
        frame = pd.DataFrame([[1, 1.5], [2.0, 3]], columns=['Value', 'Value'], dtype=object)
        restored = decode_table(json_roundtrip(encode_table(frame)))
        self.assertIs(type(restored.iloc[0, 0]), int)
        self.assertIs(type(restored.iloc[1, 0]), float)
        self.assert_roundtrip(frame)

    def test_empty_tables_preserve_their_header_axes(self) -> None:
        columns = pd.MultiIndex.from_tuples([('Latency', 'ms'), ('Latency', 'ms')], names=['measure', 'unit'])
        frame = pd.DataFrame(columns=columns)
        restored = decode_table(json_roundtrip(encode_table(frame)))
        self.assertTrue(restored.empty)
        self.assertEqual(restored.columns.tolist(), columns.tolist())
        self.assertEqual(restored.columns.names, columns.names)

    def test_every_duplicate_label_cell_participates_in_new_content_hashes(self) -> None:
        doc = paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']))
        old_hash, full_hash = doc.compute_content_hash(policy='legacy-v1'), doc.compute_content_hash()
        doc.get_tables()[0].table_data.iloc[0, 0] = 99
        self.assertNotEqual(doc.compute_content_hash(), full_hash)
        self.assertEqual(doc.compute_content_hash(policy='legacy-v1'), old_hash)

    def test_original_cloud_split_table_checkpoint_remains_readable_without_rehashing(self) -> None:
        doc = paper(pd.DataFrame([['A', 10, 20]], columns=['Metric', 'Value', 'Value']))
        snapshot = checkpoint(doc, old_hash=True)
        before = copy.deepcopy(snapshot)
        with warnings.catch_warnings(record=True) as emitted:
            restored = decode_document(snapshot['revision'], snapshot['elements'])
        self.assertEqual(emitted, [])
        self.assertEqual(restored.compute_content_hash(), snapshot['revision']['content_hash'])
        self.assertEqual(restored.get_tables()[0].table_data.values.tolist(), [['A', 10, 20]])
        self.assertEqual(snapshot, before)

    def test_malformed_cells_and_axes_fail_without_discarding_columns(self) -> None:
        table = encode_table(pd.DataFrame([[1, 2]], columns=['Value', 'Value']))
        for key, value in [('data', [[1]]), ('index', []), ('column_names', []), ('format', 'unknown')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                decode_table({**table, key: value})

    def test_table_chunking_preserves_repeated_headers_units_and_source_identifiers(self) -> None:
        doc = paper(pd.DataFrame([[i, i] for i in range(100)], columns=['Value (ms)', 'Value (ms)']))
        doc.get_tables()[0].table_markdown = '| Value (ms) | Value (ms) |\n|---|---|\n' + '\n'.join(f'| {i} | {i} |' for i in range(100))
        cfg = ChunkingConfig(max_tokens=70)
        chunks = LayoutAwareChunker(cfg).chunk(doc)
        tables = [c for c in chunks if 'elem_0002' in c.element_ids]
        self.assertGreater(len(tables), 1)
        self.assertTrue(all('Measured latency in ms' in c.text and 'Value (ms)' in c.text for c in tables))
        self.assertTrue(all(c.metadata['repeated_table_header'] and c.element_ids == ['elem_0002'] for c in tables))
        self.assertEqual(tables[0].metadata['table_row_range'][0], 0)
        self.assertEqual(tables[-1].metadata['table_row_range'][1], 100)
        doc.get_tables()[0].table_markdown = 'unstructured table row ' * 100
        with self.assertRaisesRegex(ChunkBoundaryError, 'no reliable column header'):
            LayoutAwareChunker(cfg).chunk(doc)


class TestCheckpointIngestionRegression(unittest.TestCase):
    def test_exact_json_checkpoint_reproduction_with_charspans_and_no_tables(self) -> None:
        doc = paper()
        snapshot = checkpoint(doc, old_hash=True)
        restored = decode_document(snapshot['revision'], snapshot['elements'])
        persisted = [c.to_dict() for c in decode_chunks(snapshot['chunks'])]
        rebuilt = [c.to_dict() for c in chunker_for_revision(snapshot['revision']).chunk(restored)]
        self.assertEqual(persisted, rebuilt)
        self.assertIsInstance(rebuilt[0]['metadata']['source_locations']['elem_0001'][0]['charspan'], list)
        self.assertEqual(restored.elements[0].provenance[0].charspan, (0, len(doc.elements[0].text)))

    def test_initial_ingestion_with_duplicate_table_headers_and_assets_reaches_ready(self) -> None:
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']), images=True))
        parser = harness.run()
        self.assertEqual(harness.state, 'ready')
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(harness.worker.storage.put.call_count, 2)
        self.assertEqual(harness.snapshot['revision']['runtime_fingerprint']['content_hash_policy'], 'ordered-tables-v2')
        self.assertEqual(harness.snapshot['elements'][1]['table_data']['data'], [[10, 20]])

    def test_initial_ingestion_with_multilevel_table_headers_reaches_ready(self) -> None:
        columns = pd.MultiIndex.from_tuples([('Value', 'ms'), ('Value', 'ms')], names=['measure', 'unit'])
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=columns)))
        harness.run()
        self.assertEqual(harness.state, 'ready')

    def test_retry_after_failure_reuses_immutable_checkpoint_and_existing_assets(self) -> None:
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']), images=True))
        harness.embedding_failures = 1
        with self.assertLogs('src.cloud.worker', level='ERROR') as errors:
            parser = harness.run()
        self.assertEqual(harness.state, 'failed')
        self.assertEqual(parser.call_count, 1)
        before = copy.deepcopy(harness.snapshot)
        uploaded = harness.worker.storage.put.call_count
        harness.worker.storage.get.reset_mock()
        harness.job['attempt_count'] = 2
        with self.assertLogs('src.cloud.worker', level='INFO') as resumed:
            parser = harness.run()
        self.assertEqual(harness.state, 'ready')
        parser.assert_not_called()
        self.assertIn('ingestion_checkpoint_loaded', resumed.output[0])
        self.assertIn('checkpoint=existing', resumed.output[0])
        self.assertEqual(harness.worker.storage.put.call_count, uploaded)
        self.assertTrue(all(c.args[0] == 'research-assets' for c in harness.worker.storage.get.call_args_list))
        self.assertEqual(harness.snapshot['elements'], before['elements'])
        for key, value in before['revision'].items():
            if key != 'state': self.assertEqual(harness.snapshot['revision'][key], value)
        self.assertIn('stage=4', errors.output[0])
        self.assertIn('operation=jina.embed_documents', errors.output[0])

    def test_failed_asset_upload_recreates_only_missing_assets_in_same_revision(self) -> None:
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']), images=True))
        harness.upload_failures = 1
        with self.assertLogs('src.cloud.worker', level='ERROR'):
            harness.run()
        before = copy.deepcopy(harness.snapshot)
        parser = harness.run()
        self.assertEqual(harness.state, 'ready')
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(harness.snapshot['elements'], before['elements'])
        self.assertEqual(harness.snapshot['revision']['id'], before['revision']['id'])
        # A further intact retry needs neither a reparse nor an upload.
        harness.snapshot['revision']['state'] = 'building'
        uploads = harness.worker.storage.put.call_count
        harness.run().assert_not_called()
        self.assertEqual(harness.worker.storage.put.call_count, uploads)

    def test_legacy_hash_checkpoint_with_existing_assets_resumes_without_parsing(self) -> None:
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']), images=True))
        harness.snapshot = checkpoint(harness.doc, old_hash=True)
        for row in harness.snapshot['elements']:
            if row['element_id'] in harness.images:
                content = harness.images[row['element_id']]
                key = f'{OWNER}/{DOC}/{REV}/{row["element_id"]}.png'
                row.update(asset_key=key, asset_bucket='research-assets', asset_sha256=hashlib.sha256(content).hexdigest())
                harness.blobs['research-assets', key] = content
        before = copy.deepcopy(harness.snapshot)
        parser = harness.run()
        self.assertEqual(harness.state, 'ready')
        parser.assert_not_called(); harness.worker.storage.put.assert_not_called()
        self.assertEqual(harness.snapshot['elements'], before['elements'])
        self.assertEqual(harness.snapshot['revision']['content_hash'], before['revision']['content_hash'])

    def test_legacy_hash_missing_asset_recovery_compares_original_hash_policy(self) -> None:
        harness = IngestionHarness(paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']), images=True))
        harness.snapshot = checkpoint(harness.doc, old_hash=True)
        for row in harness.snapshot['elements']:
            if row['element_id'] in harness.images:
                content = harness.images[row['element_id']]
                row.update(asset_key=f'{OWNER}/{DOC}/{REV}/{row["element_id"]}.png', asset_bucket='research-assets',
                           asset_sha256=hashlib.sha256(content).hexdigest())
        expected = harness.snapshot['revision']['content_hash']
        parser = harness.run()
        self.assertEqual(harness.state, 'ready')
        self.assertEqual(parser.call_count, 1)
        self.assertEqual(harness.snapshot['revision']['content_hash'], expected)

    def test_legacy_chunk_policy_and_partial_vectors_resume_without_reembedding_saved_vectors(self) -> None:
        doc = paper(pd.DataFrame([[10, 20]], columns=['Value', 'Value']))
        doc.elements[0].text *= 90
        harness = IngestionHarness(doc)
        harness.snapshot = checkpoint(doc, old_hash=True, old_chunks=True)
        saved = json.dumps([1.0, 0.5] + [0.0] * 1022)
        for row in harness.snapshot['chunks'][:-1]: row['embedding'] = saved
        missing = harness.snapshot['chunks'][-1]['text']
        harness.run().assert_not_called()
        self.assertEqual(harness.state, 'ready')
        self.assertTrue(all(c['embedding'] == saved for c in harness.snapshot['chunks'][:-1]))
        harness.worker.embeddings.embed_documents.assert_called_once()
        self.assertTrue(harness.worker.embeddings.embed_documents.call_args.args[0][0].endswith(missing))

    def test_real_provenance_mismatch_still_fails_with_safe_specific_diagnostics(self) -> None:
        harness = IngestionHarness(paper())
        harness.snapshot = checkpoint(harness.doc, old_hash=True)
        harness.snapshot['chunks'][0]['metadata']['source_locations']['elem_0001'][0]['charspan'][1] += 1
        harness.job['attempt_count'] = 3
        with self.assertLogs('src.cloud.worker', level='ERROR') as errors:
            parser = harness.run()
        self.assertEqual(harness.state, 'failed')
        parser.assert_not_called(); harness.worker.embeddings.embed_documents.assert_not_called()
        event = errors.output[0]
        for expected in ('stage=3', 'stage_name=Recovering persisted document data', 'checkpoint=existing', 'retry_count=2',
                         'operation=validate_checkpoint_chunk_parity', 'source_operation=src.cloud.worker._ingest',
                         'error_type=ValueError', 'error_message=Persisted chunk parity mismatch', f'job_id={TASK}',
                         f'document_id={DOC}', f'revision_id={REV}', 'code=ingestion_validation_failed'):
            self.assertIn(expected, event)
        self.assertNotIn(harness.doc.elements[0].text, event)

    def test_invalid_document_still_fails_before_assets_embeddings_or_ready(self) -> None:
        harness = IngestionHarness(paper())
        harness.snapshot = checkpoint(harness.doc)
        harness.snapshot['elements'][0]['page_no'] = 2
        with self.assertLogs('src.cloud.worker', level='ERROR'):
            harness.run()
        self.assertEqual(harness.state, 'failed')
        harness.worker.embeddings.embed_documents.assert_not_called()
        self.assertNotIn('job_publish', [c.args[0] for c in harness.worker.db.rpc.call_args_list])

    def test_unknown_or_empty_hash_policy_cannot_authorize_a_checkpoint(self) -> None:
        for policy in ('unknown', '', None):
            with self.subTest(policy=policy):
                harness = IngestionHarness(paper())
                harness.snapshot = checkpoint(harness.doc)
                harness.snapshot['revision']['runtime_fingerprint']['content_hash_policy'] = policy
                with self.assertLogs('src.cloud.worker', level='ERROR'):
                    harness.run()
                self.assertEqual(harness.state, 'failed')
                harness.worker.embeddings.embed_documents.assert_not_called()

    def test_changed_source_during_asset_recovery_cannot_replace_a_checkpoint(self) -> None:
        harness = IngestionHarness(paper(images=True))
        harness.snapshot = checkpoint(harness.doc, old_hash=True)
        row = harness.snapshot['elements'][-1]
        row.update(asset_key=f'{OWNER}/{DOC}/{REV}/elem_0003.png', asset_bucket='research-assets',
                   asset_sha256=hashlib.sha256(harness.images['elem_0003']).hexdigest())
        before = copy.deepcopy(harness.snapshot)
        harness.doc.elements[0].text = 'A changed source must not overwrite immutable ingestion evidence.'
        with self.assertLogs('src.cloud.worker', level='ERROR') as errors:
            harness.run()
        self.assertEqual(harness.snapshot, before)
        self.assertEqual(harness.state, 'failed')
        self.assertIn('Reparsed content differs; cannot resume', errors.output[0])
        harness.worker.storage.put.assert_not_called(); harness.worker.embeddings.embed_documents.assert_not_called()


class TestSafeIngestionDiagnostics(unittest.TestCase):
    def test_unknown_exception_messages_cannot_log_pdf_text_or_credentials(self) -> None:
        private = 'PRIVATE_EXTRACTED_PDF_TEXT'
        with patch.dict(os.environ, {'JINA_API_KEY': 'fixture-key-value'}):
            error = ValueError(private + ' password=private-password Bearer private-token fixture-key-value')
            message = ingestion_error_message(error)
            with self.assertLogs('ingestion.privacy', level='ERROR') as logs:
                safe_event(logging.getLogger('ingestion.privacy'), 'ingestion_failed', level=logging.ERROR,
                           error_message=message, error_type=type(error).__name__, operation='decode_checkpoint_document')
        for value in (private, 'private-password', 'private-token', 'fixture-key-value'):
            self.assertNotIn(value, logs.output[0])
        self.assertIn('message withheld', logs.output[0])

    def test_source_operation_contains_no_stack_trace_or_local_values(self) -> None:
        try:
            raise ValueError('Persisted chunk parity mismatch')
        except ValueError as error:
            operation = exception_operation(error)
        self.assertTrue(operation.endswith('.test_source_operation_contains_no_stack_trace_or_local_values'))
        self.assertNotIn('Traceback', operation)
        self.assertNotIn(str(Path.cwd()), operation)

    def test_controlled_numeric_validation_details_are_retained(self) -> None:
        self.assertEqual(ingestion_error_message(ValueError('Vector 7 must have dimension 1024.')),
                         'Vector 7 must have dimension 1024.')
        self.assertEqual(ingestion_error_message(ValueError('Serialized table cell dimensions are inconsistent')),
                         'Serialized table cell dimensions are inconsistent')

    def test_malformed_checkpoint_context_cannot_break_failure_logging(self) -> None:
        for snapshot in (None, [], {'chunks': None, 'elements': 'invalid'}, {'chunks': [None, 'invalid'], 'elements': [None]}):
            context = ingestion_checkpoint_context(snapshot)
            self.assertEqual(context['checkpoint_vectors'], 0)
            self.assertEqual(context['checkpoint_assets'], 0)

    def test_system_and_http_errors_keep_codes_without_filenames_or_private_bodies(self) -> None:
        private = 'PRIVATE_PDF_CONTENT'
        system = PermissionError(13, 'denied', private)
        http = HTTPException(503, {'detail': private, 'token': 'private-secret'})
        self.assertIn('errno=13', ingestion_error_message(system))
        self.assertEqual(ingestion_error_message(http), 'Request failed with HTTP status 503')
        self.assertNotIn(private, ingestion_error_message(system))


if __name__ == '__main__':
    unittest.main()
