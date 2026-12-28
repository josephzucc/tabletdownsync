#!/usr/bin/env python3
"""Authenticated HTTP integration, state machine, output integrity and CLI stdout isolation (no real Kimi calls)."""
import importlib.util, tempfile, threading, urllib.request, urllib.error, json, base64, hashlib, io, contextlib, sys, subprocess
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);k.HERE=root;k.STATE=root/'private'
    token=k.pairing_token();archive=root/'kimi.json';archive.write_text('ARCHIVE MUST NOT CHANGE')
    with k.make_server(archive,token) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        def req(action,data=None,origin=None,auth=token,ns='ask'):
            headers={'Authorization':'Bearer '+auth,'Content-Type':'application/json'}
            if origin:headers['Origin']=origin
            r=urllib.request.Request('http://127.0.0.1:8778/api/v1/'+ns+'/'+action,headers=headers,data=None if data is None else json.dumps(data).encode())
            try:
                with urllib.request.urlopen(r,timeout=10) as ans:return ans.status,json.load(ans)
            except urllib.error.HTTPError as e:return e.code,json.load(e)
        def ok(action,data=None,ns='ask'):
            status,res=req(action,data,ns=ns);assert status==200,res;return res['order']
        def start(**extra):
            return ok('start',{'question':'¿Pregunta?\nSegunda línea','links':['https://example.org/shared/abc'],'timeout':100,'format':'md','close_tab':True,**extra})
        try:
            assert req('status',auth='bad')[0]==401
            assert req('start',{'question':'bad'},origin='moz-extension://x')[0]==400
            assert req('start',{'question':'bad','links':['http://localhost/bad']})[0]==400
            o=start();jid=o['id'];assert 'prompt' not in o and 'claim' not in o
            assert req('start',{'question':'duplicate'})[0]==400
            assert req('start',{'timeout':30},ns='download')[0]==400
            assert ok('claim',{'id':'wrong','extension_version':k.ASK_EXTENSION_VERSION}) is None
            assert req('claim',{'id':jid,'extension_version':'1.1.16'})[0]==400
            c=ok('claim',{'id':jid,'extension_version':k.ASK_EXTENSION_VERSION})
            assert c['state']=='claimed' and 'https://example.org/shared/abc' in c['prompt']
            auth={'id':jid,'claim':c['claim']}
            assert ok('claim',{'id':jid,'extension_version':k.ASK_EXTENSION_VERSION}) is None
            assert req('arm',{**auth,'claim':'invalid'})[0]==400
            assert ok('resume',auth)['prompt']==c['prompt']
            assert req('finish',auth)[0]==400
            assert ok('arm',auth)['state']=='armed'
            assert req('arm',auth)[0]==400
            assert ok('resume',auth)['state']=='armed'
            answer='Respuesta completa.\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n'
            payload={**auth,'chat_id':'chat-123','message_id':'m-123','question':c['prompt'],'answer':answer,
                     'evidence':'api-terminal','attachments':[{'name':'../../escape.pdf','status':'downloaded','data_b64':base64.b64encode(b'hello').decode(),'bytes':5},
                        {'name':'missing.txt','status':'unsupported_url'}]}
            assert req('finish',{**payload,'question':'wrong'})[0]==400
            assert req('finish',{**payload,'evidence':'just-stable'})[0]==400
            assert req('finish',{**payload,'attachments':[{'name':'bad','status':'downloaded','data_b64':'not base64','bytes':2}]})[0]==400
            assert not list(root.glob('*respuesta-*'))
            done=ok('finish',payload);assert done['state']=='done' and done['tab_close']=='pending'
            assert Path(done['answer_file']).read_text()==answer.rstrip()+'\n'
            assert Path(done['answer_file']).parent==root
            assert len(Path(done['answer_file']).name.split('respuesta')[0])==19
            att=done['attachments'][0];assert (root/att['local_file']).read_bytes()==b'hello'
            assert att['sha256']==hashlib.sha256(b'hello').hexdigest()
            assert not (root.parent/'escape.pdf').exists()
            report=json.loads(Path(done['report_file']).read_text())
            assert 'prompt' not in report and 'https://example.org' not in json.dumps(report)
            tool=Path(__file__).with_name('test_live_ask.py')
            check=subprocess.run([sys.executable,str(tool),'--folder',str(root),'--expect','Respuesta completa.','--require-attachment'],capture_output=True,text=True)
            assert check.returncode==0,check.stderr
            assert req('finish',payload)[0]==400
            assert req('tab-closed',{**auth,'claim':'wrong','close_state':'closed'})[0]==400
            assert ok('tab-closed',{**auth,'close_state':'closed'})['tab_close']=='closed'
            assert archive.read_text()=='ARCHIVE MUST NOT CHANGE'
            o=ok('start',{'timeout':30},ns='download')
            assert req('start',{'question':'block'})[0]==400
            ok('cancel',{},ns='download');o=start(format='txt',files=False)
            c=ok('claim',{'id':o['id'],'extension_version':k.ASK_EXTENSION_VERSION})
            auth2={'id':o['id'],'claim':c['claim']};ok('arm',auth2)
            assert ok('cancel',{'id':o['id']})['state']=='cancelled'
            assert req('finish',{**payload,**auth2})[0]==400
            assert ok('resume',auth2) is None
            assert len(list(root.glob('*respuesta-kimi-*.md')))==1
            print('PASS: HTTP auth, CLI-only start, exclusivity, claim/arm/resume, exact question, completion proof, invalid attachments, safe names, hashes, no archive change, tab ack and cancellation')
            # Exercise real CLI polling through HTTP, with an independent test extension in a worker.
            new_answer='Exact stdout test Ω\n'
            def fake_browser():
                import time
                for _ in range(100):
                    o=ok('status')
                    if o and o['state']=='waiting':break
                    time.sleep(.02)
                c=ok('claim',{'id':o['id'],'extension_version':k.ASK_EXTENSION_VERSION});a={'id':c['id'],'claim':c['claim']}
                ok('arm',a)
                ok('finish',{**a,'chat_id':'chat-new','message_id':'msg-new','question':c['prompt'],'answer':new_answer,'evidence':'user-confirmed','attachments':[]})
            worker=threading.Thread(target=fake_browser);worker.start()
            args=SimpleNamespace(question='stdout test',question_file=None,question_option=None,url=[],archive=archive,format='txt',timeout=30,files=True,manual_send=False,reasoning=False,keep_tab=True,no_open=True,no_return=True,firefox_package='org.mozilla.firefox',debug=True)
            out,err=io.StringIO(),io.StringIO()
            with contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                rc=k.run_ask(args)
            worker.join();assert rc==0 and out.getvalue()==new_answer,(rc,out.getvalue(),err.getvalue())
            assert 'Firefox tab: kept' in err.getvalue()
            diag=next(root.glob('*kimi-ask-diagnostic.json'));assert 'stdout test' not in diag.read_text()
            assert len(list(root.glob('*respuesta-kimi-*.txt')))==1
            print('PASS: CLI stdout exactly answer, stderr progress, TXT output, redacted diagnostic')
        finally:server.shutdown();t.join()

# Explicit deadline and no resend after expiry, even without HTTP.
with patch.object(k.time,'monotonic',return_value=1):
    a=k.AskOrder();o=a.handle('start',{'question':'x','timeout':10},None,False)
    c=a.handle('claim',{'id':o['id'],'extension_version':k.ASK_EXTENSION_VERSION},None,False)
    a.handle('arm',{'id':c['id'],'claim':c['claim']},None,False)
with patch.object(k.time,'monotonic',return_value=12):
    assert a.public()['state']=='expired' and a.public()['submission_may_have_occurred']
    assert a.handle('resume',{'id':c['id'],'claim':c['claim']},None,False) is None
print('PASS: expired job cannot resume submission')
