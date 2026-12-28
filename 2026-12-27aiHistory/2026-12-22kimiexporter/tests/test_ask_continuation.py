import importlib.util,tempfile,json
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError('unsafe operation accepted')
with tempfile.TemporaryDirectory() as tmp,patch.object(a,'HERE',Path(tmp)):
    o=a.AskOrder()
    def call(action,**kw):return o.handle(action,kw,None,False)
    s=call('start',question='Repeated question',provider='kimi',chat_id='chat-original')
    reject(lambda:call('claim',id=s['id'],extension_version=a.ASK_LEGACY_EXTENSION,chat_id='chat-original'))
    reject(lambda:call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,chat_id='wrong'))
    c=call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,chat_id='chat-original')
    d=dict(id=c['id'],claim=c['claim'],chat_id='chat-original')
    reject(lambda:call('arm',**d))
    reject(lambda:call('arm',**d,baseline_ids=['old','old']))
    assert call('arm',**d,baseline_ids=['old-user','old-answer'])['state']=='armed'
    assert 'baseline_ids' not in o.public() and o.public(True)['baseline_ids']==['old-user','old-answer']
    payload=dict(**d,provider='kimi',message_id='new-answer',question='Repeated question',answer='Fresh response',evidence='api-terminal',structure={'text':1,'unknown':2,'private_url':123})
    reject(lambda:call('finish',**dict(payload,message_id='old-answer')))
    reject(lambda:call('finish',**dict(payload,chat_id='wrong')))
    reject(lambda:call('finish',**dict(payload,provider='chatgpt')))
    final=call('finish',**payload)
    assert final['state']=='done' and final['structure']=={'text':1,'unknown':2}
    assert a.latest_ask_chat()=='chat-original'
    assert json.loads(Path(final['report_file']).read_text())['continued']
    for provider in ['gemini','lumo','chatgpt','claude']:
        reject(lambda:call('start',question='test',provider=provider,chat_id='local-synthetic'))
        s=call('start',question='test',provider=provider,chat_id='previous',tab_id=42,close_tab=True)
        assert not s['close_requested'] and s['tab_id']==42
        reject(lambda:call('claim',id=s['id'],extension_version=a.ASK_PREVIOUS_EXTENSION,launch=True))
        c=call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True)
        d=dict(id=c['id'],claim=c['claim'],chat_id='previous')
        reject(lambda:call('arm',**d))
        reject(lambda:call('arm',**dict(d,chat_id='wrong'),baseline_mode='manual'))
        call('arm',**d,baseline_mode='manual')
        payload=dict(**d,provider=provider,message_id='local-'+c['id']+'-assistant',question='test',answer='answer',evidence='user-confirmed',capture_source='manual-paste')
        reject(lambda:call('finish',**dict(payload,capture_source='dom')))
        assert call('finish',**payload)['state']=='done' 
        s=call('start',question='test',provider=provider)
        reject(lambda:call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION))
        c=call('claim',id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True)
        d=dict(id=c['id'],claim=c['claim'])
        call('arm',**d)
        payload=dict(**d,provider=provider,chat_id='local-'+c['id'],message_id='local-'+c['id']+'-assistant',question='test',answer='answer',evidence='user-confirmed',capture_source='manual-paste')
        reject(lambda:call('finish',**dict(payload,evidence='api-terminal')))
        r=call('finish',**payload)
        assert provider in Path(r['answer_file']).name and r['capture_source']=='manual-paste'
print('PASS: continuation rejects legacy, wrong chat, missing and duplicate baseline, old answer; provider isolation and manual evidence')
