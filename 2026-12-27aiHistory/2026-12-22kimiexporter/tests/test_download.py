#!/usr/bin/env python3
"""Exercise CLI orders via the real loopback server and a synthetic browser client."""
import importlib.util, tempfile, threading, subprocess, sys, json, os, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from test_kimi import conversation
HERE=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('aichat', HERE/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
assert a.DEFAULT==HERE/'kimi.json'
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private'; target=d/'kimi.json'; token=a.pairing_token()
    with a.make_server(target,token) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        def req(action,body=None,origin=None,auth=token):
            headers={'Authorization':'Bearer '+auth,'Content-Type':'application/json'}
            if origin:headers['Origin']=origin
            r=Request(f'http://127.0.0.1:8778/api/v1/download/{action}',headers=headers,
                      data=json.dumps(body).encode() if body is not None else None)
            try:
                with urlopen(r,timeout=5) as res:return res.status,json.load(res)
            except HTTPError as e:return e.code,json.load(e)
        origin='moz-extension://example'
        try:
            assert req('claim',{'chat_id':'abc'},origin)[1]['order'] is None
            assert req('start',{},origin)[0]==400
            assert req('start',{},auth='bad')[0]==401
            order=a.download_request('start',{'chat_id':'abc','timeout':60})
            assert order['state']=='waiting'
            assert req('claim',{'chat_id':'other'},origin)[1]['order'] is None
            claim=req('claim',{'chat_id':'abc'},origin)[1]['order']
            assert claim['state']=='reading' and 'claim' in claim
            assert 'claim' not in a.download_request('status')
            assert req('claim',{'chat_id':'abc'},origin)[1]['order'] is None
            bundle={'format':a.FORMAT,'provider':'Kimi','complete':True,'conversations':[conversation('abc','CLI test',['Q','A'])]}
            payload={'id':order['id'],'claim':claim['claim'],'bundle':bundle}
            assert req('finish',{**payload,'claim':'invalid'},origin)[0]==409
            bad={**bundle,'conversations':[conversation('other','Wrong',['Q','A'])]}
            assert req('finish',{**payload,'bundle':bad},origin)[0]==400
            assert not target.exists()
            assert req('finish',payload,origin)[0]==200
            result=a.download_request('status');assert result['state']=='done' and result['archive']==str(target)
            assert a.read(target)['conversations'][0]['id']=='abc'
            assert req('finish',payload,origin)[0]==409
            a.download_request('start',{'timeout':60});a.download_request('cancel',{})
            assert a.download_request('status')['state']=='cancelled'
            a.download_request('start',{'timeout':60});claim=req('claim',{'chat_id':'abc'},origin)[1]['order']
            assert req('fail',{'id':claim['id'],'claim':claim['claim'],'error':'mock failure'},origin)[0]==200
            assert a.download_request('status')['state']=='failed'
            print('PASS: CLI order, exact selection, authenticated claim, archive save, replay rejection, cancellation and failure')
        finally:server.shutdown();t.join()
# Run a copied script from an unrelated CWD; check that a real CLI import writes beside the script.
with tempfile.TemporaryDirectory() as d:
    d=Path(d); app=d/'app';app.mkdir(); cwd=d/'elsewhere';cwd.mkdir()
    script=app/'aichat.py';script.write_bytes((HERE/'aichat.py').read_bytes())
    src=d/'input.json';src.write_text(json.dumps({'format':a.FORMAT,'provider':'Kimi','conversations':[conversation('one','T',['Q','A'])]}))
    subprocess.run([sys.executable,str(script),'import',str(src)],cwd=cwd,check=True)
    assert (app/'kimi.json').is_file() and not (cwd/'kimi.json').exists()
    print('PASS: default archive beside script, independent of working directory')
