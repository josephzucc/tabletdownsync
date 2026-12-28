#!/usr/bin/env python3
"""Android intents mocked; pairing acknowledgement tested over actual loopback."""
import importlib.util, tempfile, threading, json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from urllib.request import Request, urlopen
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parent.parent/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with patch.object(a.shutil,'which',return_value='/mock/am'),patch.object(a.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout='Starting',stderr='')) as run:
    assert a.android_launch('org.mozilla.firefox')
    assert run.call_args.args[0]==['/mock/am','start','-a','android.intent.action.MAIN','-c','android.intent.category.LAUNCHER','-p','org.mozilla.firefox']
    assert a.android_launch('org.mozilla.firefox','https://kimi.ai/chat/history')
    assert '-d' in run.call_args.args[0]
    a.return_termux();assert run.call_args.args[0][-1]=='com.termux/.app.TermuxActivity'
with tempfile.TemporaryDirectory() as d:
    a.STATE=Path(d)/'state';token=a.pairing_token();target=Path(d)/'kimi.json'
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def post(path,body,auth=False):
            headers={'Content-Type':'application/json'}
            if auth:headers['Authorization']='Bearer '+token
            with urlopen(Request(f'http://127.0.0.1:{a.PORT}/api/v1/{path}',headers=headers,data=json.dumps(body).encode()),timeout=5) as r:return json.load(r)
        def launch(package,url=None):
            if package=='org.mozilla.firefox':
                code=url.rsplit('#',1)[1]
                assert post('pair',{'code':code})['token']==token
                assert post('browser-ready',{'code':code,'closed':True,'extension_version':a.ASK_EXTENSION_VERSION},True)['ok']
            return True
        try:
            with patch.object(a,'android_launch',side_effect=launch) as calls:
                assert a.open_pairing()
                assert calls.call_args_list[-1].args==('com.termux',)
        finally:srv.shutdown();t.join()
print('PASS: Android intent construction and simulated return, real HTTP pairing acknowledgement')
