"""Bounded file consumption and non-native validation before parser preflight."""
from __future__ import annotations

from pathlib import PurePosixPath
import re
from fastapi import HTTPException, UploadFile
from src.cloud.limits import MAX_PDF_BYTES


def safe_pdf_filename(value: str | None) -> str:
    if not value or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise HTTPException(400, {'code': 'invalid_filename', 'message': 'Invalid PDF filename'})
    name = PurePosixPath(value.replace('\\', '/')).name
    if (not 1 <= len(name) <= 180 or name in ('.', '..') or not name.lower().endswith('.pdf')
            or any(c in name for c in ':"<>|?*') or name.startswith('.') or name.rstrip(' .') != name):
        raise HTTPException(400, {'code': 'invalid_filename', 'message': 'Only PDF research papers are supported. Use a valid PDF basename.'})
    return name


async def consume_file(file: UploadFile, maximum: int = MAX_PDF_BYTES) -> bytes:
    content = bytearray()
    try:
        while True:
            part = await file.read(min(1_048_576, maximum - len(content) + 1))
            if not part:
                break
            content.extend(part)
            if len(content) > maximum:
                raise HTTPException(413, {'code': 'pdf_byte_limit', 'message': 'PDF must be at most 50 MB'})
        if not content:
            raise HTTPException(400, {'code': 'empty_pdf', 'message': 'The uploaded PDF is empty'})
        return bytes(content)
    finally:
        await file.close()


def validate_signature(content: bytes) -> None:
    if re.search(rb'%PDF-[12]\.[0-9](?:\s|$)', content[:1024]) is None:
        raise HTTPException(400, {'code': 'invalid_pdf_signature', 'message': 'Invalid PDF file: PDF signature was not found.'})
