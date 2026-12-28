"""Offline catalog, exact route and transcript archive protection."""
import importlib.util,tempfile,json,sys
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t,patch.object(a,'HERE',Path(t)),patch.object(a,'STATE',Path(t)/'private'):
    root=Path(t)
    for ai,path in [('claude','/chat/abc'),('chatgpt','/c/abc'),('gemini','/app/abc'),('lumo','/u/2/c/abc')]:
        h=a.WebHistoryOrder();o=h.handle('start',dict(provider=ai,kind='list'),None)
        assert h.active() and h.public().get('claim') is None
        try:h.handle('start',dict(provider=ai,kind='list'),None)
        except ValueError:pass
        else:raise AssertionError('duplicate active')
        c=h.handle('claim',dict(id=o['id'],extension_version=a.ASK_EXTENSION_VERSION),None)
        claim=dict(id=o['id'],claim=c['claim'])
        r=h.handle('finish',dict(**claim,provider=ai,rows=[dict(id='abc',path=path,title='Soberanía Digital',updated_at='2026-12-19T13:00:00Z'),
            dict(id='abc',path=path,title='duplicate'),dict(id='evil',path='https://evil.example/c/evil',title='bad'),
            dict(id='bad',path=path,title='mismatch'),dict(id='new',path=path.replace('abc','new'),title='reserved')]),None)
        assert r['count']==1 and r['complete'] is False
        d=a.latest_web_catalog(ai);assert d['chats'][0]['path']==path and d['chats'][0]['catalog_index']==1
        h.handle('tab-closed',dict(**claim,close_state='closed'),None)
        assert h.public()['tab_close']=='closed'
        def capture(messages,p=path):
            h=a.WebHistoryOrder();o=h.handle('start',dict(provider=ai,kind='download',chat_id='abc',path=path,title='Soberanía Digital'),None)
            c=h.handle('claim',dict(id=o['id'],extension_version=a.ASK_EXTENSION_VERSION),None)
            return h.handle('finish',dict(id=o['id'],claim=c['claim'],provider=ai,chat_id='abc',path=p,messages=messages),None)
        q=dict(role='user',content='Pregunta');ans=dict(role='assistant',content='Respuesta')
        old=[q,ans];add=[dict(role='user',content='Otra'),dict(role='assistant',content='Continuación')]
        assert capture(old)['import_state']=='added'
        assert capture(old)['import_state']=='unchanged'
        assert capture(old+add)['import_state']=='updated'
        assert capture(old)['import_state']=='protected'
        assert capture([q,dict(role='assistant',content='Alternative')])['import_state']=='protected'
        d=a.read_web_archive(ai);assert len(d['conversations'])==1 and len(d['conversations'][0]['messages'])==4
        try:capture(old,p=path.replace('abc','wrong'))
        except ValueError:pass
        else:raise AssertionError('Accepted unrelated route')
        assert len(d['conversations'][0]['messages'])==4
    assert a.web_path_id('lumo','/u/7/c/x')=='x'
    assert a.web_path_id('claude','/chat/x?secret=1') is None
    assert a.web_path_id('claude','//evil/chat/x') is None
    assert a.web_date('2026-02-31') is None
    # actual reader integration, optional path supplied by developer/TestTermux.
    if len(sys.argv)>1:
        spec=importlib.util.spec_from_file_location('reader',Path(sys.argv[1]).resolve());b=importlib.util.module_from_spec(spec);sys.modules['reader']=b;spec.loader.exec_module(b)
        from types import SimpleNamespace
        o=SimpleNamespace(desde=None,hasta=None,detalles=False,razonamiento=False)
        inputs=[]
        for ai in a.WEB_HISTORY:inputs+=b.cargar(str(a.web_archive_path(ai)))
        convs,_=b.construir(inputs,o)
        print('Reader conversation count:',len(convs))
        assert len(convs)==4 and {c.fuente for c in convs}==set(a.WEB_NAMES.values())
        assert all(len(c.inter)==2 for c in convs)
print('PASS: catalog, account-preserving routes, explicit dates, partial archive, dedup/version protection and reader integration')
