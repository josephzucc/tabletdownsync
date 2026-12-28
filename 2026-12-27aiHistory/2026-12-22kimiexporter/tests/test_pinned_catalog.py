"""Live loopback test: latest messages order pinned chats above stale metadata; catalog persists during all."""
import importlib.util,tempfile,threading,io,contextlib
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private';target=d/'kimi.json';token=a.pairing_token()
    with a.make_server(target,token) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            rows=[{'id':'regular','title':'Regular','updated_at':'2026-12-17T10:00:00Z','last_activity_at':'2026-12-17T10:00:00Z','activity_source':'messages','sources':['history-api']},
                  {'id':'pin','title':'Pinned','updated_at':'2026-11-01T10:00:00Z','last_activity_at':'2026-12-18T10:00:00Z','activity_source':'messages','pinned':True,'sources':['pin-api']}]
            coverage={'history_count':1,'pinned_count':1,'sidebar_count':0,'total':2,'pin_status':'ok','pin_http':200}
            pagination={'end_reason':'empty-object','pages':2,'variant':'web-camel'}
            def claim():
                order=a.download_request('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})
                return {'id':order['id'],'claim':order['claim']}
            def launch(package,url):
                assert url=='https://www.kimi.ai/chat/history'
                auth=claim()
                a.download_request('progress',{**auth,'progress':{'stage':'activity','done':1,'total':2}})
                assert a.download_request('status')['progress']['done']==1
                result=a.download_request('catalog',{**auth,'chats':rows,'coverage':coverage,'history_pagination':pagination})
                assert result['tab_close']=='pending'
                a.download_request('tab-closed',{**auth,'close_state':'closed'})
                return True
            opts=SimpleNamespace(archive=target,cached=False,local=False,fast=False,choose=False,timeout=60,no_open=False,no_return=False,firefox_package='org.mozilla.firefox',debug=True)
            out=io.StringIO()
            def check_return():
                assert 'Pinned' in out.getvalue() and 'State: done' in out.getvalue() and 'Kimi tab closed' in out.getvalue()
            with contextlib.redirect_stdout(out),patch.object(a,'android_launch',side_effect=launch),patch.object(a,'return_termux',side_effect=check_return):
                assert a.run_list(opts)==0
            assert a.catalog_rows(target)['chats'][0]['id']=='pin'
            assert 'M*' in out.getvalue()
            a.download_request('start',{'all':True,'timeout':60});auth=claim()
            base=[{**x,'last_activity_at':None,'activity_source':'metadata'} for x in rows]
            a.download_request('plan',{**auth,'ids':['regular','pin'],'chats':base,'coverage':coverage,'history_pagination':pagination})
            assert a.catalog_rows(target)['chats'][0]['id']=='regular'
            for cid,date in [('regular','2026-12-17T10:00:00Z'),('pin','2026-12-18T10:00:00Z')]:
                c=conversation(cid,cid,['Q','A']);c['pinned']=cid=='pin'
                c['messages'][-1]['created_at']=date;c['last_activity_at']=date
                if cid=='pin':c['export_complete']=False;c['warnings']=['Additional block interpretation uncertain','Attachment unavailable: PRIVATE']
                bundle={'format':a.FORMAT,'provider':'Kimi','complete':c['export_complete'],'conversations':[c]}
                a.download_request('checkpoint',{**auth,'chat_id':cid,'bundle':bundle})
            final=a.download_request('history-finish',auth)
            assert final['warning_counts']=={'additional-blocks':1,'attachments':1}
            assert final['coverage']['pinned_count']==1 and final['coverage']['pinned_outside_history']==1 and final['coverage']['pinned_in_history']==0
            assert a.catalog_rows(target)['chats'][0]['id']=='pin'
            assert a.catalog_rows(target)['chats'][0]['activity_source']=='messages'
            assert not final['complete']
            assert 'PRIVATE' not in str(final['warning_counts'])
            with contextlib.redirect_stdout(io.StringIO()):
                assert a.show_catalog(target,local=True)[0]['id']=='pin'
        finally:server.shutdown();t.join()
print('PASS: merged catalog recency using message dates, progress, display before Android return, checkpoint catalog and redacted warning counts')
