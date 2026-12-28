#!/usr/bin/env python3
"""Local HTTP and future job contract test; uses only port 8778, and a temporary archive."""
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import urllib.request
import urllib.error
import secrets
from test_kimi import conversation

HERE=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('kimi',HERE/'aichat.py')
k=importlib.util.module_from_spec(spec);spec.loader.exec_module(k)

with tempfile.TemporaryDirectory() as d:
    d=Path(d);k.STATE=d/'private';k.HERE=d
    token=k.pairing_token();assert len(token)==64 and k.pairing_token()==token
    archive=d/'kimi.json'
    with k.make_server(archive, token) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        def request(path,body=None,auth=token,headers=None):
            h={'Authorization':'Bearer '+auth,'Content-Type':'application/json'};h.update(headers or {})
            req=urllib.request.Request('http://127.0.0.1:8778'+path,headers=h,
                                       data=json.dumps(body).encode() if body is not None else None)
            try:
                with urllib.request.urlopen(req,timeout=10) as r:return r.status,json.load(r)
            except urllib.error.HTTPError as e:return e.code,json.load(e)
        try:
            assert request('/api/v1/status',auth='invalid')[0]==401
            assert request('/api/v1/pair-info',auth='')[1]['pairing']==1
            with urllib.request.urlopen('http://127.0.0.1:8778/pair') as response:
                assert token.encode() not in response.read()
            code=k.issue_pairing()
            assert code not in (k.STATE/'pairing.json').read_text()
            assert request('/api/v1/pair',{'code':'0'*64},auth='')[0]==401
            assert request('/api/v1/pair',{'code':code},auth='',headers={'Origin':'https://evil.example'})[0]==403
            assert request('/api/v1/pair',{'code':code},auth='',headers={'Host':'evil.example'})[0]==403
            assert request('/api/v1/pair',{'code':code},auth='',headers={'Origin':'moz-extension://example'})[1]['token']==token
            assert request('/api/v1/pair',{'code':code},auth='')[0]==401
            old=k.issue_pairing();new=k.issue_pairing()
            assert request('/api/v1/pair',{'code':old},auth='')[0]==401
            path=k.STATE/'pairing.json';data=json.loads(path.read_text());data['expires']=0;k.atomic_write(path,data)
            assert request('/api/v1/pair',{'code':new},auth='')[0]==401
            assert k.pairing_token()==token
            print('PASS: one-use pairing, invalid code, Origin/Host checks, superseded and expired links, persistent token')
            assert request('/api/v1/status',headers={'Host':'evil.example'})[0]==403
            assert request('/api/v1/status',headers={'Origin':'https://evil.example'})[0]==403
            assert request('/api/v1/status',headers={'Origin':'moz-extension://example'})[1]['port']==8778
            assert request('/api/v1/not-supported')[0]==404
            c=conversation('bridge','Test',['Question','Answer'])
            bundle={'format':k.FORMAT,'provider':'Kimi','complete':True,'conversations':[c],
                    'exported_at':'2026-12-14T20:00:00Z','token':'must-not-be-saved'}
            assert request('/api/v1/import',bundle,auth='invalid')[0]==401
            assert not archive.exists()
            status,result=request('/api/v1/import',bundle);assert status==200 and result['stats']['added']==1
            before=archive.read_bytes();assert b'must-not-be-saved' not in before
            assert request('/api/v1/import',bundle)[1]['stats']['unchanged']==1
            assert archive.read_bytes()==before
            assert request('/api/v1/import',{'format':k.FORMAT,'conversations':[{}]})[0]==400
            assert archive.read_bytes()==before
            assert request('/api/v1/import',{'format':k.FORMAT,'provider':'Lumo','conversations':[c]})[0]==400
            c['messages'].append({'role':'user','id':'extra','content':'More'})
            assert request('/api/v1/import',bundle)[1]['stats']['updated']==1
            backups=list(archive.parent.glob(k.STAMP_GLOB+'kimi-backup*.json')); assert len(backups)==1 and json.loads(backups[0].read_text())==json.loads(before)
            print('PASS: HTTP port, token, Host/Origin checks, import, repeat, invalid data rejection and previous copy')
        finally:server.shutdown();t.join()
    with k.make_server(archive,k.pairing_token()) as restarted:
        t=threading.Thread(target=restarted.serve_forever,daemon=True);t.start()
        try: assert request('/api/v1/status')[0]==200
        finally: restarted.shutdown();t.join()
    print('PASS: saved token still authenticates after server restart')
    job=k.prepare_job('Compare documents',['kimi','lumo'],['https://example.com/public'],'md')
    assert 'https://example.com/public' in job['prompt'] and job['targets']['kimi']['state']=='awaiting_manual_submission'
    try:k.render_answers(job)
    except ValueError:pass
    else:raise AssertionError('Incomplete job produced an answer file')
    for provider in job['targets']:job['targets'][provider]={'state':'received_manually','answer':'Actual test '+provider+'\n```py\nprint(1)\n```'}
    p=k.render_answers(job);assert p.name[19:].startswith('answer-') and p.parent==d and 'Actual test lumo' in p.read_text() and 'Actual test kimi' in p.read_text()
    try:k.prepare_job('Test',['kimi'],['http://127.0.0.1/private'],'txt')
    except ValueError:pass
    else:raise AssertionError('Non-HTTPS link accepted')
    print('PASS: local prompt preparation, explicit URLs, incomplete-job protection and combined answer output')
