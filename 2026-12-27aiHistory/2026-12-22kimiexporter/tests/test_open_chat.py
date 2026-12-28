#!/usr/bin/env python3
"""Catalog-to-exact-URL routing, Android intent mock and actual loopback claim/import."""
import importlib.util, tempfile, threading, json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)

def args(**kw):
    return SimpleNamespace(**{**dict(chat_id=None,all=False,open_chat=False,history_tab=False,no_open=False,
        no_return=True,timeout=60,reasoning=False,files=False,debug=False,firefox_package='org.mozilla.firefox'),**kw})

assert a.download_route(args(),['abc'])==('abc',[],False,'https://kimi.ai/chat/abc')
assert a.download_route(args(open_chat=True),['abc'])[0]=='abc'
assert a.download_route(args(chat_id='abc'),[])==('abc',[],False,'https://kimi.ai/chat/abc')
assert a.download_route(args(),['abc','def'])==(None,['abc','def'],True,'https://kimi.ai/chat/history')
assert a.download_route(args(history_tab=True),['abc'])==(None,['abc'],True,'https://kimi.ai/chat/history')
assert a.download_route(args(all=True),[])==(None,[],True,'https://kimi.ai/chat/history')
assert a.download_route(args(),[])==(None,[],False,None)
for v,ids in [(args(chat_id='https://evil.example/'),[]),(args(chat_id='_history_'),[]),
              (args(),['../bad']), (args(open_chat=True),['a','b']), (args(open_chat=True,no_open=True),['a']),
              (args(history_tab=True,chat_id='abc'),[])]:
    try:a.download_route(v,ids);raise AssertionError('unsafe or ambiguous route accepted')
    except ValueError:pass
print('PASS: single exact URL, multiple selections, history override, invalid identifiers and conflicting options')

with tempfile.TemporaryDirectory() as d:
    a.STATE=Path(d)/'state';target=Path(d)/'kimi.json';token=a.pairing_token()
    a.atomic_write(target.parent/'kimi-catalog.json',{'format':'aichat-catalog-v1','fetched_at':'2026-12-15',
        'chats':[{'id':'abc','title':'First'},{'id':'def','title':'Second'}]})
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        try:
            def launch(package,url=None):
                assert package=='org.mozilla.firefox' and url=='https://kimi.ai/chat/def'
                order=a.download_request('status');assert order['expected_id']=='def' and order['scope']=='current'
                # Simulate another active tab polling first, including the history tab.
                for cid in ('abc','_history_'):
                    assert a.download_request('claim',{'chat_id':cid,'extension_version':a.ASK_EXTENSION_VERSION}) is None
                claim=a.download_request('claim',{'chat_id':'def','extension_version':a.ASK_EXTENSION_VERSION})
                assert claim['chat_id']=='def'
                bundle={'format':a.FORMAT,'provider':'Kimi','complete':True,'conversations':[conversation('def','Second',['Q','A'])]}
                result=a.download_request('finish',{'id':claim['id'],'claim':claim['claim'],'bundle':bundle})
                if order['close_requested']:
                    assert result['tab_close']=='pending'
                    a.download_request('tab-closed',{'id':claim['id'],'claim':claim['claim'],'close_state':'closed'})
                else:assert result['tab_close']=='kept'
                return True
            with patch.object(a,'android_launch',side_effect=launch) as call,patch.object(a,'return_termux') as returned:
                assert a.run_download(args(archive=target,select='2',no_return=False))==0
                returned.assert_called_once()
                call.assert_called_once_with('org.mozilla.firefox','https://kimi.ai/chat/def')
            assert [c['id'] for c in a.read(target)['conversations']]==['def']
            # Interactive cached list uses same route without needing the user to open Kimi.
            with patch('builtins.input',return_value='2'),patch.object(a,'android_launch',side_effect=launch):
                assert a.run_list(args(archive=target,cached=True,choose=True))==0
            assert len(a.read(target)['conversations'])==1
        finally:srv.shutdown();t.join()
print('PASS: real CLI order created before launch; wrong tabs rejected; correct chat saved; interactive selection and deduplication')
