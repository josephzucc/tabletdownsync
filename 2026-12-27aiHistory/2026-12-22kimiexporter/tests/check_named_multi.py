#!/usr/bin/env python3
"""Real-device verification of the dated short test; never sends messages or downloads."""
import argparse,hashlib,json,re,zipfile
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--tag',required=True)
p.add_argument('--folder',type=Path,default=Path(__file__).resolve().parents[1])
a=p.parse_args();root=a.folder.resolve()
if not re.fullmatch(r'\d{4}(?:-\d{2}){5}',a.tag):p.error('invalid test timestamp')
reports=[]
for f in root.glob('*aichat-multi-*.json'):
    try:
        d=json.loads(f.read_text(encoding='utf-8'))
        if d.get('format')=='aichat-multi-v1' and any(x.get('question_file')==a.tag+'test-lumo.txt' for x in d['providers']):
            reports.append(d)
    except (OSError,ValueError,TypeError,KeyError):continue
if len(reports)!=1:raise SystemExit('FAIL: expected one multi-provider test report')
def checked(name,digest,size=None):
    if not isinstance(name,str) or Path(name).name!=name:raise ValueError('unsafe local path')
    f=root/name
    if f.is_symlink() or f.resolve().parent!=root:raise ValueError('unsafe file')
    b=f.read_bytes()
    if hashlib.sha256(b).hexdigest()!=digest or size is not None and len(b)!=size:raise ValueError('SHA-256/size mismatch')
    return f,b
passed=0
for ai in ('lumo','chatgpt','gemini','claude'):
    row=next((x for x in reports[0]['providers'] if x['provider']==ai),{})
    marker=('AICHAT_'+ai.upper()+'_'+a.tag).encode()
    names=['aichat_'+ai+'_'+a.tag+'.md']
    if ai=='chatgpt':names+=['aichat_chatgpt_'+a.tag+'_second.txt','aichat_chatgpt_'+a.tag+'.zip']
    try:
        report=root/row['report']
        if report.resolve().parent!=root:raise ValueError('unexpected report path')
        d=json.loads(report.read_text(encoding='utf-8'))
        if d['id']!=row['job_id'] or d['provider']!=ai:raise ValueError('wrong provider/job')
        if d['prompt_sha256']!=hashlib.sha256((root/(a.tag+'test-'+ai+'.txt')).read_text(encoding='utf-8').strip().encode()).hexdigest():
            raise ValueError('wrong requested prompt')
        _,answer=checked(d['answer_file'],d['sha256'])
        text_ok=marker+b'_ANSWER' in answer
        auto=d['evidence'] in ('dom-terminal','ui-stop-to-idle','api-terminal') and d.get('prompt_attribution') in ('observed-user','verified-draft','api-user-match')
        print(ai, 'Job:',d['id'],'Answer marker:',text_ok,'Automatic completion:',auto,'Attribution:',d.get('prompt_attribution'))
        fs_ok=True
        for name in names:
            try:
                f=next(x for x in d['attachments'] if x['name']==name and x['status']=='downloaded')
                path,b=checked(f['local_file'],f['sha256'],f['bytes'])
                if name.endswith('.zip'):
                    with zipfile.ZipFile(path) as z:
                        good=[n for n in z.infolist() if not n.is_dir() and n.file_size<10240 and marker+b'_FILE' in z.read(n)]
                        if len(good)<2:raise ValueError('ZIP lacks two expected file contents')
                elif marker+b'_FILE' not in b:raise ValueError('file marker not found')
                print('  PASS:',name,len(b),'bytes; SHA-256 verified')
            except (StopIteration,OSError,ValueError,KeyError,zipfile.BadZipFile) as exc:
                fs_ok=False;print('  FAIL:',name,str(exc) or 'not downloaded')
        if text_ok and auto and fs_ok:passed+=1
    except (OSError,ValueError,KeyError,TypeError) as exc:print(ai,'FAIL:',row.get('state'),exc)
print('Fully passed:',passed,'/ 4 (automatic completion, prompt marker and actual file bytes)')
raise SystemExit(0 if passed==4 else 2)
