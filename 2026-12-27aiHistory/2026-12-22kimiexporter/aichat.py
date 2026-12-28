#!/usr/bin/env python3
"""Local Kimi archive manager and web-question bridge for Termux; standard library only."""
import argparse
import base64
import binascii
import errno
import fcntl
import hmac
import re
import hashlib
import shutil
import subprocess
import time
import threading
import socket
import secrets
import uuid
from contextlib import contextmanager
from urllib.parse import urlsplit
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

VERSION = '1.1.31'
ASK_EXTENSION_VERSION = '1.1.31'
ASK_LEGACY_EXTENSION = '1.1.18'
ASK_PREVIOUS_EXTENSION = '1.1.22'
ASK_OLDER_EXTENSION = '1.1.20'
COMPATIBLE_EXTENSIONS = {VERSION, ASK_EXTENSION_VERSION, ASK_LEGACY_EXTENSION, ASK_PREVIOUS_EXTENSION, ASK_OLDER_EXTENSION, '1.1.30', '1.1.29', '1.1.28', '1.1.27', '1.1.26', '1.1.25', '1.1.24', '1.1.23', '1.1.21', '1.1.17', '1.1.16', '1.1.15', '1.1.14'}
CLOSE_CAPABLE_EXTENSIONS = {VERSION, ASK_EXTENSION_VERSION, ASK_LEGACY_EXTENSION, ASK_PREVIOUS_EXTENSION, ASK_OLDER_EXTENSION, '1.1.30', '1.1.29', '1.1.28', '1.1.27', '1.1.26', '1.1.25', '1.1.24', '1.1.23', '1.1.21', '1.1.17', '1.1.16'}  # Older versions export but cannot confirm work-tab closure.
PORT = 8778
HERE = Path(__file__).resolve().parent
STATE = Path.home() / '.config' / 'buscarai-connector'
MAX_BODY = 128 * 1024 * 1024
PROVIDERS = ('kimi','lumo','gemini','muse','deepseek','apertus','euria','lechat','chatgpt','claude','duckai','qwen','perplexity')
DEFAULT = HERE / 'kimi.json'
FORMAT = 'buscarai-kimi-v1'


def read(path):
    with Path(path).open(encoding='utf-8-sig') as f:
        data = json.load(f)
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('conversations'), list):
        raise ValueError(f'{path}: not a compatible Kimi export')
    return data


def validate(c):
    if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id']:
        raise ValueError('Missing conversation id')
    if c.get('export_complete') not in (True,False,None): raise ValueError('Invalid completeness flag')
    if not isinstance(c.get('title'), str) or not c['title'].strip():
        raise ValueError(f"{c['id']}: missing title")
    if not isinstance(c.get('messages'), list) or not c['messages']:
        raise ValueError(f"{c['id']}: no messages")
    for m in c['messages']:
        if not isinstance(m, dict) or m.get('role') not in ('user', 'assistant') or not isinstance(m.get('content'), str) or not m['content'].strip():
            raise ValueError(f"{c['id']}: invalid message")
    for k in ('created_at','updated_at','captured_at','last_activity_at'):
        if c.get(k) is not None and not isinstance(c[k], (str,int,float)):
            raise ValueError('Invalid date field')
    if c.get('warnings') is not None and (not isinstance(c['warnings'],list) or not all(isinstance(w,str) for w in c['warnings'])):
        raise ValueError('Invalid warnings')
    for m in c['messages']:
        if m.get('id') is not None and not isinstance(m['id'],str): raise ValueError('Invalid message id')
        if m.get('created_at') is not None and not isinstance(m['created_at'],(str,int,float)): raise ValueError('Invalid message date')
    # Explicit field selection: never retain headers, tokens or unrelated account data.
    out = {k: c.get(k) for k in ('id', 'title', 'created_at', 'updated_at', 'warnings', 'export_complete', 'raw_message_count', 'captured_at','include_reasoning','integrity','raw_snapshot','attachment_manifest','last_activity_at','pinned')}
    out['pinned']=c.get('pinned') if type(c.get('pinned')) is bool else None
    out['__fuente__'], out['__voz__'] = 'Kimi', 'KIMI'
    out['messages'] = [{k: m.get(k) for k in ('id','role','created_at','content')} for m in c['messages']]
    return out


def instant(x):
    try:
        if isinstance(x, (int, float)) or isinstance(x,str) and re.fullmatch(r'\d+(?:\.\d+)?',x):
            n=float(x);return n/1000 if n>1e11 else n
        d = datetime.fromisoformat(x.replace('Z','+00:00'))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, AttributeError, OverflowError):
        return 0


def storage_error(stage, path, exc):
    return OSError(exc.errno, f'{stage}: {exc.strerror or str(exc)}', str(path))


# User-visible auxiliary files: local device time, second precision, no separator before base name.
STAMP_PATTERN = r'[0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}-[0-9]{2}'
STAMP_GLOB = '????-??-??-??-??-??'

def file_stamp():
    return datetime.now().astimezone().strftime('%Y-%m-%d-%H-%M-%S')

def dated_path(folder, name, stamp=None):
    """Choose a fresh filename, without overwriting an earlier same-second artifact."""
    folder=Path(folder)
    if Path(name).name!=name or not name:raise ValueError('Invalid output basename')
    stamp=stamp or file_stamp()
    if not re.fullmatch(STAMP_PATTERN,stamp):raise ValueError('Invalid file stamp')
    base=folder/(stamp+name)
    if not base.exists():return base
    p=Path(name)
    for n in range(2,100000):
        candidate=folder/(stamp+p.stem+'-'+str(n)+p.suffix)
        if not candidate.exists():return candidate
    raise ValueError('Too many files with the same timestamp and name')

def content_path(folder,name,stamp,legacy=None,verify=None):
    """Reuse identical content; never rename or invalidate previously stored references."""
    folder=Path(folder)
    base=Path(name)
    pattern=STAMP_PATTERN+re.escape(base.stem)+r'(?:-[0-9]+)?'+re.escape(base.suffix)
    candidates=sorted(p for p in folder.glob(STAMP_GLOB+base.stem+'*'+base.suffix)
                      if re.fullmatch(pattern,p.name))
    if legacy:candidates.insert(0,folder/legacy)
    for p in candidates:
        if p.is_file() and (verify is None or verify(p)):return p
    return dated_path(folder,name,stamp)

def backup_name(target,job_id=None):
    return target.stem+'-backup'+('-'+job_id if job_id else '')+(target.suffix or '.json')


def atomic_write(path, data):
    path = Path(path)
    stage = 'create directory'; tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stage = 'create temporary file'
        fd, tmp = tempfile.mkstemp(prefix='.kimi-', suffix='.tmp', dir=path.parent)
        stage = 'write and flush JSON'
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write('\n'); f.flush()
            stage = 'fsync temporary file'; os.fsync(f.fileno())
        stage = 'replace archive'; os.replace(tmp, path)
    except OSError as exc:
        raise storage_error(stage, path, exc) from exc
    finally:
        if tmp is not None:
            try: os.unlink(tmp)
            except FileNotFoundError: pass
            except OSError as exc: print('WARNING: cannot remove temporary file:', exc, file=sys.stderr, flush=True)


@contextmanager
def archive_lock(target):
    # Android shared storage may reject flock. Lock a stable path in private Termux storage instead.
    lock_dir = STATE / 'locks'
    lock_path = lock_dir / (hashlib.sha256(os.fsencode(Path(target).resolve())).hexdigest() + '.lock')
    try:
        lock_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        lock = open(lock_path, 'a')
    except OSError as exc:
        raise storage_error('open private lock', lock_path, exc) from exc
    with lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX)
        except OSError as exc: raise storage_error('acquire private lock', lock_path, exc) from exc
        yield


def storage_check(target):
    target = target.resolve()
    print('Version:', VERSION, flush=True)
    print('Archive:', target, flush=True)
    print('Private locks:', STATE / 'locks', flush=True)
    with archive_lock(target):
        print('Private lock: OK', flush=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.aichat-check-', dir=target.parent) as d:
            probe = Path(d) / 'probe.json'
            atomic_write(probe, {'test': 1})
            atomic_write(probe, {'test': 2})
            assert json.loads(probe.read_text(encoding='utf-8')) == {'test': 2}
        print('Create, write, fsync, replace, read, cleanup: OK', flush=True)
        if target.exists():
            read(target)
            if not os.access(target, os.W_OK): raise PermissionError(f'Existing archive not writable: {target}')
            print('Existing archive: readable, valid format, writable by access check', flush=True)
        else: print('Existing archive: not yet created', flush=True)
    print('Storage check: PASS (existing archive was not modified)', flush=True)


def merge(paths, target, allow_replace_shorter=False):
    bundles=[]
    for path in paths:
        if path.resolve() == target.resolve(): raise ValueError('Input and archive are the same file')
        bundles.append(read(path))
    with archive_lock(target):
        return merge_bundles(bundles, target, allow_replace_shorter)


def safe_snapshot(value, key='', depth=0, include_reasoning=False):
    """Defense in depth: no credential fields or signed URL queries in diagnostics."""
    if depth > 80: return '[depth limit]'
    secret = r'authorization|cookies?|kimi-auth|token|access[_-]?token|refresh[_-]?token|api[_-]?key|password|credentials?|signature|signed[_-]?url|data_b64'
    reasoning = r'think|thinking|reasoning|reasoning_content|thoughts'
    if isinstance(value, dict):
        return {k:safe_snapshot(v,k,depth+1,include_reasoning) for k,v in value.items()
                if not re.fullmatch(secret,k,re.I) and (include_reasoning or not re.fullmatch(reasoning,k,re.I))}
    if isinstance(value,list): return [safe_snapshot(v,key,depth+1,include_reasoning) for v in value]
    if isinstance(value,str) and re.search(r'(url|uri|link)$',key,re.I) and value.startswith(('https://','http://')):
        return re.split(r'[?#]',value,maxsplit=1)[0]
    return value


def schema_counts(value):
    counts={}
    def walk(v,path='',depth=0):
        if depth>40:return
        if isinstance(v,dict):
            for k,x in v.items():
                # Avoid recording arbitrary dictionary keys that might be personal data.
                safe=k if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,40}',k) else '<key>'
                name=(path+'.'+safe).lstrip('.')
                t=type(x).__name__; entry=name+':'+t
                counts[entry]=counts.get(entry,0)+1
                walk(x,name,depth+1)
        elif isinstance(v,list):
            for x in v:walk(x,path+'[]',depth+1)
    walk(value)
    return dict(sorted(counts.items()))


def save_extras(item, c, target, debug=False):
    folder=target.resolve().parent
    folder.mkdir(parents=True,exist_ok=True)
    ident=hashlib.sha256(c['id'].encode()).hexdigest()[:16]
    stamp=file_stamp()
    raw=item.get('raw_records')
    if raw is not None:
        if not isinstance(raw,list):raise ValueError('Invalid raw records')
        snapshot=safe_snapshot(raw,include_reasoning=item.get('include_reasoning') is True)
        digest=hashlib.sha256(json.dumps({'raw':snapshot,'normalized':c['messages']},ensure_ascii=True,sort_keys=True).encode()).hexdigest()[:16]
        dest=content_path(folder,f'kimi-raw-{ident}-{digest}.json',stamp,legacy=f'.kimi-raw-{ident}-{digest}.json')
        if not dest.exists():atomic_write(dest,{'format':'aichat-kimi-raw-v1','chat_id':c['id'],'records':snapshot,
                                                  'normalized_candidate':c['messages']})
        c['raw_snapshot']=dest.name
        if debug:
            atomic_write(dated_path(folder,f'kimi-debug-{ident}.json',stamp),{'format':'aichat-schema-v1','counts':schema_counts(snapshot),
                         'integrity':item.get('integrity')})
    manifest=[];total=0
    attachments=item.get('attachments',[])
    if not isinstance(attachments,list):raise ValueError('Invalid attachments')
    for a in attachments:
        if not isinstance(a,dict):raise ValueError('Invalid attachment')
        name=str(a.get('name') or 'attachment')[:300]
        info={'name':name,'id':a.get('id'),'status':str(a.get('status') or 'unknown')[:80]}
        if info['status']=='downloaded':
            encoded=a.get('data_b64')
            if not isinstance(encoded,str) or len(encoded)>14*1024*1024:raise ValueError('Invalid attachment size')
            try: data=base64.b64decode(encoded,validate=True)
            except (ValueError,binascii.Error) as exc:raise ValueError('Invalid attachment base64') from exc
            total+=len(data)
            if not data or len(data)>10*1024*1024 or total>24*1024*1024 or len(data)!=a.get('bytes'):
                raise ValueError('Attachment size mismatch or limit exceeded')
            digest=hashlib.sha256(data).hexdigest()
            safe=re.sub(r'[^A-Za-z0-9._-]+','_',name).strip('.')[:100] or 'attachment'
            name_on_disk=f'kimi-file-{ident}-{digest[:16]}-{safe}'
            dest=content_path(folder,name_on_disk,stamp,legacy=name_on_disk,
                              verify=lambda p: hashlib.sha256(p.read_bytes()).hexdigest()==digest)
            if not dest.exists():
                fd,tmp=tempfile.mkstemp(prefix='.aichat-file-',dir=folder)
                try:
                    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
                    os.replace(tmp,dest)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
            info.update(local_file=dest.name,sha256=digest,bytes=len(data))
        manifest.append(info)
    if manifest:c['attachment_manifest']=manifest
    if raw is not None or manifest:
        captured=datetime.now(timezone.utc).isoformat()
        atomic_write(dated_path(folder,f'kimi-integrity-{ident}.json',stamp),{'format':'aichat-integrity-v1','chat_id':c['id'],
                     'title':c['title'],'captured_at':captured,'integrity':c.get('integrity'),
                     'raw_snapshot':c.get('raw_snapshot'),'attachments':manifest,'warnings':c.get('warnings'),
                     'export_complete':c.get('export_complete')})


def merge_bundles(bundles, target, allow_replace_shorter=False, backup_path=None, *, emit=True):
    old = read(target) if target.exists() else {'conversations': []}
    chats = {c['id']: validate(c) for c in old['conversations']}
    stats = dict(added=0, updated=0, unchanged=0, protected=0)
    protection_reasons={}
    for bundle in bundles:
        if not isinstance(bundle,dict) or bundle.get('format') != FORMAT or not isinstance(bundle.get('conversations'),list):
            raise ValueError('Not a compatible Kimi export')
        if bundle.get('provider','Kimi') != 'Kimi': raise ValueError('Unexpected provider')
        if not bundle['conversations']: raise ValueError('Empty export')
        if bundle.get('exported_at') is not None and not isinstance(bundle['exported_at'],(str,int,float)): raise ValueError('Invalid export date')
        for item in bundle['conversations']:
            c = validate(item)
            c['captured_at'] = bundle.get('exported_at')
            save_extras(item,c,target,bundle.get('debug') is True)
            p = chats.get(c['id'])
            if p is not None and c.get('pinned') is None:c['pinned']=p.get('pinned')
            if p is None:
                chats[c['id']] = c; stats['added'] += 1; continue
            if p['messages'] == c['messages'] and p['title'] == c['title'] and p['updated_at'] == c['updated_at'] and p['export_complete'] == c['export_complete'] and p.get('raw_snapshot')==c.get('raw_snapshot') and p.get('attachment_manifest')==c.get('attachment_manifest') and p.get('last_activity_at')==c.get('last_activity_at') and p.get('pinned')==c.get('pinned'):
                stats['unchanged'] += 1; continue
            older = instant(c['updated_at']) and instant(p['updated_at']) and instant(c['updated_at']) < instant(p['updated_at'])
            shorter = len(c['messages']) < len(p['messages'])
            p_ids = {m['id'] for m in p['messages'] if m.get('id')}
            c_ids = {m['id'] for m in c['messages'] if m.get('id')}
            missing = bool(p_ids - c_ids) if c_ids else bool(p_ids)
            captured_older = instant(c.get('captured_at')) and instant(p.get('captured_at')) and instant(c['captured_at']) < instant(p['captured_at'])
            uncertain = c.get('export_complete') is not True
            if uncertain and p.get('export_complete') is not True and c_ids and p_ids <= c_ids:
                new_by_id={m['id']:m for m in c['messages']}
                uncertain=not all(m.get('id') in new_by_id and m['content'] in new_by_id[m['id']]['content'] for m in p['messages'])
            reasons=[]
            if older:reasons.append('older-chat-date')
            if captured_older:reasons.append('older-capture')
            if uncertain:reasons.append('uncertain-replacement')
            if p.get('include_reasoning') is True and c.get('include_reasoning') is not True:reasons.append('reasoning-not-requested')
            if shorter and not allow_replace_shorter:reasons.append('fewer-messages')
            if missing and not allow_replace_shorter:reasons.append('missing-message-ids')
            if reasons:
                for reason in reasons:protection_reasons[reason]=protection_reasons.get(reason,0)+1
                stats['protected'] += 1; continue
            chats[c['id']] = c; stats['updated'] += 1
    if not chats:
        raise ValueError('No valid conversations; archive not written')
    result = {'format': FORMAT, 'provider': 'Kimi', 'updated_at': datetime.now(timezone.utc).isoformat(),
              'conversations': sorted(chats.values(), key=lambda c: (instant(c['created_at']), c['id']))}
    if target.exists() and (stats['updated'] or stats['added']) and backup_path is not False:
        # Standalone import: one new dated backup; batch: keep the pre-first-change snapshot.
        backup=dated_path(target.resolve().parent,backup_name(target)) if backup_path is None else Path(backup_path)
        if not backup.exists():atomic_write(backup,old)
    if not target.exists() or stats['updated'] or stats['added']:
        atomic_write(target, result)
    if emit:
        print('Archive:', target)
        print(', '.join(f'{k}={v}' for k,v in stats.items()))
        report(result)
    return {'ok':True, 'stats':stats, 'total':len(chats), 'messages':sum(len(c['messages']) for c in chats.values()),'protection_reasons':protection_reasons}


def report(data):
    cs = data['conversations']
    print(f'{len(cs)} conversations; {sum(len(c["messages"]) for c in cs)} messages; '
          f'{sum(c.get("export_complete") is not True for c in cs)} marked incomplete or uncertain')


def pairing_token():
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = STATE / 'token'
    try:
        fd=os.open(path, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600)
        with os.fdopen(fd,'w') as f: f.write(secrets.token_hex(32)+'\n')
    except FileExistsError: pass
    os.chmod(path,0o600)
    token=path.read_text().strip()
    if len(token)!=64 or any(c not in '0123456789abcdef' for c in token): raise ValueError('Invalid local token file')
    return token


PAIR_TTL = 120


def issue_pairing():
    """Store only the digest of a short-lived, single-use enrollment code."""
    pairing_token()  # Ensure the persistent token exists, without displaying it.
    code = secrets.token_hex(32)
    path = STATE / 'pairing.json'
    with archive_lock(path):
        atomic_write(path, {'digest': hashlib.sha256(code.encode()).hexdigest(),
                            'expires': time.time() + PAIR_TTL})
    return code


def consume_pairing(code):
    if not isinstance(code, str) or len(code) != 64 or any(c not in '0123456789abcdef' for c in code):
        return False
    path = STATE / 'pairing.json'
    with archive_lock(path):
        try:
            data = json.loads(path.read_text())
        except (FileNotFoundError, ValueError):
            return False
        if time.time() >= data['expires']:
            path.unlink(missing_ok=True)
            return False
        if not hmac.compare_digest(data['digest'], hashlib.sha256(code.encode()).hexdigest()):
            return False
        path.unlink()
        return True


def android_launch(package, url=None):
    """Bring an Android app forward without force-stopping it or opening a new chat."""
    if not re.fullmatch(r'[A-Za-z0-9_.]+', package):
        raise ValueError('Invalid Android package name')
    am = shutil.which('am')
    if not am:
        return False
    cmd = [am, 'start']
    if url is None:
        cmd += ['-a', 'android.intent.action.MAIN', '-c', 'android.intent.category.LAUNCHER']
        if package == 'com.termux':
            cmd += ['--activity-reorder-to-front', '-n', 'com.termux/.app.TermuxActivity']
        else:
            cmd += ['-p', package]
    else:
        cmd += ['-a', 'android.intent.action.VIEW', '-d', url, '-p', package]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        output = r.stdout + r.stderr
        return r.returncode == 0 and not re.search(r'Error:|Exception|unable to resolve|Permission Denial', output, re.I)
    except (OSError, subprocess.TimeoutExpired):
        return False


def return_termux():
    if not android_launch('com.termux'):
        resilient_print('Android did not confirm opening Termux; switch back manually.', flush=True)


def browser_ready():
    from urllib.request import Request, build_opener, ProxyHandler
    req = Request(f'http://127.0.0.1:{PORT}/api/v1/browser-ready',
                  headers={'Authorization':'Bearer '+pairing_token()})
    with build_opener(ProxyHandler({})).open(req, timeout=3) as r:
        return json.load(r)


def open_pairing(no_open=False, firefox_package='org.mozilla.firefox', auto_return=True):
    info = server_status()
    if not info['version_match']:
        raise ValueError('Restart the updated aichat server before pairing')
    code = issue_pairing()
    digest = hashlib.sha256(code.encode()).hexdigest()
    url = f'http://127.0.0.1:{PORT}/pair#' + code
    if no_open or not android_launch(firefox_package, url):
        print('Open this single-use link in Firefox within 120 seconds (do not share):', flush=True)
        print(url, flush=True)
        return False
    print('Firefox opened for pairing/connection check; waiting for extension confirmation.', flush=True)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            ack = browser_ready()
            if ack.get('digest') == digest:
                print('Firefox confirmed: extension', ack.get('extension_version'),
                      '; temporary tab closed:', ack.get('closed'), flush=True)
                if not ack.get('closed'):
                    print('Pairing tab:', ack.get('close_state') or 'close not confirmed', flush=True)
                    print('Close the temporary pairing tab manually.', flush=True)
                if auto_return:
                    # An auto-pair acknowledgement must not steal foreground from a new order.
                    active=download_request('status')
                    if not active or active.get('state') not in ('waiting','reading'):return_termux()
                    else:print('Browser return deferred: an export order is active.',flush=True)
                return True
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    print('No pairing acknowledgement within 30 seconds. Check Firefox or run pair again.', flush=True)
    return False


def history_diagnostic(data):
    """Only keep the adapter's fixed diagnostic schema, never an API body or credentials."""
    if not isinstance(data,dict) or data.get('operation')!='ListChats': return None
    origins={'https://kimi.ai','https://www.kimi.ai','https://kimi.com','https://www.kimi.com'}
    variants={'web-camel','web-snake','gateway-camel'}
    reasons={'service-error','auth-required','access-denied','rate-limited','service-request-mismatch','not-an-object','missing-chat-list','ambiguous-chat-lists','chat-list-not-array',
             'invalid-chat-record','invalid-page-token','conflicting-page-tokens','more-pages-without-token',
             'non-json','http-error','request-error','repeated-page-token','page-limit'}
    # Check every shape word against the finite schema vocabulary. No arbitrary field names.
    shape_words=set(('chats chatList chat_list chatItems chat_items conversations conversationList list items pinnedChats pinned_chats data result response '
        'nextPageToken next_page_token nextCursor next_cursor cursor hasMore has_more pagination '
        'code error message status success ok total totalCount total_count messages id chatId chat_id chat title name other '
        'array null object string number boolean undefined').split())
    clean=[]
    for item in (data.get('attempts') if isinstance(data.get('attempts'),list) else [])[:6]:
        if not isinstance(item,dict): continue
        variant=item.get('variant'); reason=item.get('reason')
        if not isinstance(variant,str) or variant not in variants or not isinstance(reason,str) or reason not in reasons:
            continue
        shape=item.get('shape','')
        if (not isinstance(shape,str) or len(shape)>800 or
                not re.fullmatch(r'[A-Za-z0-9_,:(){}]*',shape) or
                any(w not in shape_words for w in re.findall(r'[A-Za-z_]+',shape))):
            shape='[redacted]'
        page=item.get('page'); status=item.get('http_status')
        clean.append({'variant':variant,'reason':reason,'page':page if type(page) is int and 1<=page<=10000 else None,
                      'http_status':status if type(status) is int and 100<=status<=599 else None,'shape':shape})
    if not clean: return None
    origin=data.get('origin'); count=data.get('known_chats')
    return {'format':'aichat-history-diagnostic-v1','version':VERSION,
            'time':datetime.now(timezone.utc).isoformat(),'operation':'ListChats',
            'origin':origin if isinstance(origin,str) and origin in origins else None,
            'known_chats':count if type(count) is int and 0<=count<=1000000 else None,'attempts':clean}


def history_pagination(data):
    """Validate metadata for a successfully collected history, not raw API data."""
    if data is None: return None
    if not isinstance(data,dict): raise ValueError('Invalid history pagination metadata')
    reason=data.get('end_reason'); variant=data.get('variant'); pages=data.get('pages')
    if reason not in ('empty-object','no-next-token') or variant not in ('web-camel','web-snake','gateway-camel'):
        raise ValueError('Invalid history pagination metadata')
    if type(pages) is not int or not 1<=pages<=10000 or (reason=='empty-object' and pages<2):
        raise ValueError('Invalid history pagination page count')
    return {'end_reason':reason,'variant':variant,'pages':pages}


def show_history_pagination(info):
    if not info: return
    print(f"History pagination: {info['pages']} page(s); {info['variant']}; end={info['end_reason']}")
    if info['end_reason']=='empty-object':
        print('Empty terminal JSON page accepted after previous valid chats. Compare catalog count with Kimi.')


def catalog_sort(rows):
    # Prefer actual observed message timestamps over possibly stale chat metadata.
    return sorted(rows,key=lambda c:(instant(c.get('last_activity_at')) or instant(c.get('updated_at')) or instant(c.get('created_at')),c['id']),reverse=True)

