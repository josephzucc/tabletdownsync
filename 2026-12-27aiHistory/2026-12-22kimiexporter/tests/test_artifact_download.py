import importlib.util,tempfile,json,time,hashlib
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'download';dl.mkdir()
    with patch.object(a,'HERE',root),patch.object(a,'STATE',root/'private'):
        (dl/'Sample Txt.txt').write_text('OLD')
        before=a.download_snapshot(dl)
        o=a.AskOrder(journal=True)
        s=o.handle('start',dict(question='Create sample.txt',provider='lumo',files=True),None,False)
        c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=s['id'],claim=c['claim'])
        o.handle('arm',d,None,False)
        stamp=time.time()
        r=o.handle('finish',dict(**d,provider='lumo',chat_id='chat-real',message_id='assistant-real',
            question='Create sample.txt',answer='Made file',evidence='user-confirmed',capture_source='dom',
            attachments=[dict(name='sample.txt',status='unsupported_url',reference_type='artifact',preview_text='ARTIFACT_CONTENT',native_requested_at=stamp)]),None,False)
        rp=Path(r['report_file']);f=json.loads(rp.read_text())['attachments'][0]
        assert f['reference_type']=='artifact' and f['preview_file']
        fresh=dl/'Sample Txt (1).txt';fresh.write_text('ARTIFACT_CONTENT\n')
        wrong=dl/'sample.txt';wrong.write_text('OTHER')
        assert len(a.browser_download_candidates(dl,before,'sample.txt',stamp,preview_alias=True))==2
        a.collect_native_downloads(r,dl,before,wait=5)
        f=json.loads(rp.read_text())['attachments'][0]
        assert f['status']=='downloaded' and f['source']=='browser-download'
        assert (root/f['local_file']).read_bytes()==fresh.read_bytes()
        assert hashlib.sha256(fresh.read_bytes()).hexdigest()==f['sha256']
        assert wrong.read_text()=='OTHER' and (dl/'Sample Txt.txt').read_text()=='OLD'
        # Test suite knows a random expected marker: accept a renamed native TXT only if actual bytes match.
        run='a'*32;name='aichat_claude_aaaaaaaa.txt';marker='AICHAT_CLAUDE_AAAAAAAA_FILE'
        before=a.download_snapshot(dl)
        o=a.AskOrder();s=o.handle('start',dict(question='Create '+name,provider='claude',files=True,test_run_id=run,step='file'),None,False)
        c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=s['id'],claim=c['claim']);o.handle('arm',d,None,False)
        r=o.handle('finish',dict(**d,provider='claude',chat_id='chat-real',message_id='assistant-real',question='Create '+name,
            answer='Made file',evidence='dom-terminal',capture_source='dom',
            attachments=[dict(name=name,status='unsupported_url',reference_type='artifact',native_requested_at=time.time())]),None,False)
        (dl/'Aichat Claude Aaaaaaaa.txt').write_text(marker+'\n')
        (dl/name).write_text('WRONG')
        a.collect_native_downloads(r,dl,before,wait=5)
        f=json.loads(Path(r['report_file']).read_text())['attachments'][0]
        assert f['status']=='downloaded' and (root/f['local_file']).read_text()==marker+'\n'
        o=a.AskOrder(journal=True);s=o.handle('start',dict(question='x',provider='gemini',chat_id='real'),None,False)
        c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        o.handle('fail',dict(id=s['id'],claim=c['claim'],failure_code='multiple-matching-tabs',error='private detail'),None,False)
        row=json.loads(o.journal_path.read_text())
        assert row['failure_code']=='multiple-matching-tabs' and 'private detail' not in o.journal_path.read_text()
print('PASS: observed artifact metadata, exact preview and safe humanized filename, actual distinct file bytes, redacted launch reason')
