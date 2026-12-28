"""Offline cross-provider question routing, validation and attribution tests."""
import hashlib, importlib.util, io, json, subprocess, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stdout
from types import SimpleNamespace
script=Path(__file__).resolve().parents[1]/'aichat.py'
spec=importlib.util.spec_from_file_location('aichat',script)
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);state=None;calls=[]
    expected={ai:'Responde: AICHAT_'+ai.upper()+'\nSegunda línea '+ai
              for ai in ('lumo','chatgpt','gemini','claude','kimi')}
    paths={}
    for ai,question in expected.items():
        path=root/(ai+'.txt');path.write_text(question,encoding='utf-8-sig' if ai=='gemini' else 'utf-8')
        paths[ai]=str(path)
    unknown=root/'consulta especial.txt';unknown.write_text(expected['claude'],encoding='utf-8')
    opts=SimpleNamespace(ai=None,question=None,question_option=None,question_file=None,
        question_files=[paths[x] for x in ('lumo','chatgpt','gemini')]+['claude='+str(unknown)],
        url=['https://example.org/shared'],chat=[],tab=[],timeout=120,download_wait=60,archive=root/'kimi.json',
        format='md',files=False,manual_send=False,reasoning=False,keep_tab=True,debug=False,
        download_dir=None,firefox_package='org.mozilla.firefox')
    def status(action):
        assert action=='status';return state
    def ask(o):
        global state
        assert o.question==expected[o.ai]
        calls.append(o.ai);jid=f'{len(calls):032x}'
        prompt=a.build_prompt(o.question,o.url)
        d=dict(id=jid,provider=o.ai,prompt=prompt,format=o.format,files=False,test_run_id=o.test_run_id)
        res=a.save_ask_result(d,dict(question=prompt,provider=o.ai,chat_id='real',message_id='assistant-new',
            answer='Antwort '+o.ai,evidence='api-terminal' if o.ai=='kimi' else 'user-confirmed',attachments=[]))
        state=dict(id=jid,provider=o.ai,test_run_id=o.test_run_id,state='done',**res)
        return 0
    with patch.object(a,'HERE',root),patch.object(a,'require_current_server') as require,patch.object(a,'ask_request',side_effect=status),patch.object(a,'run_ask',side_effect=ask):
        with redirect_stdout(io.StringIO()) as out:assert a.run_ask_many(opts)==0
        assert calls==['lumo','chatgpt','gemini','claude']
        d=json.loads(next(root.glob('*aichat-multi-*.json')).read_text())
        assert d['question_mode']=='per-provider'
        for e in d['providers']:
            ai=e['provider'];assert e['question_file']==('consulta especial.txt' if ai=='claude' else ai+'.txt')
            assert e['prompt_sha256']==hashlib.sha256(a.build_prompt(expected[ai],opts.url).encode()).hexdigest()
            assert json.loads((root/e['report']).read_text())['prompt_sha256']==e['prompt_sha256']
            assert 'Antwort '+ai in out.getvalue() and e['question_file'] in out.getvalue()
        opts.question_files=[paths[x] for x in expected];opts.ai=['all']
        with redirect_stdout(io.StringIO()):assert a.run_ask_many(opts)==0
        assert calls[-5:]==['kimi','gemini','lumo','chatgpt','claude']
        opts.ai=['claude','lumo'];opts.question_files=[paths['lumo'],paths['claude']]
        assert a.multi_questions(opts)[0]==['claude','lumo']
        opts.ai=None
        def rejected(files,match,**overrides):
            args=SimpleNamespace(**{**vars(opts),'question_files':files,**overrides})
            before=len(calls);cached=require.call_count
            try:a.run_ask_many(args)
            except ValueError as exc:assert match in str(exc),str(exc)
            else:raise AssertionError('Expected validation failure')
            assert len(calls)==before and require.call_count==cached
        missing=root/'kimI.txt';broken=root/'kimi.txt';original=broken.read_bytes()
        rejected([paths['lumo'],str(missing)],'does not exist')
        rejected([paths['lumo'],paths['lumo']],'Duplicate')
        rejected([str(unknown)],'Unknown provider')
        rejected([paths['lumo']],'Provider/file mismatch',ai=['all'])
        rejected([paths['lumo']],'Provider/file mismatch',ai=['claude'])
        rejected([paths['lumo']],'Choose exactly one',question='conflict')
        broken.write_text('   ')
        rejected([paths['lumo'],paths['kimi']],'1–100000')
        broken.write_bytes(b'\xff\xfe\x00')
        rejected([paths['lumo'],paths['kimi']],'UTF-8')
        broken.write_bytes(original)
        # Corrupt report prompt attribution after actual response creation; never count it as valid.
        def wrong_hash(o):
            rc=ask(o);rp=Path(state['report_file']);d=json.loads(rp.read_text());d['prompt_sha256']='0'*64
            a.atomic_write(rp,d);return rc
        opts.question_files=[paths['lumo'],paths['claude']]
        with patch.object(a,'run_ask',side_effect=wrong_hash),redirect_stdout(io.StringIO()) as out:
            assert a.run_ask_many(opts)==2 and 'unverified' in out.getvalue() and 'not-started' in out.getvalue()
        assert calls[-1]=='lumo'
    # Actual CLI argument parsing and preflight fail locally without requiring a server.
    p=subprocess.run([sys.executable,str(script),'ask-many','--question-files',paths['lumo'],str(missing)],
                     capture_output=True,text=True)
    assert p.returncode!=0 and 'does not exist' in p.stderr and 'Server' not in p.stderr
print('PASS: four/five independent questions, explicit paths, UTF-8/BOM, provider mapping, preflight, prompt hash and no misrouting')
