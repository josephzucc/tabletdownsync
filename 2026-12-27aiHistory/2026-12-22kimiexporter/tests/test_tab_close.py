"""Real localhost terminal closure handshake and old-version safety."""
import importlib.util,tempfile,threading,io,contextlib
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d); a.STATE=d/'private';target=d/'kimi.json';token=a.pairing_token()
    with a.make_server(target,token) as server:
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        try:
            def finish(version,close=True):
                a.download_request('start',{'catalog':True,'close_tab':close})
                o=a.download_request('claim',{'chat_id':'_history_','extension_version':version})
                auth={k:o[k] for k in ('id','claim')}
                r=a.download_request('catalog',{**auth,'chats':[{'id':'abc','title':'Fixture'}]})
                return r,auth
            result,auth=finish('1.1.16');assert result['tab_close']=='pending'
            try:a.download_request('tab-closed',{**auth,'claim':'wrong','close_state':'closed'})
            except ValueError:pass
            else:raise AssertionError('Bad claim accepted')
            assert a.download_request('status')['tab_close']=='pending'
            original=a.download_request
            with patch.object(a.time,'sleep',side_effect=lambda _:original('tab-closed',{**auth,'close_state':'closed'})):
                assert a.wait_tab_close(result)=='closed'
            assert a.download_request('status')['tab_close']=='closed'
            r,_=finish('1.1.15');assert r['tab_close']=='unsupported'
            r,_=finish(a.VERSION,False);assert r['tab_close']=='kept'
            print('PASS: terminal persistence before closure, authenticated acknowledgement, bounded wait, old extension and keep-tab behavior')
        finally:server.shutdown();t.join()
