import importlib.util,tempfile,json,hashlib,subprocess,sys
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);jid='a'*32
    with patch.object(a,'HERE',root),patch.object(a,'STATE',root/'private'):
        answer=root/'2026-12-19-10-00-00respuesta-kimi-aaaaaaaaaaaa.md';answer.write_text('File made\n')
        report=root/('2026-12-19-10-00-00kimi-answer-'+jid+'.json')
        d={'format':'aichat-answer-v1','id':jid,'provider':'kimi','answer_file':answer.name,'sha256':hashlib.sha256(answer.read_bytes()).hexdigest(),'chat_id':'chat123','evidence':'api-terminal','attachments':[{'name':'aichat_test.txt','status':'unsupported_url','reference_type':'sandbox'}],'content_warning':True}
        report.write_text(json.dumps(d));before=report.read_bytes()
        newer=dict(d,id='b'*32,chat_id='newer-chat',attachments=[])
        (root/('2026-12-19-10-10-00kimi-answer-'+'b'*32+'.json')).write_text(json.dumps(newer))
        source=root/'aichat_test.txt';source.write_bytes(b'AICHAT_FILE_OK') # synthetic test fixture, not a provider download
        try:a.recover_answer_file(jid,source,'wrong.txt');raise AssertionError('wrong name accepted')
        except ValueError:pass
        assert report.read_bytes()==before
        dest=a.recover_answer_file(jid[:12],source)
        assert dest.read_bytes()==source.read_bytes() and dest!=source
        after=json.loads(report.read_text());f=after['attachments'][0]
        assert f['source']=='user-selected' and f['sha256']==hashlib.sha256(source.read_bytes()).hexdigest()
        assert json.loads(next(root.glob('*kimi-recovery-backup-*.json')).read_text())==d
        assert answer.read_text()=='File made\n'
        assert a.latest_ask_chat()=='newer-chat' # importing old file must not change continue-last
        try:a.recover_answer_file(jid,source);raise AssertionError('duplicate import accepted')
        except ValueError:pass
        r=subprocess.run([sys.executable,str(Path(__file__).with_name('test_live_ask.py')),'--folder',str(root),'--job',jid,'--require-attachment','--expect-attachment-text','AICHAT_FILE_OK'],capture_output=True,text=True)
        assert r.returncode==0,r.stderr
        assert 'user-selected' in r.stdout
print('PASS: actual local bytes, exact unresolved reference, original report backup, SHA-256, duplicate rejection, targeted live verifier')
