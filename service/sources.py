"""Local PDF links and text positions for a single immutable audit run."""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess

from automation.web_marks import bind_marks

TITLES = {'description': '상품설명서', 'terms': '특약'}


def verified_pdf(folder, serial, meta):
    if not re.fullmatch('[0-9]{1,30}', serial) or meta.get('type') not in TITLES:
        return None
    path = folder / (serial + '.pdf')
    if path.is_symlink() or not path.is_file():
        return None
    data = path.read_bytes()
    if data.startswith(b'%PDF-') and hashlib.sha256(data).hexdigest() == meta.get('sha256'):
        return data
    return None


@lru_cache(maxsize=512)
def locations(folder, serial, kind, digest):
    data = verified_pdf(folder, serial, {'type': kind, 'sha256': digest})
    if not data:
        return None
    try:
        result = subprocess.run(['/usr/bin/swift', str(Path(__file__).with_name('locations.swift'))],
                                input=data, capture_output=True, timeout=20, check=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        # An unreadable text layer must not prevent download of a verified original.
        return {}


def bind(folder, audit, scope):
    # Batch and older runs may predate screenshot coordinates.
    bind_marks(folder, audit['products'])
    for serial, doc in audit['documents'].items():
        points = locations(folder, serial, doc['type'], doc['sha256'])
        if points is not None:
            doc['locations'] = points
            doc['download'] = f'/documents/{scope}/{folder.name}/{serial}.pdf'


def original(folder, serial):
    try:
        audit = json.loads((folder / 'audit.json').read_bytes())
        doc = audit['documents'].get(serial)
        if doc and any(serial == row.get('files', {}).get(doc['type']) for row in audit['products']):
            body = verified_pdf(folder, serial, doc)
            if body:
                return body, f"{TITLES[doc['type']]}-{serial}.pdf"
    except (OSError, ValueError, KeyError):
        pass
    return None
