"""Lossless normalized domain persistence; storage keys stay outside content hashes."""
from __future__ import annotations
import hashlib
import json
from typing import Any
import numpy as np
from PIL import Image
from src.models import BoundingBox, DocumentElement, DocumentMetadata, ElementType, PageInfo, ParsedDocument, ProvenanceInfo, TextChunk, LEGACY_CONTENT_HASH_POLICY
from src.table_serialization import decode_table, encode_table
from src.validation import validate_chunks, validate_extraction, validate_vectors

def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def encode_element(element: DocumentElement, position: int) -> dict[str, Any]:
    data = element.to_dict()
    data['element_id'] = data.pop('id')
    data.pop('has_image', None)
    data['position'] = position
    if element.table_data is not None:
        # Store ordered cells (including duplicate headers), not record dictionaries.
        data['table_data'] = encode_table(element.table_data)
    return data

def encode_chunks(chunks: list[TextChunk]) -> list[dict[str, Any]]:
    """Add persistence ordinals in the chunker's canonical order, outside domain hashes."""
    return [{**chunk.to_dict(), 'position': position} for position, chunk in enumerate(chunks)]

def validate_chunk_positions(rows: list[dict[str, Any]]) -> None:
    """Reject missing or reordered ordinals; never repair a serialized chunk mapping."""
    for expected, row in enumerate(rows):
        position = row.get('position')
        if type(position) is not int or position != expected:
            raise ValueError('Chunk positions must be consecutive zero-based integers in canonical order')

def content_hash_policy(revision: dict) -> str:
    """Unmarked immutable checkpoints retain their original document hash policy."""
    if 'content_hash_policy' in revision:
        return revision['content_hash_policy']
    return (revision.get('runtime_fingerprint') or {}).get('content_hash_policy', LEGACY_CONTENT_HASH_POLICY)


def decode_document(revision: dict, rows: list[dict]) -> ParsedDocument:
    meta = revision['parse_metadata']
    allowed = DocumentMetadata.__dataclass_fields__
    document = ParsedDocument(DocumentMetadata(**{k:v for k,v in meta.items() if k in allowed}),
        pages={int(k):PageInfo(**v) for k,v in revision['pages'].items()}, full_markdown=revision['full_markdown'],
        content_hash_policy=content_hash_policy(revision))
    for row in rows:
        table = row.get('table_data')
        provenance = [ProvenanceInfo(p['page_no'], BoundingBox(**p['bbox']) if p.get('bbox') else None,
                       tuple(p['charspan']) if p.get('charspan') else None) for p in row['provenance']]
        element = DocumentElement(id=row['element_id'], element_type=ElementType(row['element_type']), raw_label=row['raw_label'],
            text=row['text'], page_no=row.get('page_no'), level=row.get('level'), provenance=provenance,
            table_data=decode_table(table) if table is not None else None,
            table_markdown=row.get('table_markdown'), caption=row.get('caption'), metadata=row.get('metadata') or {},
            image=Image.new('RGB',(1,1)) if row.get('asset_key') else None)
        document.elements.append(element)
    validate_extraction(document)
    if document.compute_content_hash() != revision['content_hash']:
        raise ValueError('Persisted document content/provenance hash mismatch')
    return document

def decode_chunks(rows: list[dict]) -> list[TextChunk]:
    validate_chunk_positions(rows)
    return [TextChunk.from_dict({**row, 'document_id':row['domain_document_id']}) for row in rows]

def float32_vectors(vectors: list[list[float]]) -> list[list[float]]:
    validate_vectors(vectors,len(vectors),1024)
    result = np.asarray(vectors,dtype=np.float32).tolist()
    validate_vectors(result,len(result),1024)
    if any(not np.linalg.norm(np.asarray(v,dtype=np.float64)) for v in result):
        raise ValueError('Embedding has zero norm')
    return result

def decode_index(revision: dict, rows: list[dict]) -> tuple[list[TextChunk], list[list[float]], dict]:
    if revision['state'] != 'ready' or revision['embedding_model'] != 'jina-embeddings-v5-text-small' or revision['embedding_dimensions'] != 1024:
        raise ValueError('Unsupported or unfinished embedding revision')
    if len(rows) != revision['total_chunks']:
        raise ValueError('Vector position mapping inconsistent')
    chunks = decode_chunks(rows)
    validate_chunks(chunks)
    vectors = float32_vectors([json.loads(r['embedding']) if isinstance(r['embedding'],str) else r['embedding'] for r in rows])
    if digest([c.to_dict() for c in chunks]) != revision['chunk_manifest_hash'] or digest(vectors) != revision['vector_checksum']:
        raise ValueError('Persisted index manifest/checksum mismatch')
    if any(hashlib.sha256(c.get_embedding_text().encode()).hexdigest() != r['embedding_input_hash'] for c,r in zip(chunks,rows)):
        raise ValueError('Embedding input mismatch')
    metadata={'title':revision['parse_metadata'].get('title'), 'num_pages':revision['parse_metadata']['num_pages'],
              'model':revision['embedding_model'],'dimension':revision['embedding_dimensions'],
              'content_hash':revision['content_hash'],'config_hash':revision['chunk_config_hash']}
    return chunks,vectors,metadata
