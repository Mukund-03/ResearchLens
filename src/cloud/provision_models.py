"""Build-time public model provisioning; runtime parsing stays fully offline."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path


def main() -> None:
    if not os.getenv('HF_HOME'):
        raise SystemExit('Set HF_HOME to the model cache being packaged')
    from src.parser import DoclingParser
    from docling.datamodel.base_models import InputFormat
    # Initialize exactly the application's existing pipeline, with OCR disabled.
    DoclingParser()._get_converter().initialize_pipeline(InputFormat.PDF)
    root = Path(os.environ['HF_HOME']).resolve()
    files = []
    for path in sorted(root.rglob('*')):
        if path.is_file() and not path.name.endswith('.lock') and path.name != 'researchlens-model-manifest.json':
            with path.open('rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
            files.append({'path': str(path.relative_to(root)), 'bytes': path.stat().st_size,
                          'sha256': checksum})
    (root / 'researchlens-model-manifest.json').write_text(json.dumps(files, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
