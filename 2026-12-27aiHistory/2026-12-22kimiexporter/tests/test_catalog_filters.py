import importlib.util,tempfile,io,contextlib,json
from pathlib import Path
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
with tempfile.TemporaryDirectory() as t:
    root=Path(t);archive=root/'kimi.json'
    rows=[{'id':'one','title':'ÚLTIMA conversación','updated_at':'2026-12-19T10:00:00Z'},{'id':'two','title':'Migración VB6 Suiza','updated_at':'2026-12-18T10:00:00Z'},{'id':'three','title':'Migración Office','updated_at':'2026-12-17T10:00:00Z'}]
    a.write_catalog(archive,rows)
    assert [r['id'] for r in a.filter_catalog(rows,2)]==['one','two']
    assert [r['id'] for r in a.filter_catalog(rows,query='MIGRACION')]==['two','three']
    assert [r['id'] for r in a.filter_catalog(rows,query='suiza')]==['two']
    out=io.StringIO()
    with contextlib.redirect_stdout(out):shown=a.show_catalog(archive,limit=1,query='migracion',ids=True)
    assert shown[0]['catalog_index']==2 and 'ID: two' in out.getvalue() and 'three' not in out.getvalue()
    assert a.parse_selection('2',shown)==['two'];assert a.parse_selection('all',shown)==['two']
    for selection in ['1','2-3','3']:
        try:a.parse_selection(selection,shown);raise AssertionError('filtered-out row accepted')
        except ValueError:pass
    try:a.filter_catalog(rows,0);raise AssertionError('invalid limit')
    except ValueError:pass
print('PASS: recent limits, accent/case-insensitive title filter, exact IDs, original stable indices and filtered selection')
