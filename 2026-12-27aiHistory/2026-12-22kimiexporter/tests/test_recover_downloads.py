import importlib.util,tempfile,json,time,hashlib
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'downloads';dl.mkdir()
    with patch.object(a,'HERE',root),patch.object(a,'STATE',root/'private'):
        o=a.AskOrder()
        def call(action,**kw):return o.handle(action,kw,None,False)
        s=call('start',provider='kimi',question='Make file')
        c=call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION)
        d=dict(id=s['id'],claim=c['claim']);call('arm',**d)
        r=call('finish',**d,provider='kimi',chat_id='chat',message_id='assistant',question='Make file',answer='Made file',evidence='api-terminal',attachments=[dict(name='test.txt',status='unsupported_url',reference_type='sandbox',preview_text='EXPECTED',native_requested_at=time.time())])
        rp=Path(r['report_file'])
        (dl/'test.txt').write_text('WRONG')
        assert a.recover_downloads(s['id'],dl)==2
        f=dl/'2026-12-19-12-38-19test.txt';f.write_text('EXPECTED')
        assert len(a.browser_download_candidates(dl,set(),'test.txt',0))==2
        copy=dl/'test (1).txt';copy.write_text('EXPECTED')
        assert a.recover_downloads(s['id'],dl)==2
        copy.unlink()
        assert a.recover_downloads(s['id'],dl)==0
        meta=json.loads(rp.read_text())['attachments'][0]
        assert meta['source']=='preview-hash-match' and meta['status']=='downloaded' and meta['sha256']==hashlib.sha256(f.read_bytes()).hexdigest()
        assert a.recover_downloads(s['id'],dl)==0
print('PASS: recover dated actual file without new question, exact preview SHA-256, ambiguous/wrong excluded, idempotent')
