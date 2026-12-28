"""Offline recovery of actual renamed downloads versus derived preview text."""
import importlib.util,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);dl=root/'Download';dl.mkdir();sync=dl/'DownloadSync';sync.mkdir();out=sync/'work';out.mkdir()
    with patch.object(a,'HERE',out),patch.object(a,'STATE',root/'private'):
        o=a.AskOrder(journal=True);r=o.handle('start',dict(question='Create report.md',provider='gemini',expected_files=['report.md']),None,False)
        c=o.handle('claim',dict(id=r['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=r['id'],claim=c['claim']);o.handle('arm',d,None,False)
        o.handle('progress',dict(**d,stage='terminal-stabilizing'),None,False)
        report=o.handle('finish',dict(**d,provider='gemini',chat_id='chat',message_id='assistant',question='Create report.md',
            answer='Answer',evidence='dom-terminal',capture_source='dom',attachments=[dict(name='report.md',status='unsupported_url',
            reference_type='canvas',preview_text='EXACT_CONTENT')]),None,False)
        rp=Path(report['report_file'])
        before=rp.read_bytes()
        assert a.export_job_preview(r['id'],'report.md')==0
        assert rp.read_bytes()==before
        derived=next(out.glob('*PREVIEW-report.md'));assert derived.read_text()=='EXACT_CONTENT'
        assert a.locate_job_files(r['id'],['report.md'],[dl,sync])==2
        wrong=dl/'report.md.txt';wrong.write_text('WRONG')
        assert a.locate_job_files(r['id'],['report.md'],[dl,sync])==2
        try:a.collect_old_job(r['id'],['report.md'],None,5,wrong)
        except ValueError:pass
        else:raise AssertionError('mismatched preview accepted')
        assert wrong.exists() and rp.read_bytes()==before
        wrong.write_text('EXACT_CONTENT')
        assert a.collect_old_job(r['id'],['report.md'],None,5,wrong)==0
        assert not wrong.exists()
        f=json.loads(rp.read_text())['attachments'][0]
        assert f['status']=='downloaded' and f['source']=='user-selected-browser-download'
        assert (out/f['local_file']).read_text()=='EXACT_CONTENT' and derived.exists()
        assert a.locate_job_files(r['id'],[],[dl,sync])==0
        # Alias must require preview verification. A mislabeled or unrelated file remains intact.
        o=a.AskOrder(journal=True);r=o.handle('start',dict(question='Create sample.md',provider='gemini',expected_files=['sample.md']),None,False)
        c=o.handle('claim',dict(id=r['id'],extension_version=a.ASK_EXTENSION_VERSION,launch=True),None,False)
        d=dict(id=r['id'],claim=c['claim']);o.handle('arm',d,None,False)
        before=a.download_snapshot(sync)
        result=o.handle('finish',dict(**d,provider='gemini',chat_id='chat2',message_id='assistant2',question='Create sample.md',
            answer='Answer',evidence='dom-terminal',capture_source='dom',attachments=[dict(name='sample.md',status='unsupported_url',
            reference_type='canvas',native_export_format='txt',preview_text='MARKDOWN')]),None,False)
        wrong=sync/'sample.md';wrong.write_text('WRONG')
        assert a.collect_requested_downloads(result,sync,before,wait=3)==2
        assert wrong.exists() and wrong.read_text()=='WRONG'
        alias=sync/'sample.txt';alias.write_text('MARKDOWN')
        assert a.collect_requested_downloads(result,sync,before,wait=5)==0
        assert not alias.exists()
        f=json.loads(Path(result['report_file']).read_text())['attachments'][0]
        assert f['name']=='sample.md' and f['downloaded_name']=='sample.txt' and f['native_export_format']=='txt' and (out/f['local_file']).read_text()=='MARKDOWN'
print('PASS: diagnostic reads only, preview distinct, explicit renamed file mapped, content mismatch protected, exact preview alias verified')
