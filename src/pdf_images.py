"""PDF image crops shared by processing and presentation, without API imports."""
from __future__ import annotations

import io

import pypdfium2 as pdfium

from src.models import BoundingBox


def extract_element_image(file_bytes: bytes, page_no: int | None, bbox: BoundingBox | None) -> bytes | None:
    """Preserve the existing 2x crop coordinates and close PDFium resources."""
    if not file_bytes or bbox is None:
        return None
    try:
        page_number = int(page_no) if page_no is not None else 1
        with pdfium.PdfDocument(file_bytes) as pdf:
            if not 1 <= page_number <= len(pdf):
                return None
            page = pdf[page_number - 1]
            bitmap = None
            try:
                bitmap = page.render(scale=2.0)
                with bitmap.to_pil() as image:
                    _, page_height = page.get_size()
                    left, right = float(bbox.left), float(bbox.right)
                    top, bottom = float(bbox.top), float(bbox.bottom)
                    crop_left, crop_right = int(min(left, right) * 2), int(max(left, right) * 2)
                    if 'BOTTOMLEFT' in str(getattr(bbox, 'coord_origin', 'BOTTOMLEFT')).upper():
                        crop_top = int((page_height - max(top, bottom)) * 2)
                        crop_bottom = int((page_height - min(top, bottom)) * 2)
                    else:
                        crop_top, crop_bottom = int(min(top, bottom) * 2), int(max(top, bottom) * 2)
                    width, height = image.size
                    crop_left, crop_right = max(0, min(crop_left, width)), max(0, min(crop_right, width))
                    crop_top, crop_bottom = max(0, min(crop_top, height)), max(0, min(crop_bottom, height))
                    if crop_right - crop_left < 5 or crop_bottom - crop_top < 5:
                        return None
                    with image.crop((crop_left, crop_top, crop_right, crop_bottom)) as cropped:
                        output = io.BytesIO()
                        cropped.save(output, format='PNG')
                        return output.getvalue()
            finally:
                if bitmap is not None:
                    bitmap.close()
                page.close()
    except Exception:
        return None
