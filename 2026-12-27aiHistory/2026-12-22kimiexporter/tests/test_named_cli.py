"""Loopback HTTP + actual CLI orchestration with a fake browser and real named downloads."""
import contextlib,hashlib,importlib.util,io,json,tempfile,threading,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'DownloadSync';dl.mkdir();out=dl/'work';out.mkdir()
    with patch.object(a,'HERE',out),patch.object(a,'STATE',root/'private'):
        archive=out/'kimi.json';token=a.pairing_token()
        with a.make_server(archive,token) as server:
            server_thread=threading.Thread(target=server.serve_forever,daemon=True);server_thread.start()
            failures=[]
            def browser():
                try:
                    for _ in range(100):
                        o=a.ask_request('status')
                        if o and o['state']=='waiting':break
                        time.sleep(.05)
                    c=a.ask_request('claim',{'id':o['id'],'extension_version':a.ASK_EXTENSION_VERSION,'launch':True})
                    d={'id':o['id'],'claim':c['claim']}
                    a.ask_request('arm',d)
                    a.ask_request('progress',dict(**d,stage='verified-before-submit',structure={'draft_verified':1}))
                    a.ask_request('progress',dict(**d,stage='submitted-once',chat_id='real-chat'))
                    time.sleep(.5);(dl/'one.md').write_text('# real file')
                    time.sleep(3)
                    a.ask_request('finish',dict(**d,provider='gemini',chat_id='real-chat',message_id='new-assistant',question='Crea one.md y two.txt como archivos descargables.',
                        answer='REAL_ANSWER',evidence='dom-terminal',prompt_attribution='verified-draft',attachments=[]))
                    time.sleep(.5);(dl/'two.txt').write_text('second file')
                except Exception as e:failures.append(e)
            worker=threading.Thread(target=browser);worker.start()
            opts=SimpleNamespace(ai='gemini',question='Crea one.md y two.txt como archivos descargables.',question_file=None,question_option=None,
                url=[],archive=archive,format='md',timeout=30,files=True,manual_send=False,reasoning=False,
                keep_tab=False,no_open=True,no_return=True,firefox_package='org.mozilla.firefox',debug=True,download_wait=8,download_dir=dl,expect_file=[])
            stdout=io.StringIO();stderr=io.StringIO()
            try:
                with contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):rc=a.run_ask(opts)
                worker.join(timeout=10)
                assert not failures,failures
                assert rc==0,(rc,stderr.getvalue())
                assert stdout.getvalue()=='REAL_ANSWER\n',stdout.getvalue()
                d=json.loads(next(out.glob('*gemini-answer-*.json')).read_text())
                assert {x['name'] for x in d['attachments']}=={'one.md','two.txt'}
                for f in d['attachments']:
                    assert f['status']=='downloaded' and f['sha256']==a.file_digest(out/f['local_file'])
                assert not (dl/'one.md').exists() and not (dl/'two.txt').exists()
            finally:server.shutdown();server_thread.join()
print('PASS: CLI + authenticated loopback, expected file inference, manual download before and after answer, stdout isolation, receipts and final report')
