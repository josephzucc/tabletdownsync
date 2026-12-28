"""Loopback HTTP state transitions; never contacts an AI provider."""
import importlib.util,tempfile,threading,urllib.request,urllib.error,json
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t,patch.object(a,'HERE',Path(t)),patch.object(a,'STATE',Path(t)/'private'):
    root=Path(t);token=a.pairing_token();target=root/'kimi.json';target.write_text('UNCHANGED')
    with a.make_server(target,token) as srv:
        th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
        def req(ns,action,data=None,auth=token,origin=None):
            headers={'Authorization':'Bearer '+auth,'Content-Type':'application/json'}
            if origin:headers['Origin']=origin
            r=urllib.request.Request('http://127.0.0.1:8778/api/v1/'+ns+'/'+action,
               headers=headers,data=json.dumps(data).encode() if data is not None else None)
            try:
                with urllib.request.urlopen(r,timeout=10) as res:return res.status,json.load(res)
            except urllib.error.HTTPError as e:return e.code,json.load(e)
        def ok(action,data=None):
            code,d=req('webhistory',action,data);assert code==200,d;return d['order']
        try:
            assert req('webhistory','status',auth='bad')[0]==401
            start=dict(provider='claude',kind='download',chat_id='abc',path='/chat/abc',timeout=60)
            assert req('webhistory','start',start,origin='moz-extension://x')[0]==400
            o=ok('start',start)
            assert req('ask','start',{'question':'No'})[0]==400
            assert req('download','start',{'timeout':60})[0]==400
            assert req('tabs','start',{})[0]==400
            assert req('webhistory','claim',dict(id=o['id'],extension_version='1.1.25'))[0]==400
            c=ok('claim',dict(id=o['id'],extension_version=a.ASK_EXTENSION_VERSION))
            assert 'claim' not in ok('status')
            payload=dict(id=o['id'],claim=c['claim'],provider='claude',path='/chat/abc',chat_id='abc',
                         messages=[dict(role='user',content='Q'),dict(role='assistant',content='A')])
            assert req('webhistory','finish',dict(payload,claim='wrong'))[0]==400
            assert req('webhistory','finish',dict(payload,provider='gemini'))[0]==400
            r=ok('finish',payload);assert r['state']=='done' and r['tab_close']=='pending' and r['complete'] is False
            ok('tab-closed',dict(id=o['id'],claim=c['claim'],close_state='closed'))
            assert ok('status')['tab_close']=='closed' and target.read_text()=='UNCHANGED'
        finally:srv.shutdown();th.join()
print('PASS: HTTP auth, CLI-only start, exclusivity with ask/download/tabs, version and claim checks, no Kimi mutation')
