#!/usr/bin/env python3
"""Real loopback server, synthetic catalog and selection."""
import importlib.util, tempfile, threading, json
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parent.parent/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    a.STATE=Path(d)/'state'; target=Path(d)/'kimi.json'; token=a.pairing_token()
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def req(action,body=None):
            r=Request(f'http://127.0.0.1:{a.PORT}/api/v1/download/{action}',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},data=json.dumps(body).encode() if body is not None else None)
            try:
                with urlopen(r,timeout=5) as h:return h.status,json.load(h)
            except HTTPError as e:return e.code,json.load(e)
        try:
            order=a.download_request('start',{'catalog':True,'timeout':60})
            claim=req('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})[1]['order']
            auth={'id':order['id'],'claim':claim['claim']}
            rows=[{'id':'a','title':'Old','created_at':'2025-01-01T00:00:00Z'},{'id':'b','title':'New','updated_at':'2026-01-01T00:00:00Z'},{'id':'c','title':'Unknown'}]
            pagination={'end_reason':'empty-object','pages':2,'variant':'web-camel'}
            assert req('catalog',{**auth,'chats':rows,'history_pagination':{**pagination,'pages':1}})[0]==400
            assert req('catalog',{**auth,'chats':[],'history_pagination':pagination})[0]==400
            assert req('catalog',{**auth,'chats':rows,'history_pagination':pagination})[0]==200
            assert a.catalog_rows(target)['history_pagination']==pagination
            assert a.download_request('status')['history_pagination']==pagination
            assert not target.exists()
            rows=a.catalog_rows(target)['chats'];assert [c['id'] for c in rows]==['b','a','c']
            assert a.parse_selection('2,1-2',rows)==['a','b'];assert a.parse_selection('all',rows)==['b','a','c']
            for bad in ['0','4','2-1','1,x','']:
                try:a.parse_selection(bad,rows);raise AssertionError(bad)
                except ValueError:pass
            order=a.download_request('start',{'selected_ids':['a','b'],'timeout':60})
            claim=req('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})[1]['order'];assert claim['selected_ids']==['a','b']
            auth={'id':order['id'],'claim':claim['claim']}
            assert req('plan',{**auth,'ids':['a','b','c']})[0]==400
            assert req('plan',{**auth,'ids':['a','b']})[0]==200
            for cid in ['a','b']:
                bundle={'format':a.FORMAT,'provider':'Kimi','complete':True,'conversations':[conversation(cid,cid,['Q','A'])]}
                assert req('checkpoint',{**auth,'chat_id':cid,'bundle':bundle})[0]==200
            assert req('history-finish',auth)[0]==200
            assert {c['id'] for c in a.read(target)['conversations']}=={'a','b'}
            assert a.download_request('status')['complete']
            order=a.download_request('start',{'all':True,'timeout':60})
            claim=req('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})[1]['order']
            auth={'id':order['id'],'claim':claim['claim']}
            assert req('plan',{**auth,'ids':['a','b'],'history_pagination':pagination})[0]==200
            assert a.download_request('status')['history_pagination']==pagination
            for cid in ['a','b']:
                bundle={'format':a.FORMAT,'provider':'Kimi','complete':True,'conversations':[conversation(cid,cid,['Q','A'])]}
                assert req('checkpoint',{**auth,'chat_id':cid,'bundle':bundle})[0]==200
            assert req('history-finish',auth)[0]==200
            status=a.download_request('status')
            assert status['history_pagination']==pagination
            report=json.loads((Path(d)/status['report_file']).read_text())
            assert report['history_pagination']==pagination and report['processed_chats']==2
        finally:srv.shutdown();t.join()
print('PASS: catalog only, descending dates, stable selection and range validation, selected IDs enforced, real checkpoint imports')
