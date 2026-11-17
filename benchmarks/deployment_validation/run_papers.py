"""Private offline real-paper acceptance: no database writes or provider requests."""
from __future__ import annotations
import argparse
from collections import Counter
from dataclasses import replace
from datetime import datetime, timezone
import hashlib
import json
import logging
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.chunker import LayoutAwareChunker
from src.cloud.codec import decode_document, encode_chunks, validate_chunk_positions
from src.cloud.isolation import parse_isolated
from src.cloud.parser_security import staging_directory
from src.cloud.settings import Settings
from src.models import ElementType
from src.validation import validate_chunks


def inspect_paper(path: Path, settings: Settings) -> dict:
    started = time.perf_counter()
    content = path.read_bytes()
    report = {'source_sha256': hashlib.sha256(content).hexdigest(), 'source_bytes': len(content)}
    if not 0 < len(content) <= settings.max_pdf_bytes:
        return {**report, 'status': 'failed', 'code': 'pdf_byte_limit'}
    try:
        with staging_directory(settings.parser_staging_root) as directory:
            (directory / 'source.pdf').write_bytes(content)
            payload = parse_isolated(directory, path.name, settings, threading.Event())
            validate_chunk_positions(payload['chunks'])
            revision = {**payload, 'runtime_fingerprint': {'content_hash_policy': payload['content_hash_policy']}}
            document = decode_document(revision, payload['elements'])
            chunker = LayoutAwareChunker()
            chunks = chunker.chunk(document)
            validate_chunks(chunks)
            if encode_chunks(chunks) != payload['chunks']:
                raise ValueError('Persisted chunk parity mismatch')
            counts = Counter(e.element_type.value for e in document.elements)
            repeated = Counter(e.text for e in document.elements if e.element_type == ElementType.PARAGRAPH)
            assets = [row for row in payload['elements'] if row.get('asset_file')]
            report.update(status='offline_parse_passed', pages=len(document.pages), chunks=len(chunks),
                          element_counts=dict(counts), assets=len(assets),
                          asset_bytes=sum((directory / row['asset_file']).stat().st_size for row in assets),
                          repeated_body_groups=sum(count > 1 for count in repeated.values()),
                          multipage_chunks=sum(len(c.page_numbers) > 1 for c in chunks),
                          warnings_count=len(document.metadata.errors),
                          chunking_diagnostics=chunker.diagnostics,
                          parser_output_bytes=(directory / 'parsed.json').stat().st_size)
    except Exception as error:
        report.update(status='failed', code=getattr(error, 'code', 'paper_validation_failed'), error_type=type(error).__name__)
    return {**report, 'duration_seconds': round(time.perf_counter() - started, 3)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('papers', type=Path, nargs='+')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    settings = Settings.from_env()
    settings = replace(settings, parser_model_cache=settings.parser_model_cache or str(Path.home() / '.cache/huggingface'))
    results = [inspect_paper(path, settings) for path in args.papers]
    report = {'runtime': sys.platform, 'timestamp': datetime.now(timezone.utc).isoformat(), 'papers': results,
              'provider_calls': 0, 'database_writes': 0, 'scope': 'Actual isolated extraction and JSON/checkpoint parity; not hosted READY or semantic accuracy.'}
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write('\n')
    print(json.dumps({'papers': len(results), 'passed': sum(r['status'] == 'offline_parse_passed' for r in results), 'output': str(args.output)}))
    raise SystemExit(0 if all(r['status'] == 'offline_parse_passed' for r in results) else 1)


if __name__ == '__main__':
    main()
