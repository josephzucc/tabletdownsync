#!/usr/bin/env python3
"""Build the unsigned Firefox XPI from the local extension source."""
from pathlib import Path
import json
from zipfile import ZipFile, ZIP_DEFLATED
here=Path(__file__).resolve().parent
source=here/'extension'
manifest=json.loads((source/'manifest.json').read_text())
out=here/f"aichat-{manifest['version']}-unsigned.xpi"
with ZipFile(out,'w',ZIP_DEFLATED) as z:
    for p in sorted(source.rglob('*')):
        if p.is_file():z.write(p,p.relative_to(source).as_posix())
with ZipFile(out) as z:
    assert z.testzip() is None and 'manifest.json' in z.namelist()
    assert 'META-INF/mozilla.rsa' not in z.namelist()
print(out)
