#!/usr/bin/env python3
"""Simulate unsupported locks on shared storage and HTTP write failure."""
import errno, importlib.util, json, os, tempfile, threading
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private'; target=d/'shared'/'kimi.json'; token=a.pairing_token()
    bundle={'format':a.FORMAT,'provider':'Kimi','complete':True,'conversations':[conversation('abc','T',['Q','A'])]}
    real_flock=a.fcntl.flock
    def restricted(lock, flag):
        path=Path(os.readlink(f'/proc/self/fd/{lock.fileno()}'))
        if path.is_relative_to(target.parent): raise OSError(errno.ENOTSUP,'Operation not supported')
        return real_flock(lock,flag)
    with patch.object(a.fcntl,'flock',restricted):
        a.storage_check(target)
        with a.archive_lock(target): a.merge_bundles([bundle],target)
        assert not target.with_name('.kimi.json.lock').exists()
        original=target.read_bytes(); a.storage_check(target); assert target.read_bytes()==original
    print('PASS: private locks work when shared-directory flock is unsupported; probe does not modify archive')
    with a.make_server(target,token) as srv:
        t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
        def req(path,data):
            r=Request('http://127.0.0.1:8778/api/v1/'+path,data=json.dumps(data).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
            try:
                with urlopen(r,timeout=5) as response:return response.status,json.load(response)
            except HTTPError as e:return e.code,json.load(e)
        try:
            bundle['conversations'][0]['messages'].append({'role':'user','id':'more','content':'More'})
            with patch.object(a.os,'replace',side_effect=OSError(errno.EACCES,'Permission denied')):
                code,data=req('import',bundle);assert code==500 and 'Permission denied' in data['error'] and 'replace archive' in data['error']
                order=a.download_request('start',{'timeout':60});assert order['last_browser_poll'] is None
                claim=req('download/claim',{'chat_id':'abc'})[1]['order'];assert claim['last_browser_poll']['chat_id']=='abc'
                code,data=req('download/finish',{'id':order['id'],'claim':claim['claim'],'bundle':bundle})
                assert code==500 and 'replace archive' in data['error']
                status=a.download_request('status');assert status['state']=='failed' and 'Permission denied' in status['error']
                assert target.read_bytes()==original
            assert req('import',bundle)[0]==200
        finally:srv.shutdown();t.join()
    print('PASS: detailed HTTP errors, failed CLI order, original archive preserved, retry works')
