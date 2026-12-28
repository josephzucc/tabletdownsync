"""Read-only diagnostic of latest local candidate and exact protection reasons."""
import importlib.util,tempfile,json,io,contextlib
from pathlib import Path
from test_kimi import conversation
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as d:
    d=Path(d);target=d/'kimi.json'
    c=conversation('SECRET_ID','SECRET_TITLE',['SECRET_QUESTION','[Reasoning shown by Kimi]\nSECRET_THOUGHT\nanswer'],False)
    c['include_reasoning']=True
    c['raw_records']=[{'role':'assistant','blocks':[{'file':{'id':'SECRET_FILE','name':'SECRET_FILENAME.pdf','url':'https://external.example/SECRET_PATH?SECRET_TOKEN=SECRET'}},{'SECRET_KEY':'SECRET_CONTENT'}]}]
    c['attachments']=[{'name':'SECRET_FILENAME.pdf','id':'SECRET_FILE','status':'unsupported_url'}]
    c['integrity']={'api_messages':2,'normalized_messages':2,'excluded_messages':0}
    def bundle(c):return {'format':a.FORMAT,'provider':'Kimi','conversations':[c]}
    a.merge_bundles([bundle(c)],target)
    old=target.read_bytes()
    newer=conversation('SECRET_ID','SECRET_TITLE',['SECRET_QUESTION','answer','another'],False)
    newer['raw_records']=[{'role':'assistant','blocks':[{'file':{'id':'SECRET_FILE','meta':{'name':'SECRET_FILENAME.pdf','downloadUrl':'https://cdn.kimi.ai/file/SECRET_PATH'}}},{'SECRET_KEY':'SECRET_CONTENT'}]}]
    newer['attachments']=[{'name':'SECRET_FILENAME.pdf','id':'SECRET_FILE','status':'unsupported_url'}]
    newer['include_reasoning']=False
    r=a.merge_bundles([bundle(newer)],target)
    assert r['stats']['protected']==1 and r['protection_reasons']=={'uncertain-replacement':1,'reasoning-not-requested':1}
    assert target.read_bytes()==old
    out=io.StringIO()
    with contextlib.redirect_stdout(out):p=a.diagnose_archive(a.read(target),target)
    result=json.loads(p.read_text());assert result['comparison']['latest_candidate_messages']==3
    assert result['comparison']['archive_messages_compared']==2
    assert result['comparison']['candidate_only_ids']==1
    assert result['comparison']['chats_with_reasoning_marker_absent_in_candidate']==1
    assert result['raw_structure']['url_values_by_class']=={'provider-family-other-host':1}
    assert result['raw_structure']['block_keys']['other']==1
    assert result['latest_attachment_states']=={'unsupported_url':1}
    assert 'SECRET' not in p.read_text() and 'cdn.kimi.ai' not in p.read_text()
    assert target.read_bytes()==old
    print('PASS: protected candidate comparisons, reasoning marker, attachment shapes, no private text or IDs, archive unchanged')
    a.write_catalog(target,[{'id':'SECRET_ID','title':'SECRET_TITLE','sources':[]}])
    a.file_stamp=lambda:'2026-12-18-15-59-21'
    o={};a.snapshot_catalog(target,o);p=d/o['catalog_snapshot']
    assert p.name=='2026-12-18-15-59-21kimi-catalog.json' and p.read_bytes()==(d/'kimi-catalog.json').read_bytes()
    o={};a.snapshot_catalog(target,o);assert o['catalog_snapshot'].endswith('kimi-catalog-2.json')
    assert p.exists()
    print('PASS: timestamped catalog snapshots and collision safety')
