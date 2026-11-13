"""Safe filename and RFC 5987 Content-Disposition encoding."""
import re
from urllib.parse import quote


def attachment_header(filename: str, extension: str) -> str:
    basename = filename.replace('\\', '/').split('/')[-1]
    basename = ''.join(c for c in basename if c.isprintable()).strip(' .')[:120] or 'document'
    basename = re.sub(r'[";<>:|?*]', '_', basename) + '.' + extension
    fallback = re.sub(r'[^a-zA-Z0-9_.-]', '_', basename)
    return f'attachment; filename="{fallback}"; filename*=UTF-8\'\'{quote(basename, safe="")}'
