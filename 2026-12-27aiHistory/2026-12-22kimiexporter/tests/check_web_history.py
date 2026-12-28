#!/usr/bin/env python3
"""Check real local web-history outputs without Firefox or displaying chat contents."""
import argparse, importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('aichat',Path(__file__).resolve().parents[1]/'aichat.py')
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--ai',nargs='+',choices=sorted(a.WEB_HISTORY),default=sorted(a.WEB_HISTORY))
args=p.parse_args();ok=True
for ai in args.ai:
    try:
        catalog=a.latest_web_catalog(ai);rows=catalog['chats']
        assert rows and catalog.get('complete') is False,'Empty or invalid catalog'
        assert len({r['id'] for r in rows})==len(rows),'Duplicate catalog IDs'
        assert all(a.web_path_id(ai,r['path'])==r['id'] and r['catalog_index']==i
                   for i,r in enumerate(rows,1)),'Invalid catalog path/index'
        archive=a.read_web_archive(ai);chats=archive['conversations']
        assert chats,'No downloaded chats'
        assert len({c['id'] for c in chats})==len(chats),'Duplicate archived chats'
        assert all(c.get('__fuente__')==a.WEB_NAMES[ai] and c['export_complete'] is False
                   and a.web_path_id(ai,c['path'])==c['id'] and
                   {m['role'] for m in c['messages']}=={'user','assistant'}
                   and all(isinstance(m['content'],str) and m['content'].strip() for m in c['messages'])
                   for c in chats),'Invalid archive records'
        print(ai,'PASS — catalog:',len(rows),'archived:',len(chats),'messages:',sum(len(c['messages']) for c in chats),
              'undated catalog:',sum(not r.get('updated_at') for r in rows))
    except (OSError,ValueError,TypeError,KeyError,AssertionError) as e:
        print(ai,'FAIL —',e);ok=False
print('Local format/path/roles only; does not establish full online history coverage.')
raise SystemExit(0 if ok else 2)
