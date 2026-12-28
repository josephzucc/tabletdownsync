#!/usr/bin/env python3
"""Verify quiet default, optional verbose, exact same archive semantics and receive diagnostics."""
import importlib.util, tempfile, threading, urllib.request, json, io, contextlib, warnings
from pathlib import Path
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('app',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
assert a.ASK_EXTENSION_VERSION=='1.1.31'
assert '1.1.16' in a.COMPATIBLE_EXTENSIONS and '1.1.16' in a.CLOSE_CAPABLE_EXTENSIONS
with warnings.catch_warnings():
    warnings.simplefilter('error',DeprecationWarning)
    assert a.safe_snapshot({'url':'https://example.test/a?token=redacted'})=={'url':'https://example.test/a'}
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);a.STATE=root/'private'
    token=a.pairing_token()
    def bundle(cid='a',scope='checkpoint'):
        return {'format':a.FORMAT,'provider':'Kimi','scope':scope,'complete':True,
                'conversations':[conversation(cid,cid,['Question','Answer'])]}
    def exercise(verbose):
        target=root/('verbose.json' if verbose else 'quiet.json')
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            with a.make_server(target,token,verbose=verbose) as srv:
                th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
                def req(path,data=None):
                    r=urllib.request.Request('http://127.0.0.1:8778/api/v1/'+path,
                        headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},
                        data=None if data is None else json.dumps(data).encode())
                    with urllib.request.urlopen(r,timeout=10) as res:return json.load(res)
                try:
                    # Merely querying status does not log or count an import.
                    for _ in range(5):assert req('status')['activity']['last_operation'] is None
                    assert req('import',bundle())['stats']['added']==1
                    assert req('import',bundle())['stats']['unchanged']==1
                    assert req('import',bundle('b','current'))['stats']['added']==1
                    # Old signed exporter compatibility, authenticated history checkpoints.
                    o=req('download/start',{'all':True,'timeout':60})['order']
                    c=req('download/claim',{'chat_id':'_history_','extension_version':'1.1.16'})['order']
                    auth={'id':o['id'],'claim':c['claim']}
                    req('download/plan',{**auth,'ids':['c']})
                    req('download/checkpoint',{**auth,'chat_id':'c','bundle':bundle('c')})
                    req('download/history-finish',auth)
                    o=req('download/start',{'chat_id':'d','timeout':60})['order']
                    c=req('download/claim',{'chat_id':'d','extension_version':'1.1.16'})['order']
                    req('download/finish',{'id':o['id'],'claim':c['claim'],'bundle':bundle('d','current')})
                    info=req('status')
                    v=info['activity']
                    assert info['verbose']==verbose
                    assert (v['panel_checkpoints'],v['panel_imports'],v['cli_checkpoints'],v['cli_single_downloads'])==(2,1,1,1)
                    assert (v['added'],v['unchanged'])==(4,1)
                    assert v['last_operation']=='cli_single_downloads' and v['last_received_at']
                    assert len(a.read(target)['conversations'])==4
                finally:srv.shutdown();th.join()
        assert ('Archive:' in out.getvalue())==verbose,out.getvalue()
        assert ('added=' in out.getvalue())==verbose
        return [c['messages'] for c in a.read(target)['conversations']]
    assert exercise(False)==exercise(True)
    # Standalone import/report remains verbose by default.
    out=io.StringIO()
    with contextlib.redirect_stdout(out):a.merge_bundles([bundle()],root/'manual.json')
    assert 'Archive:' in out.getvalue()
print('PASS: idle/status polls silent, HTTP imports quiet by default, verbose opt-in, panel vs CLI counters, old extension, identical archive, manual output and URL redaction')
