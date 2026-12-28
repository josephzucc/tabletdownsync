import importlib.util,tempfile,json,io,hashlib,base64
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from types import SimpleNamespace
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);state=None;calls=[]
    def status(action):
        assert action=='status'
        return state
    def ask(opts):
        global state
        calls.append(opts.ai)
        assert opts.url==['https://example.org/shared'] and opts.question=='Question'
        assert (opts.chat_id,opts.tab)==(('existing',7) if opts.ai=='claude' else (None,None))
        jid=f'{len(calls):032x}'
        state=dict(id=jid,provider=opts.ai,test_run_id=opts.test_run_id,state='failed')
        if opts.ai=='lumo' and opts.files:return 1
        d=dict(id=jid,provider=opts.ai,prompt=a.build_prompt(opts.question,opts.url),format='md',files=True,
               expected_chat_id=opts.chat_id,test_run_id=opts.test_run_id)
        res=a.save_ask_result(d,dict(question=d['prompt'],provider=opts.ai,chat_id=opts.chat_id or 'real',
                message_id='assistant-new',answer='Answer '+opts.ai,evidence='api-terminal' if opts.ai=='kimi' else 'user-confirmed',
                attachments=[dict(name='sample.txt',status='downloaded',data_b64=base64.b64encode(b'actual bytes').decode(),bytes=12)] if opts.ai=='claude' and opts.files else [],content_warning=False))
        state.update(state='done',**res)
        return 0
    opts=SimpleNamespace(ai=['kimi','lumo','claude','kimi'],question='Question',question_option=None,question_file=None,
        url=['https://example.org/shared'],chat=['claude=existing'],tab=['claude=7'],timeout=120,download_wait=60,
        archive=root/'kimi.json',format='md',files=True,manual_send=False,reasoning=False,keep_tab=True,
        debug=False,download_dir=None,firefox_package='org.mozilla.firefox')
    with patch.object(a,'HERE',root),patch.object(a,'require_current_server'),patch.object(a,'ask_request',side_effect=status),patch.object(a,'run_ask',side_effect=ask):
        with redirect_stdout(io.StringIO()) as out:assert a.run_ask_many(opts)==2
        assert calls==['kimi','lumo','claude']
        d=json.loads(next(root.glob('*aichat-multi-*.json')).read_text())
        raw=(root/d['answer_file']).read_bytes()
        assert hashlib.sha256(raw).hexdigest()==d['sha256']
        assert 'Answer kimi' in out.getvalue() and 'Answer claude' in out.getvalue() and 'failed' in out.getvalue()
        assert [x['state'] for x in d['providers']]==['done','failed','done']
        attachment=d['providers'][2]['attachments'][0]
        assert attachment['status']=='downloaded' and (root/attachment['local_file']).read_bytes()==b'actual bytes'
        assert hashlib.sha256(b'actual bytes').hexdigest()==attachment['sha256']
        # A successful run returns zero and defaults to all five supported providers.
        opts.ai=['all'];opts.files=False
        with redirect_stdout(io.StringIO()):assert a.run_ask_many(opts)==0
        assert calls[-5:]==['kimi','gemini','lumo','chatgpt','claude']
        # A stale status cannot be treated as a response or permit further submits.
        with patch.object(a,'run_ask',return_value=0):
            with redirect_stdout(io.StringIO()):assert a.run_ask_many(opts)==2
        d=next(x for x in [json.loads(p.read_text()) for p in root.glob('*aichat-multi-*.json')] if x['providers'][0]['state']=='unverified')
        assert [x['state'] for x in d['providers']]==['unverified']+['not-started']*4
print('PASS: multi-ask ordering, deduplication, exact attribution, continuation selection, public URL forwarding, partial output, stale-job refusal')
