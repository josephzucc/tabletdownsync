"""Real local HTTP test of the history failure diagnostic, no Kimi account."""
import importlib.util
import json
import tempfile
import threading
from pathlib import Path
from urllib.request import Request, urlopen
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private'; target=d/'kimi.json'; token=a.pairing_token()
    catalog=d/'kimi-catalog.json'; catalog.write_text('previous catalog')
    target.write_text('previous archive')
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def req(action,body):
            r=Request('http://127.0.0.1:8778/api/v1/download/'+action,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},data=json.dumps(body).encode())
            with urlopen(r,timeout=5) as res:return json.load(res)['order']
        try:
            a.file_stamp=lambda:'2026-12-18-12-34-56'
            paths=set()
            for opts in ({'catalog':True},{'all':True,'debug':True}):
                job=req('start',opts)
                claim=req('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})
                result=req('fail',{'id':job['id'],'claim':claim['claim'],'error':'Fixture unexpected shape',
                    'history_diagnostic':{'origin':'https://kimi.ai','operation':'ListChats','known_chats':0,'raw':'SECRET',
                    'attempts':[{'variant':'web-camel','page':1,'reason':'missing-chat-list','shape':'{data:{,other:3}}','http_status':0,'body':'SECRET'},
                                {'variant':'web-snake','page':1,'reason':'missing-chat-list','shape':'{SECRET:string}'}]}})
                assert result['state']=='failed'
                path=Path(result['diagnostic_file'])
                assert path.parent==d and path.name.startswith('2026-12-18-12-34-56kimi-history-diagnostic')
                assert path not in paths; paths.add(path)
                data=json.loads(path.read_text())
                assert data['attempts'][0]['shape']=='{data:{,other:3}}'
                assert data['attempts'][1]['shape']=='[redacted]'
                assert not any(x in path.read_text() for x in ('SECRET',token,claim['claim'],job['id']))
                assert catalog.read_text()=='previous catalog' and target.read_text()=='previous archive'
            print('PASS: catalog and all-history failure diagnosis saved beside archive; redaction; old files preserved')
        finally:srv.shutdown();t.join()
