import importlib.util,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    dl=Path(t)/'DownloadSync';root=dl/'history'/'export';root.mkdir(parents=True)
    with patch.object(a,'HERE',root),patch.object(a,'STATE',Path(t)/'private'):
        assert a.firefox_download_dir()==dl
        assert a.firefox_download_dir(root)==root
        run='a'*32;entries=[]
        for ai in ('claude','gemini','lumo','chatgpt'):
            name='aichat_'+ai+'_aaaaaaaa.txt';marker='AICHAT_'+ai.upper()+'_AAAAAAAA_FILE'
            o=a.AskOrder();s=o.handle('start',dict(question='Create '+name,provider=ai,files=True,test_run_id=run,step='file'),None,False)
            c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
            d=dict(id=s['id'],claim=c['claim']);o.handle('arm',d,None,False)
            r=o.handle('finish',dict(**d,provider=ai,chat_id='chat-real',message_id='assistant-real',
              question='Create '+name,answer='Made file',evidence='user-confirmed',capture_source='dom',
              attachments=[dict(name=name,status='unsupported_url',reference_type='artifact',native_requested_at=time.time())]),None,False)
            entries.append(dict(provider=ai,steps=[dict(step='file',job_id=s['id'],report=Path(r['report_file']).name,
               expected_filename=name,expected_text=marker,passed=False)]))
            filename='2026-12-19-15-19-54'+name
            if ai=='lumo':filename+='.txt'
            if ai=='gemini':filename=filename[:-4]+'_txt.txt'
            (dl/filename).write_text(marker if ai!='chatgpt' else 'WRONG')
        suite=a.dated_path(root,'aichat-provider-tests-'+run[:12]+'.json')
        a.atomic_write(suite,dict(format='aichat-provider-test-v1',id=run,providers=entries))
        assert a.recheck_files(run[:8])==2
        (dl/'2026-12-19-15-19-54aichat_chatgpt_aaaaaaaa.txt').write_text('AICHAT_CHATGPT_AAAAAAAA_FILE')
        # Ambiguity must not silently choose a duplicate.
        dup=dl/'aichat_chatgpt_aaaaaaaa.txt';dup.write_text('AICHAT_CHATGPT_AAAAAAAA_FILE')
        assert a.recheck_files(run[:8],providers=['chatgpt'])==2
        dup.unlink()
        assert a.recheck_files(run[:8])==0
        assert a.recheck_files(run[:8])==0 # idempotent
        assert not any(e['steps'][0]['passed'] for e in json.loads(suite.read_text())['providers'])
        rows,_=a.job_rows([root]);assert all(r.get('rechecked') for r in rows)
print('PASS: DownloadSync, actual file hashes and exact marker, renamed TXT, duplicate refusal, offline idempotent recheck')
