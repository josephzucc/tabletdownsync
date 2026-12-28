#!/usr/bin/env python3
"""Verify a user-generated dated ask result locally, without any API/browser calls."""
import argparse, json, re, hashlib
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--folder',type=Path,default=Path(__file__).resolve().parents[1])
p.add_argument('--ai',choices=('kimi','gemini','lumo','chatgpt','claude'),default='kimi')
p.add_argument('--job',help='exact ask job ID or unique prefix (minimum 8 hex characters)')
p.add_argument('--exact',action='store_true',help='require exact expected text ignoring final whitespace')
p.add_argument('--expect');p.add_argument('--require-attachment',action='store_true')
p.add_argument('--expect-attachment-text',help='check for this text in at least one verified UTF-8 attachment')
a=p.parse_args();folder=a.folder.resolve()
reports=[x for x in folder.glob('????-??-??-??-??-??'+a.ai+'-answer-*.json') if x.is_file()]
if a.job:
    if not re.fullmatch(r'[a-f0-9]{8,32}',a.job):raise SystemExit('FAIL: invalid job ID')
    reports=[x for x in reports if str(json.loads(x.read_text(encoding='utf-8')).get('id','')).startswith(a.job)]
    if len(reports)!=1:raise SystemExit('FAIL: job ID must match exactly one report')
if not reports:raise SystemExit('FAIL: no dated ask report; run ask first')
report=max(reports,key=lambda x:x.name)
def local(name):
    if not isinstance(name,str) or Path(name).name!=name or not re.match(r'^\d{4}(?:-\d{2}){5}',name):
        raise SystemExit('FAIL: invalid dated file reference')
    return folder/name
d=json.loads(report.read_text(encoding='utf-8'))
assert d['format']=='aichat-answer-v1' and d['provider']==a.ai and d['evidence'] in ('api-terminal','ui-stop-to-idle','user-confirmed','dom-terminal')
answer=local(d['answer_file']).read_bytes()
assert hashlib.sha256(answer).hexdigest()==d['sha256']
if a.expect and (answer.decode('utf-8').strip()!=a.expect.strip() if a.exact else a.expect not in answer.decode('utf-8')):raise SystemExit('FAIL: expected test phrase not in answer')
count=0;attachment_match=False
for f in d['attachments']:
    if f['status']=='downloaded':
        b=local(f['local_file']).read_bytes()
        assert len(b)==f['bytes'] and hashlib.sha256(b).hexdigest()==f['sha256']
        count+=1
        if f.get('source'):print('Attachment origin:',f['source'],'local file:',f['name'])
        if a.expect_attachment_text and a.expect_attachment_text in b.decode('utf-8',errors='replace'):attachment_match=True
if a.expect_attachment_text and not attachment_match:raise SystemExit('FAIL: expected text not found in verified attachments')
if a.require_attachment and not count:raise SystemExit('FAIL: no verified downloaded attachment')
print('PASS: dated answer, SHA-256, completion evidence,',count,'verified downloaded attachment(s)')
print('Provider:',a.ai,'; capture:',d.get('capture_source','api'),'; continued:',d.get('continued',False))
print('Recognized references:',len(d['attachments']),'; content warning:',d['content_warning'])
