"""Filename regression, no credentials or Android required."""
import base64, importlib.util, json, tempfile, threading, copy
from pathlib import Path
from urllib.request import Request, urlopen
from test_kimi import conversation

spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
STAMP='2026-12-18-12-34-56'
a.file_stamp=lambda:STAMP
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private'; target=d/'kimi.json'
    c=conversation('abc','T',['Q','A'],True)
    c['raw_records']=[{'role':'assistant','text':'fixture'}]
    c['attachments']=[{'name':'file.txt','status':'downloaded','data_b64':base64.b64encode(b'test').decode(),'bytes':4}]
    def bundle(c):return {'format':a.FORMAT,'provider':'Kimi','debug':True,'conversations':[c]}
    a.merge_bundles([bundle(c)],target)
    first=target.read_bytes()
    stored=a.read(target)['conversations'][0]
    assert stored['raw_snapshot'].startswith(STAMP+'kimi-raw-')
    assert stored['attachment_manifest'][0]['local_file'].startswith(STAMP+'kimi-file-')
    assert a.merge_bundles([bundle(c)],target)['stats']['unchanged']==1
    assert target.read_bytes()==first
    for name,count in [('raw',1),('file',1),('debug',2),('integrity',2)]:
        assert len(list(d.glob(STAMP+'kimi-'+name+'-*')))==count,name
    assert len(list(d.glob(STAMP+'kimi-debug-*-2.json')))==1
    print('PASS: timestamps on raw, attachment, debug and integrity output; collision safety and deduplication')
    token=a.pairing_token()
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def req(action,body):
            r=Request('http://127.0.0.1:8778/api/v1/download/'+action,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},data=json.dumps(body).encode())
            with urlopen(r,timeout=5) as res:return json.load(res)['order']
        try:
            order=req('start',{'all':True,'debug':True,'files':True})
            claim=req('claim',{'chat_id':'_history_','extension_version':'1.1.14'})
            b={'id':order['id'],'claim':claim['claim']}
            req('plan',{**b,'ids':['def','ghi']})
            for ident in ['def','ghi']:
                req('checkpoint',{**b,'chat_id':ident,'bundle':bundle(conversation(ident,'T',['Q','A'],True))})
            done=req('history-finish',b)
            assert done['state']=='done'
            reports=list(d.glob(STAMP+'kimi-history-*.json'))
            backups=list(d.glob(STAMP+'kimi-backup-*.json'))
            assert len(reports)==len(backups)==1
            assert done['report_file']==reports[0].name
            assert json.loads(backups[0].read_text())==json.loads(first)
            assert len(a.read(target)['conversations'])==3
            print('PASS: signed 1.1.14 protocol claim accepted; one dated report and one pre-batch backup')
        finally:srv.shutdown();t.join()
