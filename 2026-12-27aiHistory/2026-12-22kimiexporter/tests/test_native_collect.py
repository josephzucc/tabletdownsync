import importlib.util,tempfile,json,time,hashlib
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'download';dl.mkdir()
    with patch.object(a,'HERE',root),patch.object(a,'STATE',root/'private'):
        (dl/'aichat_test.txt').write_text('OLD')
        before=a.download_snapshot(dl)
        order=a.AskOrder()
        def call(action,**kw):return order.handle(action,kw,None,False)
        s=call('start',provider='kimi',question='Make file')
        c=call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION)
        d=dict(id=s['id'],claim=c['claim'])
        call('arm',**d)
        stamp=time.time()
        r=call('finish',**d,provider='kimi',chat_id='chat',message_id='assistant',question='Make file',answer='Made file',evidence='api-terminal',attachments=[dict(name='aichat_test.txt',status='unsupported_url',reference_type='sandbox',preview_text='AICHAT_FILE_OK',native_requested_at=stamp)])
        rp=Path(r['report_file']);f=json.loads(rp.read_text())['attachments'][0]
        assert f['status']=='unsupported_url' and f['preview_file'] and r['tab_close']=='kept'
        assert (root/f['preview_file']).read_text()=='AICHAT_FILE_OK'
        assert not a.browser_download_candidates(dl,before,f['name'],stamp)
        fresh=dl/'aichat_test(1).txt';fresh.write_text('AICHAT_FILE_OK')
        second=dl/'aichat_test (2).txt';second.write_text('OTHER')
        assert len(a.browser_download_candidates(dl,before,f['name'],stamp))==2
        second.unlink()
        a.collect_native_downloads(r,dl,before,wait=5)
        f=json.loads(rp.read_text())['attachments'][0]
        assert f['status']=='downloaded' and f['source']=='browser-download'
        assert (root/f['local_file']).read_text()=='AICHAT_FILE_OK' and f['sha256']==hashlib.sha256(fresh.read_bytes()).hexdigest()
        assert (dl/'aichat_test.txt').read_text()=='OLD'
print('PASS: preview separate, ignores old filename, ambiguous new filenames, stable new bytes and hash')
