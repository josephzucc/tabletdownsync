import importlib.util, tempfile, json, io
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t,patch.object(a,'HERE',Path(t)):
    root=Path(t);o=a.AskOrder(journal=True);run='f'*32
    s=o.handle('start',dict(question='PRIVATE PROMPT',provider='lumo',test_run_id=run,step='first'),None,False)
    jid=s['id'];p=next(root.glob('*aichat-job-*.json'))
    assert json.loads(p.read_text())['state']=='waiting'
    c=o.handle('claim',dict(id=jid,extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
    payload=dict(id=jid,claim=c['claim'])
    o.handle('arm',payload,None,False)
    o.handle('progress',dict(**payload,stage='waiting-for-send-button'),None,False)
    o.handle('fail',dict(**payload,error='PRIVATE ERROR'),None,False)
    d=json.loads(p.read_text())
    assert d['state']=='failed' and d['id']==jid and d['test_run_id']==run and d['step']=='first'
    assert [x['state'] for x in d['transitions']]==['waiting','claimed','armed','armed','failed']
    assert 'PRIVATE' not in p.read_text() and c['claim'] not in p.read_text()
    # Server reset does not discard jobs; a saved answer also reconstructs historical jobs.
    o=a.AskOrder(journal=True)
    s=o.handle('start',dict(question='test',provider='kimi',step='file',test_run_id=run),None,False)
    c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,provider='kimi'),None,False)
    payload=dict(id=s['id'],claim=c['claim'])
    o.handle('arm',payload,None,False)
    o.handle('finish',dict(**payload,provider='kimi',chat_id='chat-real',message_id='assistant-real',
        question='test',answer='OK',evidence='api-terminal',attachments=[dict(name='sample.txt',status='unsupported_url')]),None,False)
    old='a'*32
    a.atomic_write(root/'2026-01-01-00-00-00claude-answer-legacy.json',dict(format='aichat-answer-v1',id=old,provider='claude',chat_id='old-chat',attachments=[]))
    rows,invalid=a.job_rows([root]);assert invalid==0 and len(rows)==3
    assert {r['id']:r['state'] for r in rows}=={jid:'failed',old:'done',s['id']:'done'}
    assert a.latest_file_job('kimi')==s['id']
    def inv(**kw):
        args=SimpleNamespace(ai=None,limit=50,folder=[root],recursive=False,step=None,id=None,json=False)
        for k,v in kw.items():setattr(args,k,v)
        with redirect_stdout(io.StringIO()) as out:assert a.run_questions(args)==0
        return out.getvalue()
    assert jid in inv(ai='lumo') and 'waiting-for-send-button' in inv(id=jid[:12])
    assert '0 matching' in inv(ai='gemini') and 'No local question reports' in inv(ai='gemini')
    assert json.loads(inv(json=True))['count']==3
    assert 'chat-real' in inv(ai='kimi',step='file')
    # A previous suite without an ID is honestly marked unknown rather than inventing one.
    a.atomic_write(root/'2026-01-01-00-00-00aichat-provider-tests-old.json',dict(format='aichat-provider-test-v1',id=run,providers=[dict(provider='gemini',steps=[dict(step='first',state='failed',passed=False)])]))
    assert 'not recorded by older version' in inv(ai='gemini')
print('PASS: durable job states, transitions, privacy, historical report merge, filters, empty feedback, latest file selection')
