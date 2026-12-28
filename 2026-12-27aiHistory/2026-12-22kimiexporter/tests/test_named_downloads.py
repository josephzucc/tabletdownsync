"""Regression: real byte transfer from DownloadSync; no browser traffic or private prompts."""
import importlib.util,tempfile,json,time,zipfile,hashlib
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
assert a.expected_output_names('Crea un único archivo llamado «01_demanda_microsoft_legacy_suiza.md», en español, UTF-8 y Markdown.')==['01_demanda_microsoft_legacy_suiza.md']
assert a.expected_output_names('Crea dos archivos llamados a.txt y b.zip.')==['a.txt','b.zip']
assert a.expected_output_names('Lee datos.csv y resume el contenido.')==[]
assert a.expected_output_names('Crea un fichero.', ['informe con espacios.md','comprimido.zip'])==['informe con espacios.md','comprimido.zip']
try:a.expected_output_names('Crea fichero.', ['../bad.txt'])
except ValueError:pass
else:raise AssertionError('unsafe name accepted')
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'DownloadSync';dl.mkdir();out=dl/'work';out.mkdir()
    with patch.object(a,'HERE',out),patch.object(a,'STATE',root/'private'):
        assert a.firefox_download_dir()==dl
        (dl/'report.md').write_text('OLD')
        (dl/'unrelated.txt').write_text('DO NOT MOVE')
        before=a.download_snapshot(dl)
        o=a.AskOrder(journal=True)
        s=o.handle('start',dict(question='Create report.md and files.zip',provider='gemini',files=True,
                expected_files=['report.md','files.zip'],watch_downloads=True,close_tab=True),None,False)
        c=o.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=s['id'],claim=c['claim']);o.handle('arm',d,None,False)
        o.handle('progress',dict(**d,stage='verified-before-submit',structure={'draft_verified':1}),None,False)
        o.handle('progress',dict(**d,stage='submitted-once',chat_id='actual-chat'),None,False)
        state=o.public()
        assert state['draft_verified'] and state['submission_clicked'] and state['chat_id']=='actual-chat'
        fresh=dl/'report (1).md';fresh.write_text('# actual downloaded report\n')
        zz=dl/'files.zip'
        with zipfile.ZipFile(zz,'w',compression=zipfile.ZIP_STORED) as z:z.writestr('big.txt',b'x'*(11*1024*1024))
        digest=a.file_digest(zz)
        partial=dl/'files.zip.part';partial.write_text('partial')
        scans={'stable':{},'receipts':{}}
        a.collect_requested_downloads(state,dl,before,scan_state=scans)
        time.sleep(2.1)
        a.collect_requested_downloads(state,dl,before,scan_state=scans)
        assert not fresh.exists() and zz.exists() and partial.exists()
        assert (dl/'report.md').read_text()=='OLD' and (dl/'unrelated.txt').exists()
        assert scans['receipts']['report.md']['local_file'].endswith('gemini-'+state['id']+'-report.md')
        # A file downloaded before completion must not manufacture a completed answer.
        assert o.public()['state']=='armed' and not list(out.glob('*respuesta-*'))
        r=o.handle('finish',dict(**d,provider='gemini',chat_id='actual-chat',message_id='assistant-real',
            question='Create report.md and files.zip',answer='# Response',evidence='dom-terminal',capture_source='dom',
            prompt_attribution='verified-draft',attachments=[]),None,False)
        assert r['tab_close']=='kept'
        rp=Path(r['report_file'])
        assert len(json.loads(rp.read_text())['attachments'])==2
        partial.unlink()
        assert a.collect_requested_downloads(r,dl,before,wait=5)==0
        report=json.loads(rp.read_text())
        assert report['prompt_attribution']=='verified-draft'
        ats={f['name']:f for f in report['attachments']}
        assert all(f['status']=='downloaded' for f in ats.values())
        assert a.file_digest(out/ats['files.zip']['local_file'])==digest and not zz.exists()
        with zipfile.ZipFile(out/ats['files.zip']['local_file']) as z:assert z.testzip() is None
        assert (out/ats['report.md']['local_file']).read_text()=='# actual downloaded report\n'
        # Old job with zero recognized references: operator explicitly binds exact names.
        old=a.AskOrder(journal=True);s=old.handle('start',dict(question='Create archive.zip',provider='claude'),None,False)
        c=old.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=s['id'],claim=c['claim']);old.handle('arm',d,None,False);old.cancel()
        one=dl/'archive.zip';two=dl/'archive (1).zip'
        one.write_bytes(b'original');two.write_bytes(b'other')
        assert a.collect_old_job(s['id'][:12],['archive.zip'],dl,3)==2
        assert one.exists() and two.exists()
        two.unlink()
        assert a.collect_old_job(s['id'][:12],['archive.zip'],dl,4)==0
        assert not one.exists()
        assert a.native_receipts(s)['archive.zip']['status']=='downloaded'
        # Idempotent old-job receipt; no new question or answer created.
        assert a.collect_old_job(s['id'][:12],['archive.zip'],dl,3)==0
        assert len(list(out.glob('*respuesta-*')))==1
        # A mismatching or partial draft cannot claim verified-draft completion.
        bad=a.AskOrder();s=bad.handle('start',dict(question='Question',provider='chatgpt'),None,False)
        c=bad.handle('claim',dict(id=s['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=s['id'],claim=c['claim']);bad.handle('arm',d,None,False)
        try:bad.handle('finish',dict(**d,provider='chatgpt',chat_id='actual-chat',message_id='real',question='Question',
          answer='Answer',evidence='dom-terminal',capture_source='dom',prompt_attribution='verified-draft'),None,False)
        except ValueError:pass
        else:raise AssertionError('unverified draft accepted')
print('PASS: inferred names, multi-file and >10 MiB ZIP, early manual download, preview-independent recovery, old jobs, ambiguity, no false completion, hashes and source removal')
