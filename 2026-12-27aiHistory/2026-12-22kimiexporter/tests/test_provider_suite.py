import importlib.util,tempfile,json,hashlib,re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);state=None;calls=[];markers={}
    def ask(action):
        assert action=='status'
        return state
    def run(opts):
        global state
        p=opts.ai;calls.append((p,opts.chat_id,opts.files))
        jid=f'{len(calls):032x}'
        if p=='lumo':
            state={'id':jid,'state':'failed'};return 1
        chat=p+'-real';attachments=[]
        if opts.chat_id is None:
            marker=re.search(r'AICHAT_[A-Z]+_[0-9A-F]+',opts.question).group()
            markers[p]=marker;answer='OK'
        elif not opts.files:
            assert opts.chat_id==chat;answer=markers[p]
        else:
            assert opts.chat_id==chat
            name=re.search(r'aichat_\w+\.txt',opts.question).group();data=(markers[p]+'_FILE').encode()
            (root/name).write_bytes(data)
            attachments=[dict(name=name,status='downloaded',local_file=name,sha256=hashlib.sha256(data).hexdigest())]
            answer='Created'
        b=(answer+'\n').encode();f=root/(jid+'.md');f.write_bytes(b);report=root/(jid+'.json')
        report.write_text(json.dumps(dict(chat_id=chat,answer_file=f.name,sha256=hashlib.sha256(b).hexdigest(),evidence='user-confirmed',attachments=attachments)))
        state=dict(id=jid,state='done',report_file=str(report));return 2
    with patch.object(a,'HERE',root),patch.object(a,'require_current_server'),patch.object(a,'ask_request',side_effect=ask),patch.object(a,'run_ask',side_effect=run):
        args=SimpleNamespace(ai=['kimi','lumo','claude'],archive=root/'kimi.json',timeout=120,download_dir=None,firefox_package='org.mozilla.firefox',skip_files=False)
        assert a.run_provider_tests(args)==2
        d=json.loads(next(root.glob('*aichat-provider-tests-*.json')).read_text())
        assert [x['provider'] for x in d['providers']]==['kimi','lumo','claude']
        assert all(x['passed'] for x in d['providers'][0]['steps']+d['providers'][2]['steps'])
        assert len(d['providers'][1]['steps'])==2 and not d['providers'][1]['steps'][0]['passed']
        assert calls==[('kimi',None,False),('lumo',None,False),('claude',None,False),('kimi','kimi-real',False),('claude','claude-real',False),('kimi','kimi-real',True),('lumo',None,True),('claude','claude-real',True)]
print('PASS: sequential suite, exact continuation, content and hash, distinct jobs, failure isolation')