def clean_catalog_rows(rows):
    if not isinstance(rows,list) or len(rows)>100000: raise ValueError('Invalid catalog')
    clean=[]; seen=set()
    for c in rows:
        if not isinstance(c,dict) or not isinstance(c.get('id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',c['id']) or c['id'] in ('history','new','_history_'):
            raise ValueError('Invalid catalog ID')
        if c['id'] in seen: raise ValueError('Duplicate catalog ID')
        seen.add(c['id'])
        row={'id':c['id'],'title':str(c.get('title') or '(untitled)')[:1000],'pinned':c.get('pinned') is True}
        for k in ('created_at','updated_at','last_activity_at'):
            row[k]=c.get(k) if isinstance(c.get(k),(str,int,float)) else None
        row['activity_source']='messages' if c.get('activity_source')=='messages' and instant(row['last_activity_at']) else 'metadata'
        row['sources']=[x for x in ('history-api','pin-api','sidebar') if isinstance(c.get('sources'),list) and x in c['sources']]
        clean.append(row)
    return catalog_sort(clean)

def clean_coverage(data):
    if data is None: return None
    if not isinstance(data,dict):raise ValueError('Invalid coverage')
    state=data.get('pin_status')
    if state not in ('ok','empty-unconfirmed','unknown-schema','unavailable','partial'):raise ValueError('Invalid pin status')
    out={'pin_status':state}
    for k in ('history_count','pin_unknown','projects_skipped','sidebar_count','pinned_count','total','pin_http'):
        v=data.get(k,0)
        if type(v) is not int or not 0<=v<=1000000:raise ValueError('Invalid coverage count')
        out[k]=v
    shape=data.get('pin_shape','')
    words=set(('chats chatList chat_list chatItems chat_items conversations conversationList list items pinnedChats pinned_chats data result response '
        'nextPageToken next_page_token nextCursor next_cursor cursor hasMore has_more pagination code error message status success ok total '
        'totalCount total_count messages id chatId chat_id chat title name resources project resourceType resourceId other array null object string number boolean undefined').split())
    if isinstance(shape,str) and len(shape)<=800 and re.fullmatch(r'[A-Za-z0-9_,:(){}]*',shape) and all(w in words for w in re.findall(r'[A-Za-z_]+',shape)):
        out['pin_shape']=shape
    return out

def coverage_sources(coverage, rows):
    if coverage is None:return None
    pins=[r for r in rows if r.get('pinned')]
    return {**coverage,
        'pinned_in_history':sum('history-api' in r['sources'] for r in pins),
        'pinned_outside_history':sum('history-api' not in r['sources'] for r in pins),
        'pin_api_count':sum('pin-api' in r['sources'] for r in rows),
        'sidebar_only':sum(r['sources']==['sidebar'] for r in rows)}

def write_catalog(target, rows, pagination=None, coverage=None):
    path=target.resolve().parent/'kimi-catalog.json'
    data={'format':'aichat-catalog-v1','fetched_at':datetime.now(timezone.utc).isoformat(),'chats':catalog_sort(rows)}
    if pagination:data['history_pagination']=pagination
    if coverage:data['coverage']=coverage
    atomic_write(path,data)
    return path

def snapshot_catalog(target, order):
    try:
        root=Path(target).resolve().parent
        data=json.loads((root/'kimi-catalog.json').read_text(encoding='utf-8'))
        p=dated_path(root,'kimi-catalog.json')
        atomic_write(p,data)
        order['catalog_snapshot']=p.name
    except (OSError,ValueError,TypeError):
        order['catalog_snapshot_failed']=True

def actual_activity(chat):
    stamps=[chat.get('last_activity_at')]+[m.get('created_at') for m in chat.get('messages',[]) if isinstance(m,dict)]
    valid=[x for x in stamps if instant(x)>0]
    return max(valid,key=instant) if valid else None

def update_catalog_checkpoint(target,chat):
    # Update the catalog made by this same all-history plan, not an unrelated cached list.
    path=target.resolve().parent/'kimi-catalog.json'
    data=json.loads(path.read_text(encoding='utf-8'))
    for row in data['chats']:
        if row['id']==chat['id']:
            stamp=actual_activity(chat)
            if stamp:row.update(last_activity_at=stamp,activity_source='messages')
            if chat.get('title') and row['title']=='(untitled)':row['title']=chat['title']
            break
    data['chats']=catalog_sort(data['chats']);atomic_write(path,data)

def classify_warnings(chat):
    # Fixed categories only; excludes titles, file names and message contents.
    result=set()
    for w in chat.get('warnings') or []:
        if re.search(r'Attachment|attachments',w,re.I):result.add('attachments')
        elif 'dates missing' in w:result.add('message-dates')
        elif 'Alternative message branches' in w:result.add('branches')
        elif 'Additional block' in w:result.add('additional-blocks')
        elif re.search(r'Unrecognized|Unreadable|without exportable|Unexported non-text|Artifact without text',w):result.add('unparsed-content')
        else:result.add('other')
    if chat.get('export_complete') is not True and not result:result.add('unspecified')
    return result

def audit_archive(data, target):
    """Read-only aggregate audit: no titles, IDs, file names, message text or tokens."""
    root=Path(target).resolve().parent
    chats=data['conversations']
    totals=dict(chats=len(chats),saved_messages=0,api_records_known=0,chats_with_api_counts=0,
                excluded_records_reported=0,chats_with_excluded_counts=0,chats_pagination_ended=0,
                placeholder_messages=0,raw_snapshots_present=0,raw_snapshots_missing=0,
                raw_snapshots_not_recorded=0)
    warnings={};attachment_states={};attachment_checks={}
    def ref(name):
        if not isinstance(name,str) or not name or Path(name).name!=name:return None
        p=root/name
        try:return p if p.resolve().parent==root and p.is_file() else None
        except (OSError,RuntimeError):return None
    def add(d,k):d[k]=d.get(k,0)+1
    allowed={'downloaded','not_requested','unsupported_url','download_failed','unavailable','unknown','skipped','too_large'}
    for c in chats:
        messages=c['messages'];totals['saved_messages']+=len(messages)
        totals['placeholder_messages']+=sum(m.get('content')=='[No readable text; see raw snapshot]' for m in messages)
        q=c.get('integrity');q=q if isinstance(q,dict) else {}
        for key,dest,count in [('api_messages','api_records_known','chats_with_api_counts'),
                               ('excluded_messages','excluded_records_reported','chats_with_excluded_counts')]:
            n=q.get(key)
            if type(n) is int and n>=0:totals[dest]+=n;totals[count]+=1
        totals['chats_pagination_ended']+=int(q.get('pagination_ended') is True)
        name=c.get('raw_snapshot')
        totals['raw_snapshots_present' if ref(name) else 'raw_snapshots_missing' if name else 'raw_snapshots_not_recorded']+=1
        for cat in classify_warnings(c):add(warnings,cat)
        for item in c.get('attachment_manifest') or []:
            if not isinstance(item,dict):add(attachment_states,'other');continue
            status=item.get('status') or 'unknown';add(attachment_states,status if isinstance(status,str) and status in allowed else 'other')
            if status!='downloaded':continue
            p=ref(item.get('local_file'))
            if not p:add(attachment_checks,'missing');continue
            try:
                h=hashlib.sha256()
                with p.open('rb') as f:
                    for part in iter(lambda:f.read(1024*1024),b''):h.update(part)
                add(attachment_checks,'hash_ok' if h.hexdigest()==item.get('sha256') else 'hash_mismatch')
            except OSError:add(attachment_checks,'unreadable')
    print('Archive audit (local, no private text):',json.dumps(totals,sort_keys=True))
    print('Warning categories (chats):',json.dumps(warnings,sort_keys=True))
    print('Attachment states (files):',json.dumps(attachment_states,sort_keys=True))
    print('Downloaded attachment checks:',json.dumps(attachment_checks,sort_keys=True))
    reports=list(root.glob(STAMP_GLOB+'kimi-history-*.json'))+list(root.glob('kimi-history-*.json'))
    def mtime(p):
        try:return p.stat().st_mtime
        except OSError:return 0
    for path in sorted(reports,key=mtime,reverse=True):
        try:
            r=json.loads(path.read_text(encoding='utf-8'))
            if r.get('format')!='aichat-history-v1':continue
            result={k:r[k] for k in ('processed_chats','expected_chats','message_count','partial','complete') if type(r.get(k)) in (int,bool)}
            result['state']=r.get('state') if r.get('state') in ('done','reading','failed','expired','cancelled') else 'unknown'
            result['stats']={k:r['stats'][k] for k in ('added','updated','unchanged','protected') if type(r.get('stats',{}).get(k)) is int}
            print('Latest history attempt (not archive total):',json.dumps(result,sort_keys=True))
            break
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    print('Counts cannot prove Kimi returned all branches, content or conversations.')

# The diagnostic never serializes arbitrary keys, IDs, paths, filenames, URLs or content.
DIAG_FILE_KEYS=set(('file files attachments attachment fileInfo file_info fileRef file_ref fileResource '
    'file_resource artifact artifacts meta metadata id fileId file_id resourceId resource_id '
    'name filename fileName file_name title url downloadUrl download_url signedUrl signed_url '
    'fileUrl file_url uri href link download source storage objectKey object_key objectId object_id '
    'size bytes mimeType mime_type contentType content_type extension type content text markdown data '
    'status uploadUrl upload_url previewUrl preview_url').split())
DIAG_URL_KEYS=('downloadUrl','download_url','signedUrl','signed_url','url','fileUrl','file_url','uri','href','link')
DIAG_FILE_ROOTS={'file','files','attachments','attachment','fileInfo','file_info','fileRef','file_ref','fileResource','file_resource','artifact','artifacts'}
DIAG_BLOCK_KEYS=set(('text think thinking reasoning artifact search multiStage stage tool file files '
    'attachments attachment image images video audio code codeBlock table canvas document citation citations '
    'toolCall toolResult tool_call tool_result output result content markdown error status message id createTime').split())
DIAG_EXTENSIONS=set('txt md markdown pdf doc docx xls xlsx csv json zip ppt pptx png jpg jpeg webp gif html xml py js sh mp3 wav mp4'.split())

def attachment_url_class(value):
    if not isinstance(value,str) or not value.strip():return 'missing'
    try:
        u=urlsplit(value.strip())
        if not u.scheme and not u.netloc:return 'relative' if value.startswith('/') else 'non-absolute'
        if u.scheme!='https':return 'non-https'
        if u.username or u.password:return 'userinfo'
        host=(u.hostname or '').lower()
        if host in ('kimi.ai','www.kimi.ai','kimi.com','www.kimi.com'):
            return 'kimi-file-like-path' if re.search(r'file|download|attachment|asset|object',u.path,re.I) else 'kimi-other-path'
        for domain in ('kimi.ai','kimi.com','moonshot.cn','moonshot.ai'):
            if host==domain or host.endswith('.'+domain):return 'provider-family-other-host'
        return 'external-host'
    except (ValueError,TypeError):return 'invalid'

def diagnostic_snapshot(records):
    """Fixed-vocabulary structural evidence from redacted raw records, not distinct files."""
    fields={};roots={};urls={};blocks={};roles={};extensions={};url_fields={};shapes={}
    def add(d,k):d[k]=d.get(k,0)+1
    def walk(v,infile=False,depth=0):
        if depth>80:return
        if isinstance(v,list):
            for x in v:walk(x,infile,depth+1)
        elif isinstance(v,dict):
            if infile:
                for k,x in v.items():
                    add(fields,k if k in DIAG_FILE_KEYS else 'other')
                    if k in DIAG_URL_KEYS:
                        add(url_fields,k)
                        add(urls,attachment_url_class(x))
                name=next((v[k] for k in ('filename','fileName','file_name','name','title') if isinstance(v.get(k),str)),None)
                if name:
                    e=name.rsplit('.',1)[-1].lower() if '.' in name else ''
                    add(extensions,e if e in DIAG_EXTENSIONS else 'other-or-none')
                # Mirror the 1.1.16 direct URL selector for file-shaped metadata.
                if any(v.get(k) for k in ('id','fileId','file_id','name','filename','fileName','file_name','title','url','downloadUrl','download_url','signedUrl','signed_url')) or isinstance(v.get('meta'),dict):
                    selected=next((v[k] for k in ('downloadUrl','download_url','signedUrl','signed_url','url') if isinstance(v.get(k),str) and v[k]),None)
                    add(shapes,attachment_url_class(selected))
            for k,x in v.items():
                if k in DIAG_FILE_ROOTS:add(roots,k)
                if isinstance(x,(list,dict)):walk(x,infile or k in DIAG_FILE_ROOTS,depth+1)
    for m in records:
        if not isinstance(m,dict):continue
        r=str(m.get('role') or m.get('sender') or '').lower()
        add(roles,r if r in ('user','assistant','system','developer','human','bot','model','message_role_user','message_role_assistant','role_user','role_assistant','role_system') else 'other')
        for b in m.get('blocks',[]) if isinstance(m.get('blocks'),list) else []:
            if isinstance(b,dict):
                for k in b:add(blocks,k if k in DIAG_BLOCK_KEYS else 'other')
        walk(m)
    return dict(file_container_keys=roots,file_metadata_keys=fields,url_field_keys=url_fields,url_values_by_class=urls,
                direct_selector_candidates=shapes,file_extension_hints=extensions,block_keys=blocks,record_roles=roles)

def diagnose_archive(data,target):
    root=Path(target).resolve().parent
    chats={c['id']:c for c in data['conversations']}
    latest={}
    for path in list(root.glob(STAMP_GLOB+'kimi-integrity-*.json'))+list(root.glob('kimi-integrity-*.json')):
        try:
            if path.resolve().parent!=root:continue
            r=json.loads(path.read_text(encoding='utf-8'))
            cid=r.get('chat_id')
            if r.get('format')!='aichat-integrity-v1' or cid not in chats:continue
            rank=(instant(r.get('captured_at')),path.stat().st_mtime)
            if cid not in latest or rank>latest[cid][0]:latest[cid]=(rank,r)
        except (OSError,ValueError,TypeError,AttributeError,RuntimeError):continue
    sums={};counts=dict(archive_chats=len(chats),latest_reports=len(latest),compared_chats=0,archive_messages_compared=0,
        latest_candidate_messages=0,exact_message_lists=0,archive_only_ids=0,candidate_only_ids=0,
        shared_ids_changed_text=0,shared_ids_old_text_not_contained=0,archive_missing_ids=0,candidate_missing_ids=0,
        chats_with_reasoning_marker_absent_in_candidate=0,latest_raw_missing=0)
    old_states={};new_states={}
    def add(d,k,n=1):d[k]=d.get(k,0)+n
    def attachment_counts(items,out):
        for x in items if isinstance(items,list) else []:
            st=x.get('status') if isinstance(x,dict) else None
            add(out,st if st in ('downloaded','unsupported_url','download_failed','not_requested','unavailable','unknown','skipped','too_large') else 'other')
    for cid,c in chats.items():
        attachment_counts(c.get('attachment_manifest'),old_states)
        if cid not in latest:continue
        r=latest[cid][1];attachment_counts(r.get('attachments'),new_states)
        name=r.get('raw_snapshot')
        try:
            if not isinstance(name,str) or not name or Path(name).name!=name:raise ValueError()
            p=root/name
            if p.resolve().parent!=root:raise ValueError()
            raw=json.loads(p.read_text(encoding='utf-8'))
            if raw.get('format')!='aichat-kimi-raw-v1' or raw.get('chat_id')!=cid:raise ValueError()
            records=raw.get('records');candidate=raw.get('normalized_candidate')
            if not isinstance(records,list) or not isinstance(candidate,list):raise ValueError()
            if not all(isinstance(m,dict) and isinstance(m.get('content'),str) for m in candidate):raise ValueError()
        except (OSError,ValueError,TypeError,AttributeError,RuntimeError):
            counts['latest_raw_missing']+=1;continue
        counts['compared_chats']+=1
        old=c['messages'];counts['archive_messages_compared']+=len(old);counts['latest_candidate_messages']+=len(candidate)
        counts['exact_message_lists']+=int(old==candidate)
        before={m['id']:m for m in old if isinstance(m.get('id'),str) and m['id']}
        after={m['id']:m for m in candidate if isinstance(m.get('id'),str) and m['id']}
        counts['archive_missing_ids']+=sum(not m.get('id') for m in old)
        counts['candidate_missing_ids']+=sum(not m.get('id') for m in candidate)
        counts['archive_only_ids']+=len(before.keys()-after.keys());counts['candidate_only_ids']+=len(after.keys()-before.keys())
        shared=before.keys()&after.keys()
        counts['shared_ids_changed_text']+=sum(before[k]['content']!=after[k]['content'] for k in shared)
        counts['shared_ids_old_text_not_contained']+=sum(before[k]['content'] not in after[k]['content'] for k in shared)
        marker='[Reasoning shown by Kimi]'
        counts['chats_with_reasoning_marker_absent_in_candidate']+=int(any(marker in before[k]['content'] and marker not in after[k]['content'] for k in shared))
        for group,values in diagnostic_snapshot(records).items():
            for k,n in values.items():add(sums.setdefault(group,{}),k,n)
    out={'format':'aichat-diagnostic-v1','version':VERSION,'comparison':counts,'archive_attachment_states':old_states,
         'latest_attachment_states':new_states,'raw_structure':sums,
         'limitations':['Latest report per chat may come from different attempts. Raw snapshots are redacted; signed URL fields may be absent.',
                        'File metadata counts are structural occurrences, not distinct documents. URL classes are not a download authorization.',
                        'No chat titles, IDs, file names, URLs, text, tokens or arbitrary schema keys are included.']}
    p=dated_path(root,'kimi-diagnostic.json');atomic_write(p,out)
    print(json.dumps(out,ensure_ascii=False,indent=2))
    print('Diagnostic file:',p.name)
    return p


def show_coverage(info):
    if not info:return
    print(f"Coverage: history={info['history_count']}; pinned={info['pinned_count']}; sidebar links={info['sidebar_count']}; merged={info['total']}; pinned API={info['pin_status']}",flush=True)
    if 'pinned_in_history' in info:
        print(f"Pinned detail: {info['pinned_in_history']} also in history; {info['pinned_outside_history']} outside history; {info['pin_api_count']} confirmed by pin API; {info['sidebar_only']} sidebar-only.",flush=True)
    if info['pin_status']!='ok':
        print('WARNING: pinned coverage unconfirmed; open the sidebar in Kimi and compare counts. HTTP:',info['pin_http'],flush=True)
        if info.get('pin_shape'):print('Pinned response shape:',info['pin_shape'],flush=True)
    if info['projects_skipped']:print('Pinned projects are not expanded:',info['projects_skipped'],flush=True)

# Interactive browser submission is deliberately separate from archive downloads.
ASK_ACTIVE = ('waiting', 'claimed', 'armed')
ASK_STAGES = ('baseline','editor', 'draft-ready', 'awaiting-chat', 'reading-answer', 'generating',
              'awaiting-completion-proof', 'manual-confirmation', 'saving-attachments',
              'waiting-for-foreground', 'waiting-for-send-button', 'draft-mismatch', 'verified-before-submit', 'submitted-once', 'terminal-stabilizing')
ASK_EVIDENCE = ('api-terminal', 'ui-stop-to-idle', 'user-confirmed', 'dom-terminal')
ASK_URL = 'https://www.kimi.ai/?aichat_job='
ASK_WEB_PROVIDERS = {'kimi','gemini','lumo','chatgpt','claude'}
ASK_WEB_HOME = {'gemini':'https://gemini.google.com/app','lumo':'https://lumo.proton.me/',
                'chatgpt':'https://chatgpt.com/','claude':'https://claude.ai/new'}
ASK_STRUCTURE_KEYS = {'text','think','artifact','file','search','multiStage','stage','tool','unknown',
                      'missing_url','same_origin','other_origin','blob','invalid_url',
                      'editor_matches','composer_candidates','placeholder_matches','send_matches','sandbox_refs','preview_cards','preview_opened','native_downloads','user_matches','answer_matches','stop_matches','download_anchors','route_chat_id','artifact_cards','lumo_generation_seen','editable_candidates','assistant_testid_candidates','user_testid_candidates','draft_chars','prompt_chars','draft_verified','user_echo_verified','terminal_matches','page_named_download_buttons','turn_named_download_buttons','page_exact_file_links','page_file_cards','page_viewer_headers','page_canvas_export_menus'}

def clean_ask_structure(value):
    if not isinstance(value,dict):return {}
    return {k:v for k,v in value.items() if k in ASK_STRUCTURE_KEYS and type(v) is int and 0<=v<=100000}

def latest_ask_chat(provider='kimi'):
    for path in sorted(HERE.glob(STAMP_GLOB+provider+'-answer-*.json'),key=lambda p:p.name,reverse=True):
        try:
            d=json.loads(path.read_text(encoding='utf-8'))
            if d.get('format')=='aichat-answer-v1' and d.get('provider')==provider and valid_ask_id(d.get('chat_id')) and not d['chat_id'].startswith('local-'):
                return d['chat_id']
        except (OSError,ValueError,TypeError):continue
    raise ValueError('No previous saved conversation for '+provider)


def normalized_prompt(s):
    return ' '.join(s.split())

def build_prompt(question, links):
    if not isinstance(question,str) or not question.strip() or len(question)>100000:
        raise ValueError('Question must contain 1–100000 characters')
    if not isinstance(links,list) or len(links)>50:
        raise ValueError('At most 50 public HTTPS URLs')
    for link in links:
        if not isinstance(link,str) or len(link)>4096:raise ValueError('Invalid public HTTPS URL')
        u=urlsplit(link)
        if u.scheme!='https' or not u.hostname or u.username or u.password or any(ch.isspace() for ch in link):
            raise ValueError('Only public HTTPS sharing links without embedded login credentials')
    prompt=question.strip()
    if links:
        prompt+='\n\nRead the files accessible through these public sharing URLs. List each file actually read, and clearly identify inaccessible files. Do not claim to have read unavailable files.\n'+'\n'.join(links)
    if len(prompt)>150000:raise ValueError('Prompt including URLs is too long')
    return prompt

def valid_ask_id(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[A-Za-z0-9_-]{1,200}',value)) and value not in ('history','new','_history_')

def write_answer_bytes(path, data):
    # All names are chosen locally, never from an attachment path supplied by Kimi.
    fd,tmp=tempfile.mkstemp(prefix='.aichat-answer-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def valid_output_name(name):
    return (isinstance(name,str) and 1<=len(name)<=180 and Path(name).name==name
            and not any(c in name for c in ('/',chr(92),':')) and not name.startswith('.')
            and all(c.isprintable() for c in name) and bool(Path(name).suffix)
            and Path(name).suffix.lower() not in ('.part','.crdownload','.tmp','.download'))


def expected_output_names(prompt, explicit=()):
    # Restrict inference to instructions to generate a named file. Explicit names override ambiguity.
    result=[]
    for name in explicit:
        if not valid_output_name(name):raise ValueError('Invalid expected output filename: '+str(name))
        if name not in result:result.append(name)
    if not result:
        for line in prompt.splitlines():
            if not re.search(r'\b(crea|genera|entrega|guarda|produce|create|generate|save|deliver|produce)\b',line,re.I):continue
            if not re.search(r'\b(archivo[s]?|fichero[s]?|file[s]?|zip|descargable|downloadable|txt|markdown)\b',line,re.I):continue
            for name in re.findall(r'[«“"`]([^»”"`]+)[»”"`]|(?<![\w/])([A-Za-z0-9][A-Za-z0-9._-]{0,150}\.(?:md|txt|zip|pdf|docx|xlsx|csv|json|html|pptx|png|jpg|jpeg|py|xml|tar|gz))\b',line,re.I):
                value=next((x for x in name if x),'')
                if valid_output_name(value) and value not in result:result.append(value)
    if len(result)>50:raise ValueError('At most 50 expected files')
    return result


def save_ask_result(o, data):
    """Validate all payloads before writing; do not touch kimi.json or older answer files."""
    answer=data.get('answer')
    if not isinstance(answer,str) or not answer.strip() or len(answer)>8*1024*1024:
        raise ValueError('Empty or oversized answer')
    if not isinstance(data.get('question'),str) or normalized_prompt(data['question'])!=normalized_prompt(o['prompt']):
        raise ValueError('Returned user message does not match the submitted question')
    if not valid_ask_id(data.get('chat_id')) or not valid_ask_id(data.get('message_id')):
        raise ValueError('Missing chat or assistant message identifier')
    provider=o.get('provider','kimi')
    if data.get('provider','kimi')!=provider:raise ValueError('Response provider does not match question')
    if o.get('expected_chat_id') and data['chat_id']!=o['expected_chat_id']:raise ValueError('Response chat does not match continued conversation')
    if data['message_id'] in o.get('baseline_ids',[]):raise ValueError('Response belongs to the previous conversation baseline')
    capture_source=data.get('capture_source','api' if provider=='kimi' else 'dom')
    if capture_source not in ('api','dom','manual-paste') or (provider=='kimi' and capture_source!='api') or (capture_source=='manual-paste' and data.get('evidence')!='user-confirmed'):
        raise ValueError('Invalid response attribution')
    if o.get('baseline_mode')=='manual' and capture_source!='manual-paste':raise ValueError('Manual baseline requires explicit manual capture')
    if data.get('evidence') not in ASK_EVIDENCE:
        raise ValueError('No recognized completion evidence')
    attribution=data.get('prompt_attribution')
    if attribution is not None and attribution not in ('observed-user','verified-draft','user-confirmed'):
        raise ValueError('Invalid prompt attribution')
    if attribution=='verified-draft' and (not o.get('draft_verified') or not o.get('submission_clicked')):
        raise ValueError('Missing verified automatic draft evidence')
    if data.get('evidence')=='dom-terminal' and (provider not in ('gemini','chatgpt','claude','lumo') or capture_source!='dom'):
        raise ValueError('DOM terminal evidence restricted to observed Gemini, ChatGPT and Claude structures')
    attachments=data.get('attachments',[])
    if not isinstance(attachments,list) or len(attachments)>500:raise ValueError('Invalid attachment list')
    attachments=list(attachments)
    for name in o.get('expected_files',[]):
        if not any(isinstance(a,dict) and a.get('name')==name for a in attachments):
            attachments.append({'name':name,'status':'unavailable','reference_type':'expected'})
    prepared=[];total=0
    for a in attachments:
        if not isinstance(a,dict):raise ValueError('Invalid answer attachment')
        name=str(a.get('name') or 'attachment')[:300]
        status=a.get('status')
        if status not in ('downloaded','unsupported_url','download_failed','not_requested','unavailable'):
            raise ValueError('Invalid attachment status')
        meta={'name':name,'status':status};raw=None
        if a.get('reference_type') in ('sandbox','https','blob','canvas','artifact','expected'):meta['reference_type']=a['reference_type']
        if a.get('source') in ('provider-url','user-selected','browser-download'):meta['source']=a['source']
        if provider=='chatgpt' and a.get('native_method') in ('chatgpt-card','chatgpt-viewer'):
            meta['native_method']=a['native_method']
        if provider=='gemini' and a.get('reference_type')=='canvas' and a.get('native_export_format') in ('txt','md','pdf','docx'):
            meta['native_export_format']=a['native_export_format']
        stamp_native=a.get('native_requested_at')
        if o['files'] and type(stamp_native) in (int,float) and abs(time.time()-stamp_native)<3600:
            meta['native_requested_at']=stamp_native
        if provider in ('kimi','gemini','lumo') and o['files'] and isinstance(a.get('preview_text'),str) and len(a['preview_text'].encode('utf-8'))<=1024*1024:
            meta['preview_text_sha256']=hashlib.sha256(a['preview_text'].encode('utf-8')).hexdigest()
            meta['_preview_text']=a['preview_text']
        if status=='downloaded':
            encoded=a.get('data_b64')
            if not o['files'] or not isinstance(encoded,str) or len(encoded)>14*1024*1024:
                raise ValueError('Unexpected or oversized attachment')
            try:raw=base64.b64decode(encoded,validate=True)
            except (ValueError,binascii.Error) as exc:raise ValueError('Invalid answer attachment encoding') from exc
            total+=len(raw)
            if not raw or len(raw)>10*1024*1024 or total>24*1024*1024 or len(raw)!=a.get('bytes'):
                raise ValueError('Attachment size mismatch or limit exceeded')
            meta.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        prepared.append((meta,raw))
    folder=HERE.resolve();stamp=file_stamp();prefix='respuesta-'+provider+'-'+o['id'][:12]
    path=dated_path(folder,prefix+'.'+o['format'],stamp)
    report_path=dated_path(folder,provider+'-answer-'+o['id']+'.json',stamp)
    created=[];manifest=[]
    try:
        for i,(meta,raw) in enumerate(prepared,1):
            preview=meta.pop('_preview_text',None)
            if preview is not None:
                safe=re.sub(r'[^A-Za-z0-9._-]+','_',meta['name']).strip('.')[:100] or 'attachment'
                dest=dated_path(folder,prefix+'-preview-'+str(i)+'-'+safe+('' if safe.lower().endswith('.txt') else '.txt'),stamp)
                write_answer_bytes(dest,preview.encode('utf-8'));created.append(dest);meta['preview_file']=dest.name
            if raw is not None:
                safe=re.sub(r'[^A-Za-z0-9._-]+','_',meta['name']).strip('.')[:100] or 'attachment'
                dest=dated_path(folder,provider+'-'+o['id']+'-'+safe,stamp)
                write_answer_bytes(dest,raw);created.append(dest);meta['local_file']=dest.name
            manifest.append(meta)
        write_answer_bytes(path,(answer.rstrip()+'\n').encode('utf-8'));created.append(path)
        # Store only sanitized metadata, not URLs, tokens, or prompt text.
        report={'format':'aichat-answer-v1','id':o['id'],'provider':provider,'chat_id':data['chat_id'],
                'message_id':data['message_id'],'evidence':data['evidence'],'answer_file':path.name,
                'capture_source':capture_source,'prompt_attribution':data.get('prompt_attribution','api-user-match' if provider=='kimi' else 'legacy-unverified'),'expected_files':o.get('expected_files',[]),'baseline_mode':o.get('baseline_mode'),'continued':bool(o.get('expected_chat_id')),'structure':clean_ask_structure(data.get('structure')),
                'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'prompt_sha256':hashlib.sha256(o['prompt'].encode('utf-8')).hexdigest(),'attachments':manifest,
                'attachment_coverage':'recognized references only; unknown formats may be missing',
                'content_warning':data.get('content_warning') is True,'step':o.get('step','ask'),'test_run_id':o.get('test_run_id'),'created_at':datetime.now(timezone.utc).isoformat()}
        atomic_write(report_path,report);created.append(report_path)
    except Exception:
        for dest in reversed(created):
            try:dest.unlink()
            except OSError:pass
        raise
    return {'chat_id':data['chat_id'],'answer_file':str(path),'report_file':str(report_path),
            'answer_sha256':report['sha256'],'evidence':data['evidence'],
            'attachments':manifest,'prompt_attribution':report['prompt_attribution'],'content_warning':report['content_warning'],'capture_source':capture_source,'structure':report['structure']}

def resolve_answer_report(job, folder=None):
    if not isinstance(job,str) or not re.fullmatch(r'[a-f0-9]{8,32}',job):
        raise ValueError('Use the full question job ID or a unique prefix of at least 8 hex characters')
    root=Path(folder or HERE).resolve()
    found=[]
    for p in root.glob(STAMP_GLOB+'*-answer-*.json'):
        if not p.is_file():continue
        try:d=json.loads(p.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        if d.get('format')=='aichat-answer-v1' and isinstance(d.get('id'),str) and d['id'].startswith(job):found.append(p)
    if len(found)!=1:raise ValueError(f'Job ID matched {len(found)} reports; specify an exact existing job')
    return found[0]

def recover_answer_file(job, source, name=None, provenance='user-selected'):
    """Import an actual locally downloaded file, not reconstructed prose or a guessed sandbox path."""
    root=HERE.resolve();report_path=resolve_answer_report(job,root);source=Path(source).expanduser()
    with archive_lock(report_path):
        d=json.loads(report_path.read_text(encoding='utf-8'))
        if d.get('format')!='aichat-answer-v1' or d.get('provider') not in ASK_WEB_PROVIDERS:raise ValueError('Invalid question report')
        def local_file(n):
            if not isinstance(n,str) or Path(n).name!=n or not re.match(STAMP_PATTERN,n):raise ValueError('Invalid local report reference')
            p=root/n
            if p.resolve().parent!=root:raise ValueError('Report reference outside output directory')
            return p
        answer=local_file(d['answer_file'])
        if hashlib.sha256(answer.read_bytes()).hexdigest()!=d['sha256']:raise ValueError('Existing answer hash mismatch')
        desired=name or source.name
        attachments=d.get('attachments')
        if not isinstance(attachments,list):raise ValueError('Invalid attachment manifest')
        matching=[(i,x) for i,x in enumerate(attachments,1) if isinstance(x,dict) and x.get('name')==desired and x.get('status')!='downloaded']
        if len(matching)!=1:raise ValueError(f'Expected exactly one unresolved attachment named {desired!r}; found {len(matching)}')
        if not source.is_file():raise ValueError('Select the actual file downloaded from the provider')
        with source.open('rb') as f:raw=f.read(10*1024*1024+1)
        if not raw or len(raw)>10*1024*1024:raise ValueError('Attachment must be nonempty and at most 10 MiB')
        total=0
        for x in attachments:
            if x.get('status')=='downloaded':
                old=local_file(x['local_file']).read_bytes()
                if len(old)!=x['bytes'] or hashlib.sha256(old).hexdigest()!=x['sha256']:raise ValueError('Existing attachment hash mismatch')
                total+=len(old)
        if total+len(raw)>24*1024*1024:raise ValueError('Attachment total exceeds 24 MiB')
        i,x=matching[0]
        if x.get('preview_text_sha256') and x.get('preview_file') and (desired.lower().endswith('.txt') or x.get('native_export_format')=='txt'):
            preview=local_file(x['preview_file']).read_bytes()
            if hashlib.sha256(preview).hexdigest()!=x['preview_text_sha256']:raise ValueError('Stored preview hash mismatch')
            if raw.decode('utf-8-sig').strip()!=preview.decode('utf-8').strip():raise ValueError('Selected TXT differs from provider preview')
        safe=re.sub(r'[^A-Za-z0-9._-]+','_',desired).strip('.')[:100] or 'attachment'
        dest=dated_path(root,'respuesta-'+d['provider']+'-'+d['id'][:12]+'-adjunto-'+str(i)+'-'+safe)
        backup=dated_path(root,d['provider']+'-recovery-backup-'+d['id']+'.json')
        atomic_write(backup,d)
        try:
            write_answer_bytes(dest,raw)
            x.update(status='downloaded',source=provenance,local_file=dest.name,bytes=len(raw),
                     sha256=hashlib.sha256(raw).hexdigest(),recovered_at=datetime.now(timezone.utc).isoformat())
            atomic_write(report_path,d)
        except Exception:
            if dest.exists():dest.unlink()
            raise
        resilient_print('Recovered actual local attachment:',dest)
        resilient_print('Source:',provenance, '(actual file bytes)')
        resilient_print('Updated report:',report_path)
        resilient_print('Previous report:',backup)
        return dest


def firefox_download_dir(explicit=None):
    """Use the user's shared DownloadSync root, never scan unrelated subdirectories."""
    if explicit is not None:return Path(explicit).expanduser()
    for parent in (HERE,*HERE.parents):
        if parent.name=='DownloadSync' and parent.is_dir():return parent
    preferred=Path.home()/'storage'/'shared'/'Download'/'DownloadSync'
    return preferred if preferred.is_dir() else Path.home()/'storage'/'downloads'


def download_snapshot(folder):
    """Remember filenames, never ingest existing files or unrelated browser downloads."""
    try:return {p.name for p in Path(folder).iterdir()}
    except OSError:return None

def browser_download_candidates(folder,before,name,requested_at,preview_alias=False,max_size=10*1024*1024):
    if before is None or not isinstance(name,str) or not name or Path(name).name!=name or '/' in name or '\\' in name or name in ('.','..'):return []
    stem,suffix=Path(name).stem,Path(name).suffix
    pattern=re.compile(r'(?:\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})?'+re.escape(stem)+r'(?: ?\([0-9]+\))?'+re.escape(suffix)+r'$')
    def alias_match(filename):
        if not preview_alias or suffix.lower() not in ('.md','.txt') or Path(filename).suffix.lower() not in ('.md','.txt','.markdown'):return False
        norm=lambda x:re.sub(r'[^a-z0-9]','',x.lower())
        base=re.sub(r'^'+STAMP_PATTERN,'',Path(filename).stem)
        base=re.sub(r' ?\([0-9]+\)$','',base)
        return norm(base) in (norm(stem),norm(stem)+'txt',norm(stem)+'md',norm(stem)+'markdown')
    found=[]
    try:
        for p in Path(folder).iterdir():
            if p.name in before or not (pattern.fullmatch(p.name) or alias_match(p.name)) or p.is_symlink() or not p.is_file():continue
            st=p.stat()
            if st.st_mtime>=requested_at-2 and 0<st.st_size<=max_size:
                found.append((p,st.st_size,st.st_mtime_ns))
    except OSError:return []
    return found

def matching_preview(path,preview):
    try:return Path(path).read_bytes().decode('utf-8-sig').strip()==preview.decode('utf-8').strip()
    except (OSError,UnicodeError):return False


def collect_native_downloads(order,folder,before,wait=60):
    """Collect only a unique newly downloaded, stable file associated with the current job."""
    pending=[f for f in order.get('attachments',[]) if f.get('native_requested_at') and f['status']!='downloaded']
    run=order.get('test_run_id');provider=order.get('provider')
    test_marker=(('AICHAT_'+provider.upper()+'_'+run[:8].upper()+'_FILE').encode()
        if order.get('step')=='file' and provider in ASK_WEB_PROVIDERS and isinstance(run,str) and re.fullmatch(r'[a-f0-9]{32}',run) else None)
    test_filename='aichat_'+provider+'_'+run[:8]+'.txt' if test_marker else None
    if not pending or before is None:return
    deadline=time.monotonic()+wait;stable={}
    while pending and time.monotonic()<deadline:
        for f in pending[:]:
            test_content=test_marker if f.get('name')==test_filename else None
            matches=browser_download_candidates(folder,before,f['name'],f['native_requested_at'],
                preview_alias=bool((test_content or (f.get('preview_text_sha256') and f.get('preview_file'))) and f.get('reference_type') in ('artifact','canvas')))
            if test_content:matches=[entry for entry in matches if matching_preview(entry[0],test_content)]
            # A renamed native TXT requires matching the actual stored preview text as well as a unique filename.
            if f.get('preview_text_sha256') and f.get('preview_file') and (f['name'].lower().endswith('.txt') or f.get('native_export_format')=='txt'):
                try:
                    preview=(HERE/f['preview_file']).read_bytes()
                    if hashlib.sha256(preview).hexdigest()!=f['preview_text_sha256']:raise ValueError('Preview checksum mismatch')
                    matches=[entry for entry in matches if matching_preview(entry[0],preview)]
                except (OSError,ValueError):matches=[]
            if len(matches)!=1:stable.pop(f['name'],None);continue
            entry=matches[0]
            prev=stable.get(f['name'])
            if prev and prev[0]==entry and time.monotonic()-prev[1]>=2:
                try:
                    if f.get('preview_text_sha256') and f.get('preview_file') and (f['name'].lower().endswith('.txt') or f.get('native_export_format')=='txt'):
                        preview=(HERE/f['preview_file']).read_bytes()
                        if hashlib.sha256(preview).hexdigest()!=f['preview_text_sha256']:raise ValueError('Preview checksum mismatch')
                        actual=entry[0].read_bytes()
                        if actual.decode('utf-8-sig').strip()!=preview.decode('utf-8').strip():raise ValueError('Downloaded TXT differs from preview')
                    recover_answer_file(order['id'],entry[0],f['name'],provenance='browser-download')
                    before.add(entry[0].name);pending.remove(f)
                except (OSError,ValueError):pending.remove(f)
            elif not prev or prev[0]!=entry:stable[f['name']]=(entry,time.monotonic())
        if pending:time.sleep(.5)


# Native downloads are local files, so they need not fit the WebExtension base64 payload limit.
NATIVE_MAX_BYTES=1024**3

def file_digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def download_partial(source):
    try:return any(p.name.startswith(source.name) and p.name.endswith('.part') for p in source.parent.iterdir())
    except OSError:return True


def safe_output_basename(name):
    safe=re.sub(r'[^\w. -]+','_',name,flags=re.UNICODE).strip('. ')
    if len(safe.encode('utf-8'))>140:
        suffix=Path(safe).suffix;stem=Path(safe).stem
        while len((stem+suffix).encode('utf-8'))>140 and stem:stem=stem[:-1]
        safe=(stem+suffix) if stem else hashlib.sha256(name.encode()).hexdigest()[:20]+suffix[:20]
    return safe or 'attachment'


def move_job_download(order,entry,name,folder,report_path=None,provenance='browser-download-expected-name'):
    """Durably transfer a stable, specifically named file. Never delete until verified and recorded."""
    root=HERE.resolve();source,size,mtime=entry
    if not valid_output_name(name) or source.is_symlink() or source.resolve().parent!=Path(folder).resolve():
        raise ValueError('Unsafe download source')
    if source.resolve().parent==root:raise ValueError('Download already in the output directory; no move needed')
    if not re.fullmatch(r'[a-f0-9]{32}',order['id']) or order['provider'] not in ASK_WEB_PROVIDERS:raise ValueError('Invalid job')
    # Serialize collectors for this job and any report update; old originals survive a failed write.
    lock_target=report_path or root/('aichat-files-'+order['id']+'.json')
    with archive_lock(lock_target):
        report=json.loads(report_path.read_text(encoding='utf-8')) if report_path else None
        if report:
            if report.get('id')!=order['id'] or report.get('provider')!=order['provider']:raise ValueError('Report mismatch')
            answer=root/report['answer_file']
            if answer.resolve().parent!=root or file_digest(answer)!=report['sha256']:raise ValueError('Answer hash mismatch')
            matches=[x for x in report['attachments'] if x.get('name')==name]
            if any(x.get('status')=='downloaded' for x in matches):raise ValueError('File already recorded as downloaded')
            if len(matches)>1:raise ValueError('Ambiguous attachment reference')
        else:matches=[]
        def signature():
            st=source.stat()
            return st.st_size,st.st_mtime_ns
        if signature()!=(size,mtime) or not 0<size<=NATIVE_MAX_BYTES:raise ValueError('Download changed')
        if download_partial(source):raise ValueError('Download still partial')
        if matches and matches[0].get('native_export_format')=='txt' and matches[0].get('preview_file'):
            info=matches[0]
            preview=verified_report_file(HERE,info['preview_file'],info['preview_text_sha256'])
            if size>10*1024*1024 or not matching_preview(source,preview):
                raise ValueError('Native TXT differs from recorded preview; original left intact')
        safe=safe_output_basename(name)
        dest=dated_path(root,order['provider']+'-'+order['id']+'-'+safe)
        fd,tmp=tempfile.mkstemp(prefix='.aichat-native-',dir=root)
        try:
            with os.fdopen(fd,'wb') as out,source.open('rb') as inp:
                shutil.copyfileobj(inp,out,1024*1024);out.flush();os.fsync(out.fileno())
            digest=file_digest(tmp)
            if Path(tmp).stat().st_size!=size or signature()!=(size,mtime) or file_digest(source)!=digest:raise ValueError('Source changed during copy')
            os.replace(tmp,dest)
            if file_digest(dest)!=digest:raise ValueError('Copied checksum mismatch')
            meta={'name':name,'status':'downloaded','source':provenance,
                  'local_file':dest.name,'bytes':size,'sha256':digest,'downloaded_name':source.name,
                  'recovered_at':datetime.now(timezone.utc).isoformat()}
            # A receipt is retained even if the answer wasn't captured or report update fails.
            receipt=dated_path(root,'aichat-files-'+order['id']+'-'+safe+'.json')
            atomic_write(receipt,{'format':'aichat-native-file-v1','id':order['id'],'provider':order['provider'],'attachment':meta})
            if report:
                if matches:matches[0].update(meta)
                else:report['attachments'].append(meta)
                atomic_write(report_path,report)
            if signature()==(size,mtime) and file_digest(source)==digest:
                try:source.unlink()
                except OSError:print('Copied and verified; source could not be removed:',source)
            else:print('Source changed after copying; original retained:',source)
            print('Collected:',dest)
            return dest
        finally:
            if os.path.exists(tmp):os.unlink(tmp)


def native_receipts(order):
    found={}
    for path in HERE.glob(STAMP_GLOB+'aichat-files-'+order['id']+'-*.json'):
        if path.is_symlink():continue
        try:
            d=json.loads(path.read_text(encoding='utf-8'));a=d['attachment']
            if d.get('format')!='aichat-native-file-v1' or d.get('id')!=order['id'] or d.get('provider')!=order['provider']:continue
            local=HERE/a['local_file']
            if local.resolve().parent!=HERE.resolve() or local.is_symlink() or not re.fullmatch(STAMP_PATTERN,local.name[:19]):continue
            if local.stat().st_size!=a['bytes'] or file_digest(local)!=a['sha256']:continue
            if a['name'] not in found:found[a['name']]=a
        except (OSError,ValueError,TypeError,KeyError):continue
    return found


def merge_native_receipts(order,receipts):
    """Attach already transferred files to the final report, without inventing answer completion."""
    if not order.get('report_file') or not receipts:return
    rp=Path(order['report_file'])
    with archive_lock(rp):
        d=json.loads(rp.read_text(encoding='utf-8'))
        if d.get('id')!=order['id'] or d.get('provider')!=order['provider']:raise ValueError('Answer mismatch')
        changed=False
        for name,a in receipts.items():
            matching=[f for f in d['attachments'] if f.get('name')==name]
            if len(matching)>1 or any(f['status']=='downloaded' for f in matching):continue
            if matching:
                f=matching[0]
                if f.get('preview_text_sha256') and f.get('preview_file') and (name.lower().endswith('.txt') or f.get('native_export_format')=='txt'):
                    preview=verified_report_file(HERE,f['preview_file'],f['preview_text_sha256'])
                    if not matching_preview(HERE/a['local_file'],preview):
                        print('Collected file differs from provider preview; receipt kept separately:',name);continue
                f.update(a)
            else:d['attachments'].append(a)
            changed=True
        if changed:atomic_write(rp,d)


def collect_requested_downloads(order,folder,before,wait=60,explicit_names=None,offline=False,scan_state=None):
    """Independent of HTML: watch uniquely named new files, including manually clicked downloads."""
    if before is None:
        print('Download folder unavailable:',folder);return 2
    report_path=Path(order['report_file']) if order.get('report_file') else None
    scan=scan_state is not None
    receipts=scan_state['receipts'] if scan else native_receipts(order)
    if report_path:merge_native_receipts(order,receipts)
    report=json.loads(report_path.read_text(encoding='utf-8')) if report_path else {}
    names=list(dict.fromkeys(explicit_names if explicit_names is not None else
        [*order.get('expected_files',[]),*[f['name'] for f in report.get('attachments',[]) if f['status']!='downloaded' and valid_output_name(f.get('name'))]]))
    if not names:return 0
    known={f['name']:f for f in report.get('attachments',[])}
    pending=[n for n in names if known.get(n,{}).get('status')!='downloaded' and (report_path or n not in receipts)]
    if not pending:return 0
    # In a previous job the explicit name is user authorization; no time filter, but ambiguity is refused.
    started=0 if offline else datetime.fromisoformat(order['started_at']).timestamp()
    if not scan:
        print('Waiting for named downloads:',', '.join(pending),'in',folder,flush=True)
        print('Explicit recovery: only a unique matching existing file is eligible.' if offline else 'If needed, click Download in Firefox. Unrelated or pre-existing files are not moved.',flush=True)
    deadline=time.monotonic()+wait;stable=scan_state['stable'] if scan else {}
    while pending and (scan or time.monotonic()<deadline):
        for name in pending[:]:
            if not valid_output_name(name):raise ValueError('Invalid expected filename')
            f=known.get(name,{})
            marker=None;run=order.get('test_run_id');provider=order['provider']
            if order.get('step')=='file' and isinstance(run,str) and re.fullmatch(r'[a-f0-9]{32}',run) and name=='aichat_'+provider+'_'+run[:8]+'.txt':
                marker=('AICHAT_'+provider.upper()+'_'+run[:8].upper()+'_FILE').encode()
            preview=None
            if f.get('preview_text_sha256') and f.get('preview_file') and Path(name).suffix.lower() in ('.txt','.md'):
                try:preview=verified_report_file(HERE,f['preview_file'],f['preview_text_sha256'])
                except (OSError,ValueError):continue
            matches=browser_download_candidates(folder,before,name,started,
                preview_alias=bool((marker or preview) and f.get('reference_type') in ('artifact','canvas')),max_size=NATIVE_MAX_BYTES)
            if marker or preview:
                exact={e[0] for e in browser_download_candidates(folder,before,name,started,max_size=NATIVE_MAX_BYTES)}
                matches=[e for e in matches if (not marker or e[1]<=10*1024*1024 and matching_preview(e[0],marker))
                         and (not preview or (Path(name).suffix.lower()=='.md' and e[0] in exact and f.get('native_export_format')!='txt') or
                              e[1]<=10*1024*1024 and matching_preview(e[0],preview))]
            matches=[e for e in matches if not download_partial(e[0])]
            if len(matches)!=1:
                stable.pop(name,None);continue
            entry=matches[0];prev=stable.get(name)
            if prev and prev[0]==entry and time.monotonic()-prev[1]>=2:
                try:
                    move_job_download(order,entry,name,folder,report_path)
                    if scan:scan_state['receipts']=native_receipts(order)
                    before.add(entry[0].name);pending.remove(name)
                except (OSError,ValueError) as exc:
                    print('Could not collect',name,':',exc);stable.pop(name,None)
            elif not prev or prev[0]!=entry:stable[name]=(entry,time.monotonic())
        if scan:break
        if pending:time.sleep(.5)
    if not scan:
        for name in pending:
            matches=browser_download_candidates(folder,set(),name,0,max_size=NATIVE_MAX_BYTES)
            fresh=browser_download_candidates(folder,before,name,started,max_size=NATIVE_MAX_BYTES)
            reason=('multiple fresh matches' if len(fresh)>1 else 'incomplete or still changing' if fresh and any(download_partial(e[0]) for e in fresh)
                    else 'candidate not verified or still changing' if fresh else 'only pre-existing or too-old matches' if matches else 'no matching complete file in this directory')
            print('Pending:',name,'—',reason)
            for entry in matches[:10]:print('  Candidate:',entry[0],entry[1],'bytes')
            print('  Diagnose: python3 aichat.py locate-files --job',order['id'])
    return 2 if pending else 0


def resolve_file_job(job):
    if not re.fullmatch(r'[a-f0-9]{8,32}',job):raise ValueError('Use jobs --limit 50 to obtain the job ID')
    rows=job_rows([HERE]);rows=rows[0] if isinstance(rows,tuple) else rows
    matches=[r for r in rows if r.get('id') and r['id'].startswith(job)]
    if len(matches)!=1:raise ValueError(f'Job ID matched {len(matches)} entries')
    order=matches[0];order['report_file']=order.get('report')
    return order


def file_job_names(order,names):
    if not names:names=order.get('expected_files') or [x['name'] for x in order.get('attachments',[]) if x['status']!='downloaded']
    if not names:raise ValueError('Supply --name EXACT_FILENAME (repeat for multiple files)')
    if any(not valid_output_name(n) for n in names):raise ValueError('Invalid expected filename')
    return list(dict.fromkeys(names))


def locate_job_files(job,names,folders):
    """Read-only diagnosis, no recursive scans and no unrelated filename listing."""
    order=resolve_file_job(job);names=file_job_names(order,names)
    default=firefox_download_dir()
    candidates=folders or [default,default.parent,Path.home()/'storage'/'downloads']
    roots=[]
    for p in candidates:
        root=Path(p).expanduser().resolve()
        if root not in roots and root.is_dir():roots.append(root)
    if not roots:raise ValueError('No readable download directory')
    report=json.loads(Path(order['report_file']).read_text(encoding='utf-8')) if order['report_file'] else {}
    receipts=native_receipts(order)
    missing=0
    for name in names:
        print('Requested:',name)
        known=next((x for x in report.get('attachments',[]) if x['name']==name and x['status']=='downloaded'),None) or receipts.get(name)
        if known:
            try:verified_report_file(HERE,known['local_file'],known['sha256'],known['bytes']);print('  Already verified:',HERE/known['local_file']);continue
            except (OSError,ValueError,KeyError):print('  Previously recorded file missing or corrupt')
        exact=[];similar=[]
        stem=Path(name).stem
        norm=lambda x:re.sub(r'[^a-z0-9]','',x.lower())
        for root in roots:
            try:
                for p in root.iterdir():
                    if p.is_symlink() or not p.is_file():continue
                    base=re.sub(r'^'+STAMP_PATTERN,'',p.name)
                    base=re.sub(r' ?\([0-9]+\)(?=\.)','',base)
                    if base==name:exact.append(p)
                    elif norm(stem) and norm(stem) in norm(base):similar.append(p)
            except OSError:print('  Unreadable:',root)
        for p in exact:print('  EXACT:',p,p.stat().st_size,'bytes', '(partial)' if download_partial(p) else '')
        for p in similar[:30]:print('  POSSIBLE (manual selection required):',p,p.stat().st_size,'bytes')
        if not exact and not similar:print('  Missing in:',', '.join(map(str,roots)))
        if len(exact)!=1 or download_partial(exact[0]):missing+=1
    print('No file moved. Use collect-files with --source and --name for a specifically selected actual download.')
    return 2 if missing else 0


def collect_old_job(job,names,folder,wait,source=None):
    order=resolve_file_job(job);names=file_job_names(order,names)
    if not 3<=wait<=3600:raise ValueError('Wait must be 3–3600 seconds')
    if source is not None:
        if len(names)!=1:raise ValueError('--source requires exactly one --name')
        path=Path(source).expanduser()
        if path.is_symlink() or not path.is_file() or path.resolve().parent==HERE.resolve():raise ValueError('Select an actual external download')
        path=path.resolve();name=names[0]
        if not valid_output_name(path.name):raise ValueError('Invalid actual filename')
        if download_partial(path):raise ValueError('Download still partial')
        st=path.stat();time.sleep(2);now=path.stat()
        if (st.st_size,st.st_mtime_ns)!=(now.st_size,now.st_mtime_ns):raise ValueError('Download still changing')
        rp=Path(order['report_file']) if order['report_file'] else None
        if rp:
            report=json.loads(rp.read_text(encoding='utf-8'))
            info=next((a for a in report.get('attachments',[]) if a['name']==name),{})
            if info.get('preview_file') and info.get('preview_text_sha256') and Path(name).suffix.lower() in ('.txt','.md'):
                preview=verified_report_file(HERE,info['preview_file'],info['preview_text_sha256'])
                if now.st_size>10*1024*1024 or not matching_preview(path,preview):raise ValueError('Selected file differs from recorded preview; original left intact')
        move_job_download(order,(path,now.st_size,now.st_mtime_ns),name,path.parent,rp,provenance='user-selected-browser-download')
        return 0
    folder=firefox_download_dir(folder)
    if not folder.is_dir():raise ValueError('Download folder unavailable: '+str(folder))
    return collect_requested_downloads(order,folder,set(),wait,explicit_names=names,offline=True)


def export_job_preview(job,name):
    """Explicitly save verified textual preview separately; never mislabel as original download."""
    order=resolve_file_job(job)
    if not order['report_file']:raise ValueError('No answer report')
    report=json.loads(Path(order['report_file']).read_text(encoding='utf-8'))
    f=[a for a in report.get('attachments',[]) if a.get('name')==name and a.get('preview_file') and a.get('preview_text_sha256')]
    if len(f)!=1 or not valid_output_name(name) or Path(name).suffix.lower() not in ('.md','.txt'):raise ValueError('No unique textual TXT/Markdown preview')
    raw=verified_report_file(HERE,f[0]['preview_file'],f[0]['preview_text_sha256'])
    raw.decode('utf-8')
    path=dated_path(HERE,order['provider']+'-'+order['id']+'-PREVIEW-'+safe_output_basename(name))
    write_answer_bytes(path,raw)
    if file_digest(path)!=f[0]['preview_text_sha256']:raise ValueError('Export verification failed')
    print('Verified preview text exported:',path)
    print('Not a provider download; original attachment status remains:',f[0]['status'])
    return 0


def recover_downloads(job,folder):
    """Recover a previously downloaded TXT only if it matches the stored provider preview, byte for byte."""
    folder=firefox_download_dir(folder)
    if not folder.is_dir():raise ValueError('Download folder unavailable: '+str(folder))
    report=resolve_answer_report(job)
    d=json.loads(report.read_text(encoding='utf-8'));found=0;pending=0
    for f in d.get('attachments',[]):
        if f.get('status')=='downloaded':continue
        pending+=1
        name=f.get('name');digest=f.get('preview_text_sha256')
        if not digest or not isinstance(name,str) or not name.lower().endswith('.txt'):
            print('No exact preview hash for:',name,'— use explicit recover-file');continue
        matches=[]
        for path,_,_ in browser_download_candidates(folder,set(),name,0,preview_alias=f.get('reference_type') in ('artifact','canvas')):
            if path.resolve().parent!=folder.resolve():continue
            if hashlib.sha256(path.read_bytes()).hexdigest()==digest:matches.append(path)
        # A preview file is never a candidate: filename matching permits only provider filename/date/copy suffix.
        if len(matches)!=1:
            print('Exact file matches for',name,':',len(matches),'— select actual download explicitly');continue
        recover_answer_file(d['id'],matches[0],name,provenance='preview-hash-match');found+=1
    print('Recovered',found,'of',pending,'pending attachment(s). No new question sent.')
    return 0 if found==pending else 2


def verified_report_file(root,name,digest,expected_bytes=None):
    if not isinstance(name,str) or Path(name).name!=name or not re.match(STAMP_PATTERN,name):
        raise ValueError('Unsafe local report reference')
    path=root/name
    if path.is_symlink() or path.resolve().parent!=root.resolve():raise ValueError('Unsafe local file')
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=digest or (expected_bytes is not None and len(raw)!=expected_bytes):
        raise ValueError('Local file checksum or size mismatch')
    return raw


def recheck_files(run,folder=None,providers=None):
    """Recheck only randomized file tests with saved job attribution and actual local downloads."""
    if not re.fullmatch(r'[a-f0-9]{8,32}',run):raise ValueError('Use a test run ID or unique prefix of 8+ hex characters')
    root=HERE.resolve();folder=firefox_download_dir(folder)
    if not folder.is_dir():raise ValueError('Download folder unavailable: '+str(folder))
    suites=[]
    for p in root.glob(STAMP_GLOB+'aichat-provider-tests-*.json'):
        if p.is_symlink():continue
        try:d=json.loads(p.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        if d.get('format')=='aichat-provider-test-v1' and re.fullmatch(r'[a-f0-9]{32}',str(d.get('id'))) and d['id'].startswith(run):
            suites.append((p,d))
    if len(suites)!=1:raise ValueError(f'Test run matched {len(suites)} reports; use jobs --step file to find the test_run_id')
    suite_path,suite=suites[0];run=suite['id'];rows=[]
    selected=set(providers or [p['provider'] for p in suite['providers']])
    if not selected or not selected.issubset({p['provider'] for p in suite['providers']}):
        raise ValueError('Selected provider not present in the test suite')
    for provider in suite['providers']:
        ai=provider['provider']
        if ai not in selected:continue
        name='aichat_'+ai+'_'+run[:8]+'.txt';marker=('AICHAT_'+ai.upper()+'_'+run[:8].upper()+'_FILE').encode()
        row={'provider':ai,'passed':False,'expected_filename':name}
        rows.append(row)
        try:
            if ai not in ASK_WEB_PROVIDERS:raise ValueError('Unknown provider')
            steps=[x for x in provider['steps'] if x.get('step')=='file']
            if len(steps)!=1:raise ValueError('Expected exactly one file step')
            step=steps[0];jid=step.get('job_id');row['job_id']=jid
            if step.get('expected_filename')!=name or step.get('expected_text')!=marker.decode():raise ValueError('Test marker mismatch')
            rp=resolve_answer_report(jid,root)
            d=json.loads(rp.read_text(encoding='utf-8'))
            if (rp.name!=step.get('report') or d.get('id')!=jid or d.get('provider')!=ai or
                d.get('test_run_id')!=run or d.get('step')!='file' or d.get('evidence') not in ASK_EVIDENCE):
                raise ValueError('Answer not attributed to this file test')
            verified_report_file(root,d['answer_file'],d['sha256'])
            matches=[f for f in d.get('attachments',[]) if f.get('name')==name]
            if len(matches)!=1:raise ValueError('Expected exactly one recognized file')
            f=matches[0]
            if f.get('status')!='downloaded':
                candidates=[p for p,_,_ in browser_download_candidates(folder,set(),name,0,preview_alias=True)
                            if matching_preview(p,marker)]
                if len(candidates)!=1:raise ValueError(f'{len(candidates)} matching downloaded files; resolve duplicate/missing files first')
                recover_answer_file(jid,candidates[0],name,provenance='browser-download')
                d=json.loads(rp.read_text(encoding='utf-8'))
                f=next(x for x in d['attachments'] if x.get('name')==name)
            raw=verified_report_file(root,f['local_file'],f['sha256'],f['bytes'])
            if raw.decode('utf-8-sig').strip()!=marker.decode():raise ValueError('Actual TXT has incorrect content')
            row.update(passed=True,local_file=f['local_file'],sha256=f['sha256'],bytes=len(raw),report=rp.name)
        except (OSError,ValueError,TypeError,KeyError) as exc:row['error']=str(exc)
        print(ai, 'PASS' if row['passed'] else 'FAIL', row.get('local_file',row.get('error','')))
    result={'format':'aichat-file-recheck-v1','id':run,'suite':suite_path.name,'providers':rows}
    path=dated_path(root,'aichat-file-recheck-'+run[:12]+'.json');atomic_write(path,result)
    print('Recheck report:',path,'; no AI request submitted')
    return 0 if all(r['passed'] for r in rows) else 2


class AskOrder:
    def __init__(self, journal=False):
        self.order=None
        self.journal=journal
        self.journal_path=None
        self.last_record=None
        self.transitions=[]
    def record(self):
        # Durable local identifier ledger, independent of CLI stdout and private browser content.
        o=self.order
        if not self.journal or not o:return
        row={'format':'aichat-job-v1','id':o['id'],'provider':o['provider'],
             'state':o['state'],'stage':o['stage'],'started_at':o['started_at'],
             'chat_id':o.get('chat_id'),'expected_chat_id':o.get('expected_chat_id'),
             'test_run_id':o.get('test_run_id'),'step':o.get('step','ask'),
             'submission_may_have_occurred':bool(o.get('submission_may_have_occurred')),
             'expected_files':o.get('expected_files',[]),'draft_verified':o.get('draft_verified',False),'report':Path(o['report_file']).name if o.get('report_file') else None,
             'tab_close':o.get('tab_close'),'failure_code':o.get('failure_code')}
        if row==self.last_record:return
        now=datetime.now(timezone.utc).isoformat()
        if not self.transitions or (row['state'],row['stage'])!=(self.transitions[-1]['state'],self.transitions[-1]['stage']):
            self.transitions.append({'at':now,'state':row['state'],'stage':row['stage']})
        if self.journal_path is None:self.journal_path=dated_path(HERE,'aichat-job-'+o['id']+'.json')
        atomic_write(self.journal_path,{**row,'updated_at':now,'transitions':self.transitions})
        self.last_record=row
    def current(self):
        o=self.order
        if o and o['state'] in ASK_ACTIVE and time.monotonic()>=o['deadline']:
            o['state']='expired'
        if o and o.get('tab_close')=='pending' and time.monotonic()>=o['close_deadline']:
            o['tab_close']='timeout'
        self.record()
        return o
    def active(self):
        o=self.current()
        return bool(o and (o['state'] in ASK_ACTIVE or o.get('tab_close')=='pending'))
    def public(self, private=False):
        o=self.current()
        if not o:return None
        hide={'deadline','close_deadline','claim','prompt','baseline_ids'}
        result={k:v for k,v in o.items() if k not in hide}
        if private:result.update(prompt=o['prompt'],claim=o['claim'],baseline_ids=o.get('baseline_ids'))
        return result
    def cancel(self):
        o=self.current()
        if o and o['state'] in ASK_ACTIVE:
            o['state']='cancelled';self.record()
    def handle(self,action,data,origin,download_busy):
        o=self.current()
        if action=='start':
            if origin:raise ValueError('Start from Termux only')
            if self.active() or download_busy:raise ValueError('Another browser operation is active')
            timeout=data.get('timeout',900)
            if type(timeout) is not int or not 10<=timeout<=3600:raise ValueError('Timeout must be 10–3600 seconds')
            fmt=data.get('format','md')
            if fmt not in ('md','txt'):raise ValueError('Invalid output format')
            prompt=build_prompt(data.get('question'),data.get('links',[]))
            provider=data.get('provider','kimi')
            if provider not in ASK_WEB_PROVIDERS:raise ValueError('Unsupported browser provider')
            expected=data.get('chat_id')
            if expected is not None and (not valid_ask_id(expected) or expected.startswith('local-')):raise ValueError('Continuation requires a real provider conversation identifier')
            tab_id=data.get('tab_id')
            if tab_id is not None and (provider=='kimi' or not expected or type(tab_id) is not int or tab_id<0):raise ValueError('--tab requires a non-Kimi provider and exact --chat-id')
            run_id=data.get('test_run_id')
            step=data.get('step','ask')
            if step not in ('ask','first','continue','file') or (run_id is not None and (not isinstance(run_id,str) or not re.fullmatch(r'[a-f0-9]{32}',run_id))):
                raise ValueError('Invalid question test metadata')
            names=data.get('expected_files',[])
            if not isinstance(names,list) or len(names)>50 or any(not valid_output_name(n) for n in names):raise ValueError('Invalid expected files')
            jid=uuid.uuid4().hex
            self.journal_path=None;self.last_record=None;self.transitions=[]
            self.order={'id':jid,'state':'waiting','provider':provider,'expected_chat_id':expected,'prompt':prompt,'format':fmt,
                        'deadline':time.monotonic()+timeout,'timeout':timeout,'started_at':datetime.now(timezone.utc).isoformat(),'files':data.get('files',True) is True,
                        'expected_files':list(dict.fromkeys(names)) if data.get('files',True) is True else [],'watch_downloads':data.get('watch_downloads') is True,'manual_send':data.get('manual_send') is True,'close_requested':data.get('close_tab') is True and not (expected and provider!='kimi'),
                        'tab_id':tab_id,'tab_close':'kept','stage':'awaiting-browser','reasoning':data.get('reasoning') is True,
                        'test_run_id':run_id,'step':step}
            return self.public()
        if action=='cancel':
            if origin:raise ValueError('Cancel from Termux only')
            if o and (not data.get('id') or data['id']==o['id']):self.cancel()
            return self.public()
        if action=='claim':
            if not o or o['state']!='waiting' or data.get('id')!=o['id']:return None
            legacy=o['provider']=='kimi' and not o.get('expected_chat_id') and not data.get('launch') and data.get('extension_version')==ASK_LEGACY_EXTENSION
            if data.get('extension_version') not in (ASK_EXTENSION_VERSION, ASK_PREVIOUS_EXTENSION, ASK_OLDER_EXTENSION, '1.1.30', '1.1.29', '1.1.28', '1.1.27', '1.1.26', '1.1.25', '1.1.24', '1.1.23', '1.1.21') and not legacy:raise ValueError('Use signed extension '+ASK_EXTENSION_VERSION+' for this ask operation')
            if o['provider']=='kimi':
                if data.get('launch') or data.get('provider','kimi')!='kimi' or data.get('chat_id')!=o.get('expected_chat_id'):
                    raise ValueError('Kimi claim does not match requested conversation')
            elif data.get('launch') is not True:
                raise ValueError('Other providers must claim the dedicated local launch tab')
            if o['provider']!='kimi' and o.get('expected_chat_id') and data.get('extension_version')!=ASK_EXTENSION_VERSION:
                raise ValueError('Install current extension for non-Kimi continuation')
            o.update(state='claimed',claim=secrets.token_hex(32),stage='editor')
            return self.public(True)
        if not o or data.get('id')!=o['id'] or not isinstance(data.get('claim'),str) or not hmac.compare_digest(data['claim'],o.get('claim','')):
            raise ValueError('Question job not active or claim mismatch')
        if action=='resume':
            return self.public(True) if o['state'] in ('claimed','armed') else None
        if action=='tab-closed':
            if o['state']!='done' or o.get('tab_close')!='pending':raise ValueError('No tab closure pending')
            state=data.get('close_state')
            if state not in ('closed','tab-changed','remove-failed'):raise ValueError('Invalid closure state')
            o['tab_close']=state;return self.public()
        if o['state'] not in ('claimed','armed'):raise ValueError('Question job no longer active')
        if action=='arm':
            if o['state']!='claimed':raise ValueError('Submission already armed; never resend automatically')
            if o.get('expected_chat_id') and o['provider']=='kimi':
                ids=data.get('baseline_ids')
                if data.get('chat_id')!=o['expected_chat_id'] or not isinstance(ids,list) or not ids or len(ids)>100000 or any(not valid_ask_id(mid) for mid in ids) or len(set(ids))!=len(ids):
                    raise ValueError('Missing or invalid preceding conversation baseline')
                o['baseline_ids']=ids
            elif o.get('expected_chat_id'):
                if data.get('chat_id')!=o['expected_chat_id']:raise ValueError('Continued provider conversation mismatch')
                mode=data.get('baseline_mode')
                if mode not in ('dom-count','manual'):raise ValueError('Missing continuation baseline mode')
                counts=data.get('baseline_counts')
                if mode=='dom-count' and (not isinstance(counts,dict) or any(type(counts.get(k)) is not int or not 1<=counts[k]<=100000 for k in ('users','answers'))):
                    raise ValueError('Invalid DOM baseline')
                o['baseline_mode']=mode;o['baseline_counts']=counts if mode=='dom-count' else None
            o.update(state='armed',stage='awaiting-chat',submission_may_have_occurred=True)
        elif action=='progress':
            if data.get('stage') not in ASK_STAGES:raise ValueError('Invalid ask progress')
            o['stage']=data['stage']
            if data['stage']=='verified-before-submit':
                if o['provider']=='kimi' or o['state']!='armed' or data.get('structure',{}).get('draft_verified')!=1:
                    raise ValueError('Missing browser draft verification')
                o['draft_verified']=True;o['auto_submit_armed']=True
            if data['stage']=='submitted-once':
                if not o.get('auto_submit_armed'):raise ValueError('Submission not verified')
                o['submission_clicked']=True
            if data.get('chat_id') and valid_ask_id(data['chat_id']) and not data['chat_id'].startswith('local-'):
                if not o.get('expected_chat_id') or data['chat_id']==o['expected_chat_id']:o['chat_id']=data['chat_id']
            if data.get('structure') is not None:o['structure']=clean_ask_structure(data['structure'])
        elif action=='fail':
            o.update(state='failed',error=str(data.get('error','Browser question failed'))[:300])
            if data.get('failure_code') in ('multiple-matching-tabs','no-matching-tab','tab-activation-failed'):
                o['failure_code']=data['failure_code']
        elif action=='finish':
            if o['state']!='armed':raise ValueError('Question was not armed')
            result=save_ask_result(o,data)
            o.update(state='done',stage='saved',**result)
            if o['close_requested'] and not (o.get('watch_downloads') and any(a['status']!='downloaded' for a in result['attachments'])) and not any(a.get('native_requested_at') and a['status']!='downloaded' for a in result['attachments']):o.update(tab_close='pending',close_deadline=time.monotonic()+12)
        else:raise ValueError('Unknown question endpoint')
        return self.public()


WEB_HISTORY = ASK_WEB_PROVIDERS-{'kimi'}
WEB_NAMES={'claude':'Claude','chatgpt':'ChatGPT','gemini':'Gemini','lumo':'Lumo'}
WEB_PATHS={'claude':r'/chat/([A-Za-z0-9_-]+)', 'chatgpt':r'/c/([A-Za-z0-9_-]+)',
           'gemini':r'/app/([A-Za-z0-9_-]+)', 'lumo':r'/(?:u/\d+/)?(?:chat|conversation|conversations|c)/([A-Za-z0-9_-]+)'}


def web_path_id(provider,path):
    if provider not in WEB_HISTORY or not isinstance(path,str) or len(path)>300:return None
    match=re.fullmatch(WEB_PATHS[provider]+r'/?',path)
    if not match and provider=='lumo':
        match=re.fullmatch(r'/(?:u/\d+/)?([0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12})/?',path)
    cid=match.group(1) if match else None
    return cid if valid_ask_id(cid) and not cid.startswith('local-') else None


def web_title(title):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(title or '')).split())[:250]


def web_date(value):
    # Only explicit machine-readable timestamps, never infer from a UI group or capture time.
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?',value):return None
    try:datetime.fromisoformat(value.replace('Z','+00:00'));return value
    except ValueError:return None


def web_catalog_clean(provider,rows):
    if not isinstance(rows,list) or len(rows)>5000:raise ValueError('Invalid history catalog')
    clean=[];seen=set()
    for r in rows:
        if not isinstance(r,dict):continue
        path=r.get('path');cid=web_path_id(provider,path)
        if not cid or r.get('id')!=cid or cid in seen:continue
        title=web_title(r.get('title'))
        if not title:continue
        seen.add(cid);clean.append({'id':cid,'path':path,'title':title,'updated_at':web_date(r.get('updated_at')),
                                     'pinned':r.get('pinned') is True,'catalog_index':len(clean)+1})
    return clean


def web_archive_path(provider):
    if provider not in WEB_HISTORY:raise ValueError('Unsupported history provider')
    return HERE/f'aichat-{provider}-conversations.json'


def read_web_archive(provider):
    path=web_archive_path(provider)
    if not path.exists():return {'format':'buscarai-web-v1','provider':provider,'conversations':[]}
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('format')!='buscarai-web-v1' or data.get('provider')!=provider or not isinstance(data.get('conversations'),list):
        raise ValueError('Existing provider archive is not an aichat web archive; not modified')
    return data


def save_web_history(o,data):
    ai=o['provider'];cid=o['chat_id'];path=data.get('path')
    if web_path_id(ai,path)!=cid or data.get('chat_id')!=cid:raise ValueError('Wrong conversation route')
    if o.get('path') and path.rstrip('/')!=o['path'].rstrip('/'):raise ValueError('Unexpected conversation path/account')
    raw=data.get('messages')
    if not isinstance(raw,list) or not 1<=len(raw)<=10000:raise ValueError('No recognized messages or too many messages')
    messages=[];total=0
    for i,m in enumerate(raw):
        if not isinstance(m,dict) or m.get('role') not in ('user','assistant') or not isinstance(m.get('content'),str) or not m['content'].strip():
            raise ValueError('Invalid captured message')
        content=m['content'];total+=len(content)
        if total>16*1024*1024:raise ValueError('Transcript too large')
        # No invented server message IDs or timestamps. Fingerprint visible message only.
        messages.append({'role':m['role'],'content':content,'created_at':web_date(m.get('created_at'))})
    if not any(m['role']=='user' for m in messages) or not any(m['role']=='assistant' for m in messages):
        raise ValueError('Expected both user and assistant messages; nothing saved')
    title=web_title(o.get('title') or data.get('title')) or 'Conversation '+cid
    c={'id':cid,'title':title,'__fuente__':WEB_NAMES[ai],'__voz__':WEB_NAMES[ai].upper(),
       'path':path,'created_at':None,'updated_at':None,'captured_at':datetime.now(timezone.utc).isoformat(),
       'export_complete':False,'warnings':['dom-visible-history-only','branches-and-attachments-not-verified'],
       'include_reasoning':bool(o.get('reasoning')),'messages':messages}
    # Preserve the last accepted conversation if a later partial view is shorter or incompatible.
    # This includes altered/regenerated branches: save the new snapshot separately.
    archive=web_archive_path(ai)
    snap=dated_path(HERE,f'{ai}-capture-{o["id"][:12]}.json')
    atomic_write(snap,{'format':'aichat-web-capture-v1','provider':ai,'conversation':c})
    status='added'
    with archive_lock(archive):
        d=read_web_archive(ai);old=next((x for x in d['conversations'] if x.get('id')==cid),None)
        if old is not None:
            def fingerprint(x):return [(m['role'],m['content']) for m in x['messages']]
            a,b=fingerprint(old),fingerprint(c)
            if a==b:status='unchanged'
            elif len(b)>=len(a) and any(b[i:i+len(a)]==a for i in range(len(b)-len(a)+1)):status='updated'
            else:status='protected'
        if status in ('added','updated'):
            d['conversations']=[x for x in d['conversations'] if x.get('id')!=cid]+[c]
            atomic_write(archive,d)
    return {'archive':str(archive),'snapshot':str(snap),'message_count':len(messages),'import_state':status,'complete':False}


class WebHistoryOrder:
    def __init__(self):self.order=None
    def current(self):
        o=self.order
        if o and o['state'] in ('waiting','reading') and time.monotonic()>o['deadline']:o['state']='expired'
        if o and o.get('tab_close')=='pending' and time.monotonic()>o['close_deadline']:o['tab_close']='timeout'
        return o
    def active(self):
        o=self.current();return bool(o and (o['state'] in ('waiting','reading') or o.get('tab_close')=='pending'))
    def public(self,private=False):
        o=self.current()
        if not o:return None
        return {k:v for k,v in o.items() if k not in ('deadline','close_deadline') and (private or k!='claim')}
    def handle(self,action,data,origin,busy=False):
        o=self.current()
        if action=='start':
            if origin or busy or self.active():raise ValueError('Another browser operation is active or request not local')
            ai=data.get('provider');kind=data.get('kind');timeout=data.get('timeout',120)
            if ai not in WEB_HISTORY or kind not in ('list','download') or type(timeout) is not int or not 10<=timeout<=3600:raise ValueError('Invalid web history order')
            path=data.get('path');cid=data.get('chat_id')
            if kind=='download' and (not valid_ask_id(cid) or web_path_id(ai,path)!=cid):raise ValueError('Exact catalog chat ID and path required')
            tab=data.get('tab')
            if tab is not None and (type(tab) is not int or tab<0):raise ValueError('Invalid tab ID')
            self.order={'id':uuid.uuid4().hex,'provider':ai,'kind':kind,'state':'waiting','deadline':time.monotonic()+timeout,
                        'chat_id':cid if kind=='download' else None,'path':path if kind=='download' else None,
                        'title':web_title(data.get('title')),'tab':tab,'keep_tab':data.get('keep_tab') is True,
                        'reasoning':data.get('reasoning') is True}
            return self.public()
        if not o or data.get('id')!=o['id']:raise ValueError('Web history order mismatch')
        if action=='cancel':
            if origin:raise ValueError('Cancel from Termux only')
            if o['state'] in ('waiting','reading'):o['state']='cancelled'
            return self.public()
        if action=='claim':
            if o['state']!='waiting' or data.get('extension_version')!=ASK_EXTENSION_VERSION:raise ValueError('Install current history extension')
            o.update(state='reading',claim=secrets.token_hex(32))
            return self.public(True)
        if not hmac.compare_digest(str(data.get('claim','')),o.get('claim','')) or not o.get('claim'):
            raise ValueError('History claim mismatch')
        if action=='tab-closed':
            if o['state']!='done' or o.get('tab_close')!='pending':raise ValueError('No pending history tab closure')
            o['tab_close']=data.get('close_state') if data.get('close_state') in ('closed','tab-changed','remove-failed') else 'remove-failed'
            return self.public()
        if o['state']!='reading':raise ValueError('History order inactive')
        if action=='resume':return self.public(True)
        if action=='fail':
            o.update(state='failed',error=web_title(data.get('error')) or 'Browser capture failed')
        elif action=='finish':
            if data.get('provider')!=o['provider']:raise ValueError('Wrong provider')
            if o['kind']=='list':
                rows=web_catalog_clean(o['provider'],data.get('rows'))
                path=dated_path(HERE,o['provider']+'-catalog.json')
                atomic_write(path,{'format':'aichat-web-catalog-v1','provider':o['provider'],
                    'fetched_at':datetime.now(timezone.utc).isoformat(),'complete':False,'coverage':'observed sidebar links only',
                    'chats':rows,'diagnostic':{k:v for k,v in (data.get('diagnostic') or {}).items() if k in ('scans','anchors','scrolls','sidebar_opened') and type(v) in (int,bool)}})
                o.update(state='done',catalog=str(path),count=len(rows),complete=False)
            else:
                o.update(state='done',**save_web_history(o,data))
            o['tab_close']='kept' if o['keep_tab'] else 'pending'
            o['close_deadline']=time.monotonic()+7
        else:raise ValueError('Unknown history action')
        return self.public()


def latest_web_catalog(provider):
    paths=sorted(HERE.glob(STAMP_GLOB+provider+'-catalog*.json'),key=lambda p:(p.stat().st_mtime_ns,p.name),reverse=True)
    for p in paths:
        d=json.loads(p.read_text(encoding='utf-8'))
        if d.get('format')=='aichat-web-catalog-v1' and d.get('provider')==provider:return d
    raise ValueError('No cached catalog for '+provider+'; run list --ai '+provider+' first')


def web_history_job(args,kind,provider,row=None):
    timeout=args.timeout or (180 if kind=='list' else 120)
    data={'kind':kind,'provider':provider,'timeout':timeout,'keep_tab':args.keep_tab,
          'reasoning':args.reasoning,'tab':getattr(args,'tab',None)}
    if row:data.update(chat_id=row['id'],path=row['path'],title=row.get('title'))
    o=download_request('start',data,namespace='webhistory');jid=o['id']
    url=f'http://127.0.0.1:{PORT}/ask-launch#history-{jid}'
    opened=not args.no_open and android_launch(args.firefox_package,url)
    print('Firefox launch requested.' if opened else 'Open exact Firefox URL: '+url,flush=True)
    last=None
    try:
        until=time.monotonic()+timeout+5
        while time.monotonic()<until:
            result=download_request('status',namespace='webhistory')
            if not result or result['id']!=jid:raise ValueError('History order replaced')
            if result['state']!=last:print('State:',result['state'],flush=True);last=result['state']
            if last=='done':
                end=time.monotonic()+8
                while result.get('tab_close')=='pending' and time.monotonic()<end:
                    time.sleep(.25);result=download_request('status',namespace='webhistory')
                    if not result or result['id']!=jid:raise ValueError('History order replaced')
                print('Firefox tab:',result.get('tab_close','unknown'),flush=True)
                return result
            if last in ('failed','expired','cancelled'):raise ValueError(result.get('error','History order '+last+'; verify signed extension and Firefox foreground'))
            time.sleep(.5)
        raise ValueError('History timeout')
    finally:
        try:download_request('cancel',{'id':jid},namespace='webhistory')
        except (ValueError,OSError):pass
        if opened and not args.no_return:return_termux()


def show_web_catalog(args,data):
    import unicodedata
    def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold()) if not unicodedata.combining(c))
    rows=data['chats'];unknown=0;selected=[]
    since=getattr(args,'since',None);until=getattr(args,'until',None)
    for v in (since,until):
        if v and not (web_date(v) and len(v)==10):raise ValueError('Dates must be YYYY-MM-DD')
    if since and until and since>until:raise ValueError('Invalid date range')
    for r in rows:
        if args.search and norm(args.search) not in norm(r['title']) and args.search not in r['id']:continue
        date=r.get('updated_at')
        if (since or until) and not date:unknown+=1;continue
        if (since and date[:10]<since) or (until and date[:10]>until):continue
        selected.append(r)
    if args.limit is not None:
        if args.limit<1:raise ValueError('--limit must be positive')
        selected=selected[:args.limit]
    print('Catalog:',data.get('fetched_at','local archive'),'—',len(rows),'known conversations; partial, provider UI order (not verified chronology)')
    for r in selected:
        prefix=f"{r['catalog_index']:5} {'*' if r.get('pinned') else ' '} {(r.get('updated_at') or 'unknown')[:10]:12} "
        print(prefix+r['title'][:max(1,121-len(prefix))]);print('       ID:',r['id'])
    print('Unknown dates in catalog:',sum(not r.get('updated_at') for r in rows),'; excluded by date filter:',unknown)
    return selected


def run_web_list(args):
    ai=args.ai
    if args.local:
        data={'chats':[dict(c,catalog_index=i) for i,c in enumerate(read_web_archive(ai)['conversations'],1)]}
    elif args.cached:data=latest_web_catalog(ai)
    else:
        require_current_server(args.archive.expanduser())
        r=web_history_job(args,'list',ai)
        data=json.loads(Path(r['catalog']).read_text(encoding='utf-8'));print('Catalog report:',r['catalog'])
    rows=show_web_catalog(args,data)
    if not rows:print('No matches. If sidebar list is empty, send an HTML captured with the history/sidebar open.')
    if args.choose and rows:
        value=input('Download numbers (e.g. 1,3,7-10), all, or Enter to exit: ').strip()
        if value:
            ids=parse_selection(value,rows)
            return run_web_download(args,[r for r in rows if r['id'] in ids])
    return 0


def run_web_download(args,selected=None):
    ai=args.ai
    if args.files:print('WARNING: web history attachment downloads not implemented; text capture only.')
    if selected is None:
        if getattr(args,'chat_id',None):
            cid=args.chat_id
            try:rows=latest_web_catalog(ai)['chats']
            except ValueError:rows=[]
            selected=[r for r in rows if r['id']==cid]
            if not selected:
                if ai=='lumo':raise ValueError('Lumo requires a cached exact account/path; run list --ai lumo')
                path={'claude':'/chat/','gemini':'/app/','chatgpt':'/c/'}[ai]+cid
                if web_path_id(ai,path)!=cid:raise ValueError('Invalid chat ID')
                selected=[{'id':cid,'path':path,'title':''}]
        else:
            rows=latest_web_catalog(ai)['chats']
            if not args.all and not args.select:raise ValueError('Specify --chat-id, --select or --all (known catalog only)')
            ids=parse_selection('all' if args.all else args.select,rows)
            selected=[r for r in rows if r['id'] in ids]
    if not selected:raise ValueError('No known conversations to download')
    require_current_server(args.archive.expanduser())
    print('Exporting',len(selected),'known chats; browser-visible history only, not a complete account export.')
    succeeded=0
    for i,row in enumerate(selected,1):
        print(f'[{i}/{len(selected)}]',row['title'][:90],flush=True)
        try:
            r=web_history_job(args,'download',ai,row);succeeded+=1
            print('Messages:',r['message_count'],'Import:',r['import_state'],'Archive:',r['archive'])
            print('Snapshot:',r['snapshot'])
        except (ValueError,OSError) as exc:print('Download stopped:',exc);break
    print('Saved:',succeeded,'of',len(selected),'— partial coverage; no prompts sent.')
    return 2 if succeeded else 1


def make_server(target, token, verbose=False):
    # One explicit download order at a time; no automatic exports without a CLI request.
    order = None
    ask = AskOrder(journal=True)
    tab_order=None
    webhistory=WebHistoryOrder()
    last_claim = None
    last_signal = None
    pair_digest = None
    pair_ack = {}
    activity = {'cli_checkpoints':0,'cli_single_downloads':0,'panel_checkpoints':0,
                'panel_imports':0,'added':0,'updated':0,'unchanged':0,'protected':0,
                'last_operation':None,'last_received_at':None}
    def record_merge(operation,result):
        # Count only acknowledged successful processing, including protected/no-change candidates.
        # No conversation text, titles, IDs, token or URLs enter these counters.
        activity[operation]+=1
        for key,value in result['stats'].items():activity[key]+=value
        activity['last_operation']=operation
        activity['last_received_at']=datetime.now(timezone.utc).isoformat()
    def current_order():
        if order and order['state'] in ('waiting','reading') and time.monotonic() >= order['deadline']:
            order['state'] = 'expired'
        if order and order.get('tab_close')=='pending' and time.monotonic()>=order.get('close_deadline',0):
            order['tab_close']='timeout'
        return order
    def mark_done_close(o):
        if o.get('tab_close')=='awaiting-completion':
            o.update(tab_close='pending',close_deadline=time.monotonic()+12)
    def public_order():
        o = current_order()
        return {**{k:v for k,v in o.items() if k not in ('deadline','claim','planned','processed','selected_ids','backup_path','close_deadline')}, 'last_browser_poll':last_claim,'last_browser_signal':last_signal,'processed_chats':len(o.get('processed',[]))} if o else None
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup(); self.connection.settimeout(30)
        def log_message(self, fmt, *args):
            # Never log request bodies, authorization headers or URLs.
            pass
        def reply(self, status, data):
            body=json.dumps(data,ensure_ascii=False).encode('utf-8')
            self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8')
            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)))
            self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def valid_client(self):
            if self.headers.get('Host') != f'127.0.0.1:{PORT}':
                self.reply(403,{'ok':False,'error':'Invalid Host'});return False
            origin=self.headers.get('Origin')
            if origin and not origin.startswith('moz-extension://'):
                self.reply(403,{'ok':False,'error':'Invalid Origin'});return False
            return True
        def authorized(self):
            if not self.valid_client(): return False
            if not hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode()):
                self.reply(401,{'ok':False,'error':'Invalid pairing token'});return False
            return True
        def do_GET(self):
            if self.path == '/ask-launch':
                if not self.valid_client():return
                body=b'<!doctype html><meta charset="utf-8"><title>aichat launch</title><p id="aichat-launch-status">Waiting for the signed aichat extension...</p>'
                self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store')
                self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'");self.send_header('Referrer-Policy','no-referrer')
                self.send_header('X-Frame-Options','DENY');self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
            if self.path in ('/pair', '/api/v1/pair-info'):
                if not self.valid_client(): return
                if self.path == '/api/v1/pair-info':
                    self.reply(200, {'ok': True, 'service': 'aichat', 'pairing': 1}); return
                body = (b'<!doctype html><html lang="en"><meta charset="utf-8">'
                        b'<meta name="viewport" content="width=device-width, initial-scale=1">'
                        b'<title>aichat pairing</title><h1>aichat</h1>'
                        b'<p id="pair-status">Waiting for the Firefox extension. Use extension 1.1.16 or later for automatic tab closure.</p></html>')
                self.send_response(200)
                self.send_header('Content-Type', 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Referrer-Policy', 'no-referrer')
                self.send_header('Content-Security-Policy', "default-src 'none'; frame-ancestors 'none'")
                self.send_header('X-Frame-Options', 'DENY')
                self.send_header('X-Content-Type-Options', 'nosniff')
                self.end_headers(); self.wfile.write(body); return
            if not self.authorized(): return
            if self.path == '/api/v1/browser-ready':
                self.reply(200, {'ok':True, **pair_ack});return
            if self.path == '/api/v1/webhistory/status':
                self.reply(200,{'ok':True,'order':webhistory.public()});return
            if self.path == '/api/v1/tabs/status':
                self.reply(200,{'ok':True,'order':tab_order});return
            if self.path == '/api/v1/ask/status':
                self.reply(200,{'ok':True,'order':ask.public()});return
            if self.path == '/api/v1/download/status':
                self.reply(200, {'ok':True,'order':public_order()});return
            if self.path not in ('/api/v1/status','/api/v1/capabilities'):
                self.reply(404,{'ok':False,'error':'Unknown endpoint'});return
            self.reply(200,{'ok':True,'service':'aichat','version':VERSION,'protocol':1,'port':PORT,'cli_download':True,'history_download':True,
                            'pid':os.getpid(),'archive':str(Path(target).resolve()),'disconnect_supported':True,
                            'verbose':bool(verbose),'activity':dict(activity),'ask_extension_version':ASK_EXTENSION_VERSION,
                            'providers':{p:{'export':True,'export_scope':'api-history' if p=='kimi' else 'partial-web-dom','submit':True,'receive':True,'experimental':p!='kimi'} for p in sorted(ASK_WEB_PROVIDERS)}})
        def do_POST(self):
            nonlocal order, last_claim, last_signal, pair_digest, pair_ack, tab_order
            if self.path == '/api/v1/pair':
                if not self.valid_client(): return
                try:
                    n = int(self.headers.get('Content-Length', '0'))
                    if not 0 < n <= 1024 or self.headers.get_content_type() != 'application/json':
                        raise ValueError('Invalid pairing request')
                    data = json.loads(self.rfile.read(n))
                    if not isinstance(data, dict): raise ValueError('Invalid pairing request')
                    if not consume_pairing(data.get('code')):
                        self.reply(401, {'ok': False, 'error': 'Invalid, expired or already used pairing link'}); return
                except (ValueError, TypeError, KeyError, OSError):
                    self.reply(400, {'ok': False, 'error': 'Pairing request rejected'}); return
                pair_digest=hashlib.sha256(data['code'].encode()).hexdigest();pair_ack={}
                self.reply(200, {'ok': True, 'service': 'aichat', 'token': token}); return
            if not self.authorized(): return
            if self.path in ('/api/v1/browser-ready','/api/v1/browser-signal'):
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=4096 or self.headers.get_content_type()!='application/json': raise ValueError('Invalid diagnostic request')
                    data=json.loads(self.rfile.read(n))
                    if not isinstance(data,dict): raise ValueError('Invalid diagnostic request')
                    if self.path.endswith('browser-ready'):
                        code=data.get('code','')
                        if not isinstance(code,str) or not pair_digest or not hmac.compare_digest(hashlib.sha256(code.encode()).hexdigest(),pair_digest):
                            raise ValueError('Unexpected pairing confirmation')
                        pair_ack={'digest':pair_digest,'closed':data.get('closed') is True,'close_state':str(data.get('close_state',''))[:100],'extension_version':str(data.get('extension_version',''))[:32]}
                        pair_digest=None
                    else:
                        last_signal={'time':datetime.now(timezone.utc).isoformat(),'state':str(data.get('state',''))[:120],
                                     'extension_version':str(data.get('extension_version',''))[:32]}
                    self.reply(200,{'ok':True});return
                except (ValueError,TypeError,OSError) as exc:
                    self.reply(400,{'ok':False,'error':str(exc)[:200]});return
            if self.path == '/api/v1/disconnect':
                # A browser page or extension cannot stop the server. Only a paired local CLI can.
                if self.headers.get('Origin'):
                    self.reply(403, {'ok':False,'error':'Disconnect from Termux only'});return
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=1024 or self.headers.get_content_type()!='application/json': raise ValueError('Invalid request')
                    data=json.loads(self.rfile.read(n))
                    if not isinstance(data,dict) or data.get('pid')!=os.getpid(): raise ValueError('Server PID changed; retry disconnect')
                except (ValueError,TypeError,OSError) as exc:
                    self.reply(400,{'ok':False,'error':str(exc)});return
                ask.cancel()
                o=current_order()
                if o and o['state'] in ('waiting','reading'): o['state']='cancelled'
                try:
                    self.reply(200,{'ok':True,'service':'aichat','pid':os.getpid(),'stopping':True})
                finally:
                    # shutdown() must run outside the single HTTPServer serving thread.
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            if self.path.startswith('/api/v1/webhistory/'):
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=MAX_BODY or self.headers.get_content_type()!='application/json':raise ValueError('Invalid history request')
                    data=json.loads(self.rfile.read(n));action=self.path.rsplit('/',1)[1]
                    if not isinstance(data,dict):raise ValueError('Invalid history request')
                    old=current_order()
                    busy=ask.active() or bool(old and (old['state'] in ('waiting','reading') or old.get('tab_close')=='pending'))
                    result=webhistory.handle(action,data,self.headers.get('Origin'),busy)
                    self.reply(200,{'ok':True,'order':result});return
                except (ValueError,TypeError,KeyError,OSError) as exc:
                    self.reply(400,{'ok':False,'error':str(exc)[:300]});return
            if self.path.startswith('/api/v1/tabs/'):
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=2*1024*1024 or self.headers.get_content_type()!='application/json':raise ValueError('Invalid tabs request')
                    data=json.loads(self.rfile.read(n));action=self.path.rsplit('/',1)[1]
                    if not isinstance(data,dict):raise ValueError('Invalid tabs request')
                    if action=='start':
                        if self.headers.get('Origin') or ask.active() or webhistory.active():raise ValueError('Start tabs from Termux with no active ask')
                        old=current_order()
                        if old and (old['state'] in ('waiting','reading') or old.get('tab_close')=='pending'):raise ValueError('Download active')
                        tab_order={'id':uuid.uuid4().hex,'state':'waiting','tabs':[]}
                    elif action=='finish':
                        if not tab_order or tab_order['state']!='waiting' or tab_order['id']!=data.get('id'):raise ValueError('Tab inventory request mismatch')
                        rows=data.get('tabs')
                        if not isinstance(rows,list) or len(rows)>2000:raise ValueError('Invalid tabs inventory')
                        clean=[]
                        for row in rows:
                            if not isinstance(row,dict) or row.get('provider') not in ASK_WEB_PROVIDERS or type(row.get('tab_id')) is not int:continue
                            cid=row.get('chat_id')
                            if cid is not None and not valid_ask_id(cid):continue
                            title=' '.join(''.join(c if c.isprintable() else ' ' for c in str(row.get('title',''))).split())[:250]
                            clean.append({'tab_id':row['tab_id'],'provider':row['provider'],'chat_id':cid,'title':title})
                        sidebar=[];seen=set()
                        for row in (data.get('conversations') or [])[:2000]:
                            if not isinstance(row,dict) or row.get('provider') not in ASK_WEB_PROVIDERS or not valid_ask_id(row.get('chat_id')):continue
                            k=(row['provider'],row['chat_id'])
                            if k in seen:continue
                            seen.add(k);sidebar.append({'provider':k[0],'chat_id':k[1],'title':' '.join(str(row.get('title','')).split())[:250]})
                        tab_order.update(state='done',tabs=clean,conversations=sidebar)
                    else:raise ValueError('Unknown tabs action')
                    self.reply(200,{'ok':True,'order':tab_order});return
                except (ValueError,TypeError,KeyError,OSError) as exc:
                    self.reply(400,{'ok':False,'error':str(exc)[:200]});return
            if self.path.startswith('/api/v1/ask/'):
                action=self.path.rsplit('/',1)[1]
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=MAX_BODY or self.headers.get_content_type()!='application/json':raise ValueError('Invalid ask request')
                    data=json.loads(self.rfile.read(n))
                    if not isinstance(data,dict):raise ValueError('Invalid ask request')
                    o=current_order()
                    busy=bool(o and (o['state'] in ('waiting','reading') or o.get('tab_close')=='pending'))
                    result=ask.handle(action,data,self.headers.get('Origin'),busy or webhistory.active())
                    self.reply(200,{'ok':True,'order':result});return
                except (ValueError,TypeError,KeyError,RecursionError) as e:
                    self.reply(400,{'ok':False,'error':str(e)[:300]});return
                except OSError:
                    o=ask.current()
                    if o and o['state'] in ASK_ACTIVE:o.update(state='failed',error='Local answer write failed')
                    self.reply(500,{'ok':False,'error':'Local answer write failed'});return
            if self.path.startswith('/api/v1/download/'):
                o=None; action=None
                try:
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=MAX_BODY or self.headers.get_content_type()!='application/json': raise ValueError('Invalid request body')
                    data=json.loads(self.rfile.read(n))
                    if not isinstance(data,dict): raise ValueError('Invalid request')
                    action=self.path.rsplit('/',1)[1]; o=current_order()
                    if action=='start':
                        # Only local CLI (not extension origin) can create a download order.
                        if self.headers.get('Origin'): raise ValueError('Start from Termux')
                        if ask.active() or webhistory.active():raise ValueError('Question or web history job active')
                        if o and (o['state'] in ('waiting','reading') or o.get('tab_close')=='pending'): raise ValueError('Download or tab closure pending; use download-status')
                        timeout=data.get('timeout',300); cid=data.get('chat_id')
                        if type(timeout) is not int or not 10<=timeout<=3600: raise ValueError('Timeout must be 10–3600 seconds')
                        if cid is not None and (not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',cid) or cid in ('history','new','_history_')): raise ValueError('Invalid chat id')
                        selected=data.get('selected_ids',[])
                        if not isinstance(selected,list) or len(selected)>100000 or not all(isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}',x) and x not in ('history','new','_history_') for x in selected) or len(set(selected))!=len(selected): raise ValueError('Invalid selection')
                        scope='catalog' if data.get('catalog') is True else 'history' if data.get('all') is True or selected else 'current'
                        last_claim=None;last_signal=None
                        order={'id':uuid.uuid4().hex,'state':'waiting','provider':'kimi','expected_id':cid,'scope':scope,'selected_ids':selected,'files':data.get('files') is True,'debug':data.get('debug') is True,'reasoning':data.get('reasoning') is True,'catalog_fast':data.get('catalog_fast') is True,'close_requested':data.get('close_tab') is True,'deadline':time.monotonic()+timeout}
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action=='claim':
                        cid=data.get('chat_id')
                        if not isinstance(cid,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',cid) or cid in ('history','new'): raise ValueError('Invalid chat id')
                        last_claim={'chat_id':cid,'time':datetime.now(timezone.utc).isoformat(),
                                    'extension_version':str(data.get('extension_version') or 'not reported')[:32]}
                        if not o or o['state']!='waiting' or (o['expected_id'] and o['expected_id']!=cid) or (cid=='_history_' and o['scope']=='current'):
                            self.reply(200,{'ok':True,'order':None});return
                        if (o['scope']!='current' or o['files'] or o['debug']) and data.get('extension_version') not in COMPATIBLE_EXTENSIONS:
                            o.update(state='failed',error='Update Firefox extension to '+ASK_EXTENSION_VERSION+' and reload Kimi')
                            self.reply(400,{'ok':False,'error':o['error']});return
                        o.update(state='reading',chat_id=cid,claim=secrets.token_hex(32),
                                 tab_close=('awaiting-completion' if data.get('extension_version') in CLOSE_CAPABLE_EXTENSIONS else 'unsupported') if o['close_requested'] else 'kept')
                        self.reply(200,{'ok':True,'order':{**public_order(),'claim':o['claim'],'selected_ids':o['selected_ids']}});return
                    if action=='cancel':
                        if self.headers.get('Origin'): raise ValueError('Cancel from Termux')
                        if o and o['state'] in ('waiting','reading') and (not data.get('id') or data['id']==o['id']): o['state']='cancelled'
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action=='tab-closed':
                        if not o or o['state']!='done' or o.get('tab_close')!='pending' or data.get('id')!=o['id'] or not isinstance(data.get('claim'),str) or not hmac.compare_digest(data['claim'],o['claim']):
                            self.reply(409,{'ok':False,'error':'Tab close not pending or claim mismatch'});return
                        result=data.get('close_state')
                        if result not in ('closed','tab-changed','remove-failed'):raise ValueError('Invalid closure result')
                        o['tab_close']=result
                        if o.get('report_file'):
                            try:atomic_write(target.resolve().parent/o['report_file'],{'format':'aichat-history-v1',**public_order()})
                            except OSError:o['report_close_update_failed']=True
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action not in ('finish','fail','plan','checkpoint','history-error','history-finish','catalog','progress'): raise ValueError('Unknown download endpoint')
                    if not o or o['state']!='reading' or data.get('id')!=o['id'] or not isinstance(data.get('claim'),str) or not hmac.compare_digest(data['claim'],o['claim']):
                        self.reply(409,{'ok':False,'error':'Download no longer active or claim mismatch'});return
                    if action=='fail':
                        o.update(state='failed',error=str(data.get('error','Browser export failed'))[:500])
                        diag=history_diagnostic(data.get('history_diagnostic'))
                        if diag and o['scope'] in ('catalog','history'):
                            path=dated_path(target.resolve().parent,'kimi-history-diagnostic.json')
                            try:
                                atomic_write(path,diag)
                                o['diagnostic_file']=str(path)
                            except OSError:
                                o['diagnostic_write_failed']=True
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action=='progress':
                        progress=data.get('progress')
                        if not isinstance(progress,dict) or progress.get('stage') not in ('discovery','activity','saving'):
                            raise ValueError('Invalid progress')
                        done=progress.get('done');total=progress.get('total')
                        if type(done) is not int or type(total) is not int or not 0<=done<=total<=100000:raise ValueError('Invalid progress count')
                        o['progress']={'stage':progress['stage'],'done':done,'total':total}
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action=='catalog':
                        if o['scope']!='catalog': raise ValueError('Not a catalog order')
                        clean=clean_catalog_rows(data.get('chats'))
                        pagination=history_pagination(data.get('history_pagination')); coverage=clean_coverage(data.get('coverage'))
                        if pagination and pagination['end_reason']=='empty-object' and not clean:
                            raise ValueError('Empty terminal page requires previous chats')
                        if coverage and (coverage['total']!=len(clean) or coverage['pinned_count']!=sum(c['pinned'] for c in clean)):raise ValueError('Catalog coverage mismatch')
                        coverage=coverage_sources(coverage,clean)
                        catalog=write_catalog(target,clean,pagination,coverage)
                        o.update(state='done',count=len(clean),catalog=str(catalog));snapshot_catalog(target,o);mark_done_close(o)
                        if pagination:o['history_pagination']=pagination
                        if coverage:o['coverage']=coverage
                        self.reply(200,{'ok':True,'order':public_order()});return
                    if action in ('plan','checkpoint','history-error','history-finish'):
                        if o['scope']!='history':raise ValueError('Not a history order')
                        if action=='plan':
                            ids=data.get('ids')
                            if 'planned' in o or not isinstance(ids,list) or len(ids)>100000 or len(set(ids))!=len(ids) or not all(isinstance(x,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,200}',x) for x in ids):raise ValueError('Invalid history plan')
                            if o['selected_ids'] and ids!=o['selected_ids']:raise ValueError('Plan differs from requested selection')
                            pagination=history_pagination(data.get('history_pagination'))
                            if pagination and (o['selected_ids'] or (pagination['end_reason']=='empty-object' and not ids)):
                                raise ValueError('Invalid history pagination for this plan')
                            coverage=clean_coverage(data.get('coverage'))
                            if data.get('chats') is not None:
                                if o['selected_ids']:raise ValueError('Selected plan cannot replace catalog')
                                rows=clean_catalog_rows(data['chats'])
                                if set(ids)!={c['id'] for c in rows}:raise ValueError('Catalog IDs differ from plan')
                                if coverage and (coverage['total']!=len(rows) or coverage['pinned_count']!=sum(c['pinned'] for c in rows)):raise ValueError('Catalog coverage mismatch')
                                coverage=coverage_sources(coverage,rows)
                                o['catalog']=str(write_catalog(target,rows,pagination,coverage))
                            o.update(planned=ids,expected_chats=len(ids),processed=[],errors=[],partial=0,message_count=0,warning_counts={},protection_reasons={},stats=dict(added=0,updated=0,unchanged=0,protected=0))
                            if pagination:o['history_pagination']=pagination
                            if coverage:o['coverage']=coverage
                            # One backup per history operation, capturing the archive before its first change.
                            o['backup_path']=str(dated_path(target.resolve().parent,backup_name(target,o['id']))) if target.exists() else False
                        else:
                            if 'planned' not in o:raise ValueError('Missing history plan')
                            if action=='history-finish':
                                complete=len(o['processed'])==o['expected_chats'] and not o['errors'] and not o['partial'] and not o['stats']['protected'] and (not o.get('coverage') or o['coverage']['pin_status']=='ok')
                                o.update(state='done',complete=complete,title=('Selected Kimi chats' if o['selected_ids'] else 'Kimi history and pinned chats'),archive=str(target),warnings=[f"{o['partial']} uncertain chats; {len(o['errors'])} failed chats"])
                                if o.get('catalog'):snapshot_catalog(target,o)
                                if o['errors'] and not any(o['stats'].values()):o['tab_close']='kept'
                                else:mark_done_close(o)
                            else:
                                cid=data.get('chat_id')
                                if cid not in o['planned'] or cid in o['processed']:raise ValueError('Unexpected or repeated history chat')
                                if action=='history-error':o['errors'].append({'id':cid,'error':str(data.get('error'))[:500]})
                                else:
                                    bundle=data.get('bundle')
                                    if not isinstance(bundle,dict) or not isinstance(bundle.get('conversations'),list) or len(bundle['conversations'])!=1:raise ValueError('Expected one checkpoint')
                                    chat=validate(bundle['conversations'][0])
                                    if chat['id']!=cid:raise ValueError('Checkpoint chat mismatch')
                                    bundle['debug']=o['debug']
                                    with archive_lock(target):result=merge_bundles([bundle],target,backup_path=o.get('backup_path'),emit=verbose)
                                    record_merge('cli_checkpoints',result)
                                    for k,v in result['stats'].items():o['stats'][k]+=v
                                    for k,v in result['protection_reasons'].items():o['protection_reasons'][k]=o['protection_reasons'].get(k,0)+v
                                    o['message_count']+=len(chat['messages'])
                                    o['partial']+=int(chat['export_complete'] is not True)
                                    for cat in classify_warnings(chat):o['warning_counts'][cat]=o['warning_counts'].get(cat,0)+1
                                    if o.get('catalog'):
                                        # Archive checkpoint is already confirmed; catalog write failure must not undo it.
                                        try:update_catalog_checkpoint(target,chat)
                                        except (OSError,ValueError,KeyError):o['catalog_update_failed']=True
                                o['processed'].append(cid)
                        if not o.get('report_file'):
                            o['report_file']=dated_path(target.resolve().parent,f"kimi-history-{o['id']}.json").name
                        progress_path=target.resolve().parent/o['report_file']
                        atomic_write(progress_path,{'format':'aichat-history-v1',**public_order()})
                        self.reply(200,{'ok':True,'order':public_order()});return
                    bundle=data.get('bundle')
                    if not isinstance(bundle,dict) or bundle.get('provider')!='Kimi' or not isinstance(bundle.get('conversations'),list) or len(bundle['conversations'])!=1: raise ValueError('Expected one Kimi conversation')
                    chat=validate(bundle['conversations'][0])
                    if o['scope']!='current' or chat['id']!=o['chat_id']: raise ValueError('Conversation changed; nothing imported')
                    bundle['debug']=o['debug']
                    with archive_lock(target): result=merge_bundles([bundle],target,emit=verbose)
                    record_merge('cli_single_downloads',result)
                    o.update(state='done',title=chat['title'],message_count=len(chat['messages']),complete=chat['export_complete'] is True and bundle.get('complete') is True, warnings=chat['warnings'] or [],archive=str(target),stats=result['stats'],protection_reasons=result['protection_reasons'],integrity=chat.get('integrity'));mark_done_close(o)
                    self.reply(200,{'ok':True,'order':public_order()});return
                except (ValueError,TypeError,KeyError,RecursionError) as e:
                    self.reply(400,{'ok':False,'error':str(e)[:500]});return
                except OSError as e:
                    error='Local archive write failed: '+str(e)
                    print(error,file=sys.stderr,flush=True)
                    if o and action in ('finish','checkpoint','catalog') and o['state']=='reading': o.update(state='failed',error=error)
                    self.reply(500,{'ok':False,'error':error});return
            if self.path != '/api/v1/import': self.reply(404,{'ok':False,'error':'Unknown endpoint'});return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if n<=0 or n>MAX_BODY: self.reply(413,{'ok':False,'error':'Invalid size; limit 128 MiB'});return
                if self.headers.get_content_type()!='application/json': self.reply(415,{'ok':False,'error':'JSON required'});return
                bundle=json.loads(self.rfile.read(n))
                with archive_lock(target): result=merge_bundles([bundle],target,emit=verbose)
                record_merge('panel_checkpoints' if bundle.get('scope')=='checkpoint' else 'panel_imports',result)
            except (ValueError,TypeError,KeyError,RecursionError) as e:
                error='Invalid Kimi export or existing archive: '+str(e)[:500]
                print(error,file=sys.stderr,flush=True)
                self.reply(400,{'ok':False,'error':error});return
            except OSError as e:
                error='Local archive write failed: '+str(e)
                print(error,file=sys.stderr,flush=True)
                self.reply(500,{'ok':False,'error':error});return
            self.reply(200,result)
    return HTTPServer(('127.0.0.1', PORT),Handler)


def serve(target, no_open=False, firefox_package='org.mozilla.firefox', auto_return=True, verbose=False):
    try:
        server = make_server(target,pairing_token(),verbose=verbose)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            raise ValueError(f'Port {PORT} already in use. Run python aichat.py server-status; run disconnect to stop it before restarting.') from exc
        raise
    with server:
        storage_check(target)
        print(f'aichat {VERSION}: http://127.0.0.1:{PORT} (PID {os.getpid()})',flush=True)
        print('Archive:',target,flush=True)
        print('Run python aichat.py disconnect in another session to stop; Ctrl+C also works.',flush=True)
        print('Server activity: '+('verbose per-import output' if verbose else 'quiet; use server-status for receive counters, --verbose to restore detail'),flush=True)
        if not no_open and shutil.which('am') and os.environ.get('PREFIX','').startswith('/data/data/'):
            def startup():
                try: open_pairing(False,firefox_package,auto_return)
                except (OSError,ValueError) as exc: print('Automatic browser check:',exc,flush=True)
            threading.Thread(target=startup,daemon=True).start()
        else:
            print('Automatic browser check disabled or Android unavailable. Run pair if needed.',flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
    print('Server stopped. Pairing and archive preserved.',flush=True)


def job_path(job_id):
    if not isinstance(job_id,str) or len(job_id)!=32 or any(c not in '0123456789abcdef' for c in job_id):
        raise ValueError('Invalid job id')
    return STATE/'jobs'/f'{job_id}.json'


def prepare_job(question, selected, links, output_format):
    if not question.strip(): raise ValueError('Empty question')
    providers=list(dict.fromkeys(PROVIDERS if selected==['all'] else selected))
    if not providers or any(p not in PROVIDERS for p in providers): raise ValueError('Select known providers or all alone')
    for link in links:
        u=urlsplit(link)
        if u.scheme!='https' or not u.hostname or u.username or u.password or any(ch.isspace() for ch in link):
            raise ValueError('Only public HTTPS sharing links without embedded login credentials')
    jid=uuid.uuid4().hex
    prompt=question.strip()
    if links:
        prompt+='\n\nRead the files accessible through these public sharing URLs. List each file actually read, and clearly identify inaccessible files. Do not claim to have read unavailable files.\n'+'\n'.join(links)
    job={'protocol':1,'id':jid,'created_at':datetime.now(timezone.utc).isoformat(),'question':question,'links':links,
         'prompt':prompt,'format':output_format,'targets':{p:{'state':'awaiting_manual_submission'} for p in providers}}
    atomic_write(job_path(jid),job)
    return job


def load_job(jid):
    return json.loads(job_path(jid).read_text(encoding='utf-8'))


def render_answers(job):
    missing=[p for p,v in job['targets'].items() if v['state']!='received_manually']
    if missing: raise ValueError('Missing answers: '+', '.join(missing))
    path=dated_path(HERE,'answer-'+job['id']+'.'+job['format'])
    sections=['Question\n========\n'+job['question']]
    for p,v in job['targets'].items():
        sections.append(('## ' if job['format']=='md' else '')+p+' (manually supplied)\n\n'+v['answer'])
    # Preserve Markdown, code, Unicode and exact text; no line wrapping.
    fd,tmp=tempfile.mkstemp(prefix='.answer-',dir=HERE)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:f.write('\n\n'.join(sections)+'\n')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    return path


def download_request(action, body=None, namespace='download'):
    from urllib.request import Request, build_opener, ProxyHandler
    from urllib.error import HTTPError
    # Do not use environment proxy settings for authenticated local requests.
    url=f'http://127.0.0.1:{PORT}/api/v1/{namespace}/{action}'
    req=Request(url,headers={'Authorization':'Bearer '+pairing_token(),'Content-Type':'application/json'},
                data=json.dumps(body).encode() if body is not None else None)
    try:
        with build_opener(ProxyHandler({})).open(req,timeout=10) as r: return json.load(r)['order']
    except HTTPError as e:
        try: error=json.load(e).get('error',str(e))
        except ValueError: error=str(e)
        raise ValueError(error+' (check that aichat.py server is version '+VERSION+')') from e
    except OSError as e: raise ValueError('Start python aichat.py server in another Termux session first') from e


def server_status():
    """Query the actual authenticated server, not the script version on disk."""
    from urllib.request import Request, build_opener, ProxyHandler
    from urllib.error import HTTPError
    req = Request(f'http://127.0.0.1:{PORT}/api/v1/status',
                  headers={'Authorization':'Bearer '+pairing_token()})
    try:
        with build_opener(ProxyHandler({})).open(req, timeout=5) as response:
            info = json.load(response)
    except HTTPError as exc:
        raise ValueError(f'Server on port {PORT} returned HTTP {exc.code}; check the running server and pairing.') from exc
    except OSError as exc:
        raise ValueError(f'Cannot reach server on port {PORT}: {exc}. Start python aichat.py server.') from exc
    if not isinstance(info,dict) or info.get('service')!='aichat' or info.get('ok') is not True or info.get('port')!=PORT:
        raise ValueError(f'Unexpected service on port {PORT}; do not stop an unrelated process.')
    return {**info, 'client_version':VERSION, 'version_match':info.get('version')==VERSION}


def disconnect():
    """Stop only the authenticated aichat server, preserving its token and archive."""
    from http.client import HTTPConnection
    # Check whether the port is already closed, without touching saved pairing state.
    try:
        with socket.create_connection(('127.0.0.1', PORT), timeout=1): pass
    except ConnectionRefusedError:
        print(f'Server already stopped (port {PORT} is not listening).');return
    info=server_status()
    if not info.get('disconnect_supported'):
        raise ValueError(f"Running server {info.get('version','unknown')} predates disconnect. Stop it once with Ctrl+C in its original tmux window, then start the new server. No process was killed.")
    pid=info.get('pid')
    if type(pid) is not int or pid<=0: raise ValueError('Invalid server PID; refusing to stop')
    conn=HTTPConnection('127.0.0.1',PORT,timeout=10)
    try:
        conn.request('POST','/api/v1/disconnect',body=json.dumps({'pid':pid}),headers={
            'Authorization':'Bearer '+pairing_token(),'Content-Type':'application/json'})
        resp=conn.getresponse();data=json.loads(resp.read())
        if resp.status!=200 or not isinstance(data,dict) or data.get('ok') is not True or data.get('pid')!=pid or data.get('service')!='aichat' or data.get('stopping') is not True:
            raise ValueError('Server did not confirm shutdown: '+str(data.get('error','unknown error') if isinstance(data,dict) else 'invalid reply'))
    finally: conn.close()
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        try:
            with socket.create_connection(('127.0.0.1',PORT),timeout=0.5): pass
        except ConnectionRefusedError:
            print(f'Server disconnected (PID {pid}); port {PORT} released. Pairing and archive preserved.');return
        except TimeoutError: pass
        time.sleep(0.15)
    raise ValueError(f'Shutdown acknowledged by PID {pid}, but port {PORT} is still reachable or unconfirmed. Run server-status.')


def require_current_server(target):
    info=server_status()
    if not info['version_match']:
        raise ValueError(f"Running server version {info.get('version','unknown')}, local script {VERSION}. Run disconnect (older servers may need Ctrl+C in their tmux window), then restart with server. No new download was requested.")
    if info.get('archive') != str(Path(target).resolve()):
        raise ValueError(f"Running server archive differs from requested archive: {info.get('archive')}. Restart server with the intended --archive option. No new download was requested.")
    resilient_print(f"Server verified: {info['version']} (PID {info.get('pid')}); archive: {info['archive']}",flush=True)
    return info


def catalog_rows(target):
    p=Path(target).resolve().parent/'kimi-catalog.json'
    with p.open(encoding='utf-8') as f: data=json.load(f)
    if data.get('format')!='aichat-catalog-v1' or not isinstance(data.get('chats'),list): raise ValueError('Invalid catalog; run list again')
    return data


def filter_catalog(rows, limit=None, query=None):
    import unicodedata
    def norm(s):
        return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',str(s).casefold()) if not unicodedata.combining(c)).split())
    if limit is not None and (type(limit) is not int or limit<1):
        raise ValueError('--limit must be a positive integer')
    matches=[c for c in catalog_sort(rows) if not query or norm(query) in norm(c.get('title',''))]
    return matches if limit is None else matches[:limit]

def show_catalog(target, local=False, limit=None, query=None, ids=False):
    if local or not (Path(target).resolve().parent/'kimi-catalog.json').exists():
        data={'fetched_at':'local archive, not live Kimi','chats':catalog_sort([
            {'id':c['id'],'title':c['title'],'created_at':c.get('created_at'),'updated_at':c.get('updated_at'),
             'last_activity_at':actual_activity(c),'activity_source':'messages' if actual_activity(c) else 'metadata','pinned':c.get('pinned') is True}
             for c in read(target)['conversations']])}
    else:data=catalog_rows(target)
    full=list(data['chats']); indices={c['id']:i for i,c in enumerate(full,1)}
    rows=[dict(c,catalog_index=indices[c['id']]) for c in filter_catalog(full,limit,query)]
    print('Catalog fetched:',data['fetched_at'],'—',len(data['chats']),'conversations; showing',len(rows))
    show_history_pagination(data.get('history_pagination'))
    show_coverage(data.get('coverage'))
    print('Dates: M=message timestamp; ~=chat metadata. * = pinned.')
    archived={c['id']:('saved' if c.get('export_complete') is True else 'partial') for c in read(target)['conversations']} if Path(target).exists() else {}
    for c in rows:
        i=c['catalog_index']
        stamp=instant(c.get('last_activity_at')) or instant(c.get('updated_at')) or instant(c.get('created_at'))
        try: date=datetime.fromtimestamp(stamp).astimezone().strftime('%Y-%m-%d %H:%M') if stamp else 'unknown date    '
        except (OverflowError, OSError, ValueError): date='unknown date    '
        title=' '.join(''.join(ch if ch.isprintable() else ' ' for ch in c['title']).split())
        marker='M' if c.get('activity_source')=='messages' and c.get('last_activity_at') else '~'
        pin='*' if c.get('pinned') is True else ' '
        print(f'{i:5}  {date:16} {marker}{pin} {archived.get(c["id"],"new"):7}  {title}',flush=True)
        if ids:print('       ID:',c['id'],flush=True)
    return rows


def parse_selection(value,rows):
    if value.strip().lower()=='all': return [c['id'] for c in rows]
    result=[]; numbered={c.get('catalog_index',i):c for i,c in enumerate(rows,1)}
    for part in re.split(r'[,\s]+',value.strip()):
        m=re.fullmatch(r'(\d+)(?:-(\d+))?',part)
        if not m: raise ValueError('Use numbers and ranges, e.g. 1,3,7-10, or all')
        a=int(m[1]); b=int(m[2] or m[1])
        if not 1<=a<=b<=max(numbered,default=0) or any(i not in numbered for i in range(a,b+1)): raise ValueError('Selection outside displayed catalog range')
        for i in range(a,b+1):
            cid=numbered[i]['id']
            if cid not in result: result.append(cid)
    if not result: raise ValueError('No selection')
    return result


def close_requested(args):
    return not getattr(args,'keep_tab',False) and not getattr(args,'no_return',False)

def wait_tab_close(o):
    # The archive result is final before the close request. Never return to Termux early.
    state=o.get('tab_close')
    if state=='pending':
        print('Waiting for Firefox to close the Kimi tab...',flush=True)
        deadline=time.monotonic()+13
        while state=='pending' and time.monotonic()<deadline:
            time.sleep(.25)
            try:next_order=download_request('status')
            except (OSError,ValueError):break
            if not next_order or next_order['id']!=o['id']:break
            state=next_order.get('tab_close')
    if state=='closed':print('Firefox confirmed: Kimi tab closed.',flush=True)
    elif state=='unsupported':print('Kimi tab not closed: install signed extension 1.1.16 or later.',flush=True)
    elif state=='kept':print('Kimi tab kept open.',flush=True)
    elif state in ('tab-changed','remove-failed','timeout','pending'):
        print('Kimi tab closure not confirmed ('+str(state)+'); close manually if needed.',flush=True)
    return state

def run_list(args):
    target=args.archive.expanduser()
    local=getattr(args,'local',False)
    options=dict(limit=getattr(args,'limit',None),query=getattr(args,'search',None),ids=getattr(args,'ids',False))
    if options['limit'] is not None and options['limit']<1:raise ValueError('--limit must be a positive integer')
    if not args.cached and not local:
        require_current_server(target)
        timeout=args.timeout or 300
        order=download_request('start',{'timeout':timeout,'catalog':True,'debug':getattr(args,'debug',False),'catalog_fast':getattr(args,'fast',False),'close_tab':close_requested(args)})
        print('Listing Kimi history and pinned chats. Firefox must stay foreground until finished.',flush=True)
        started=time.monotonic(); deadline=started+timeout+5
        opened=not args.no_open and android_launch(args.firefox_package,'https://www.kimi.ai/chat/history')
        print('Firefox launch requested.' if opened else 'Switch to the already logged-in Kimi tab in Firefox.',flush=True)
        last=None; last_heartbeat=0
        try:
            while True:
                o=download_request('status')
                if not o or o['id']!=order['id']: raise ValueError('Catalog order replaced')
                now=time.monotonic()
                progress=o.get('progress') or {}
                key=(o['state'],progress.get('stage'),progress.get('done'),progress.get('total'))
                if key!=last or now-last_heartbeat>=10:
                    print('State:',o['state'], ('— '+str(progress.get('stage'))+f" {progress.get('done',0)}/{progress.get('total',0)}") if progress else '',f"(elapsed {int(now-started)}s)",flush=True)
                    if o['state']=='waiting' and now-started>=10:print('Keep Firefox in foreground. Last poll:',o.get('last_browser_poll'),'signal:',o.get('last_browser_signal'),flush=True)
                    last=key;last_heartbeat=now
                if o['state']=='done':break
                if o['state'] in ('expired','cancelled','failed'):
                    if o.get('diagnostic_file'):print('History diagnostic:',o['diagnostic_file'],flush=True)
                    if o.get('diagnostic_write_failed'):print('Could not write history diagnostic file.',flush=True)
                    raise ValueError(o.get('error','Catalog '+o['state']+'; check Firefox and pairing'))
                if now>=deadline:
                    download_request('cancel',{'id':order['id']})
                    raise ValueError('Catalog local deadline reached; retry with Firefox foreground or use list --cached')
                time.sleep(1)
            rows=show_catalog(target,**options)
            if o.get('catalog_snapshot'):print('Catalog snapshot:',o['catalog_snapshot'],flush=True)
            if o.get('catalog_snapshot_failed'):print('WARNING: dated catalog copy not saved; active catalog still available.',flush=True)
            wait_tab_close(o)
        except KeyboardInterrupt:
            download_request('cancel',{'id':order['id']});return 130
        finally:
            if opened and not args.no_return:return_termux()
    else:rows=show_catalog(target,local=local,**options)
    if args.choose and rows:
        value=input('Download numbers (e.g. 1,3,7-10), all, or Enter to exit: ').strip()
        if value:
            args.selected_ids=parse_selection(value,rows);args.all=False;args.chat_id=None
            return run_download(args)
    return 0


def download_route(args, selected):
    """Resolve immutable catalog selection to an exact chat or an API batch."""
    cid = args.chat_id
    force_chat = getattr(args, 'open_chat', False)
    history_tab = getattr(args, 'history_tab', False)
    if force_chat and (args.all or (not cid and len(selected) != 1)):
        raise ValueError('--open-chat requires exactly one catalog selection or --chat-id')
    if force_chat and args.no_open:
        raise ValueError('--open-chat cannot be combined with --no-open')
    if history_tab and (cid or not (args.all or selected)):
        raise ValueError('--history-tab requires --select or --all, not --chat-id')
    if not cid and len(selected) == 1 and not history_tab and not args.all:
        cid = selected[0]
        selected = []
    if cid is not None:
        if (not isinstance(cid, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', cid)
                or cid in ('history', 'new', '_history_')):
            raise ValueError('Invalid Kimi chat ID')
        if selected or args.all:
            raise ValueError('Cannot combine exact chat with a batch')
    batch = args.all or bool(selected)
    url = ('https://kimi.ai/chat/' + cid if cid else
           'https://kimi.ai/chat/history' if batch else None)
    return cid, selected, batch, url


def run_download(args):
    require_current_server(args.archive.expanduser())
    selected=getattr(args,'selected_ids',None) or (parse_selection(args.select,catalog_rows(args.archive.expanduser())['chats']) if getattr(args,'select',None) else [])
    cid, selected, batch, url = download_route(args, selected)
    order=download_request('start',{'selected_ids':selected,'timeout':args.timeout if args.timeout is not None else (3600 if batch else 300),'chat_id':cid,'reasoning':args.reasoning,'all':args.all,'files':args.files,'debug':args.debug,'close_tab':close_requested(args)})
    jid=order['id']
    if cid:
        print('Download requested for exact Kimi conversation:',cid,flush=True)
    else:
        print('Download requested. Return to Kimi in Firefox (history or a chat).' if batch else 'Download requested. Return to the desired open Kimi conversation in Firefox.',flush=True)
    opened=False
    if not args.no_open:
        opened=android_launch(args.firefox_package,url)
        print('Firefox launch requested.' if opened else 'Switch to Firefox manually (Android launch unavailable).',flush=True)
    if cid and not opened:
        print('Open this exact conversation in Firefox:',url,flush=True)
    print('Keep Firefox in the foreground until finished. Check download-status in Termux.',flush=True)
    last=None; last_progress=None; started=time.monotonic(); hinted=False
    try:
        while True:
            o=download_request('status')
            if not o or o['id']!=jid: raise ValueError('Download order lost or replaced; retry')
            state=o['state']
            if state!=last:
                print('State:',state,flush=True);last=state
            if state=='waiting' and not hinted and time.monotonic()-started>=12:
                hinted=True
                print('Firefox has not claimed the order. Last poll:',o.get('last_browser_poll'),flush=True)
                print('Last browser signal:',o.get('last_browser_signal'),flush=True)
                print('Check that the desired Kimi tab is selected; reload it once if needed. No other tab will be exported automatically.',flush=True)
            progress=(o.get('processed_chats'),o.get('expected_chats'))
            if batch and progress!=last_progress and progress[1] is not None:
                print(f'Chats processed: {progress[0]}/{progress[1]}',flush=True);last_progress=progress
            if state=='done':
                print('Title:',o['title']);print('Messages:',o['message_count']);print('Archive:',o['archive']);print('Import:',o['stats'])
                if o.get('report_file'): print('History report:',o['report_file'])
                if o.get('catalog_snapshot'):print('Catalog snapshot:',o['catalog_snapshot'],flush=True)
                if o.get('catalog_snapshot_failed'):print('WARNING: dated catalog copy not saved; active catalog still available.',flush=True)
                show_history_pagination(o.get('history_pagination'))
                show_coverage(o.get('coverage'))
                if o.get('warning_counts'): print('Warning categories (chats):',o['warning_counts'],flush=True)
                if o.get('integrity'): print('Integrity:',o['integrity'])
                if not o['complete']: print('WARNING: partial or uncertain export; inspect warnings and compare with Kimi.')
                for w in o['warnings']: print(' -',w)
                if o.get('protection_reasons'):print('Protection reasons (chats, overlapping):',o['protection_reasons'],flush=True)
                if o['stats'].get('protected'): print('Previous archive copy retained; shorter or incomplete replacement rejected.')
                wait_tab_close(o)
                if opened and not args.no_return: return_termux()
                return 0 if o['complete'] and not o['stats'].get('protected') else 2
            if state in ('failed','expired','cancelled'):
                print(o.get('error','Order '+state+'. Verify the signed extension, pairing, active Kimi tab and reload if needed.'))
                if o.get('diagnostic_file'): print('History diagnostic:',o['diagnostic_file'],flush=True)
                if o.get('diagnostic_write_failed'): print('Could not write history diagnostic file.',flush=True)
                if state=='expired' and not o.get('last_browser_poll'): print('No browser poll received for this order. Reload the open chat; check connection and retry.')
                if opened and not args.no_return: return_termux()
                return 1
            time.sleep(2)
    except KeyboardInterrupt:
        try: download_request('cancel',{'id':jid})
        except (ValueError,OSError): pass
        print('Download cancelled');return 130


def ask_request(action,body=None):
    return download_request(action,body,namespace='ask')

def run_tabs(args):
    require_current_server(args.archive.expanduser())
    o=download_request('start',{},namespace='tabs');jid=o['id']
    url=f'http://127.0.0.1:{PORT}/ask-launch#tabs-{jid}'
    opened=android_launch(args.firefox_package,url)
    if not opened:print('Open exact Firefox URL:',url)
    try:
        until=time.monotonic()+args.timeout
        while time.monotonic()<until:
            data=download_request('status',namespace='tabs')
            if data and data['id']==jid and data['state']=='done':
                rows=[r for r in data['tabs'] if not args.ai or r['provider']==args.ai]
                print('Accessible open Firefox AI tabs (not complete provider history):')
                for r in rows:print(f"{r['tab_id']:6} {r['provider']:8} {r['chat_id'] or '(no stable chat ID)':40} {r['title'][:45]}")
                catalog=[r for r in data.get('conversations',[]) if not args.ai or r['provider']==args.ai]
                print('Visible sidebar conversations found:',len(catalog),'(partial)')
                for r in catalog:print(f"{r['provider']:8} {r['chat_id']:40} {r['title'][:45]}")
                path=dated_path(HERE,'aichat-tabs.json');atomic_write(path,{'format':'aichat-tabs-v1','tabs':rows,'conversations':catalog})
                print('Inventory:',path);return 0
            time.sleep(.5)
        raise ValueError('Tab inventory timed out; open Firefox and install current extension')
    finally:
        if opened:return_termux()

def job_rows(folders, recursive=False):
    """Merge durable job ledgers with older answer and suite reports; never read prompt text or logs."""
    rows={};unknown=[];invalid=0
    def merge(jid,fields):
        if not isinstance(jid,str) or not re.fullmatch(r'[a-f0-9]{32}',jid):return
        r=rows.setdefault(jid,{'id':jid})
        for k,v in fields.items():
            if v is not None:r[k]=v
    files=set()
    for folder in folders:
        root=Path(folder).expanduser().resolve()
        if not root.is_dir():raise ValueError('Job folder not found: '+str(root))
        for pattern in ('*aichat-job-*.json','*-answer-*.json','*aichat-provider-tests-*.json','*-ask-diagnostic*.json','*aichat-file-recheck-*.json'):
            files.update(root.rglob(pattern) if recursive else root.glob(pattern))
    # Process reports after ledgers so an actual saved answer supersedes stale progress.
    def kind(p):
        return 0 if 'aichat-job-' in p.name else 1 if '-ask-diagnostic' in p.name else 2 if 'aichat-provider-tests-' in p.name else 4 if 'aichat-file-recheck-' in p.name else 3
    for p in sorted(files,key=lambda p:(kind(p),str(p))):
        try:
            d=json.loads(p.read_text(encoding='utf-8'))
            if not isinstance(d,dict):raise ValueError('Invalid report')
            fmt=d.get('format');provider=d.get('provider')
            when=d.get('started_at') or d.get('created_at') or p.name[:19]
            if fmt=='aichat-job-v1' and provider in ASK_WEB_PROVIDERS:
                merge(d.get('id'),{k:d.get(k) for k in ('provider','state','stage','chat_id','expected_chat_id','step','test_run_id','transitions','submission_may_have_occurred','failure_code','expected_files','draft_verified')})
                merge(d.get('id'),{'at':when,'journal':str(p)})
            elif fmt=='aichat-ask-diagnostic-v1' and provider in ASK_WEB_PROVIDERS:
                jid=d.get('job_id')
                if jid not in rows:
                    merge(jid,{'provider':provider,'state':d.get('state'),'stage':d.get('stage'),'at':when,
                               'chat_id':d.get('chat_id'),'step':d.get('step'),'test_run_id':d.get('test_run_id')})
            elif fmt=='aichat-provider-test-v1':
                for provider_data in d.get('providers',[]):
                    provider=provider_data.get('provider')
                    if provider not in ASK_WEB_PROVIDERS:continue
                    for step in provider_data.get('steps',[]):
                        jid=step.get('job_id')
                        fields={'provider':provider,'step':step.get('step'),'state':step.get('state'),'chat_id':step.get('chat_id'),
                                'test_run_id':d.get('id'),'passed':step.get('passed'),'expected_filename':step.get('expected_filename'),'failure_code':step.get('failure_code')}
                        if jid in rows:fields.pop('state',None)
                        else:fields['at']=when
                        if jid:merge(jid,fields)
                        else:unknown.append({**fields,'id':None,'at':when,'suite':str(p)})
            elif fmt=='aichat-file-recheck-v1':
                for entry in d.get('providers',[]):
                    jid=entry.get('job_id');row=rows.get(jid)
                    if row and row.get('test_run_id')==d.get('id') and row.get('provider')==entry.get('provider') and entry.get('passed') is True:
                        row.update(passed=True,rechecked=True)
            elif fmt=='aichat-answer-v1' and provider in ASK_WEB_PROVIDERS:
                jid=d.get('id')
                merge(jid,{'at':(rows.get(jid) or {}).get('at') if (rows.get(jid) or {}).get('journal') else when,'provider':provider,'state':'done','stage':'saved',
                           'chat_id':d.get('chat_id'),'step':d.get('step'),'test_run_id':d.get('test_run_id'),
                           'report':str(p),'attachments':[{'name':f.get('name'),'status':f.get('status')} for f in d.get('attachments',[]) if isinstance(f,dict)]})
        except (OSError,ValueError,TypeError,AttributeError):invalid+=1
    unlinked=[]
    for step in unknown:
        candidates=[r for r in rows.values() if r.get('test_run_id') and
                    (r.get('test_run_id'),r.get('step'),r.get('provider'))==
                    (step.get('test_run_id'),step.get('step'),step.get('provider'))]
        if len(candidates)==1:
            for k in ('passed','expected_filename'):
                if step.get(k) is not None:candidates[0][k]=step[k]
        else:unlinked.append(step)
    result=[*rows.values(),*unlinked]
    def sort_time(r):
        value=str(r.get('at',''))
        try:
            dt=datetime.strptime(value[:19],'%Y-%m-%d-%H-%M-%S') if re.fullmatch(STAMP_PATTERN,value[:19]) else datetime.fromisoformat(value)
            return dt.timestamp()
        except (ValueError,OverflowError,OSError):return 0
    result.sort(key=lambda r:(sort_time(r),str(r.get('id') or '')),reverse=True)
    return result,invalid


def run_questions(args):
    """List current and past question job IDs, including unfinished and failed tests."""
    if args.limit<1:raise ValueError('--limit must be positive')
    folders=getattr(args,'folder',None) or list(dict.fromkeys([HERE.resolve(),Path.cwd().resolve()]))
    rows,invalid=job_rows(folders,getattr(args,'recursive',False))
    if args.ai:rows=[r for r in rows if r.get('provider')==args.ai]
    if getattr(args,'step',None):rows=[r for r in rows if r.get('step','ask')==args.step]
    if getattr(args,'id',None):
        if not re.fullmatch(r'[a-f0-9]{8,32}',args.id):raise ValueError('--id must be 8–32 hex characters')
        rows=[r for r in rows if (r.get('id') or '').startswith(args.id)]
        if len(rows)>1:raise ValueError('Ambiguous job ID prefix; use the full identifier')
    selected=rows[:args.limit]
    if getattr(args,'json',False):
        print(json.dumps({'count':len(rows),'unreadable_reports':invalid,'jobs':[{**r,'job_id':r.get('id')} for r in selected]},ensure_ascii=False,indent=2));return 0
    print('Job inventory:',len(rows),'matching entries;',len(selected),'shown. Last recorded states; no Firefox or server required.')
    for folder in folders:print('Source folder:',folder)
    if invalid:print('Unreadable or malformed reports:',invalid)
    if not rows:print('No local question reports found. Use --folder PATH to choose the previous output directory.')
    for r in selected:
        outcome=('recheck PASS' if r.get('rechecked') else 'test PASS' if r.get('passed') is True else 'test FAIL' if r.get('passed') is False else '')
        print(f"{str(r.get('at',''))[:19]:19} {r.get('provider','?'):8} {r.get('step','ask') or 'ask':8} {r.get('state','unknown'):12} {outcome}")
        print('  job_id:',r.get('id') or '(not recorded by older version; cannot reconstruct without log)')
        if r.get('chat_id'):print('  chat_id:',r['chat_id'])
        elif r.get('expected_chat_id'):print('  requested chat_id:',r['expected_chat_id'])
        if r.get('test_run_id'):print('  test_run_id:',r['test_run_id'])
        if r.get('stage'):print('  stage:',r['stage'])
        if r.get('failure_code'):print('  failure_code:',r['failure_code'])
        for f in r.get('attachments',[]):print('  file:',str(f['name'])[:75],f['status'])
        if getattr(args,'id',None):
            if r.get('report'):print('  report:',r['report'])
            for e in r.get('transitions',[]):print('  ',e['at'][:19],e['state'],e['stage'])
    return 0


def latest_file_job(provider):
    rows,_=job_rows([HERE])
    for r in rows:
        if r.get('provider')==provider and r.get('report') and r.get('attachments'):
            return r['id']
    raise ValueError('No saved answer with attachments for '+provider+' in '+str(HERE))


def resilient_print(*parts, **kwargs):
    try:print(*parts, **kwargs)
    except BrokenPipeError:
        # A closed output pipe must not discard an already submitted question or its saved response.
        pass


def run_provider_tests(args):
    """Run one provider at a time (Android foreground constraint), retaining distinct job IDs."""
    from types import SimpleNamespace
    if not 10<=args.timeout<=3600:raise ValueError('Timeout must be 10–3600 seconds')
    providers=list(dict.fromkeys(args.ai));require_current_server(args.archive.expanduser())
    runid=uuid.uuid4().hex;path=dated_path(HERE,'aichat-provider-tests-'+runid[:12]+'.json')
    result={'format':'aichat-provider-test-v1','id':runid,'execution':'sequential-foreground-by-phase','providers':[]}
    def persist():atomic_write(path,result)
    def one(provider,question,chat=None,files=False):
        before=ask_request('status');old=(before or {}).get('id')
        opts=SimpleNamespace(ai=provider,question=question,question_file=None,question_option=None,url=[],chat_id=chat,
            continue_last=False,chat_title=None,archive=args.archive,format='md',timeout=args.timeout,files=files,
            manual_send=False,reasoning=False,keep_tab=True,no_open=False,no_return=False,
            firefox_package=args.firefox_package,debug=True,download_dir=args.download_dir,download_wait=getattr(args,'download_wait',60),tab=None,test_run_id=runid,test_phase=phase)
        error=None
        try:rc=run_ask(opts)
        except (ValueError,OSError) as exc:rc=1;error=str(exc)[:250]
        try:current=ask_request('status')
        except (ValueError,OSError) as exc:return {'state':'status-unavailable','error':str(exc)[:250]},None
        if error and (not current or current['id']==old):return {'state':'failed','error':error},None
        if rc==130:raise KeyboardInterrupt
        if not current or current['id']==old:return {'state':'no-new-job','return_code':rc},None
        step={'job_id':current['id'],'state':current['state'],'return_code':rc}
        if error:step['error']=error
        if current['state']!='done':
            if current.get('failure_code'):step['failure_code']=current['failure_code']
            return step,None
        try:
            rp=Path(current['report_file'])
            if rp.resolve().parent!=HERE.resolve():raise ValueError('Report outside output folder')
            d=json.loads(rp.read_text(encoding='utf-8'))
            if Path(d['answer_file']).name!=d['answer_file']:raise ValueError('Unsafe answer report reference')
            raw=(HERE/d['answer_file']).read_bytes()
            step.update(chat_id=d['chat_id'],capture=d.get('capture_source'),completion=d['evidence'],
                        answer_sha256_ok=hashlib.sha256(raw).hexdigest()==d['sha256'],report=rp.name)
            if not step['answer_sha256_ok']:return step,None
            return step,(d,raw.decode('utf-8'))
        except (OSError,ValueError,TypeError,KeyError) as exc:
            step.update(state='report-invalid',error=str(exc)[:250]);return step,None
    only=getattr(args,'file_only',False)
    if only and args.skip_files:raise ValueError('--file-only conflicts with --skip-files')
    entries={p:{'provider':p,'steps':[]} for p in providers};result['providers']=list(entries.values())
    chats={};eligible=set(providers);persist()
    phases=['file'] if only else ['first','continue']+([] if args.skip_files else ['file'])
    try:
        for phase in phases:
            resilient_print('\n=== PHASE:',phase,'===',flush=True)
            for provider in providers:
                if provider not in eligible and phase!='file':continue
                entry=entries[provider];marker='AICHAT_'+provider.upper()+'_'+runid[:8].upper()
                resilient_print('\n===',provider,phase,'===',flush=True)
                name='aichat_'+provider+'_'+runid[:8]+'.txt';content=marker+'_FILE'
                if phase=='first':
                    a,data=one(provider,f'Recuerda literalmente {marker}. Responde exactamente: OK')
                    a.update(step=phase,passed=bool(data and data[1].strip()=='OK'))
                    if a['passed'] and data and not data[0]['chat_id'].startswith('local-'):
                        chats[provider]=data[0]['chat_id']
                    else:
                        eligible.discard(provider);entry['remaining']='continuation skipped: first response or stable conversation ID missing; file test independent'
                elif phase=='continue':
                    chat=chats[provider]
                    a,data=one(provider,'¿Qué palabra te pedí recordar? Responde exactamente esa palabra, sin otra explicación.',chat)
                    a.update(step=phase,passed=bool(data and data[0]['chat_id']==chat and data[1].strip()==marker))
                    if not a['passed']:eligible.discard(provider);entry['remaining']='continuation failed; file test independent'
                else:
                    a,data=one(provider,f'Crea un archivo TXT descargable llamado {name}, con exactamente el contenido {content}. No escribas solo código.',chats.get(provider) if provider in eligible else None,True)
                    verified=False
                    if data:
                        for f in data[0].get('attachments',[]):
                            if f.get('name')!=name or f.get('status')!='downloaded':continue
                            try:
                                raw=(HERE/f['local_file']).read_bytes()
                                verified=hashlib.sha256(raw).hexdigest()==f['sha256'] and raw.decode('utf-8-sig').strip()==content
                            except (OSError,ValueError,KeyError):pass
                    a.update(step=phase,expected_filename=name,expected_text=content,passed=verified)
                entry['steps'].append(a);persist()

    except KeyboardInterrupt:
        result['cancelled']=True;persist();resilient_print('Test suite interrupted; no automatic resend');return 130
    finally:
        resilient_print('Test suite report:',path)
    return 0 if all(len(p['steps'])==len(phases) and all(s['passed'] for s in p['steps']) for p in result['providers']) else 2

def multi_questions(args):
    """Resolve and validate every question before any browser/server operation."""
    files=getattr(args,'question_files',None)
    common=(args.question,args.question_option,args.question_file)
    if sum(x is not None for x in common)+bool(files)!=1:
        raise ValueError('Choose exactly one question source: text, --question-file or --question-files')
    selection=args.ai
    if selection and 'all' in selection and selection!=['all']:
        raise ValueError('Use all alone or an explicit provider list')
    if selection and any(ai not in ASK_WEB_PROVIDERS and ai!='all' for ai in selection):
        raise ValueError('Unsupported provider')
    providers=['kimi','gemini','lumo','chatgpt','claude'] if selection==['all'] else list(dict.fromkeys(selection or []))
    def read_question(path):
        path=Path(path).expanduser()
        if not path.is_file():raise ValueError('Question file does not exist or is not a regular file: '+str(path))
        if path.stat().st_size>400003:raise ValueError('Question file is too large: '+str(path))
        try:return path.read_text(encoding='utf-8-sig')
        except UnicodeError as exc:raise ValueError('Question file must be UTF-8: '+str(path)) from exc
    questions={};sources={}
    if files:
        for value in files:
            ai,sep,filename=str(value).partition('=')
            if not sep:
                filename=ai;ai=Path(filename).stem.lower()
            else:ai=ai.lower()
            if ai not in ASK_WEB_PROVIDERS:
                raise ValueError('Unknown provider for '+str(value)+'; use provider.txt or PROVIDER=PATH')
            if ai in questions:raise ValueError('Duplicate question file for '+ai)
            if not filename:raise ValueError('Missing question filename for '+ai)
            path=Path(filename).expanduser()
            question=read_question(path)
            build_prompt(question,args.url)
            questions[ai]=question;sources[ai]=path.name
        if not providers:providers=list(questions)
        elif set(providers)!=set(questions):
            raise ValueError('Provider/file mismatch; missing: '+(', '.join(sorted(set(providers)-set(questions))) or 'none')+
                             '; unexpected: '+(', '.join(sorted(set(questions)-set(providers))) or 'none'))
    else:
        if not providers:raise ValueError('Specify --ai for a shared question, or --question-files to infer providers')
        question=read_question(args.question_file) if args.question_file else args.question_option if args.question_option is not None else args.question
        build_prompt(question,args.url)
        questions={ai:question for ai in providers}
        sources={ai:Path(args.question_file).name if args.question_file else None for ai in providers}
    return providers,questions,sources


def run_ask_many(args):
    """One foreground browser job at a time; save verified responses incrementally."""
    from contextlib import redirect_stdout
    from types import SimpleNamespace
    import io
    providers,questions,sources=multi_questions(args)
    if not 10<=args.timeout<=3600 or not 5<=args.download_wait<=3600:raise ValueError('Invalid timeout or download wait')
    def assignments(values,kind):
        result={}
        for value in values:
            ai,sep,identifier=value.partition('=')
            if not sep or ai not in providers or ai in result:raise ValueError('Invalid or duplicate '+kind+' assignment: '+value)
            if kind=='chat':
                if not valid_ask_id(identifier) or identifier.startswith('local-'):raise ValueError('Use a real conversation ID')
            else:
                if not identifier.isdecimal() or ai=='kimi' or ai not in chats:raise ValueError('Tab needs exact non-Kimi chat assignment')
                identifier=int(identifier)
            result[ai]=identifier
        return result
    chats=assignments(args.chat,'chat');tabs=assignments(args.tab,'tab')
    expected_by_ai={ai:[] for ai in providers}
    for v in getattr(args,'expect_file',[]):
        ai,sep,name=v.partition('=')
        if not sep or ai not in expected_by_ai or not valid_output_name(name):raise ValueError('Invalid --expect-file AI=FILENAME: '+v)
        expected_by_ai[ai].append(name)
    for ai in providers:expected_output_names(questions[ai],expected_by_ai[ai])
    with redirect_stdout(sys.stderr):require_current_server(args.archive.expanduser())
    root=HERE.resolve();run=uuid.uuid4().hex;stamp=file_stamp()
    output=dated_path(root,'respuesta-multi-'+run[:12]+'.'+args.format,stamp)
    report=dated_path(root,'aichat-multi-'+run[:12]+'.json',stamp)
    entries=[{'provider':ai,'state':'pending','question_file':sources[ai],
              'prompt_sha256':hashlib.sha256(build_prompt(questions[ai],args.url).encode('utf-8')).hexdigest()}
             for ai in providers];answers={}
    result={'format':'aichat-multi-v1','id':run,'execution':'sequential-foreground','question_mode':'per-provider' if getattr(args,'question_files',None) else 'shared','providers':entries,'answer_file':output.name}
    def log(*parts):resilient_print(*parts,file=sys.stderr,flush=True)
    def persist():
        lines=['# Respuestas de IA' if args.format=='md' else 'RESPUESTAS DE IA','']
        for e in entries:
            ai=e['provider'];lines.extend([('## ' if args.format=='md' else '')+ai.upper(),''])
            if e['question_file']:lines.extend(['Archivo de pregunta: '+e['question_file'],''])
            if ai in answers:
                lines.extend([answers[ai].rstrip(),''])
                for f in e.get('attachments',[]):
                    lines.append('Adjunto: '+str(f['name'])+' — '+str(f.get('local_file') or f['status']))
                if e.get('content_warning'):lines.append('Aviso: bloques de contenido no interpretados.')
                lines.extend(['Job: '+e['job_id'],'Conversación: '+e['chat_id'],''])
            else:lines.extend(['Sin respuesta verificada: '+e['state'],''])
        raw=('\n'.join(lines).rstrip()+'\n').encode('utf-8')
        write_answer_bytes(output,raw);result['sha256']=hashlib.sha256(raw).hexdigest();atomic_write(report,result)
    persist()
    interrupted=False;halt=False
    try:
        for e in entries:
            ai=e['provider']
            if halt:e['state']='not-started';continue
            log('===',ai,'===',e['question_file'] or '(shared question)')
            try:
                prior=ask_request('status') or {}
                if prior.get('state') in ASK_ACTIVE or prior.get('tab_close')=='pending':
                    raise ValueError('Another browser operation is active')
            except (OSError,ValueError) as exc:
                e.update(state='status-unavailable',error=str(exc)[:250]);halt=True;persist();continue
            opts=SimpleNamespace(ai=ai,question=questions[ai],question_file=None,question_option=None,url=args.url,
                chat_id=chats.get(ai),tab=tabs.get(ai),continue_last=False,chat_title=None,archive=args.archive,
                format=args.format,timeout=args.timeout,files=args.files,manual_send=args.manual_send,reasoning=args.reasoning,
                keep_tab=args.keep_tab,no_open=False,no_return=False,firefox_package=args.firefox_package,
                debug=args.debug,download_dir=args.download_dir,download_wait=args.download_wait,expect_file=expected_by_ai[ai],test_run_id=run,test_phase='ask')
            try:
                # Single-provider progress still goes to stderr; combined text is the only stdout.
                with redirect_stdout(io.StringIO()):rc=run_ask(opts)
            except (OSError,ValueError) as exc:
                rc=1;e['error']=str(exc)[:250]
            try:
                cur=ask_request('status') or {}
                if cur.get('id')==prior.get('id') or cur.get('provider')!=ai or cur.get('test_run_id')!=run:
                    raise ValueError('No new uniquely attributed job')
                e.update(job_id=cur['id'],state=cur['state'],return_code=rc)
                if cur['state'] in ASK_ACTIVE:halt=True
                if cur['state']=='done':
                    rp=resolve_answer_report(cur['id'],root)
                    if Path(cur['report_file']).resolve()!=rp.resolve():raise ValueError('Unexpected answer report')
                    d=json.loads(rp.read_text(encoding='utf-8'))
                    if (d.get('provider')!=ai or d.get('id')!=cur['id'] or d.get('test_run_id')!=run or
                        d.get('evidence') not in ASK_EVIDENCE or d.get('prompt_sha256')!=e['prompt_sha256'] or
                        (chats.get(ai) and d.get('chat_id')!=chats[ai])):
                        raise ValueError('Answer attribution mismatch')
                    raw=verified_report_file(root,d['answer_file'],d['sha256'])
                    attachments=[]
                    for f in d.get('attachments',[]):
                        item={'name':f['name'],'status':f['status']}
                        if f['status']=='downloaded':
                            try:
                                verified_report_file(root,f['local_file'],f['sha256'],f['bytes'])
                                item.update(local_file=f['local_file'],sha256=f['sha256'],bytes=f['bytes'])
                            except (OSError,ValueError,KeyError):item['status']='integrity-failed'
                        attachments.append(item)
                    answers[ai]=raw.decode('utf-8')
                    e.update(state='done',chat_id=d['chat_id'],report=rp.name,evidence=d['evidence'],
                        attachments=attachments,prompt_attribution=d.get('prompt_attribution'),content_warning=bool(d.get('content_warning')),
                        complete=not d.get('content_warning') and (not args.files or all(f['status']=='downloaded' for f in attachments)))
            except (OSError,ValueError,KeyError,TypeError) as exc:
                e.update(state='unverified',error=str(exc)[:250]);halt=True
            persist()
            if rc==130:interrupted=True;break
    except KeyboardInterrupt:
        interrupted=True
    finally:
        for e in entries:
            if e['state']=='pending':e['state']='not-started'
        result['interrupted']=interrupted;persist()
        resilient_print(output.read_text(encoding='utf-8'),end='')
        log('Combined answer:',output);log('Multi-provider report:',report)
    return 130 if interrupted else 0 if all(e.get('complete') for e in entries) else 2


def run_ask(args):
    # stdout is the answer only; diagnostics and paths go to stderr (redirection/pipes work).
    from contextlib import redirect_stdout
    def log(*parts):resilient_print(*parts,file=sys.stderr,flush=True)
    question=args.question_file.read_text(encoding='utf-8-sig') if args.question_file else args.question_option if args.question_option is not None else args.question
    if question is None:raise ValueError('Supply a question or --question-file')
    if sum(x is not None for x in (args.question,args.question_option,args.question_file))!=1:raise ValueError('Choose exactly one question source')
    build_prompt(question,args.url)
    provider=getattr(args,'ai','kimi')
    expected=getattr(args,'chat_id',None)
    if getattr(args,'chat_title',None):
        if provider!='kimi':raise ValueError('--chat-title currently supports Kimi only')
        matches=filter_catalog(catalog_rows(args.archive.expanduser())['chats'],query=args.chat_title)
        if len(matches)!=1:raise ValueError(f'Title search matched {len(matches)} conversations; use list --cached --search with --ids, then --chat-id')
        expected=matches[0]['id'];log('Matched conversation:',expected)
    if getattr(args,'continue_last',False):
        expected=latest_ask_chat(provider)
    with redirect_stdout(sys.stderr):require_current_server(args.archive.expanduser())
    download_wait=getattr(args,'download_wait',60)
    if not 5<=download_wait<=3600:raise ValueError('--download-wait must be 5–3600 seconds')
    expected_files=expected_output_names(question,getattr(args,'expect_file',[])) if args.files else []
    order=ask_request('start',{'expected_files':expected_files,'watch_downloads':args.files,'question':question,'links':args.url,'format':args.format,
                      'timeout':args.timeout,'files':args.files,'manual_send':args.manual_send,'provider':provider,'chat_id':expected,
                      'reasoning':args.reasoning,'close_tab':not args.keep_tab,'tab_id':getattr(args,'tab',None),
                      'test_run_id':getattr(args,'test_run_id',None),'step':getattr(args,'test_phase','ask')})
    jid=order['id']
    download_dir=firefox_download_dir(getattr(args,'download_dir',None))
    before=download_snapshot(download_dir) if args.files else None
    if provider=='kimi':
        url=('https://www.kimi.ai/chat/'+expected+'?aichat_job=' if expected else ASK_URL)+jid
    else:url=f'http://127.0.0.1:{PORT}/ask-launch#{jid}'
    log(provider.title()+' question job:',jid,'— keep Firefox in foreground until saved.')
    if expected_files:log('Expected generated files:',', '.join(expected_files))
    opened=not args.no_open and android_launch(args.firefox_package,url)
    log('Firefox launch requested.' if opened else 'Open this exact URL in the logged-in Firefox: '+url)
    if args.manual_send:log('Manual send enabled: review the draft in Firefox and press Send once.')
    last=None; trace=[];o=None;scan_state={'stable':{},'receipts':{}}
    try:
        while True:
            o=ask_request('status')
            if not o or o['id']!=jid:raise ValueError('Question job replaced or the server restarted; do not resend blindly')
            state=o['state'];key=(state,o.get('stage'))
            if key!=last:
                log('State:',state,'—',o.get('stage',''));last=key
                trace.append({'state':state,'stage':o.get('stage','')})
            if state=='armed' and expected_files and before is not None and o.get('step')!='file':
                # A user may download the finished artifact before the site exposes completion controls.
                with redirect_stdout(sys.stderr):collect_requested_downloads(o,download_dir,before,scan_state=scan_state)
            if state=='done':
                path=Path(o['answer_file'])
                raw=path.read_bytes()
                if hashlib.sha256(raw).hexdigest()!=o['answer_sha256']:raise ValueError('Saved answer hash mismatch')
                try:sys.stdout.write(raw.decode('utf-8'));sys.stdout.flush()
                except BrokenPipeError:pass
                log('Answer:',path);log('Report:',o['report_file']);log('Completion:',o['evidence']);log('Capture:',o.get('capture_source','api'))
                if args.files and scan_state['receipts']:
                    merge_native_receipts(o,scan_state['receipts'])
                if args.files and (o.get('expected_files') or any(a['status']!='downloaded' and valid_output_name(a.get('name')) for a in o['attachments'])):
                    with redirect_stdout(sys.stderr):collect_requested_downloads(o,download_dir,before,wait=download_wait)
                    o['attachments']=json.loads(Path(o['report_file']).read_text(encoding='utf-8'))['attachments']
                if o.get('prompt_attribution'):log('Prompt attribution:',o['prompt_attribution'])
                missing=0
                for a in o['attachments']:
                    if a.get('preview_file'):log('Preview text (not verified original bytes):',HERE/a['preview_file'])
                    log('Attachment:',a.get('local_file',a['name']),a['status'])
                    if a['status']!='downloaded' and args.files:missing+=1
                if missing:
                    log('WARNING:',missing,'recognized attachment(s) not downloaded.')
                    log('If you download later: python3 aichat.py collect-files --job',jid,'--name EXACT_FILENAME (repeat --name for each file)')
                if o.get('content_warning'):log('WARNING: some non-text or ambiguous blocks could not be interpreted.')
                end=time.monotonic()+13
                while o.get('tab_close')=='pending' and time.monotonic()<end:
                    time.sleep(.25);next_order=ask_request('status')
                    if not next_order or next_order['id']!=jid:break
                    o=next_order
                log('Firefox tab:',o.get('tab_close'))
                return 2 if missing or o.get('content_warning') else 0
            if state in ('failed','cancelled','expired'):
                log(o.get('error','Question '+state))
                if o.get('submission_may_have_occurred'):log('The question may already have been sent: inspect the provider conversation; no automatic retry.')
                if args.files and expected_files and o.get('submission_may_have_occurred'):
                    with redirect_stdout(sys.stderr):collect_requested_downloads(o,download_dir,before,wait=min(download_wait,10))
                return 1
            time.sleep(1)
    except KeyboardInterrupt:
        try:ask_request('cancel',{'id':jid})
        except (OSError,ValueError):pass
        log('Local capture cancelled. The provider may continue generating; no retry or remote stop was sent.')
        if expected_files:log('To collect afterwards: python3 aichat.py collect-files --job',jid,' '.join('--name '+repr(n) for n in expected_files))
        return 130
    finally:
        if args.debug:
            try:
                diag=dated_path(HERE,provider+'-ask-diagnostic.json')
                atomic_write(diag,{'format':'aichat-ask-diagnostic-v1','version':VERSION,'trace':trace,
                    'job_id':jid,'failure_code':(o or {}).get('failure_code'),'state':(o or {}).get('state'),'stage':(o or {}).get('stage'),'chat_id':(o or {}).get('chat_id'),
                    'test_run_id':getattr(args,'test_run_id',None),'step':getattr(args,'test_phase','ask'),
                    'submission_may_have_occurred':bool(o and o.get('submission_may_have_occurred')),
                    'completion_evidence':o.get('evidence') if o else None,'provider':provider,'structure':clean_ask_structure((o or {}).get('structure')),
                    'attachment_states':{s:sum(a['status']==s for a in (o or {}).get('attachments',[])) for s in ('downloaded','unsupported_url','download_failed','not_requested','unavailable')}})
                log('Diagnostic:',diag)
            except OSError:log('Could not write ask diagnostic.')
        if opened and not args.no_return:
            with redirect_stdout(sys.stderr):return_termux()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--version', action='version', version=f'aichat.py {VERSION}')
    ap.add_argument('--archive', type=Path, default=DEFAULT, help='archive path (default: kimi.json next to aichat.py)')
    sp = ap.add_subparsers(dest='command', required=True)
    p = sp.add_parser('import', help='merge browser export(s)'); p.add_argument('files', nargs='*', type=Path)
    p.add_argument('--latest', action='store_true', help='also import newest export from Android downloads')
    p.add_argument('--allow-replace-shorter', action='store_true', help='permit complete newer export missing old message ids')
    p=sp.add_parser('server', aliases=['serve'], help='start authenticated loopback archive server on 8778')
    p.add_argument('--no-open',action='store_true');p.add_argument('--no-return',action='store_true')
    p.add_argument('--verbose',action='store_true',help='show per-conversation import reports; default quiet')
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    sp.add_parser('disconnect', help='stop the running local aichat server; preserve pairing and archive')
    sp.add_parser('server-status', help='show actual running server version, PID and archive path')
    sp.add_parser('storage-check', help='test local archive directory without modifying existing archive')
    sp.add_parser('token', help='show local pairing token (manual fallback); do not share')
    p=sp.add_parser('pair', help='open a single-use automatic Firefox pairing link')
    p.add_argument('--no-open', action='store_true', help='print a short-lived link instead of launching Firefox')
    p.add_argument('--firefox-package', default='org.mozilla.firefox', help='Android Firefox package name')
    p.add_argument('--no-return',action='store_true',help='leave Firefox in foreground')
    p=sp.add_parser('download',help='export Kimi or known web conversations to local archive')
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)),default='kimi')
    group=p.add_mutually_exclusive_group();group.add_argument('--all',action='store_true',help='export regular history, saving each chat');group.add_argument('--select',help='numbers/ranges from last list (e.g. 1,3,7-10)');group.add_argument('--chat-id',help='optional exact chat id from URL to prevent selection of another tab')
    p.add_argument('--timeout',type=int,default=None,help='seconds before order expires (default 300 current, 3600 history)')
    p.add_argument('--reasoning',action='store_true',help='include displayed reasoning')
    p.add_argument('--files',action='store_true',help='try direct same-origin attachment downloads')
    p.add_argument('--debug',action='store_true',help='save structural diagnostic without message text')
    route=p.add_mutually_exclusive_group()
    route.add_argument('--open-chat',action='store_true',help='open exactly one selected conversation (also the default for a single selection)')
    route.add_argument('--history-tab',action='store_true',help='use history instead of opening a single selected conversation')
    p.add_argument('--no-open',action='store_true');p.add_argument('--no-return',action='store_true')
    p.add_argument('--keep-tab',action='store_true',help='do not close the Kimi tab after saving')
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p=sp.add_parser('list',help='list Kimi history or known web sidebar conversations')
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)),default='kimi');p.add_argument('--tab',type=int)
    p.add_argument('--since',help='web catalog date YYYY-MM-DD');p.add_argument('--until',help='web catalog date YYYY-MM-DD')
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--cached',action='store_true',help='show previous catalog without Firefox (local archive fallback)')
    mode.add_argument('--local',action='store_true',help='list locally saved chats, no Firefox or server')
    p.add_argument('--fast',action='store_true',help='skip message timestamp verification; use chat metadata')
    p.add_argument('--limit',type=int,help='show only the newest N matching chats')
    p.add_argument('--search',help='filter by title (case and accent insensitive)')
    p.add_argument('--ids',action='store_true',help='show exact chat identifiers')
    p.add_argument('--choose',action='store_true',help='select conversations interactively')
    p.add_argument('--timeout',type=int,default=None)
    route=p.add_mutually_exclusive_group()
    route.add_argument('--open-chat',action='store_true',help='open exactly one selected conversation (also the default for a single selection)')
    route.add_argument('--history-tab',action='store_true',help='use history instead of opening a single selected conversation')
    p.add_argument('--no-open',action='store_true');p.add_argument('--no-return',action='store_true')
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p.add_argument('--keep-tab',action='store_true',help='do not close the Kimi tab after listing')
    p.add_argument('--files',action='store_true');p.add_argument('--reasoning',action='store_true');p.add_argument('--debug',action='store_true')
    sp.add_parser('history-status',help='show current non-Kimi history order')
    sp.add_parser('history-cancel',help='cancel current non-Kimi history order')
    sp.add_parser('download-status',help='show current download order and result')
    sp.add_parser('download-cancel',help='cancel the pending download order')
    p=sp.add_parser('ask',help='send one question through a supported browser provider (experimental)')
    p.add_argument('question',nargs='?')
    q=p.add_mutually_exclusive_group();q.add_argument('--question',dest='question_option');q.add_argument('--question-file',type=Path)
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)),default='kimi');p.add_argument('--url',action='append',default=[])
    p.add_argument('--tab',type=int,help='choose existing provider tab with --chat-id (non-Kimi)')
    p.add_argument('--download-dir',type=Path,help='Firefox download folder (default DownloadSync if present, otherwise ~/storage/downloads)')
    p.add_argument('--download-wait',type=int,default=120,help='seconds to wait for actual new browser download (5–3600)')
    p.add_argument('--expect-file',action='append',default=[],help='expected generated filename; repeat for multiple files')
    cont=p.add_mutually_exclusive_group();cont.add_argument('--chat-id',help='continue exact existing provider conversation (non-Kimi needs matching open tab)')
    cont.add_argument('--chat-title',help='continue unique title match from saved Kimi catalog')
    cont.add_argument('--continue-last',action='store_true',help='continue newest saved real conversation for selected provider')
    p.add_argument('--format',choices=('md','txt'),default='md');p.add_argument('--timeout',type=int,default=900)
    f=p.add_mutually_exclusive_group();f.add_argument('--files',dest='files',action='store_true');f.add_argument('--no-files',dest='files',action='store_false')
    p.set_defaults(files=True)
    p.add_argument('--manual-send',action='store_true');p.add_argument('--reasoning',action='store_true');p.add_argument('--debug',action='store_true')
    p.add_argument('--keep-tab',action='store_true');p.add_argument('--no-open',action='store_true');p.add_argument('--no-return',action='store_true')
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p=sp.add_parser('ask-many',help='send shared or individual questions to web providers in sequence; save combined answers')
    p.add_argument('question',nargs='?')
    q=p.add_mutually_exclusive_group();q.add_argument('--question',dest='question_option');q.add_argument('--question-file',type=Path)
    q.add_argument('--question-files',nargs='+',metavar='FILE',help='one UTF-8 question per provider: lumo.txt, gemini.txt, or PROVIDER=PATH; infers --ai')
    p.add_argument('--ai',nargs='+',choices=(*sorted(ASK_WEB_PROVIDERS),'all'),help='required for a shared question; optional for individual files')
    p.add_argument('--url',action='append',default=[],help='public HTTPS sharing URL, repeatable')
    p.add_argument('--chat',action='append',default=[],metavar='AI=CHAT_ID',help='optional exact existing conversation per provider')
    p.add_argument('--tab',action='append',default=[],metavar='AI=TAB_ID',help='optional exact existing non-Kimi tab for --chat')
    p.add_argument('--format',choices=('md','txt'),default='md')
    p.add_argument('--timeout',type=int,default=900,help='timeout per provider')
    f=p.add_mutually_exclusive_group();f.add_argument('--files',dest='files',action='store_true');f.add_argument('--no-files',dest='files',action='store_false')
    p.set_defaults(files=True)
    p.add_argument('--download-dir',type=Path);p.add_argument('--download-wait',type=int,default=120)
    p.add_argument('--expect-file',action='append',default=[],metavar='AI=FILENAME',help='expected generated file per provider; repeat')
    p.add_argument('--manual-send',action='store_true');p.add_argument('--reasoning',action='store_true')
    p.add_argument('--keep-tab',action='store_true');p.add_argument('--debug',action='store_true')
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p=sp.add_parser('test-providers',help='sequential foreground test: new question, continuation, generated file')
    p.add_argument('--ai',nargs='+',choices=tuple(sorted(ASK_WEB_PROVIDERS)),default=['claude','lumo','gemini','chatgpt'])
    p.add_argument('--timeout',type=int,default=300);p.add_argument('--skip-files',action='store_true')
    p.add_argument('--file-only',action='store_true',help='only ask for a new downloadable file (no memory tests)')
    p.add_argument('--download-wait',type=int,default=60)
    p.add_argument('--download-dir',type=Path);p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p=sp.add_parser('tabs',help='list accessible open AI tabs and conversation IDs in Firefox')
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)));p.add_argument('--timeout',type=int,default=60)
    p.add_argument('--firefox-package',default='org.mozilla.firefox')
    p=sp.add_parser('jobs',aliases=['questions'],help='list question job IDs, phases, states and conversations (offline)')
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)));p.add_argument('--limit',type=int,default=20)
    p.add_argument('--folder',type=Path,action='append',help='look in this output folder (repeatable)')
    p.add_argument('--recursive',action='store_true',help='also read subdirectories of selected folders')
    p.add_argument('--step',choices=('ask','first','continue','file'));p.add_argument('--id',help='show one job and its transitions')
    p.add_argument('--json',action='store_true',help='machine readable inventory')
    p=sp.add_parser('recover-file',help='import actual downloaded attachment into an existing answer report')
    p.add_argument('--job',required=True,help='full ask job ID or unique prefix of 8+ hex chars')
    p.add_argument('file',type=Path);p.add_argument('--name',help='exact original attachment name if locally renamed')
    p=sp.add_parser('recheck-files',help='verify a previous file-test suite against actual Firefox downloads without new questions')
    p.add_argument('--run',required=True,help='test suite ID or unique prefix of 8+ hex characters')
    p.add_argument('--download-dir',type=Path)
    p.add_argument('--ai',nargs='+',choices=tuple(sorted(ASK_WEB_PROVIDERS)),help='optional subset of providers')
    p=sp.add_parser('recover-downloads',help='recover existing TXT download by exact preview hash without sending a question')
    choice=p.add_mutually_exclusive_group(required=True);choice.add_argument('--job');choice.add_argument('--latest',action='store_true',help='latest saved answer with attachments')
    p.add_argument('--ai',choices=tuple(sorted(ASK_WEB_PROVIDERS)),default='kimi',help='provider for --latest')
    p.add_argument('--download-dir',type=Path)
    p=sp.add_parser('collect-files',help='move actual existing Firefox downloads for a known job, without resending')
    p.add_argument('--job',required=True);p.add_argument('--name',action='append',default=[],help='exact generated filename; repeat')
    p.add_argument('--download-dir',type=Path);p.add_argument('--wait',type=int,default=5)
    p.add_argument('--source',type=Path,help='explicit actual downloaded file; requires exactly one --name')
    p=sp.add_parser('locate-files',help='diagnose expected or renamed downloads without moving anything')
    p.add_argument('--job',required=True);p.add_argument('--name',action='append',default=[])
    p.add_argument('--download-dir',type=Path,action='append')
    p=sp.add_parser('export-preview',help='export saved TXT/Markdown preview separately (not original file)')
    p.add_argument('--job',required=True);p.add_argument('--name',required=True)
    sp.add_parser('ask-status',help='show current question job status without the prompt')
    sp.add_parser('ask-cancel',help='cancel local capture; does not stop the provider remotely')
    sp.add_parser('providers', help='list current and planned provider capabilities')
    p=sp.add_parser('prepare', help='prepare a local job; does NOT send it to any AI')
    q=p.add_mutually_exclusive_group(required=True);q.add_argument('--question');q.add_argument('--question-file',type=Path)
    p.add_argument('--ai',nargs='+',required=True,choices=(*PROVIDERS,'all'));p.add_argument('--url',action='append',default=[]);p.add_argument('--format',choices=('md','txt'),default='md')
    p=sp.add_parser('job',help='show prepared prompt and job status');p.add_argument('id')
    p=sp.add_parser('record-answer',help='manually supply an answer; assemble one output when all received');p.add_argument('id');p.add_argument('provider',choices=PROVIDERS);p.add_argument('file',type=Path)
    p=sp.add_parser('collect',help='assemble all manually recorded answers into one output');p.add_argument('id')
    p=sp.add_parser('status', help='show archive counts');p.add_argument('--warnings',action='store_true',help='show incomplete conversation titles and parser warnings');p.add_argument('--warning-summary',action='store_true',help='show warning counts without titles or private content');p.add_argument('--audit',action='store_true',help='audit stored counts, snapshots and attachment hashes without private content');p.add_argument('--diagnose',action='store_true',help='write redacted structural report from latest locally saved raw snapshots')
    argv=sys.argv[1:]
    if argv == ['--storage-check']: argv=['storage-check']
    args = ap.parse_args(argv); target = args.archive.expanduser()
    try:
        if args.command in ('server','serve'): serve(target,args.no_open,args.firefox_package,not args.no_return,args.verbose)
        elif args.command == 'disconnect': disconnect()
        elif args.command == 'storage-check': storage_check(target)
        elif args.command == 'server-status':
            info=server_status(); print(json.dumps(info,ensure_ascii=False,indent=2))
            if not info['version_match']: return 2
        elif args.command == 'token': print(pairing_token())
        elif args.command == 'pair': open_pairing(args.no_open, args.firefox_package, not args.no_return)
        elif args.command == 'download': return run_web_download(args) if args.ai!='kimi' else run_download(args)
        elif args.command == 'list':
            if args.ai!='kimi':return run_web_list(args)
            if args.since or args.until or args.tab is not None:raise ValueError('--since, --until and --tab currently apply to non-Kimi catalogs')
            return run_list(args)
        elif args.command == 'history-status': print(json.dumps(download_request('status',namespace='webhistory'),ensure_ascii=False,indent=2))
        elif args.command == 'history-cancel':
            current=download_request('status',namespace='webhistory')
            if current:print(json.dumps(download_request('cancel',{'id':current['id']},namespace='webhistory'),ensure_ascii=False,indent=2))
            else:print('No web history operation')
        elif args.command == 'download-status': print(json.dumps(download_request('status'),ensure_ascii=False,indent=2))
        elif args.command == 'download-cancel': print(json.dumps(download_request('cancel',{}),ensure_ascii=False,indent=2))
        elif args.command == 'ask': return run_ask(args)
        elif args.command == 'test-providers': return run_provider_tests(args)
        elif args.command == 'ask-many': return run_ask_many(args)
        elif args.command == 'recheck-files': return recheck_files(args.run,args.download_dir,args.ai)
        elif args.command == 'tabs': return run_tabs(args)
        elif args.command in ('jobs','questions'): return run_questions(args)
        elif args.command == 'collect-files': return collect_old_job(args.job,args.name,args.download_dir,args.wait,args.source)
        elif args.command == 'locate-files': return locate_job_files(args.job,args.name,args.download_dir)
        elif args.command == 'export-preview': return export_job_preview(args.job,args.name)
        elif args.command == 'recover-file': recover_answer_file(args.job,args.file,args.name)
        elif args.command == 'recover-downloads':
            jid=args.job or latest_file_job(args.ai)
            print('Recovering job:',jid)
            return recover_downloads(jid,args.download_dir)
        elif args.command == 'ask-status': print(json.dumps(ask_request('status'),ensure_ascii=False,indent=2))
        elif args.command == 'ask-cancel': print(json.dumps(ask_request('cancel',{}),ensure_ascii=False,indent=2))
        elif args.command == 'providers':
            for provider in PROVIDERS:
                print(provider, 'export: implemented; ask: live-tested for new Kimi chat' if provider=='kimi' else
                      'ask: live-tested; history export: experimental, browser-visible partial' if provider in ASK_WEB_PROVIDERS else 'adapter planned; automatic prompt: disabled')
        elif args.command == 'prepare':
            question=args.question if args.question is not None else args.question_file.read_text(encoding='utf-8')
            job=prepare_job(question,args.ai,args.url,args.format)
            print('LOCAL job only; not submitted:',job['id']);print(job['prompt'])
        elif args.command == 'job':
            job=load_job(args.id);print('Prompt:\n'+job['prompt']);print('States:',{p:v['state'] for p,v in job['targets'].items()})
        elif args.command == 'record-answer':
            job=load_job(args.id)
            if args.provider not in job['targets']: raise ValueError('Provider not selected for job')
            answer=args.file.read_text(encoding='utf-8')
            if not answer.strip(): raise ValueError('Empty answer')
            job['targets'][args.provider]={'state':'received_manually','answer':answer}
            atomic_write(job_path(args.id),job)
            if all(v['state']=='received_manually' for v in job['targets'].values()): print('Answer file:',render_answers(job))
            else: print('Answer recorded; waiting for other manual answers')
        elif args.command == 'collect': print('Answer file:',render_answers(load_job(args.id)))
        elif args.command == 'status':
            data=read(target);report(data)
            if args.diagnose:diagnose_archive(data,target)
            if args.audit:audit_archive(data,target)
            elif args.warning_summary:
                counts={}
                for c in data['conversations']:
                    for cat in classify_warnings(c):counts[cat]=counts.get(cat,0)+1
                print('Warning categories (chats):',json.dumps(counts,sort_keys=True))
            if args.warnings:
                for c in data['conversations']:
                    if c.get('warnings') or c.get('export_complete') is not True:
                        print(c['title'], 'complete='+str(c.get('export_complete')))
                        for w in c.get('warnings') or []:print('  -',w)
        else:
            paths = [p.expanduser() for p in args.files]
            if args.latest:
                candidates = [p for d in (Path.home()/'storage/downloads',Path('/sdcard/Download'),Path.home()/'Downloads')
                              for p in d.glob('*kimi-export*.json') if p.is_file() and (p.name.startswith('kimi-export-') or re.fullmatch(STAMP_PATTERN+r'kimi-export(?:[^/]*?)\.json',p.name))]
                if not candidates: raise ValueError('No Kimi export JSON in downloads; try termux-setup-storage or specify file')
                paths.append(max(candidates,key=lambda p:p.stat().st_mtime))
            if not paths: raise ValueError('Specify export file(s) or --latest')
            merge(list(dict.fromkeys(p.resolve() for p in paths)), target, args.allow_replace_shorter)
    except KeyboardInterrupt:
        print('Cancelled',file=sys.stderr);return 130
    except (OSError, ValueError, KeyError) as e:
        print('Error:', e, file=sys.stderr); return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
