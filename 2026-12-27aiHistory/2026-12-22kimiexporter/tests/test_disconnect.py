#!/usr/bin/env python3
"""Real server subprocess test on 8778. Stop your normal server first."""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from test_kimi import conversation

app = Path(__file__).resolve().parents[1] / 'aichat.py'
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    env = {**os.environ, 'HOME': d}
    target = root / 'kimi.json'
    command = [sys.executable, str(app), '--archive', str(target)]
    def cli(*args, check=True):
        return subprocess.run(command+list(args), env=env, capture_output=True, text=True, check=check, timeout=20)
    assert 'already stopped' in cli('disconnect').stdout
    token=cli('token').stdout.strip()
    def req(path, data, auth=token, origin=None):
        h={'Authorization':'Bearer '+auth,'Content-Type':'application/json'}
        if origin: h['Origin']=origin
        r=Request('http://127.0.0.1:8778/api/v1/'+path,data=json.dumps(data).encode(),headers=h)
        try:
            with urlopen(r,timeout=5) as response: return response.status,json.load(response)
        except HTTPError as e: return e.code,json.load(e)
    for alias in ('server','serve'):
        p=subprocess.Popen(command+[alias],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True)
        try:
            for _ in range(50):
                r=cli('server-status',check=False)
                if r.returncode==0:break
                assert p.poll() is None, p.stderr.read()
                time.sleep(.1)
            else: raise AssertionError('server did not start')
            info=json.loads(r.stdout);assert info['pid']==p.pid and info['disconnect_supported']
            bundle={'format':'buscarai-kimi-v1','provider':'Kimi','complete':True,
                    'conversations':[conversation('abc','T',['Q','A'])]}
            assert req('import',bundle)[0]==200
            before=target.read_bytes()
            assert req('disconnect',{'pid':p.pid},auth='bad')[0]==401
            assert req('disconnect',{'pid':p.pid},origin='moz-extension://test')[0]==403
            assert req('disconnect',{'pid':p.pid+1})[0]==400
            assert req('download/start',{'timeout':60})[0]==200
            assert 'port 8778 released' in cli('disconnect').stdout
            assert p.wait(timeout=10)==0
            assert target.read_bytes()==before and cli('token').stdout.strip()==token
            assert 'already stopped' in cli('disconnect').stdout
        finally:
            if p.poll() is None: p.terminate();p.wait(timeout=10)
            p.stderr.close()
    print('PASS: server/serve, authenticated disconnect, forbidden browser and wrong PID, pending order, restart, archive/token preserved')
