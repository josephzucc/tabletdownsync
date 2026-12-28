"""Synthetic raw-block/attachment persistence and real history-order HTTP tests."""
import base64, hashlib, importlib.util, json, tempfile, threading, io, contextlib
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private'; target=d/'kimi.json'; token=a.pairing_token()
    c=conversation('abc','T',['Q','A'],False)
    c['raw_records']=[{'role':'assistant','blocks':[{'multiStage':{'content':'New text','mystery':42}},{'think':{'text':'secret reasoning'}},{'file':{'url':'https://kimi.ai/file/a?token=SECRET','name':'x.pdf'}}], 'access_token':'SECRET'}]
    c['integrity']={'api_messages':2,'normalized_messages':2,'excluded_messages':0,'pagination_ended':True}
    data=b'%PDF fixture';c['attachments']=[{'id':'file1','name':'../../x.pdf','status':'downloaded','data_b64':base64.b64encode(data).decode(),'bytes':len(data)}]
    def bundle(c):return {'format':a.FORMAT,'provider':'Kimi','complete':False,'conversations':[c]}
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def req(action,body=None):
            r=Request('http://127.0.0.1:8778/api/v1/download/'+action,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},data=json.dumps(body).encode() if body is not None else None)
            try:
                with urlopen(r,timeout=5) as res:return res.status,json.load(res)
            except HTTPError as e:return e.code,json.load(e)
        try:
            order=req('start',{'all':True,'debug':True,'files':True})[1]['order']
            assert req('claim',{'chat_id':'_history_','extension_version':'1.1.7'})[0]==400
            assert req('status')[1]['order']['state']=='failed'
            order=req('start',{'all':True,'debug':True,'files':True})[1]['order']
            claim=req('claim',{'chat_id':'_history_','extension_version':a.ASK_EXTENSION_VERSION})[1]['order']
            b={'id':order['id'],'claim':claim['claim']}
            assert req('plan',{**b,'ids':['abc','def']})[0]==200
            assert req('checkpoint',{**b,'chat_id':'abc','bundle':bundle(c)})[0]==200
            assert req('checkpoint',{**b,'chat_id':'abc','bundle':bundle(c)})[0]==400
            assert req('history-error',{**b,'chat_id':'def','error':'fixture unavailable'})[0]==200
            done=req('history-finish',b)[1]['order']; assert done['state']=='done' and not done['complete'] and done['processed_chats']==2
            stored=a.read(target)['conversations'][0]; raw=(d/stored['raw_snapshot']).read_text(); assert 'New text' in raw and 'mystery' in raw and 'SECRET' not in raw and 'secret reasoning' not in raw
            file=stored['attachment_manifest'][0]; assert (d/file['local_file']).read_bytes()==data and file['sha256']==hashlib.sha256(data).hexdigest()
            assert '/' not in file['local_file'] and file['local_file'][19:].startswith('kimi-file-')
            assert stored['raw_snapshot'][19:].startswith('kimi-raw-')
            debug=next(d.glob(a.STAMP_GLOB+'kimi-debug-*.json')).read_text();assert 'multiStage' in debug and 'New text' not in debug
            assert next(d.glob(a.STAMP_GLOB+'kimi-history-*.json')).exists()
            assert next(d.glob(a.STAMP_GLOB+'kimi-integrity-*.json')).exists()
            print('PASS: history checkpoints, version guard, duplicate rejection, partial summary, redacted raw, structural debug, safe binary persistence')
            # Uncertain richer snapshot can update an uncertain earlier chat without losing message text.
            newer={**c,'messages':[dict(m) for m in c['messages']]};newer['messages'][1]['content']+='\nNew text'
            with a.archive_lock(target): result=a.merge_bundles([bundle(newer)],target)
            assert result['stats']['updated']==1
            assert 'New text' in a.read(target)['conversations'][0]['messages'][1]['content']
            print('PASS: non-destructive enrichment of previous incomplete chat')
            out=io.StringIO()
            with contextlib.redirect_stdout(out):a.audit_archive(a.read(target),target)
            audit=out.getvalue();assert '"hash_ok": 1' in audit and '"raw_snapshots_present": 1' in audit
            assert 'Latest history attempt' in audit and 'secret reasoning' not in audit and 'x.pdf' not in audit
            (d/file['local_file']).write_bytes(b'wrong')
            out=io.StringIO()
            with contextlib.redirect_stdout(out):a.audit_archive(a.read(target),target)
            assert '"hash_mismatch": 1' in out.getvalue()
            print('PASS: private-text-free audit and attachment hash verification')
        finally:srv.shutdown();t.join()
