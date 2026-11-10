"""Isolated CPU parser subprocess: no database or provider credentials."""
from __future__ import annotations
import io
import json
import os
import re
import sys
from pathlib import Path
from src.cloud.codec import encode_chunks, encode_element


def main() -> None:
    directory=Path(sys.argv[1]).resolve()
    spec=json.loads((directory/'spec.json').read_text(encoding='utf-8'))
    limit=spec['memory_mb']*1024*1024
    if os.name!='nt':
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(limit,limit))
        resource.setrlimit(resource.RLIMIT_CPU,(spec['timeout'],spec['timeout']+5))
        resource.setrlimit(resource.RLIMIT_FSIZE,(64_000_000,64_000_000))
    from src.parser import DoclingParser
    from src.chunker import LayoutAwareChunker
    from src.validation import validate_extraction,validate_chunks
    import pypdfium2 as pdfium
    content=(directory/'source.pdf').read_bytes()
    with pdfium.PdfDocument(content) as pdf:
        if len(pdf)>spec['max_pages']: raise ValueError('PDF page limit exceeded')
    parser=DoclingParser(do_ocr=False,generate_page_images=True,do_table_structure=True)
    result=parser.parse(content,spec['filename'])
    if not result.success or result.document is None: raise ValueError('PDF parsing failed')
    doc=result.document
    validate_extraction(doc)
    chunks=LayoutAwareChunker().chunk(doc)
    validate_chunks(chunks)
    if not 1<=len(chunks)<=5000 or len(doc.elements)>50000: raise ValueError('Parsed content limit exceeded')
    total=0
    elements=[]
    # Persist all binary element images. Tables remain structured data as well.
    for i,element in enumerate(doc.elements):
        row=encode_element(element,i)
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',element.id): raise ValueError('Invalid extracted element identifier')
        image=element.image
        if image is None and element.element_type.value=='picture' and element.bbox:
            from src.pdf_images import extract_element_image
            data=extract_element_image(content,element.page_no,element.bbox)
        elif image is not None:
            buffer=io.BytesIO(); image.save(buffer,format='PNG'); data=buffer.getvalue()
        else: data=None
        if data:
            total+=len(data)
            if total>spec['max_asset_bytes']: raise ValueError('Extracted asset budget exceeded')
            (directory/(element.id+'.png')).write_bytes(data)
            row['asset_file']=element.id+'.png'
        elements.append(row)
    payload={'parse_metadata':doc.metadata.to_dict(),'pages':{str(k):v.to_dict() for k,v in doc.pages.items()},
             'full_markdown':doc.full_markdown,'content_hash':doc.compute_content_hash(),
             'elements':elements,'chunks':encode_chunks(chunks)}
    encoded=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
    if len(encoded)>64_000_000: raise ValueError('Parsed artifact size limit exceeded')
    (directory/'parsed.json').write_bytes(encoded)

if __name__=='__main__':
    main()
