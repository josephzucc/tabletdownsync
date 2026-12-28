VERSION = "3.6.0"
import glob, hashlib, argparse, sqlite3, zipfile, email, email.policy, re, json, base64, unicodedata, csv, sys
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from datetime import datetime
from email.utils import parsedate_to_datetime
CANTONS='AG AI AR BE BL BS FR GE GL GR JU LU NE NW OW SG SH SO SZ TG TI UR VD VS ZG ZH'.split()
def norm(s): return ''.join(c for c in unicodedata.normalize('NFKD',s or '').casefold() if not unicodedata.combining(c))
def db(path):
 c=sqlite3.connect(path); c.row_factory=sqlite3.Row; c.create_function('norm',1,norm); c.execute('pragma foreign_keys=on'); c.executescript('''CREATE TABLE IF NOT EXISTS correos(id TEXT PRIMARY KEY, fecha TEXT, asunto TEXT, archivo TEXT, cuerpo TEXT);
 CREATE TABLE IF NOT EXISTS publicaciones(id TEXT PRIMARY KEY, proyecto TEXT, tipo TEXT, categoria TEXT, titulo TEXT, organismo TEXT, lugar_ejecucion TEXT, cp_postal TEXT, localidad_ejecucion TEXT, canton_ejecucion TEXT, municipio_organismo TEXT, canton_organismo TEXT, fundamento_origen TEXT, plazo TEXT, url TEXT, uuid_proyecto TEXT, uuid_lote TEXT, cpv TEXT, texto_original TEXT);
 CREATE TABLE IF NOT EXISTS fuentes(publicacion TEXT REFERENCES publicaciones(id), correo TEXT REFERENCES correos(id), PRIMARY KEY(publicacion,correo));
 CREATE INDEX IF NOT EXISTS idx_proyecto ON publicaciones(proyecto); CREATE INDEX IF NOT EXISTS idx_canton ON publicaciones(canton_ejecucion);'''); migrate(c); return c

def origin(org):
 # Only explicit names, not the place of performance.
 names={'zurich':'ZH','aargau':'AG','thurgau':'TG','luzern':'LU','bern':'BE','vaud':'VD','genève':'GE','geneve':'GE','schaffhausen':'SH','basel-landschaft':'BL','freiburg':'FR','neuchateloise':'NE'}
 o=norm(org); canton=None; municipio=None; why=None
 for name,code in names.items():
  if re.search(r'\b(?:kanton(?:spolizei)?|etat de|canton de|informatik|amt fur informatik)\s+'+re.escape(norm(name))+r'\b',o): canton=code; why='Nombre explícito del organismo'; break
 m=re.search(r'^(?:Einwohnergemeinde|Gemeindeverwaltung|Gemeinde|Stadt|Ville de)\s+([^,]+)',org or '',re.I)
 if m:
  municipio=re.split(r'\s+(?:Liegenschaften|–|-)\s*',m[1])[0].strip(); why='Nombre explícito del organismo'; canton=canton or {'luzern':'LU','biel':'BE','lausanne':'VD','interlaken':'BE','zumikon':'ZH','kirchdorf':None,'birsfelden':'BL'}.get(norm(municipio))
 return municipio,canton,why

def ingest(c, name, data):
 m=email.message_from_bytes(data,policy=email.policy.default); p=m.get_body(('plain',));
 if not p: raise ValueError('Sin cuerpo text/plain: '+name)
 s=p.get_content(); mid=str(m.get('Message-ID') or hashlib.sha256(data).hexdigest()); date=parsedate_to_datetime(str(m['Date'])).isoformat(); c.execute('INSERT OR IGNORE INTO correos VALUES(?,?,?,?,?)',(mid,date,str(m['Subject']),name,s))
 blocks=re.findall(r'<(https://www\.simap\.ch/[^>]+)>\s*\n\s*-\s*([^\n]+#\d+-\d+[^\n]*)\n(.*?)(?=\n\s*<https://|\n\[Ende Abschnitt|\Z)',s,re.S)
 expected=len(re.findall(r'^\s*- .*#\d+-\d+',s,re.M))
 if len(blocks)!=expected or not blocks: raise ValueError(f'{name}: {len(blocks)} bloques, {expected} esperados')
 for url,head,body in blocks:
  h=re.fullmatch(r'(.*?)\s+#(\d+-\d+)(?:\s*\|\s*(.*))?',head.strip()); tipo,id,cat=h.groups(); fields={}; title=[]
  for line in body.splitlines():
   line=line.strip()
   if line.startswith('>'): title.append(line[1:].strip())
   elif line.startswith('- ') and ':' in line: k,v=line[2:].split(':',1); fields[k]=v.strip()
  org=fields.get('Auftraggeber'); place=fields.get('Ort der Auftragserfüllung'); postal=local=canton=None
  loc=re.fullmatch(r'(\d{4}),\s*(.*),\s*([A-Z]{2})',place or '')
  if loc: postal,local,canton=loc.groups(); canton=canton if canton in CANTONS else None
  mun,co,why=origin(org); deadline=fields.get('Einreichefrist'); deadline=datetime.strptime(deadline,'%d.%m.%Y %H:%M').isoformat(' ') if deadline else None
  ctx=parse_qs(urlparse(url).query)['context'][0]; ctx=json.loads(base64.urlsafe_b64decode(ctx+'='*(-len(ctx)%4))); cpv='; '.join(re.findall(r'\b\d{8}(?:-\d)?\b',fields.get('CPV',''))) or None
  vals=(id,id.split('-')[0],tipo,cat,' '.join(title),org,place,postal,local,canton,mun,co,why,deadline,url,ctx.get('projectId'),ctx.get('lotId'),cpv,head+'\n'+body.strip())
  c.execute('INSERT OR IGNORE INTO publicaciones(id,proyecto,tipo,categoria,titulo,organismo,lugar_ejecucion,cp_postal,localidad_ejecucion,canton_ejecucion,municipio_organismo,canton_organismo,fundamento_origen,plazo,url,uuid_proyecto,uuid_lote,cpv,texto_original) VALUES('+','.join('?'*len(vals))+')',vals); c.execute('INSERT OR IGNORE INTO fuentes VALUES(?,?)',(id,mid))
 return len(blocks)

def main():
 a=argparse.ArgumentParser(description='Gestión local de publicaciones SIMAP'); a.add_argument('--version', action='version', version='SIMAP '+VERSION); a.add_argument('--db',default=str(Path(__file__).resolve().parent/'simap.sqlite')); sub=a.add_subparsers(dest='cmd',required=True)
 i=sub.add_parser('importar',help='Importar EML o ZIP'); i.add_argument('archivos',nargs='*'); i.add_argument('--carpeta',default=str(Path(__file__).resolve().parent)); i.add_argument('--recursivo',action='store_true'); i.add_argument('--listar',action='store_true')
 b=sub.add_parser('buscar'); b.add_argument('palabras',nargs='*'); b.add_argument('--canton'); b.add_argument('--municipio'); b.add_argument('--organismo'); b.add_argument('--tipo'); b.add_argument('--cpv'); b.add_argument('--csv'); b.add_argument('--origen',action='store_true'); b.add_argument('--detalle',action='store_true'); sub.add_parser('estadisticas'); e=sub.add_parser('enriquecer'); e.add_argument('--id',action='append'); e.add_argument('--limite',type=int,default=50); e.add_argument('--pausa',type=float,default=1); e.add_argument('--forzar',action='store_true'); e.add_argument('--reintentar',action='store_true'); i.add_argument('--enriquecer',action='store_true'); b.add_argument('--adjudicatario'); b.add_argument('--estado-api'); b.add_argument('--id'); b.add_argument('--or',dest='anyword',action='store_true');
 for name in ('auditoria','errores','reprocesar','reparar','organismos','empresas','oportunidades','renovaciones','clasificar','mercado','informe'): sub.add_parser(name)
 for name in ('investigar','documentos','historial','cpv','importes','colaboradores','contactos','exportar','evidencias'):
  x=sub.add_parser(name); x.add_argument('--id'); x.add_argument('--canton'); x.add_argument('--limite',type=int,default=0); x.add_argument('--csv'); x.add_argument('--archivo'); x.add_argument('--carpeta')
 add_access_commands(sub)
 add_market_commands(sub)
 add_public_commands(sub)
 cap=sub.add_parser('capturar',help='Exportar ficha SIMAP desde Firefox o SingleFile a PDF y Markdown')
 cap.add_argument('--id',help='Proyecto o publicación, por ejemplo 42161-02')
 source=cap.add_mutually_exclusive_group()
 source.add_argument('--url',help='Enlace directo al detalle')
 source.add_argument('--html',help='Ficha SingleFile guardada en UTF-8')
 cap.add_argument('--salida',default=str(Path(__file__).resolve().parent/'capturas'))
 cap.add_argument('--manual',action='store_true',help='Mostrar enlace sin abrirlo automáticamente')
 cap.add_argument('--espera',type=int,default=180,help='Tiempo de espera en segundos')
 args=a.parse_args()
 if args.cmd=='capturar':
  try: return capture_command(args)
  except (ValueError,OSError) as exc: print('ERROR:',exc,file=sys.stderr);return 1
  except KeyboardInterrupt: return 130
 if args.cmd in PUBLIC_CMDS:return public_command(args)
 if args.cmd in MARKET_CMDS:return market_command(args)
 if args.cmd in ("diagnostico-api","login","sesion","logout","comparar","permisos","fuentes","busquedas"):
  return access_command(args)
 if args.cmd=='importar':
  root=Path(args.carpeta).expanduser(); paths=set(); errors=0
  if not root.is_dir(): a.error('Carpeta inexistente: '+str(root))
  for pattern in args.archivos or ['*.eml']:
   p=Path(pattern).expanduser()
   if p.is_file(): matches=[p]
   else:
    pat=str(p if p.is_absolute() else root/p)
    if args.recursivo and not p.is_absolute() and p.parent==Path('.'): pat=str(root/'**'/p)
    matches=[Path(x) for x in glob.glob(pat,recursive=args.recursivo)]
   valid=[x.resolve() for x in matches if x.is_file() and x.suffix.lower() in ('.eml','.zip')]
   if not valid: print('Sin coincidencias: '+pattern,file=sys.stderr); errors+=1
   paths.update(valid)
  if args.listar:
   for p in sorted(paths): print(p)
   return int(bool(errors))
  c=db(args.db); before=c.execute('select count(*) from publicaciones').fetchone()[0]; ok=0
  def one(name,data):
   nonlocal ok,errors
   try:
    with c: count=ingest(c,name,data)
    print(f'{name}: {count} publicaciones procesadas'); ok+=1
   except Exception as e: print(f'ERROR {name}: {e}',file=sys.stderr); errors+=1
  for f in sorted(paths):
   try:
    if f.suffix.lower()=='.zip':
     with zipfile.ZipFile(f) as z:
      for n in z.namelist():
       if n.lower().endswith('.eml'): one(n,z.read(n))
    else: one(f.name,f.read_bytes())
   except Exception as e: print(f'ERROR {f}: {e}',file=sys.stderr); errors+=1
  after=c.execute('select count(*) from publicaciones').fetchone()[0]; print(f'Correos procesados: {ok}; errores: {errors}; nuevas publicaciones: {after-before}; total: {after}'); 
  if args.enriquecer and not errors: errors += enrich(c, None, 50, 1, False, False)
  c.close(); return int(bool(errors))
 c=db(args.db)
 if args.cmd in ('investigar','documentos','historial','cpv','importes','colaboradores','contactos','exportar','evidencias'):
  try: return advanced(c,args)
  finally: c.close()
 if args.cmd=='enriquecer':
  try: return enrich(c,args.id,args.limite,args.pausa,args.forzar,args.reintentar)
  finally: c.close()
 if args.cmd in ('auditoria','errores','reprocesar','reparar','organismos','empresas','oportunidades','renovaciones','clasificar','mercado','informe'):
  try: return local_command(c,args.cmd)
  finally: c.close()
 if args.cmd=='estadisticas':
  for r in c.execute("select coalesce(estado_api,'pendiente'),count(*) from publicaciones group by estado_api"): print('API',*r)
  for t in ['correos','publicaciones','fuentes']: print(t,c.execute('select count(*) from '+t).fetchone()[0])
  for r in c.execute('select tipo,count(*) from publicaciones group by tipo'): print(*r)
 else:
  q='SELECT * FROM publicaciones WHERE 1=1'; params=[]
  if args.id: q+=' AND id=?'; params.append(args.id)
  clauses=[]
  for word in args.palabras:
   clauses.append(" AND instr(norm(titulo||' '||coalesce(organismo,'')||' '||coalesce(texto_original,'')||' '||coalesce(descripcion,'')||' '||coalesce(adjudicatarios,'')),?)>0"); params.append(norm(word))
  if clauses: q+=' AND ('+(' OR ' if args.anyword else ' AND ').join(x.removeprefix(' AND ') for x in clauses)+')'
  for col,val in [('canton_organismo' if args.origen else 'canton_ejecucion',args.canton),('municipio_organismo' if args.origen else 'localidad_ejecucion',args.municipio),('organismo',args.organismo),('tipo',args.tipo),('cpv',args.cpv),('adjudicatarios',args.adjudicatario),('estado_api',args.estado_api)]:
   if val: q+=' AND instr(norm('+col+'),?)>0'; params.append(norm(val))
  cur=c.execute(q+' ORDER BY id DESC',params); rows=cur.fetchall()
  if args.csv:
   with open(args.csv,'w',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f); w.writerow([d[0] for d in cur.description]); w.writerows(rows)
  else:
   for r in rows: print(f"#{r['id']} | {r['tipo']} | {r['titulo']}\n  {r['organismo']} | {r['lugar_ejecucion'] or '—'} | plazo: {r['plazo'] or '—'}\n  {r['url']}\n")
  if args.detalle and not args.csv:
   for r in rows: print('\n'.join(f'{k}: {r[k] or "—"}' for k in r.keys()),'\n')
  print(f'{len(rows)} resultados',file=sys.stderr)

import time, urllib.request, urllib.error, uuid
API='https://www.simap.ch/api'
EXTRA=['descripcion','adjudicatarios','importes','duracion','json_api','fecha_api','estado_api','error_api','url_api','id_api']
def migrate(c):
 existing={r[1] for r in c.execute('pragma table_info(publicaciones)')}
 for key in EXTRA:
  if key not in existing: c.execute('alter table publicaciones add column '+key+' TEXT')
 for key in ('organismo_api','organismo_id','ciudad_organismo','direccion_organismo','destinatario','fecha_publicacion','tipo_api','subcontratacion','clasificacion'):
  if key not in existing: c.execute('alter table publicaciones add column '+key+' TEXT')
 c.execute('CREATE TABLE IF NOT EXISTS api_archivo (huella TEXT PRIMARY KEY, referencia TEXT, proyecto TEXT, json TEXT, fecha TEXT, url TEXT)')
 c.commit()
def walk(x):
 if isinstance(x,dict):
  yield x
  for v in x.values(): yield from walk(v)
 elif isinstance(x,list):
  for v in x: yield from walk(v)
def dump(x): return json.dumps(x,ensure_ascii=False)
from html.parser import HTMLParser
class Plain(HTMLParser):
 def __init__(self): super().__init__(); self.parts=[]
 def handle_data(self,x): self.parts.append(x)
 def handle_starttag(self,tag,attrs):
  if tag in ('p','br','li','div'): self.parts.append('\n')
def txt(v):
 if isinstance(v,dict): return '\n'.join(dict.fromkeys(txt(x) for x in v.values() if x))
 if not isinstance(v,str): return ''
 p=Plain(); p.feed(v); return ''.join(p.parts).strip()
def extract(data):
 p=data.get('procurement') or {}; base=data.get('base') or {}; dec=data.get('decision') or {}; cpv=[]
 for obj in (p,base):
  for k in ('cpvCode','additionalCpvCodes','cpvCodes','mainCpvCode'):
   for v in walk(obj.get(k)):
    if re.fullmatch(r'\d{8}(?:-\d)?',str(v.get('code',''))): cpv.append(v['code'])
 desc='\n'.join(dict.fromkeys(txt(p.get(k)) for k in ('orderDescription','projectOrderDescription','description') if txt(p.get(k))))
 winners=[]; prices=[]
 if base.get('type') in ('award','direct_award'):
  for w in dec.get('vendors') or []:
   name=txt(w.get('vendorName')); price=w.get('price') or {}
   if name: winners.append(name)
   if isinstance(price,dict) and isinstance(price.get('price'),(int,float)): prices.append({'empresa':name,'precio':price,'nota':w.get('note')})
  r=dec.get('totalPriceRange') or {}
  if r.get('range') is not None: prices.append({'totalPriceRange':r})
 duration={k:p[k] for k in ('contractPeriod','contractDays','canContractBeExtended','canContractBeExtendedNote','options','optionsNote','executionPeriod','executionDays','executionNote') if p.get(k) is not None and (not isinstance(p[k],dict) or any(p[k].values()))}
 if not any(k in duration for k in ('contractPeriod','contractDays','executionPeriod','executionDays','executionNote')): duration={}
 return ('; '.join(dict.fromkeys(cpv)) or None,desc or None,'; '.join(dict.fromkeys(winners)) or None,dump(prices) if prices else None,dump(duration) if duration else None)
def archive(c,data,fecha=None,url=None):
 raw=dump(data); base=data.get('base') or {}; c.execute('INSERT OR IGNORE INTO api_archivo VALUES(?,?,?,?,?,?)',(hashlib.sha256(raw.encode()).hexdigest(),base.get('publicationNumber'),base.get('projectId'),raw,fecha,url))
def apply(c,ref,data,fecha=None,url=None):
 base=data['base']; row=c.execute('select * from publicaciones where id=?',(ref,)).fetchone()
 if not row or not matches(data,ref) or base.get('projectId')!=row['uuid_proyecto']: raise ValueError('Identidad no coincide')
 info=data.get('project-info') or {}; office=info.get('procOfficeAddress') or {}; recipient=info.get('procurementRecipientAddress') or {}; canton=office.get('cantonId'); canton=canton if canton in CANTONS else None
 cpv,desc,winners,prices,duration=extract(data)
 c.execute("""UPDATE publicaciones SET cpv=?,descripcion=?,adjudicatarios=?,importes=?,duracion=?,json_api=?,fecha_api=?,estado_api='ok',error_api=NULL,url_api=?,id_api=?,organismo_api=?,organismo_id=?,ciudad_organismo=?,direccion_organismo=?,destinatario=?,fecha_publicacion=?,tipo_api=?,subcontratacion=?,canton_organismo=coalesce(?,canton_organismo),fundamento_origen=case when ? is not null then 'API: dirección del comprador' else fundamento_origen end WHERE id=?""",(cpv,desc,winners,prices,duration,dump(data),fecha or datetime.now().astimezone().isoformat(),url,base.get('id'),txt(office.get('name')) or None,base.get('procOfficeId'),txt(office.get('city')) or None,dump(office),dump(recipient),base.get('publicationDate'),base.get('type'),(data.get('terms') or {}).get('subContractorAllowed'),canton,canton,ref))
def get_json(path,pause):
 time.sleep(max(1,pause)); req=urllib.request.Request(API+path,headers={'Accept':'application/json','User-Agent':'SIMAP-local-research/3.0'})
 with urllib.request.build_opener(NoRedirect()).open(req,timeout=30) as resp:
  if not resp.geturl().startswith(API+'/'): raise ValueError('Redireccion fuera de API')
  raw=resp.read(20_000_001)
  if len(raw)>20_000_000: raise ValueError('Respuesta demasiado grande')
 return json.loads(raw)
def candidates(data):
 for o in walk(data):
  for k in ('publicationId','currentPublicationId','latestPublicationId','newestPublicationId','referencingPubId'):
   if isinstance(o.get(k),str):
    try: yield str(uuid.UUID(o[k]))
    except ValueError: pass
  if ('publicationNumber' in o or 'pubType' in o) and isinstance(o.get('id'),str):
   try: yield str(uuid.UUID(o['id']))
   except ValueError: pass
def matches(data,ref): return str((data.get('base') or {}).get('publicationNumber','')).strip().lstrip('#')==ref
def enrich(c,ids,limit,pause,force,retry):
 if limit<0 or pause<1: raise SystemExit('Limite >= 0; pausa >= 1 segundo')
 q='select * from publicaciones where 1=1'; args=[]
 if ids: q+=' and id in ('+','.join('?' for _ in ids)+')'; args+=ids
 if not force: q+=" and (estado_api is null"+(" or estado_api='error'" if retry else '')+")"
 q+=' order by id'; rows=c.execute(q,args).fetchall(); rows=rows[:limit] if limit else rows
 errors=0; headers={}; histories={}
 for r in rows:
  try:
   project=str(uuid.UUID(r['uuid_proyecto'])); lot=str(uuid.UUID(r['uuid_lote'])) if r['uuid_lote'] else None
   if project not in headers: headers[project]=get_json('/publications/v2/project/'+project+'/project-header',pause)
   candidates_all=list(dict.fromkeys(candidates(headers[project]))); found=None
   for pid in candidates_all:
    key=(pid,lot)
    if key not in histories:
     try: histories[key]=get_json('/publications/v1/publication/'+pid+'/past-publications'+('?lotId='+lot if lot else ''),pause)
     except urllib.error.HTTPError as exc:
      if exc.code not in (400,404): raise
      histories[key]=[]
    queue=list(dict.fromkeys([pid]+list(candidates(histories[key])))); seen=set()
    for cid in queue:
     if cid in seen: continue
     seen.add(cid)
     path='/publications/v1/project/'+project+'/publication-details/'+cid
     try: data=get_json(path,pause)
     except urllib.error.HTTPError as exc:
      if exc.code in (400,404): continue
      raise
     queue.extend(x for x in candidates(data) if x not in seen and x not in queue)
     with c: archive(c,data,datetime.now().astimezone().isoformat(),API+path)
     if matches(data,r['id']) and data['base'].get('projectId')==project: found=(cid,path,data); break
    if found: break
   if not found: raise ValueError('No se pudo verificar la referencia exacta; no se asignan datos de otra publicacion')
   cid,path,data=found
   with c: apply(c,r['id'],data,url=API+path)
   print(r['id'],'API ok',flush=True)
  except Exception as exc:
   errors+=1
   with c: c.execute("update publicaciones set estado_api='error',error_api=? where id=?",(str(exc),r['id']))
   print(r['id'],str(exc),file=sys.stderr,flush=True)
   if isinstance(exc,urllib.error.HTTPError) and exc.code in (401,403,429,503): break
 return int(bool(errors))

def repair(c):
 with c:
  rows=c.execute('select * from publicaciones where json_api is not null').fetchall()
  for r in rows: archive(c,json.loads(r['json_api']),r['fecha_api'],r['url_api'])
  for r in rows:
   d=json.loads(r['json_api'])
   if not matches(d,r['id']) or d['base'].get('projectId')!=r['uuid_proyecto']:
    c.execute("UPDATE publicaciones SET cpv=NULL,descripcion=NULL,adjudicatarios=NULL,importes=NULL,duracion=NULL,json_api=NULL,fecha_api=NULL,url_api=NULL,id_api=NULL,estado_api='error',error_api='Referencia incorrecta; JSON conservado en api_archivo' WHERE id=?",(r['id'],))
  for r in c.execute('select * from api_archivo order by fecha').fetchall():
   target=c.execute('select uuid_proyecto from publicaciones where id=?',(r['referencia'],)).fetchone()
   if target and target[0]==r['proyecto']: apply(c,r['referencia'],json.loads(r['json']),r['fecha'],r['url'])
 print('Reprocesamiento terminado; JSON originales conservados.')
 return local_command(c,'auditoria')
GROUPS={'legacy':r'legacy|altsystem|modernis|ablösung|vb6|visual basic|\bvba\b|microsoft access','migracion':r'migrat|migraz|umstellung','soberania':r'open.source|libreoffice|opendesk|souverän|souverain|software libre','desarrollo':r'softwareentwicklung|fachapplikation|fachanwendung|individualsoftware|développement logiciel|\.net\b|sql server|postgresql','seguridad':r'cyber|informationssicherheit|datenschutz|sécurité informatique','ia':r'künstliche intelligenz|artificial intelligence|intelligence artificielle|automatisierung|\brag\b'}
def local_command(c,cmd):
 if cmd in ('reparar','reprocesar'): return repair(c)
 if cmd=='auditoria':
  print('Integridad:',c.execute('pragma integrity_check').fetchone()[0]); print('Referencias incorrectas:',sum(not matches(json.loads(r[1]),r[0]) for r in c.execute('select id,json_api from publicaciones where json_api is not null')))
  for k in ('cpv','descripcion','adjudicatarios','importes','duracion','json_api','organismo_api','canton_organismo'): print(k,c.execute('select count(*) from publicaciones where nullif(trim('+k+"),'') is not null").fetchone()[0])
 elif cmd=='errores':
  for r in c.execute("select id,tipo,error_api from publicaciones where estado_api='error'"): print(*r,sep=' | ')
 elif cmd=='organismos':
  for r in c.execute("select coalesce(organismo_id,organismo),min(coalesce(organismo_api,organismo)),count(distinct proyecto) n from publicaciones group by 1 order by n desc"): print(*r,sep=' | ')
 elif cmd=='empresas':
  from collections import defaultdict
  firms=defaultdict(set); names={}
  for r in c.execute("select proyecto,json_api from publicaciones where estado_api='ok' and tipo_api in ('award','direct_award')"):
   for w in (json.loads(r[1]).get('decision') or {}).get('vendors') or []:
    name=txt(w.get('vendorName')); key=w.get('vendorId') or norm(name)
    if name: firms[key].add(r[0]); names[key]=name
  for k,v in sorted(firms.items(),key=lambda x:-len(x[1])): print(names[k],len(v),sep=' | ')
 elif cmd=='clasificar':
  with c:
   for r in c.execute('select id,titulo,descripcion from publicaciones').fetchall():
    tags=[k for k,v in GROUPS.items() if re.search(v,(r[1] or '')+' '+(r[2] or ''),re.I)]; c.execute('update publicaciones set clasificacion=? where id=?',('; '.join(tags),r[0]))
  print('Clasificación heurística terminada')
 elif cmd=='oportunidades':
  local_command(c,'clasificar')
  for r in c.execute("select id,titulo,plazo,clasificacion,url from publicaciones where tipo like '%Ausschreibung%' and plazo>=datetime('now') and clasificacion<>'' order by plazo"): print(*r,sep=' | ')
 elif cmd=='renovaciones':
  for r in c.execute("select id,titulo,duracion from publicaciones where duracion is not null"): print(*r,sep=' | ')
 elif cmd=='mercado':
  for r in c.execute('select tipo,count(*),count(distinct proyecto) from publicaciones group by tipo'): print(*r,sep=' | ')
 elif cmd=='informe':
  for name in ('auditoria','mercado','organismos','empresas','oportunidades'): print('===',name,'==='); local_command(c,name)
 return 0


# Análisis local, sin peticiones web.
TECH={
 'office_legacy':r'\b(?:vb6|visual basic(?: 6(?:\.0)?)?|vba|microsoft access|ms access|access datenbank|accdb|mdb|xlsm|docm|excel makro|word makro|office 20(?:03|07|10|13|16|19)|libreoffice|opendesk)\b',
 'dotnet':r'(?<!\w)\.net\b|\b(?:asp\.net|vb\.net|webforms|wcf|sql server|winforms|c#|dotnet)\b',
 'legacy':r'altsystem|altanwendung|ablösung|abloesung|modernisier|modernisation|obsolescen|bestandssystem|end.of.life|legacy|replatform|refactor|applicazioni legacy|système existant|systeme existant',
 'migration':r'migrat|migraz|datenübernahme|datenuebernahme|portierung|umstellung|reprise des données',
 'office':r'microsoft office|microsoft 365|\bm365\b|office 365|sharepoint|excel|libreoffice|openoffice|bureautique',
 'app':r'fachapplikation|fachanwendung|individualsoftware|softwareentwicklung|application métier|application metier|développement logiciel|applikationsentwicklung|anwendungsentwicklung',
 'open':r'open.source|souverän|souverain|libreoffice|opendesk|offene standards|logiciel libre',
 'dependency':r'herstellerabhängig|anbieterwechsel|vendor.lock.in|wechselkosten|systemwissen|quellcode|source code|proprietär|propriétaire|spezifische fach'}
def verified(r):
 try:
  d=json.loads(r['json_api'] or '{}'); return d if matches(d,r['id']) and d['base'].get('projectId')==r['uuid_proyecto'] else {}
 except (ValueError,TypeError,KeyError): return {}
def technical(r,d):
 fields={'titulo':r['titulo'] or ''}
 for section,keys in {'procurement':('orderDescription','projectOrderDescription','executionNote','optionsNote','canContractBeExtendedNote'),'decision':('awardDecisionJustification','awardDecisionNote','totalPriceSelectionNote'),'terms':tuple(k for k in (d.get('terms') or {}) if k not in ('termsOfBusiness','remediesNotice')),'criteria':()}.items():
  obj=d.get(section) or {}
  if isinstance(obj,dict):
   for k in keys:
    v=txt(obj.get(k));
    if v: fields[section+'.'+k]=v
 for section in ('lots','criteria'):
  for obj in walk(d.get(section)):
   for k,v in obj.items():
    if k in ('description','orderDescription','title','name','criterionDescription','note') and txt(v): fields[section+'.'+k+'#'+str(len(fields))]=txt(v)
 hits=[]
 for field,value in fields.items():
  for tag,pattern in TECH.items():
   m=re.search(pattern,value,re.I)
   if m: hits.append((tag,field,' '.join(value[max(0,m.start()-95):m.end()+130].split())))
 return hits

def advanced(c,a):
 import csv, collections, hashlib
 rows=list(c.execute('select * from publicaciones order by fecha_publicacion,id'))
 if a.canton: rows=[r for r in rows if (r['canton_organismo'] or '').upper()==a.canton.upper()]
 if a.id:
  seeds=[r for r in rows if r['id']==a.id or r['proyecto']==a.id or r['uuid_proyecto']==a.id]
  if not seeds: raise SystemExit('Referencia no encontrada')
  projects={r['uuid_proyecto'] for r in seeds}; rows=[r for r in rows if r['uuid_proyecto'] in projects]
 def emit(header,items):
  items=list(items); items=items[:a.limite] if a.limite>0 else items
  if a.csv:
   with open(a.csv,'w',encoding='utf-8',newline='') as f: w=csv.writer(f);w.writerow(header);w.writerows(items)
  else:
   print(' | '.join(header));
   for item in items: print(' | '.join(str(x or '').replace('\n',' ') for x in item))
 if a.cmd=='evidencias':
  if not a.id or not a.carpeta: raise SystemExit('Usa --id REFERENCIA --carpeta DIRECTORIO')
  import subprocess
  root=Path(a.carpeta); out=[]
  for f in sorted(root.rglob('*')):
   if not f.is_file(): continue
   try:
    if f.suffix.lower() in ('.txt','.md','.csv'): content=f.read_text(errors='replace')
    elif f.suffix.lower()=='.pdf': content=subprocess.run(['pdftotext','-layout',str(f),'-'],capture_output=True,check=True,timeout=90).stdout.decode(errors='replace')
    elif f.suffix.lower()=='.xls':
     try: import xlrd
     except ImportError: raise RuntimeError('Formato XLS antiguo: instala xlrd con python -m pip install xlrd')
     book=xlrd.open_workbook(str(f),on_demand=True)
     try: content='\n'.join(' '.join(str(v) for v in sh.row_values(i)) for sh in book.sheets() for i in range(sh.nrows))
     finally: book.release_resources()
    elif f.suffix.lower() in ('.docx','.docm','.xlsx','.xlsm','.pptx','.pptm','.odt','.ods'):
     import xml.etree.ElementTree as ET
     with zipfile.ZipFile(f) as z: content='\n'.join(' '.join(ET.fromstring(z.read(n)).itertext()) for n in z.namelist() if n.endswith('.xml') and (n.startswith(('word/','xl/','ppt/')) or n=='content.xml'))
    else: continue
    for tag,pat in TECH.items():
     for m in list(re.finditer(pat,content,re.I))[:20]: out.append((a.id,str(f),tag,' '.join(content[max(0,m.start()-100):m.end()+130].split())))
   except Exception as e: print(str(f)+': '+str(e),file=sys.stderr)
  emit(('referencia_declarada','archivo','tema','fragmento'),out);return 0
 out=[]; counts=collections.defaultdict(set); names={}
 for r in rows:
  d=verified(r); project=r['uuid_proyecto'] or r['proyecto']; office=(d.get('project-info') or {}).get('procOfficeAddress') or {}; dec=d.get('decision') or {}; hits=technical(r,d) if a.cmd in ('investigar','documentos','colaboradores','exportar') else []; tags={h[0] for h in hits}
  score=sum({'office_legacy':10,'dotnet':6,'legacy':4,'migration':3,'office':3,'app':2,'open':3,'dependency':2}[t] for t in tags)
  if a.cmd=='investigar' and hits:
   for tag,field,fragment in hits: out.append((score,r['id'],r['titulo'],r['canton_organismo'],tag,field,fragment,r['url']))
  if a.cmd=='documentos' and d.get('hasProjectDocuments') is True: out.append((score,r['id'],r['titulo'],r['canton_organismo'],r['url'],'; '.join(sorted(tags))))
  if a.cmd=='historial': out.append((project,r['id'],r['fecha_publicacion'],r['tipo_api'] or r['tipo'],r['titulo'],r['plazo'],r['url']))
  if a.cmd=='cpv':
   for code in (r['cpv'] or '').split('; '):
    if d and code: counts[code].add(project)
  if a.cmd=='contactos' and office: out.append((r['id'],txt(office.get('name')),office.get('cantonId'),txt(office.get('city')),office.get('email'),office.get('phone'),txt(office.get('url'))))
  if a.cmd in ('importes','colaboradores') and d.get('base',{}).get('type') in ('award','direct_award'):
   for v in dec.get('vendors') or []:
    name=txt(v.get('vendorName')); price=v.get('price') or {}; key=v.get('vendorId') or norm(name)
    if a.cmd=='importes': out.append((project,r['id'],r['uuid_lote'],name,price.get('price'),price.get('currency'),price.get('vatType'),dec.get('awardDecisionDate'),r['tipo_api']))
    elif name and score: counts[key].add(project);names[key]=name
  if a.cmd=='exportar': out.append((r['id'],project,r['titulo'],r['tipo_api'],r['canton_organismo'],r['descripcion'],r['adjudicatarios'],r['url'],score))
 if a.cmd in ('investigar','documentos'): out.sort(key=lambda x:-x[0])
 if a.cmd in ('cpv','colaboradores'): out=[(names.get(k,k),len(v)) for k,v in sorted(counts.items(),key=lambda x:-len(x[1]))]
 headers={'investigar':'puntos referencia titulo canton tema campo evidencia url','documentos':'puntos referencia titulo canton url temas','historial':'proyecto referencia fecha tipo titulo plazo url','cpv':'cpv proyectos','contactos':'referencia organismo canton ciudad email telefono web','importes':'proyecto referencia lote empresa importe moneda iva fecha tipo','colaboradores':'empresa proyectos_con_indicios','exportar':'referencia proyecto titulo tipo canton descripcion empresa url puntos'}
 emit(headers[a.cmd].split(),out); return 0
# 3.3.0: consultas de solo lectura y cliente OAuth nativo opcional.
import os, stat, secrets, math, contextlib, subprocess
from urllib.parse import urlencode, urlsplit

SIMAP_HOSTS = {'produccion': 'https://www.simap.ch', 'pruebas': 'https://int.simap.ch'}
OIDC_PATH = '/auth/realms/simap/protocol/openid-connect'
SESSION_DIR = Path.home() / '.config' / 'simap'
SESSION_FILE = SESSION_DIR / 'simapsesion.json'
DEFAULT_REDIRECT_URI = 'http://127.0.0.1:8790/callback'

def add_access_commands(sub):
    p = sub.add_parser('diagnostico-api', help='Prueba un endpoint público, sin modificar SQLite')
    p.add_argument('--id', required=True)
    p = sub.add_parser('login', help='OAuth2 PKCE con cliente público aprobado y login manual')
    p.add_argument('--client-id', required=True)
    p.add_argument('--redirect-uri', default=DEFAULT_REDIRECT_URI, help='URI loopback aprobada por SIMAP (predeterminada: %(default)s)')
    p.add_argument('--entorno', choices=SIMAP_HOSTS, default='produccion')
    p = sub.add_parser('sesion', help='Estado local del token, sin mostrar secretos')
    sub.add_parser('logout', help='Borra la sesión local; no cierra la sesión web')
    p = sub.add_parser('comparar', help='Compara ficha pública y autenticada, solo lectura')
    p.add_argument('--id', required=True)
    p = sub.add_parser('permisos', help='Explica permisos y estado local; no deduce rol de proveedor')
    p = sub.add_parser('fuentes', help='Fuentes de pliegos SIMAP y externas, desde JSON o HTML local')
    p.add_argument('--id')
    p.add_argument('--canton')
    p.add_argument('--externas', action='store_true')
    p.add_argument('--html', nargs='+')
    p.add_argument('--csv')
    p = sub.add_parser('busquedas', help='Genera consultas específicas sin ejecutar búsquedas')
    p.add_argument('--id', required=True)
    p.add_argument('--tecnologia', default='')
    p.add_argument('--csv')

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def secure_json(url, token=None, form=None):
    """Solo HTTPS oficial, sin redirecciones ni volcado de cuerpos de error."""
    u = urlsplit(url)
    if u.scheme != 'https' or u.netloc not in ('www.simap.ch', 'int.simap.ch'):
        raise ValueError('Host no autorizado')
    if not u.path.startswith(('/api/', OIDC_PATH+'/')):
        raise ValueError('Ruta no autorizada')
    headers = {'Accept':'application/json','User-Agent':'SIMAP-local-research/'+VERSION}
    body = None
    if token:
        headers['Authorization'] = 'Bearer '+token
    if form is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
        body = urlencode(form).encode()
    opener = urllib.request.build_opener(NoRedirect())
    try:
        with opener.open(urllib.request.Request(url, data=body, headers=headers), timeout=30) as resp:
            raw = resp.read(20_000_001)
            if len(raw)>20_000_000: raise ValueError('Respuesta excesiva')
            data = json.loads(raw)
            if not isinstance(data, dict): raise ValueError('Se esperaba un objeto JSON')
            return data
    except urllib.error.HTTPError as ex:
        # No imprimir cuerpos, Location, headers ni datos de autenticación.
        raise RuntimeError('HTTP '+str(ex.code)) from None
    except urllib.error.URLError as ex:
        raise RuntimeError('Error de conexión: '+type(ex.reason).__name__) from None
    except (TimeoutError, json.JSONDecodeError) as ex:
        raise RuntimeError('Respuesta inválida o timeout: '+type(ex).__name__) from None

def private_dir(create=False):
    if create:
        SESSION_DIR.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=SESSION_DIR.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise ValueError('Directorio de sesión no privado; use HOME privado de Termux y chmod 700')
    if any(str(SESSION_DIR.resolve()).startswith(p) for p in ('/sdcard/','/storage/','/mnt/media_rw/')):
        raise ValueError('No se guardan tokens en almacenamiento compartido')
    return SESSION_DIR

def save_session(data):
    private_dir(True)
    import tempfile
    fd, name = tempfile.mkstemp(prefix='.sesion-',dir=SESSION_DIR)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(data,f); f.flush(); os.fsync(f.fileno())
        os.replace(name,SESSION_FILE)
    finally:
        if os.path.exists(name): os.unlink(name)

def read_session(valid=True):
    private_dir()
    fd=os.open(SESSION_FILE,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'r',encoding='utf-8') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
            raise ValueError('Archivo de sesión no privado')
        if st.st_size>65536: raise ValueError('Archivo de sesión demasiado grande')
        data=json.load(f)
    if valid and data['expires_at']<=time.time()+30:
        raise ValueError('Token caducado o próximo a caducar. Ejecuta login de nuevo.')
    if data.get('host') not in SIMAP_HOSTS.values() or not isinstance(data.get('access_token'),str):
        raise ValueError('Sesión inválida')
    return data

def oauth_parameters(client_id, redirect):
    u=urlsplit(redirect)
    if u.scheme!='http' or u.hostname!='127.0.0.1' or not u.port or u.username or u.password or u.query or u.fragment or not u.path or u.path=='/':
        raise ValueError('Se requiere una URI loopback aprobada, p.ej. '+DEFAULT_REDIRECT_URI)
    verifier=secrets.token_urlsafe(64); state=secrets.token_urlsafe(32)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    params={'response_type':'code','client_id':client_id,'redirect_uri':redirect,
            'code_challenge':challenge,'code_challenge_method':'S256','scope':'openid profile','state':state}
    return verifier, state, params

def oauth_callback(path, redirect, state):
    u=urlsplit(path); q=parse_qs(u.query)
    if u.path!=urlsplit(redirect).path or len(q.get('state',[]))!=1 or not secrets.compare_digest(q['state'][0],state):
        return None
    if 'error' in q: raise ValueError('Autorización denegada por SIMAP')
    return q['code'][0] if len(q.get('code',[]))==1 and q['code'][0] else None

def login_oauth(a):
    from http.server import HTTPServer,BaseHTTPRequestHandler
    verifier,state,params=oauth_parameters(a.client_id,a.redirect_uri)
    u=urlsplit(a.redirect_uri); host=SIMAP_HOSTS[a.entorno]
    private_dir(True)
    result={}
    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            try: code=oauth_callback(self.path,a.redirect_uri,state)
            except ValueError:
                result['denied']=True; code=None
            if code: result['code']=code
            self.send_response(200 if code else 400)
            self.send_header('Content-Type','text/plain; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            self.wfile.write(('Autorización recibida. Vuelve a Termux.' if code else 'Solicitud no válida o denegada.').encode())
    with HTTPServer(('127.0.0.1',u.port),Callback) as server:
        server.timeout=1
        url=host+OIDC_PATH+'/auth?'+urlencode(params)
        print('Inicia sesión SOLO en SIMAP, incluyendo 2FA si lo solicita.')
        print('Si Firefox no se abre, abre esta URL en el mismo dispositivo:',url,sep='\n',flush=True)
        import shutil,webbrowser
        if shutil.which('termux-open-url'):
            subprocess.run(['termux-open-url',url],check=False)
        elif os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'):
            webbrowser.open(url)
        deadline=time.monotonic()+300
        while not result and time.monotonic()<deadline: server.handle_request()
    if not result.get('code'): raise ValueError('No se recibió una autorización válida en 5 minutos')
    token_data=secure_json(host+OIDC_PATH+'/token',form={'grant_type':'authorization_code',
        'client_id':a.client_id,'redirect_uri':a.redirect_uri,'code':result['code'],'code_verifier':verifier})
    token=token_data.get('access_token'); expiry=float(token_data.get('expires_in',0))
    if not isinstance(token,str) or not token or token_data.get('token_type','').lower()!='bearer' or not math.isfinite(expiry) or expiry<=0:
        raise ValueError('SIMAP no devolvió un token Bearer utilizable')
    # No guardar contraseña, ID token ni refresh token. Reautenticar tras caducidad.
    save_session({'host':host,'client_id':a.client_id,'access_token':token,'expires_at':time.time()+expiry})
    print('Sesión OAuth local guardada. No acredita rol de proveedor.')
    return 0

def readonly_db(path):
    c=sqlite3.connect(Path(path).expanduser().resolve().as_uri()+'?mode=ro',uri=True)
    c.row_factory=sqlite3.Row
    return c

def source_rows(c, ref=None, canton=None):
    q='SELECT * FROM publicaciones WHERE 1=1'; p=[]
    if ref:
        q+=' AND (id=? OR proyecto=? OR uuid_proyecto=? OR proyecto=(SELECT proyecto FROM publicaciones WHERE id=?))'
        p.extend([ref]*4)
    if canton: q+=' AND canton_organismo=?';p.append(canton.upper())
    return c.execute(q+' ORDER BY proyecto,id',p)

def exact_api_detail(c, ref):
    r=c.execute('SELECT * FROM publicaciones WHERE id=?',(ref,)).fetchone()
    if r is None: raise ValueError('Referencia no encontrada en SQLite')
    d=verified(r)
    if not d: raise ValueError('Usa una referencia con JSON ya verificado para esta prueba')
    path='/api/publications/v1/project/'+str(uuid.UUID(r['uuid_proyecto']))+'/publication-details/'+str(uuid.UUID(d['base']['id']))
    return r,path

def assert_identity(data,row):
    if not matches(data,row['id']) or data['base'].get('projectId')!=row['uuid_proyecto']:
        raise ValueError('Respuesta recibida pero referencia/proyecto no coincide')

def fields_shape(d,prefix=''):
    keys=set()
    if isinstance(d,dict):
        for k,v in d.items():
            path=prefix+'.'+k if prefix else k
            keys.add(path); keys.update(fields_shape(v,path))
    elif isinstance(d,list):
        for v in d: keys.update(fields_shape(v,prefix+'[]'))
    return keys

def compare_api(c,a):
    r,path=exact_api_detail(c,a.id)
    data=secure_json(SIMAP_HOSTS['produccion']+path)
    assert_identity(data,r)
    print('Público: HTTP correcto, identidad verificada:',r['id'])
    if a.cmd=='diagnostico-api':
        print('hasProjectDocuments:',data.get('hasProjectDocuments'))
        print('Fuente:',(data.get('project-info') or {}).get('documentsSourceType'))
        return 0
    session=read_session()
    if session['host']!=SIMAP_HOSTS['produccion']:
        raise ValueError('La base corresponde a producción, no se enviará un token de pruebas')
    other=secure_json(session['host']+path,token=session['access_token'])
    assert_identity(other,r)
    print('Autenticado: identidad verificada. Comparación de estructura; no muestra valores.')
    first=fields_shape(data); second=fields_shape(other)
    for k in sorted(second-first): print('Solo autenticado:',k)
    for k in sorted(first-second): print('Solo público:',k)
    if first==second: print('Mismas claves. Esto no prueba que los valores sean iguales ni que los pliegos sean accesibles.')
    return 0

# Extraer únicamente fuentes explícitas de documentación publicadas en SIMAP.
def json_sources(r):
    d=verified(r)
    if not d: return
    info=d.get('project-info') or {}
    kind=info.get('documentsSourceType')
    base=(r['id'],r['proyecto'],r['titulo'],r['canton_organismo'] or '')
    if d.get('hasProjectDocuments') is True or kind=='documents_source_simap':
        yield base+('SIMAP', 'project-info.documentsSourceType / hasProjectDocuments',r['url'] or '')
    for k,label in [('documentsSourceUrl','WEB_DOCUMENTOS'),('documentsSourceEmail','EMAIL_DOCUMENTOS'),('documentsSourceNote','NOTA_DOCUMENTOS')]:
        v=txt(info.get(k))
        if v: yield base+(label,'project-info.'+k,v)
    for v in (info.get('offerDigitalExternalPlatformUrl'),):
        if txt(v): yield base+('WEB_OFERTAS','project-info.offerDigitalExternalPlatformUrl',txt(v))
    for qa in (d.get('dates') or {}).get('qnas') or []:
        if txt(qa.get('externalLink')): yield base+('WEB_PREGUNTAS','dates.qnas.externalLink',txt(qa['externalLink']))
    if txt((d.get('ted') or {}).get('url')):
        yield base+('TED','ted.url',txt(d['ted']['url']))

class SourceHTML(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.skip=0; self.tokens=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','svg'): self.skip+=1
    def handle_endtag(self,tag):
        if tag in ('script','style','svg'): self.skip=max(0,self.skip-1)
    def handle_data(self,value):
        if not self.skip and value.strip(): self.tokens.append(value.strip())

def html_sources(path):
    src=SourceHTML(); src.feed(Path(path).read_text(encoding='utf-8',errors='replace'))
    tokens=src.tokens
    # Require explicit publication numbers; never attach arbitrary HTML to a different project.
    refs=[x.lstrip('#') for x in tokens if re.fullmatch(r'#\d+-\d+',x)]
    if not refs: return
    ref=refs[0]; project=ref.split('-')[0]; base=(ref,project,Path(path).name,'')
    labels={'bezugsquelle fur ausschreibungsunterlagen':'WEB_DOCUMENTOS',
            'source of tender documentation':'WEB_DOCUMENTOS','source for tender documentation':'WEB_DOCUMENTOS',
            'source des documents d’appel d’offres':'WEB_DOCUMENTOS'}
    for i,t in enumerate(tokens):
        if norm(t) not in labels: continue
        for v in tokens[i+1:i+5]:
            if re.match(r'^(https?://|www\.)[^\s]+$',v):
                yield base+(labels[norm(t)],'HTML: '+t,v if not v.startswith('www.') else 'https://'+v)
                break

def emit_rows(header,rows,filename):
    rows=list(dict.fromkeys(rows))
    if filename:
        with open(filename,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(header);w.writerows(rows)
    else:
        print(' | '.join(header))
        for r in rows: print(' | '.join(str(x or '').replace('\n',' ') for x in r))
    print(str(len(rows))+' filas',file=sys.stderr)

def source_command(a):
    rows=[]
    if a.html:
        if a.canton: raise ValueError('--canton solo se admite para fuentes SQLite')
        for p in a.html: rows.extend(html_sources(p))
        if a.id: rows=[r for r in rows if r[0]==a.id or r[1]==a.id]
    else:
        with contextlib.closing(readonly_db(a.db)) as c:
            for r in source_rows(c,a.id,a.canton):
                rows.extend(json_sources(r))
    if a.externas: rows=[r for r in rows if r[4] in ('WEB_DOCUMENTOS','EMAIL_DOCUMENTOS','NOTA_DOCUMENTOS')]
    emit_rows(('referencia','proyecto','titulo_o_archivo','canton','clase','campo','fuente'),rows,a.csv)
    return 0

def query_items(c,ref,technology):
    r=c.execute('SELECT * FROM publicaciones WHERE id=?',(ref,)).fetchone()
    if r is None: raise ValueError('Usa la referencia completa de publicación')
    q=lambda x:'"'+str(x or '').replace('"',' ').replace('\n',' ').strip()+'"'
    org=q((r['organismo_api'] or r['organismo'] or '').split('\n')[0])
    title=q(r['titulo']); tech=q(technology) if technology else ''
    items=[('referencia',q(r['id'])),('pliego',title+' Pflichtenheft filetype:pdf'),
           ('sistema_actual',org+' '+tech+' Altanwendungen'),('inventario',org+' '+tech+' Applikationsinventar'),
           ('presupuesto',org+' '+tech+' Informatik Kredit filetype:pdf'),
           ('fin_soporte',org+' '+tech+' Ablösung'),('archivo_SIMAP',title+' site:archive.simap.ch')]
    return [(k,' '.join(v.split())) for k,v in items]

def web_queries(c,a):
    items=query_items(c,a.id,a.tecnologia)
    emit_rows(('objetivo','consulta','url_busqueda'),[(k,v,'https://www.google.com/search?'+urlencode({'q':v})) for k,v in items],a.csv)
    return 0

def access_command(a):
    try:
        if a.cmd=='login': return login_oauth(a)
        if a.cmd=='logout':
            try: private_dir(); SESSION_FILE.unlink(missing_ok=True)
            except FileNotFoundError: pass
            print('Sesión LOCAL eliminada. Para cerrar la sesión web, usa Logout en el navegador.')
            return 0
        if a.cmd in ('sesion','permisos'):
            if a.cmd=='permisos': print('Público: publicaciones. Documentos protegidos: rol autorizado y 2FA. No se verifican roles con este comando.')
            try:
                d=read_session(valid=False)
                print('Entorno:',d['host'],'| Caduca:',datetime.fromtimestamp(d['expires_at']).astimezone().isoformat(),
                      '| Estado local:', 'vigente' if d['expires_at']>time.time()+30 else 'caducado')
            except FileNotFoundError: print('No hay sesión OAuth local.')
            return 0
        if a.cmd=='fuentes': return source_command(a)
        with contextlib.closing(readonly_db(a.db)) as c:
            if a.cmd=='busquedas': return web_queries(c,a)
            return compare_api(c,a)
    except (ValueError,RuntimeError,OSError,sqlite3.Error,KeyError,TypeError) as e:
        print('ERROR:',str(e),file=sys.stderr); return 1

# 3.4.0: fuentes federales y evidencia de buscadores, sin mezclar con registros SIMAP.
import io
from datetime import date

BKB_HEADER=('departement','verwaltungseinheit','lieferant','postleitzahl','ort',
            'beschaffungsgegenstand','vergabeverfahren','vertragsbeginn','vertragsende','auftragsvolumen')
BKB_COLS=('archivo','sha256','hoja','fila','edicion','clase','departamento','organismo','empresa',
          'codigo_postal_empresa','localidad_empresa','objeto','procedimiento','inicio','fin',
          'importe_chf_iva','importe_anterior_chf_iva','republicacion_chf_iva','it','software_servicios')
BKB_SCHEMA="""CREATE TABLE IF NOT EXISTS bkb_contratos (
 archivo TEXT NOT NULL, sha256 TEXT NOT NULL, hoja TEXT NOT NULL, fila INTEGER NOT NULL,
 edicion INTEGER NOT NULL, clase TEXT NOT NULL, departamento TEXT, organismo TEXT, empresa TEXT,
 codigo_postal_empresa TEXT, localidad_empresa TEXT, objeto TEXT, procedimiento TEXT,
 inicio TEXT, fin TEXT, importe_chf_iva TEXT, importe_anterior_chf_iva TEXT, republicacion_chf_iva TEXT,
 it INTEGER NOT NULL, software_servicios INTEGER NOT NULL, PRIMARY KEY(sha256,hoja,fila));
 CREATE INDEX IF NOT EXISTS bkb_edicion ON bkb_contratos(edicion,clase);
 CREATE INDEX IF NOT EXISTS bkb_empresa ON bkb_contratos(empresa);
 CREATE TABLE IF NOT EXISTS pistas_web (
 referencia TEXT NOT NULL, busqueda TEXT NOT NULL, fecha_busqueda TEXT NOT NULL, duck_id INTEGER NOT NULL,
 estado TEXT, pais TEXT, motor TEXT, orden INTEGER, titulo TEXT, url TEXT NOT NULL, extracto TEXT,
 PRIMARY KEY(referencia,busqueda,fecha_busqueda,duck_id,url));"""

def add_market_commands(sub):
    p=sub.add_parser('importar-bkb',help='Importar Excel federales 50.000 CHF, sin mezclar con SIMAP')
    p.add_argument('archivos',nargs='*');p.add_argument('--carpeta',default=str(Path(__file__).resolve().parent))
    p.add_argument('--ano',type=int,help='Edición del informe cuando no figura en el archivo; solo un XLSX')
    p=sub.add_parser('bkb-estadisticas',help='Filas por edición y clase, no suma importes')
    for cmd in ('bkb','bkb-empresas'):
        p=sub.add_parser(cmd,help='Consultar registros federales; las republicaciones se excluyen por defecto')
        p.add_argument('palabras',nargs='*');p.add_argument('--ano',type=int)
        p.add_argument('--empresa');p.add_argument('--organismo')
        p.add_argument('--it',action='store_true');p.add_argument('--software',action='store_true')
        p.add_argument('--revisiones',action='store_true',help='Solo republicaciones de importes')
        p.add_argument('--fin-desde');p.add_argument('--fin-hasta')
        p.add_argument('--csv');p.add_argument('--limite',type=int,default=0)
    p=sub.add_parser('cruzar-bkb',help='Buscar coincidencias exactas de nombre de adjudicatario en BKB, no de contrato')
    p.add_argument('--id',required=True);p.add_argument('--ano',type=int)
    p.add_argument('--it',action='store_true');p.add_argument('--csv');p.add_argument('--limite',type=int,default=0)
    p=sub.add_parser('duck-importar',help='Vincular una búsqueda concreta de Duck a una referencia (pistas no verificadas)')
    p.add_argument('--id',required=True);p.add_argument('--duck-db',required=True)
    p.add_argument('--busqueda',type=int,required=True)
    p=sub.add_parser('duck-buscar',help='Ejecutar duck.py (solo DuckDuckGo) y vincular resultado identificado')
    p.add_argument('--id',required=True);p.add_argument('--duck',required=True)
    p.add_argument('--consulta');p.add_argument('--tecnologia',default='')
    p.add_argument('--objetivo',choices=['referencia','pliego','sistema_actual','inventario','presupuesto','fin_soporte','archivo_SIMAP'],default='referencia')
    p.add_argument('--pais',choices=['ch','ch-fr'],default='ch')
    p.add_argument('--paginas',type=int,choices=[1,2,3],default=1)
    p.add_argument('--timeout',type=int,default=600)
    p=sub.add_parser('pistas-web',help='Listar resultados de búsqueda, no hechos verificados')
    p.add_argument('--id');p.add_argument('--csv');p.add_argument('--limite',type=int,default=0)
    p=sub.add_parser('buscar-ted',help='Consulta pública TED: exportar una página a JSON y CSV, sin vincular automáticamente')
    p.add_argument('--consulta',default='buyer-country = CHE AND (classification-cpv = 72* OR classification-cpv = 48*)')
    p.add_argument('--pagina',type=int,default=1);p.add_argument('--limite',type=int,default=50)
    p.add_argument('--json',required=True);p.add_argument('--csv')
    p=sub.add_parser('documentos-locales',help='Buscar indicios en PDF/HTML/TXT autorizados, sin atribución automática')
    p.add_argument('--carpeta',required=True);p.add_argument('--csv');p.add_argument('--termino',action='append',default=[])
    p.add_argument('--limite',type=int,default=0)

def bkb_value(v):
    if v is None:return ''
    if isinstance(v,(datetime,date)):return v.date().isoformat() if isinstance(v,datetime) else v.isoformat()
    return str(v).strip()

def bkb_date(v):
    t=bkb_value(v)
    for fmt in ('%d.%m.%Y','%Y-%m-%d','%d/%m/%Y'):
        try:return datetime.strptime(t,fmt).date().isoformat()
        except ValueError:pass
    return ''  # fecha no interpretable; no inferir

def bkb_amount(v):
    from decimal import Decimal,InvalidOperation
    if isinstance(v,bool) or v is None:return ''
    t=bkb_value(v).replace("'",'').replace('’','').replace(' ','').replace('\u00a0','')
    try:
        x=Decimal(t)
        if x.is_finite():return format(x,'f')
    except InvalidOperation:pass
    return ''

def bkb_flags(obj):
    labels=[norm(k).strip() for k in obj.split('|')]
    soft=any(re.search(r'\b(?:informatikdienstleistungen|software|lizenzen|fuhrungs- und informatiksysteme|personalverleih.*im bereich ikt)\b',x) and not re.search(r'exkl\.\s*(?:bereich\s+)?ikt',x) for x in labels)
    it=soft or any(re.search(r'\b(?:hardware|telekommunikation|informatiksysteme)\b',x) and not re.search(r'exkl\.\s*(?:bereich\s+)?ikt',x) for x in labels)
    return int(it),int(soft)

def workbook_inputs(a):
    paths=set()
    root=Path(a.carpeta).expanduser()
    if not root.is_dir():raise ValueError('Carpeta no encontrada: '+str(root))
    for pat in a.archivos or ['*']:
        p=Path(pat).expanduser()
        found=[p] if p.is_file() else [Path(x) for x in glob.glob(str(p if p.is_absolute() else root/p))]
        paths.update(x.resolve() for x in found if x.is_file() and x.suffix.lower() in ('.xlsx','.zip'))
    if a.ano and (len(paths)!=1 or next(iter(paths)).suffix.lower()!='.xlsx'):raise ValueError('--ano solo para un XLSX')
    if not paths:raise ValueError('No se encontraron archivos XLSX o ZIP')
    for p in sorted(paths):
        if p.suffix.lower()=='.zip':
            with zipfile.ZipFile(p) as z:
                for m in z.infolist():
                    if not m.is_dir() and m.filename.lower().endswith('.xlsx'):
                        if m.file_size>50_000_000:raise ValueError('Excel excesivamente grande')
                        yield Path(m.filename).name,z.read(m)
        else:
            if p.stat().st_size>50_000_000:raise ValueError('Excel excesivamente grande')
            yield p.name,p.read_bytes()

def bkb_year(name,book,override):
    years={int(m.group(1)) for s in book.sheetnames if (m:=re.fullmatch(r'Vertragsdaten\s+(20\d\d)',s,re.I))}
    if len(years)==1:return next(iter(years))
    if override:return override
    m=re.search(r'vertr[aä]ge[_ ]*(?:ab[_ ]*50000[_ ]*franken[_ ]*)?(20\d\d)',name,re.I)
    if m:return int(m.group(1))
    raise ValueError('No se pudo identificar la edición BKB; use --ano para un XLSX individual')

def parse_bkb(name,raw,override=None):
    if 'mustervorlage' in norm(name):return None
    try:import openpyxl
    except ImportError:raise RuntimeError('Instala openpyxl: python3 -m pip install openpyxl')
    digest=hashlib.sha256(raw).hexdigest()
    book=openpyxl.load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    try:
        # Solo hojas de contrato; 'Glossar' y listas de validación son ajenas a las filas reales.
        if any('20xx' in s.lower() for s in book.sheetnames):return None
        sheets=[s for s in book if re.fullmatch(r'(?:Bekanntgabe Vertragsdaten|Vertragsdaten 20\d\d|Nachpublikation(?:en| Vertragsdaten)?)',s.title,re.I)]
        if not sheets:return None
        year=bkb_year(name,book,override)
        if not 2000<=year<=2100:raise ValueError('Edición no válida')
        records=[]; skipped=0
        for s in sheets:
            it=iter(s.iter_rows(values_only=True))
            next(it,None);header=next(it,())
            if len(header)<10 or not all(norm(bkb_value(header[i])).startswith(k) for i,k in enumerate(BKB_HEADER)):
                raise ValueError('Cabecera BKB no reconocida: '+s.title)
            revision=s.title.lower().startswith('nachpublikation')
            if revision and (len(header)<12 or not norm(bkb_value(header[11])).startswith('nachpublikation')):
                raise ValueError('Cabecera de republicación no reconocida')
            for pos,row in enumerate(it,3):
                if not any(v is not None and bkb_value(v) for v in row):continue
                vals=list(row)+[None]*12
                if not all(bkb_value(vals[i]) for i in (0,1,2,5,6)):
                    skipped+=1;continue   # totales/notas/pies, no registros
                v=[bkb_value(x) for x in vals[:10]]
                # Preserve exact textual fields, normalized date and numeric strings (no guessed values).
                flags=bkb_flags(v[5])
                records.append((name,digest,s.title,pos,year,'republicacion' if revision else 'original',
                    *v[:7],bkb_date(vals[7]),bkb_date(vals[8]),bkb_amount(vals[9]),
                    bkb_amount(vals[10]) if revision else '',bkb_amount(vals[11]) if revision else '',*flags))
        return records,skipped
    finally:book.close()

def market_write(path):
    c=sqlite3.connect(path)
    c.row_factory=sqlite3.Row
    c.executescript(BKB_SCHEMA)
    return c

def import_bkb(a):
    errors=0;total=0
    with contextlib.closing(market_write(a.db)) as c:
        for name,raw in workbook_inputs(a):
            try:
                digest=hashlib.sha256(raw).hexdigest()
                if c.execute('SELECT 1 FROM bkb_contratos WHERE sha256=? LIMIT 1',(digest,)).fetchone():
                    print(name+': ya importado (SHA-256 idéntico)');continue
                parsed=parse_bkb(name,raw,a.ano)
                if parsed is None:print(name+': omitido (plantilla o no BKB)');continue
                records,skipped=parsed
                with c:c.executemany('INSERT INTO bkb_contratos VALUES ('+','.join('?'*len(BKB_COLS))+')',records)
                count=len(records);total+=count
                print(f'{name}: {count} filas; {skipped} filas no contractuales/incompletas omitidas')
            except Exception as e:
                print(f'ERROR {name}: {e}',file=sys.stderr);errors+=1
    print(f'Nuevas filas: {total}; errores: {errors}. No equivalen a contratos únicos.')
    return int(bool(errors))

def bkb_filtered(c,a):
    c.create_function('norm',1,norm)
    q='SELECT * FROM bkb_contratos WHERE clase=?'
    args=['republicacion' if a.revisiones else 'original']
    for col,val in [('edicion',a.ano),('it',1 if a.it else None),('software_servicios',1 if a.software else None)]:
        if val is not None:q+=' AND '+col+'=?';args.append(val)
    for col,val in [('empresa',a.empresa),('organismo',a.organismo)]:
        if val:q+=' AND instr(norm('+col+'),?)>0';args.append(norm(val))
    for op,val in [('>=',a.fin_desde),('<=',a.fin_hasta)]:
        if val:
            date.fromisoformat(val)
            q+=' AND fin<>\'\' AND fin'+op+'?';args.append(val)
    for word in a.palabras:
        q+=" AND instr(norm(coalesce(objeto,'')||' '||coalesce(empresa,'')||' '||coalesce(organismo,'')),?)>0"
        args.append(norm(word))
    return c.execute(q+' ORDER BY edicion DESC,archivo,hoja,fila',args)

def bkb_view(c,a):
    if a.cmd=='bkb-estadisticas':
        emit_rows(('edicion','clase','filas','it','software_servicios'),c.execute(
            'SELECT edicion,clase,count(*),sum(it),sum(software_servicios) FROM bkb_contratos GROUP BY edicion,clase ORDER BY edicion,clase'),None)
        return 0
    rows=list(bkb_filtered(c,a))
    if a.cmd=='bkb':
        emit_rows(BKB_COLS,[tuple(r[k] for k in BKB_COLS) for r in rows][:a.limite or None],a.csv)
    else:
        from collections import Counter,defaultdict
        counts=Counter();orgs=defaultdict(set);names={}
        for r in rows:
            key=' '.join(norm(r['empresa']).split())
            names.setdefault(key,r['empresa']);counts[key]+=1;orgs[key].add(r['organismo'])
        emit_rows(('empresa','filas_no_contratos_unicos','organismos'),
                  [(names[k],n,len(orgs[k])) for k,n in counts.most_common(a.limite or None)],a.csv)
    return 0

def cross_bkb(c,a):
    key=lambda name:' '.join(norm(name).split())
    if not c.execute('SELECT 1 FROM publicaciones WHERE id=?',(a.id,)).fetchone():
        raise ValueError('Usa una referencia SIMAP exacta')
    vendors={}
    for r in source_rows(c,a.id):
        d=verified(r)
        if d.get('base',{}).get('type') not in ('award','direct_award'):continue
        for v in (d.get('decision') or {}).get('vendors') or []:
            name=txt(v.get('vendorName'))
            if name:vendors.setdefault(key(name),set()).add(r['id'])
    if not vendors:raise ValueError('No hay adjudicatario API verificado en este proyecto')
    q="SELECT * FROM bkb_contratos WHERE clase='original'";p=[]
    if a.ano:q+=' AND edicion=?';p.append(a.ano)
    if a.it:q+=' AND it=1'
    matches=[]
    for r in c.execute(q+' ORDER BY edicion DESC,archivo,hoja,fila',p):
        k=key(r['empresa'])
        if k in vendors:
            matches.append(('; '.join(sorted(vendors[k])),'COINCIDENCIA_NOMBRE_NO_CONTRATO',*(r[x] for x in BKB_COLS)))
    emit_rows(('referencias_simap','estado_enlace',*BKB_COLS),matches[:a.limite or None],a.csv)
    return 0

def duck_snapshot(path,bid):
    with contextlib.closing(readonly_db(path)) as c:
        b=c.execute('SELECT * FROM busquedas WHERE id=?',(bid,)).fetchone()
        if b is None:raise ValueError('Búsqueda Duck no encontrada')
        # A partial/captcha result is not imported as a completed search.
        if b['estado']!='ok':raise ValueError('Duck indica búsqueda no completa: '+str(b['estado']))
        rows=c.execute('SELECT * FROM resultados WHERE busqueda_id=? ORDER BY orden',(bid,)).fetchall()
        if not rows or len(rows)!=b['total']:raise ValueError('Duck no guardó resultados completos')
        return dict(b),[dict(r) for r in rows]

def known_ref(dbpath,ref):
    with contextlib.closing(readonly_db(dbpath)) as c:
        if not c.execute('SELECT 1 FROM publicaciones WHERE id=?',(ref,)).fetchone():raise ValueError('Referencia SIMAP exacta no encontrada')

def import_duck(a,path,bid,expected=None):
    known_ref(a.db,a.id)
    b,rows=duck_snapshot(path,bid)
    if expected is not None and b['consulta']!=expected:raise ValueError('No coincide la consulta Duck; no se atribuyen resultados')
    values=[(a.id,b['consulta'],b['ts'],bid,b['estado'],r.get('kl'),r.get('motor'),r.get('orden'),
             r.get('titulo'),r['url'],r.get('extracto')) for r in rows
             if urlsplit(r.get('url') or '').scheme in ('https','http')]
    with contextlib.closing(market_write(a.db)) as c:
        before=c.total_changes
        with c:c.executemany('INSERT OR IGNORE INTO pistas_web VALUES (?,?,?,?,?,?,?,?,?,?,?)',values)
        print(f'{c.total_changes-before} pistas nuevas; son resultados de búsqueda, no hechos verificados.')
    return 0

def run_duck(a):
    known_ref(a.db,a.id)
    with contextlib.closing(readonly_db(a.db)) as c:
        consulta=(a.consulta or dict(query_items(c,a.id,a.tecnologia))[a.objetivo]).strip()
    duck=Path(a.duck).expanduser().resolve()
    if not duck.is_file():raise ValueError('duck.py no encontrado')
    # Duck saves beside the script unless DUCK_HOME is configured.
    home=Path(os.environ.get('DUCK_HOME') or duck.parent).expanduser().resolve()
    path=home/'duck.db'
    def maxid():
        if not path.exists():return 0
        with contextlib.closing(readonly_db(path)) as c:return c.execute('SELECT COALESCE(max(id),0) FROM busquedas').fetchone()[0]
    before=maxid()
    print('Ejecutando DuckDuckGo en Firefox; si solicita CAPTCHA, resuélvalo manualmente.',flush=True)
    # No shell, no other engines: the supplied signed extension has DDG-only content scripts.
    r=subprocess.run([sys.executable,str(duck),'buscar','--pais',a.pais,'--motores','ddg','--paginas',str(a.paginas),'--',consulta],
                     cwd=str(duck.parent),env=dict(os.environ,DUCK_HOME=str(home)),capture_output=True,text=True,timeout=a.timeout)
    print(r.stdout,end='');print(r.stderr,end='',file=sys.stderr)
    ids=re.findall(r'b[uú]squeda n[º°]\s*(\d+)',r.stdout,re.I)
    if r.returncode or len(set(ids))!=1 or int(ids[0])<=before:
        raise ValueError('Duck no confirmó una búsqueda nueva; no se importan resultados')
    bid=int(ids[0])
    if maxid()!=bid:raise ValueError('Duck ejecutó otras búsquedas simultáneas; use duck-importar con el ID exacto')
    return import_duck(a,path,bid,consulta)

def doc_scan(a):
    root=Path(a.carpeta).expanduser()
    if not root.is_dir():raise ValueError('Carpeta no encontrada')
    # More precise explicit technology families, and separate generic migration signals.
    patterns=dict(TECH)
    patterns['fin_vida']=r'ende (?:seiner|ihrer|der) lebenszeit|end.of.support|end.of.life|fin de vie|hors support'
    patterns['sustitucion']=r'ablosung|ablösung|ersetzen|remplacement|sostituzione|replacement'
    for k in a.termino:patterns['literal:'+k]=re.escape(k)
    output=[];errors=0
    for p in sorted(root.rglob('*')):
        if not p.is_file() or p.suffix.lower() not in ('.pdf','.html','.htm','.txt','.md'):continue
        try:
            if p.stat().st_size>50_000_000:raise ValueError('Archivo excesivamente grande')
            raw=p.read_bytes()
            if p.suffix.lower()=='.pdf':
                data=subprocess.run(['pdftotext','-layout',str(p),'-'],capture_output=True,check=True,timeout=90).stdout.decode(errors='replace')
                if not data.strip():raise ValueError('PDF sin texto; necesita OCR')
                pages=data.split('\f')
            elif p.suffix.lower() in ('.html','.htm'):
                h=SourceHTML();h.feed(raw.decode(errors='replace'));pages=[' '.join(h.tokens)]
            else:pages=[raw.decode(errors='replace')]
            digest=hashlib.sha256(raw).hexdigest()
            for page,t in enumerate(pages,1):
                # Translate breaks to spaces; no invented identity or facts.
                t=' '.join(t.split())
                for tag,pat in patterns.items():
                    m=re.search(pat,t,re.I)
                    if m:output.append((str(p),digest,page if p.suffix.lower()=='.pdf' else '',tag,
                                        t[max(0,m.start()-110):m.end()+140],'NO_VINCULADO'))
        except Exception as e:print(f'ERROR {p}: {e}',file=sys.stderr);errors+=1
    emit_rows(('archivo','sha256','pagina_pdf','tema','fragmento','estado'),output[:a.limite or None],a.csv)
    return int(bool(errors))

TED_API='https://api.ted.europa.eu/v3/notices/search'
TED_FIELDS=('publication-number','notice-title','buyer-name','buyer-country','publication-date','classification-cpv','notice-type')

def ted_request(body):
    req=urllib.request.Request(TED_API,data=json.dumps(body).encode('utf-8'),
                               headers={'Accept':'application/json','Content-Type':'application/json','User-Agent':'SIMAP-local-research/'+VERSION})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=45) as r:
            raw=r.read(15_000_001)
            if len(raw)>15_000_000:raise ValueError('Respuesta TED excesiva')
            return json.loads(raw)
    except urllib.error.HTTPError as e:raise RuntimeError('TED HTTP '+str(e.code)) from None
    except urllib.error.URLError as e:raise RuntimeError('Error de conexión TED: '+type(e.reason).__name__) from None

def ted_search(a):
    if not 1<=a.limite<=250 or not 1<=a.pagina or a.pagina*a.limite>15000:
        raise ValueError('TED: límite 1-250 y no superar 15000 resultados en modo paginado')
    if not a.consulta.strip():raise ValueError('Consulta TED vacía')
    if a.csv and Path(a.csv).resolve()==Path(a.json).resolve():raise ValueError('JSON y CSV deben ser archivos distintos')
    body={'query':a.consulta,'fields':list(TED_FIELDS),'page':a.pagina,'limit':a.limite,
          'paginationMode':'PAGE_NUMBER','scope':'ALL','checkQuerySyntax':False}
    data=ted_request(body)
    if not isinstance(data,dict) or not isinstance(data.get('notices'),list):
        raise ValueError('TED no devolvió lista notices; no se guarda una respuesta no reconocida')
    rows=[]
    for n in data['notices']:
        if not isinstance(n,dict) or not n.get('publication-number'):raise ValueError('TED devolvió anuncio sin número')
        cell=lambda k:json.dumps(n[k],ensure_ascii=False) if isinstance(n.get(k),(dict,list)) else n.get(k,'')
        rows.append(tuple(cell(k) for k in (*TED_FIELDS,'links')))
    Path(a.json).write_text(json.dumps({'origen':TED_API,'consulta':body,'respuesta':data},ensure_ascii=False,indent=2),encoding='utf-8')
    if a.csv:emit_rows((*TED_FIELDS,'links'),rows,a.csv)
    else:print(f'Filas en esta página: {len(rows)}')
    print('TED total comunicado:',data.get('totalNoticeCount',data.get('total','no indicado')),'| Página:',a.pagina)
    print('Resultados TED, no vinculados a SIMAP. JSON:',a.json)
    return 0

MARKET_CMDS=('importar-bkb','bkb-estadisticas','bkb','bkb-empresas','cruzar-bkb','duck-importar','duck-buscar','pistas-web','documentos-locales','buscar-ted')
def market_command(a):
    try:
        if a.cmd=='importar-bkb':return import_bkb(a)
        if a.cmd=='documentos-locales':return doc_scan(a)
        if a.cmd=='buscar-ted':return ted_search(a)
        if a.cmd=='duck-importar':return import_duck(a,a.duck_db,a.busqueda)
        if a.cmd=='duck-buscar':return run_duck(a)
        with contextlib.closing(readonly_db(a.db)) as c:
            if a.cmd=='pistas-web':
                rows=c.execute('SELECT * FROM pistas_web'+(' WHERE referencia=?' if a.id else '')+' ORDER BY referencia,fecha_busqueda,orden',([a.id] if a.id else []))
                cols=('referencia','busqueda','fecha_busqueda','duck_id','estado','pais','motor','orden','titulo','url','extracto')
                emit_rows(cols,[tuple(r[k] for k in cols) for r in rows][:a.limite or None],a.csv)
                return 0
            if a.cmd=='cruzar-bkb':return cross_bkb(c,a)
            return bkb_view(c,a)
    except (ValueError,RuntimeError,OSError,sqlite3.Error,subprocess.TimeoutExpired,KeyError,zipfile.BadZipFile) as e:
        print('ERROR:',str(e),file=sys.stderr);return 1

# Captura local de una publicación SIMAP. Sin cookies ni acceso a SQLite.
from html.parser import HTMLParser
import urllib.parse

DETAIL = re.compile(r'https://www\.simap\.ch/(?:en|de|it|fr)/project-detail/[a-fA-F0-9-]{36}(?:/[a-fA-F0-9-]{36}(?:/past)?)?/?(?:#[\w-]+)?')
REF = re.compile(r'[0-9]{1,14}(?:-[0-9]{2,5})?')

class SimapPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines, self.links, self.buf = [], [], []
        self.inside = self.header = self.skip = False
        self.level = self.ref = self.title = ''
        self.done = False

    def flush(self):
        line = ' '.join(''.join(self.buf).split())
        self.buf.clear()
        if not line:
            return
        if self.header and not self.ref:
            match = re.match(r'#([0-9]+-[0-9]+)\b',line)
            if match:
                self.ref = match[1]
        if self.level == 'h1':
            self.title = line
        self.lines.append((self.level,line))

    def handle_starttag(self,tag,attrs):
        if tag == 'main':
            self.inside = True
        if not self.inside or self.skip:
            return
        if tag in ('script','style','svg','template','noscript'):
            self.skip = tag
            return
        if tag in ('div','header','footer','p','li','br','article','section','tr','td','button','dt','dd','hr') or re.fullmatch('h[1-6]',tag):
            self.flush()
        if tag == 'header':
            self.header = True
        if re.fullmatch('h[1-6]',tag):
            self.level = tag
        if tag == 'a':
            href = dict(attrs).get('href') or ''
            if href.startswith('/'):
                href = urllib.parse.urljoin('https://www.simap.ch',href)
            if href.startswith(('https://','http://','tel:','mailto:')) and href not in self.links:
                self.links.append(href)

    def handle_endtag(self,tag):
        if self.skip:
            if tag == self.skip:
                self.skip = False
            return
        if not self.inside:
            return
        if tag in ('div','header','footer','p','li','article','section','tr','td','button','main','dt','dd') or re.fullmatch('h[1-6]',tag):
            self.flush()
        if tag == 'header':
            self.header = False
        if tag == self.level:
            self.level = ''
        if tag == 'main':
            self.inside = False
            self.done = True

    def handle_data(self,data):
        if self.inside and not self.skip:
            self.buf.append(data)

def simap_pdf(rows,ref,stamp):
    # PDF A4 con fuentes estándar WinAnsi. Anchuras en milésimas de em.
    import zlib
    widths = [[0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 350, 556, 350, 222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 350, 611, 350, 350, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 350, 500, 667, 278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278, 556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500], [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 350, 556, 350, 278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 350, 611, 350, 350, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 350, 500, 667, 278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333, 400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278, 611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556]]
    pages = []
    lost = set()
    def put(x,y,text,size,bold=False,color='0.11 0.18 0.24'):
        lost.update(c for c in text if not c.encode('cp1252','ignore'))
        raw = text.encode('cp1252','replace').hex()
        pages[-1].append(f'BT /F{1+int(bold)} {size} Tf {color} rg {x} {y} Td <{raw}> Tj ET')
    def new():
        pages.append([])
        put(44,802,'SIMAP.CH     /     #'+ref,11,True,'0.02 0.32 0.38')
        put(416,802,stamp,9)
        pages[-1].append('0.04 0.48 0.48 RG 44 788 m 551 788 l S')
        put(44,29,'SIMAP  '+VERSION+'    /    Copia de lectura',9)
        return 765
    y = new()
    for level,line in rows:
        line = line.replace('\u00ad','')
        bold = bool(level)
        size = {'h1':17,'h3':14,'h4':13,'h5':11,'h6':10,'meta':9}.get(level,10)
        if level == 'meta':
            bold = False
        y -= 7 if bold else 2
        if y < (98 if bold else 60):
            y = new()
        buf = ''
        width = 0
        table = widths[int(bold)]
        def measure(s):
            return sum(table[b] for b in s.encode('cp1252','replace'))*size/1000
        for word in line.split():
            if buf and width+measure(' '+word)>500:
                put(44,y,buf,size,bold,'0.02 0.32 0.38' if bold else '0.11 0.18 0.24')
                y -= size+4
                if y < 57: y = new()
                buf,width = '',0
            if buf:
                buf += ' '
                width += measure(' ')
            for ch in word:
                step = measure(ch)
                if width+step>500:
                    put(44,y,buf,size,bold)
                    y -= size+4
                    if y < 57: y = new()
                    buf,width = '',0
                buf += ch
                width += step
        put(44,y,buf,size,bold,'0.02 0.32 0.38' if bold else '0.11 0.18 0.24')
        y -= size+4
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',b'']
    for font in ['Helvetica','Helvetica-Bold']:
        objects.append(f'<< /Type /Font /Subtype /Type1 /BaseFont /{font} /Encoding /WinAnsiEncoding >>'.encode())
    kids = []
    for i,commands in enumerate(pages,1):
        commands.append(f'BT /F1 9 Tf 0.1 0.2 0.3 rg 502 29 Td ({i} / {len(pages)}) Tj ET')
        stream = zlib.compress('\n'.join(commands).encode())
        n = len(objects)+1
        kids.append(f'{n} 0 R')
        objects.append(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources '
                        f'<< /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {n+1} 0 R >>').encode())
        objects.append(f'<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n'.encode()+stream+b'\nendstream')
    objects[1] = f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for i,obj in enumerate(objects,1):
        offsets.append(len(out))
        out.extend(f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n')
    xref = len(out)
    out.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for pos in offsets:
        out.extend(f'{pos:010} 00000 n \n'.encode())
    out.extend(f'trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return out,lost

def save_capture(raw,url,expected,a):
    page = SimapPage()
    page.feed(raw)
    page.close()
    if not page.done or not page.title or not page.ref or not REF.fullmatch(page.ref):
        raise ValueError('Falta la cabecera de publicación o el final de la ficha. Comprueba que sea el detalle y no la búsqueda.')
    if expected and expected not in (page.ref,page.ref.split('-')[0]):
        raise ValueError(f'Se esperaba #{expected} y la ficha es #{page.ref}. No se ha guardado.')
    now = datetime.now().astimezone()
    stamp = now.strftime('%Y-%m-%d %H:%M:%S %z')
    rows = [('meta',url or 'HTML local sin URL de origen')]+page.lines
    if page.links:
        rows += [('h4','Enlaces de la ficha')]+[('meta',x) for x in page.links]
    pdf,lost = simap_pdf(rows,page.ref,stamp)
    md = '# SIMAP #'+page.ref+'\n\nExportación local '+stamp+'\n\n'
    for level,line in rows:
        prefix = {'h1':'## ','h3':'### ','h4':'### ','h5':'#### ','h6':'##### '}.get(level,'')
        md += prefix+line+'\n\n'
    dest = Path(a.salida).expanduser()
    dest.mkdir(parents=True,exist_ok=True)
    name = now.strftime('%Y-%m-%d-%H-%M-%S')+page.ref
    for i in range(1000):
        base = name+(f'_{i}' if i else '')
        paths = [dest/(base+suffix) for suffix in ('.pdf','.md')]
        if not any(p.exists() for p in paths): break
    else: raise ValueError('Demasiadas copias con la misma fecha.')
    created = []
    try:
        for path,data in zip(paths,[pdf,md.encode()]):
            with path.open('xb') as f:
                created.append(path)
                f.write(data)
    except OSError:
        for p in created: p.unlink(missing_ok=True)
        raise
    print('Publicación',page.ref,page.title)
    for p in paths: print(p.resolve())
    if lost: print('Algunos caracteres no son WinAnsi. Consulta el Markdown UTF-8.')
    return page.ref

def firefox_capture(a,expected):
    from http.server import BaseHTTPRequestHandler,HTTPServer
    import shutil
    host = '127.0.0.1:8791'
    key = secrets.token_hex(24)
    start = 'http://'+host+'/simap/'+key
    target = a.url or 'https://www.simap.ch/en?search='+urllib.parse.quote('"#'+expected+'"')
    state = {}
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(8)
        def log_message(self,*args): pass
        def reply(self,code,body):
            data = body.encode()
            self.send_response(code)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('Content-Security-Policy',"default-src 'none'; frame-ancestors 'none'")
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def do_GET(self):
            if self.headers.get('Host') != host or self.path != '/simap/'+key:
                return self.reply(404,'')
            self.reply(200,f'<!doctype html><html><body data-target="{target}" data-ref="{expected}">'
                       'SIMAP 3.5.0 · Esperando la extensión de Firefox. Si esta página permanece abierta, '
                       'comprueba que la extensión esté instalada y activa.</body></html>')
        def do_POST(self):
            if (self.headers.get('Host') != host or self.path != '/captura'
                or not secrets.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+key).encode())):
                return self.reply(403,'')
            try:
                size = int(self.headers.get('Content-Length','0'))
                if not 0<size<=12000000: raise ValueError('Tamaño no admitido')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict): raise ValueError('Respuesta inválida')
                if data.get('error'):
                    raise ValueError('Firefox: '+str(data['error'])[:280])
                url = data.get('url','')
                if not DETAIL.fullmatch(url): raise ValueError('URL inválida')
                if a.url and url.split('#')[0].rstrip('/')!=a.url.split('#')[0].rstrip('/'):
                    raise ValueError('Firefox cambió de ficha')
                state['ref'] = save_capture(data['html'],url,expected,a)
            except (ValueError,TypeError,KeyError,OSError,AttributeError) as err:
                state['error'] = ''.join(c for c in str(err) if c.isprintable())
                return self.reply(422,'Revisa el error en Termux.')
            self.reply(200,'Guardado')
    with HTTPServer(('127.0.0.1',8791),Handler) as server:
        server.timeout = 1
        print('Abre este enlace una vez en Firefox en el mismo dispositivo:',start,flush=True)
        if not a.manual and shutil.which('termux-open-url'):
            subprocess.run(['termux-open-url',start],check=False)
        deadline = time.monotonic()+a.espera
        while not state and time.monotonic()<deadline: server.handle_request()
        if 'ref' not in state:
            raise ValueError(state.get('error','Tiempo agotado. Comprueba Firefox, la extensión y el inicio de sesión.'))

def capture_command(a):
    expected = (a.id or '').removeprefix('#')
    if a.id is not None and not REF.fullmatch(expected):
        raise ValueError('Usa 42161 o 42161-02')
    if a.html:
        raw = Path(a.html).expanduser().read_text(encoding='utf-8-sig')
        origin = re.search(r'(?m)^\s*url:\s*(https://www\.simap\.ch/\S+)',raw[:4096])
        url = origin[1] if origin and DETAIL.fullmatch(origin[1]) else ''
        save_capture(raw,url,expected,a)
    else:
        if a.url is not None and not DETAIL.fullmatch(a.url): raise ValueError('URL de ficha SIMAP inválida')
        if not (a.url or expected): raise ValueError('Indica --id, --url o --html')
        firefox_capture(a,expected)
    return 0

# 3.6.0: observatorio anónimo. No usa sesión, credenciales ni rutas de proveedores.
from datetime import date, timedelta
PUBLIC_SEARCH = '/publications/v2/project/project-search'
PUBLIC_CMDS = ('api-buscar','api-actualizar','api-proyecto','api-detalle','api-historial')
PUBLIC_TERMS = ('VB6','Visual Basic','VBA','Microsoft Access','Excel Makros','Office Migration',
                'LibreOffice','openDesk','.NET Framework','WebForms','WCF','SQL Server',
                'Altsystem','Altanwendung','Fachapplikation','Modernisierung','Ablösung','migration bureautique','application métier','migrazione applicazioni')
PUBLIC_TYPES = {'tender':'Ausschreibung','award':'Zuschlag','direct_award':'Freihändige Vergabe',
                'advance_notice':'Vorankündigung','request_for_information':'Request for Information (RFI)',
                'study_contract':'Studienauftrag','competition':'Wettbewerb','participant_selection':'Teilnehmerauswahl',
                'abandonment':'Abbruch','revocation':'Widerruf'}

def add_public_commands(sub):
    def common(p):
        p.add_argument('--pausa',type=float,default=3,help='Segundos entre peticiones (mínimo 1)')
        p.add_argument('--json',help='Informe JSON público, incluye estado y respuestas')
        p.add_argument('--csv',help='Tabla CSV UTF-8 de publicaciones descubiertas')
    def filters(p):
        p.add_argument('--texto',action='append',default=[],help='Una consulta por término; repetible (unión)')
        p.add_argument('--cpv',action='append',default=[],help='Código CPV de 8 cifras, repetible')
        p.add_argument('--canton',action='append',choices=CANTONS,default=[],help='Cantón de ejecución, no del comprador')
        p.add_argument('--desde',type=date.fromisoformat)
        p.add_argument('--hasta',type=date.fromisoformat)
        p.add_argument('--paginas',type=int,default=20,help='Máximo por consulta; si se alcanza, resultado incompleto')
        p.add_argument('--importar',action='store_true',help='Verificar y guardar detalles en SQLite')
        p.add_argument('--forzar',action='store_true',help='Volver a solicitar detalles ya verificados')
        p.add_argument('--limite-detalles',type=int,default=300,help='Máximo de peticiones de detalle por ejecución')
    p=sub.add_parser('api-buscar',help='Buscar publicaciones públicas sin estar registrado')
    common(p); filters(p)
    p=sub.add_parser('api-actualizar',help='Vigilancia IT/legacy de los últimos días por API pública')
    common(p); filters(p)
    p.add_argument('--dias',type=int,default=3,help='Ventana inclusiva de días, si no se indican fechas')
    p.add_argument('--solo-listar',action='store_true',help='No modificar la base de datos')
    p=sub.add_parser('api-proyecto',help='Leer cabecera pública de un proyecto por UUID o referencia local')
    common(p)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--proyecto'); group.add_argument('--id')
    p=sub.add_parser('api-detalle',help='Leer el detalle de una publicación pública exacta')
    common(p)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--proyecto'); group.add_argument('--id',help='Referencia local con UUID verificado')
    p.add_argument('--publicacion',help='UUID de la publicación, obligatorio con --proyecto')
    p.add_argument('--importar',action='store_true')
    p=sub.add_parser('api-historial',help='Descubrir publicaciones anteriores públicas de un proyecto')
    common(p)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--proyecto'); group.add_argument('--id')
    p.add_argument('--importar',action='store_true')
    p.add_argument('--limite-detalles',type=int,default=100)
    p.add_argument('--forzar',action='store_true')

def public_uuid(value):
    try: return str(uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError): raise ValueError('UUID inválido: '+str(value)) from None

def public_get(path, pause, params=()):
    if not math.isfinite(pause) or pause<1: raise ValueError('Pausa mínima: 1 segundo')
    # Lista cerrada de endpoints públicos. Historial ya usado por enriquecer y verificado sin login.
    u=r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}'
    if path!=PUBLIC_SEARCH and not re.fullmatch(r'/publications/(?:v2/project/'+u+r'/project-header|v1/project/'+u+r'/publication-details/'+u+r'|v1/publication/'+u+r'/past-publications)',path):
        raise ValueError('Ruta fuera de la API pública permitida')
    time.sleep(pause)
    url=API+path+('?' + urlencode(params,doseq=True) if params else '')
    return secure_json(url)  # jamás un token, formulario, cookie ni redirección

def public_path(project,pub):
    return '/publications/v1/project/'+public_uuid(project)+'/publication-details/'+public_uuid(pub)

def public_label(value,language='de'):
    if isinstance(value,dict):
        return txt(value.get(language)) or next((txt(v) for v in value.values() if txt(v)), '')
    return txt(value)

def public_rows(page):
    # La API devuelve proyectos; si hay lotes, la cabecera de cada lote es independiente.
    projects=page.get('projects')
    if not isinstance(projects,list): raise ValueError('Respuesta sin projects[]')
    for pr in projects:
        project=public_uuid(pr.get('id'))
        lots=pr.get('lots') or []
        if not isinstance(lots,list): raise ValueError('Formato de lotes desconocido')
        heads=lots if lots else [pr]
        if pr.get('lotsType')=='with' and not lots:
            raise ValueError('Proyecto con lotes sin cabeceras; revisar JSON')
        grouped={}
        for h in heads:
            ref=str(h.get('publicationNumber') or '').lstrip('#')
            if not re.fullmatch(r'\d+-\d+',ref): raise ValueError('Referencia no identificada en resultado')
            pub=public_uuid(h.get('publicationId'))
            row=grouped.setdefault(pub,{'proyecto_uuid':project,'publicacion_uuid':pub,
                   'referencia':ref,'titulo':public_label(pr.get('title')),
                   'tipo_api':str(h.get('pubType') or ''),'fecha':str(h.get('publicationDate') or ''),
                   'organismo':public_label(pr.get('procOfficeName')),
                   'canton_ejecucion':(h.get('orderAddress') or pr.get('orderAddress') or {}).get('cantonId'),
                   'lotes':[], 'url_api':API+public_path(project,pub)})
            if row['referencia']!=ref: raise ValueError('Referencia discordante entre lotes')
            if h.get('lotId'):
                row['lotes'].append({'id':public_uuid(h['lotId']),'titulo':public_label(h.get('lotTitle')),
                                     'canton':(h.get('orderAddress') or {}).get('cantonId')})
        for row in grouped.values():
            row['lote_uuid']='; '.join(dict.fromkeys(l['id'] for l in row['lotes']))
            cantons={l['canton'] for l in row['lotes']}
            if len(cantons)>1: row['canton_ejecucion']=None
            yield row


def public_identity(data,project,pub,ref=None,lot=None):
    b=data.get('base')
    if not isinstance(b,dict): raise ValueError('Detalle sin base')
    if public_uuid(b.get('id'))!=pub or public_uuid(b.get('projectId'))!=project:
        raise ValueError('Identidad del detalle no coincide con los UUID solicitados')
    actual=str(b.get('publicationNumber') or '').strip().lstrip('#')
    if not re.fullmatch(r'\d+-\d+',actual) or (ref and ref!=actual):
        raise ValueError('Referencia de detalle no coincide')
    if b.get('projectNumber') is not None and str(b['projectNumber'])!=actual.split('-')[0]:
        raise ValueError('Número de proyecto incoherente')
    if data.get('id') and public_uuid(data['id'])!=pub: raise ValueError('ID de nivel superior incoherente')
    detail_lot=(data.get('lot') or {}).get('id') or b.get('referencingLotId')
    if lot:
        expected={public_uuid(x) for x in lot.split('; ')}
        found={public_uuid(detail_lot)} if detail_lot else set()
        for item in b.get('lots') or []:
            if isinstance(item,dict) and (item.get('id') or item.get('lotId')):
                found.add(public_uuid(item.get('id') or item.get('lotId')))
        if not expected.issubset(found): raise ValueError('Identidad de lote no coincide')
    return actual

def public_cached(c,project,pub,ref,lot=None):
    r=c.execute('SELECT * FROM publicaciones WHERE id=?',(ref,)).fetchone()
    if not r: return None
    d=verified(r)
    if not d or r['estado_api']!='ok': return None
    try: public_identity(d,project,pub,ref,lot)
    except ValueError: return None
    return d

def public_import(c,data,project,pub,ref=None,lot=None):
    ref=public_identity(data,project,pub,ref,lot); b=data['base']
    p=data.get('procurement') or {}; office=(data.get('project-info') or {}).get('procOfficeAddress') or {}
    addr=p.get('orderAddress') or {}; loc=public_label(addr.get('city')); postal=addr.get('postalCode')
    canton=addr.get('cantonId') if addr.get('cantonId') in CANTONS else None
    title=public_label(b.get('title'),b.get('creationLanguage') or 'de')
    org=public_label(office.get('name')); typ=PUBLIC_TYPES.get(b.get('type'),b.get('type'))
    if b.get('type')=='award' and b.get('projectType')=='study_contract': typ='Ergebnis Studienauftrag'
    if b.get('corrected') is True: typ='Berichtigung '+str(typ)
    deadline=(data.get('dates') or {}).get('offerDeadline')
    if not isinstance(deadline,str): deadline=None
    detail_lot=(data.get('lot') or {}).get('id') or b.get('referencingLotId')
    if detail_lot: detail_lot=public_uuid(detail_lot)
    url=API+public_path(project,pub)
    # Enlace web al proyecto, no se presenta como enlace exacto de publicación.
    webpage='https://www.simap.ch/de/project-detail/'+project
    now=datetime.now().astimezone().isoformat()
    with c:
        old=c.execute('select * from publicaciones where id=?',(ref,)).fetchone()
        if old:
            if old['uuid_proyecto'] and public_uuid(old['uuid_proyecto'])!=project:
                raise ValueError('Conflicto de proyecto en SQLite: '+ref)
            if old['uuid_lote'] and detail_lot and public_uuid(old['uuid_lote'])!=detail_lot:
                raise ValueError('Conflicto de lote en SQLite: '+ref)
            # Un id_api no verificado (de una versión antigua) no es evidencia.
            prior=verified(old)
            if prior and old['id_api'] and public_uuid(old['id_api'])!=pub:
                raise ValueError('Conflicto con detalle previamente verificado: '+ref)
            c.execute('update publicaciones set uuid_proyecto=?, uuid_lote=coalesce(uuid_lote,?) where id=?',
                      (project,detail_lot,ref))
        else:
            c.execute('''insert into publicaciones(id,proyecto,tipo,categoria,titulo,organismo,lugar_ejecucion,
                       cp_postal,localidad_ejecucion,canton_ejecucion,plazo,url,uuid_proyecto,uuid_lote)
                       values(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                      (ref,ref.split('-')[0],typ,p.get('orderType') or b.get('orderType'),title,org,
                       ', '.join(str(x) for x in (postal,loc,canton) if x),postal,loc,canton,deadline,webpage,project,detail_lot))
        archive(c,data,now,url)
        apply(c,ref,data,now,url)
        # No borrar CPV de correo si esta publicación no los declara en JSON.
        if old and not extract(data)[0] and old['cpv']:
            c.execute('update publicaciones set cpv=? where id=?',(old['cpv'],ref))
        c.execute('''create table if not exists api_publica_origen
                   (referencia text primary key references publicaciones(id), publicacion_uuid text not null,
                    proyecto_uuid text not null, primera_consulta text, ultima_consulta text, url text)''')
        c.execute('''insert into api_publica_origen values(?,?,?,?,?,?)
                   on conflict(referencia) do update set ultima_consulta=excluded.ultima_consulta,url=excluded.url''',
                  (ref,pub,project,now,now,url))
    return ref,not bool(old)

def public_signals(data,title):
    # Evidence in the actual publication, not simply the keyword returned by the search engine.
    patterns={
        'VB6':r'\b(?:VB6|Visual Basic 6(?:\.0)?)\b',
        'VBA':r'\bVBA\b|Visual Basic for Applications|Excel[- ]Makro|Word[- ]Makro',
        'Access':r'\b(?:Microsoft Access|MS Access|Access[- ]Datenbank|Access database|ACCDB|MDB)\b',
        'Office antiguo':r'\bOffice 20(?:03|07|10|13|16|19)\b',
        '.NET Framework':r'\.NET Framework|VB\.NET|ASP\.NET WebForms|Web Forms|\bWCF\b|\bWinForms\b',
        'LibreOffice/openDesk':r'LibreOffice|openDesk|OpenOffice',
        'SQL Server':r'\bSQL Server\b'}
    hits=technical({'titulo':title},data)
    fields={'titulo':title,'descripcion':extract(data)[1] or ''}
    # Individual lots and public award notes / terms provide independent context.
    for sec in ('lots','base','decision','terms'):
        for obj in walk(data.get(sec)):
            for k,v in obj.items():
                if k in ('title','lotTitle','description','orderDescription','awardDecisionJustification','note'):
                    val=txt(v)
                    if val: fields[sec+'.'+k+'#'+str(len(fields))]=val
    exact=[]
    for label,pat in patterns.items():
        for key,val in fields.items():
            m=re.search(pat,val,re.I)
            if m:
                exact.append((label,key,' '.join(val[max(0,m.start()-70):m.end()+100].split())))
                break
    return {'temas':'; '.join(sorted({h[0] for h in hits})),
            'indicios_tecnicos':'; '.join(x[0] for x in exact),
            'evidencia_tecnica':' | '.join(k+': '+v for _,k,v in exact+hits[:4])}


def public_queries(a):
    texts=list(dict.fromkeys(t.strip() for t in a.texto))
    if any(not 3<=len(t)<=1000 for t in texts): raise ValueError('Texto: entre 3 y 1000 caracteres')
    if any(not re.fullmatch(r'\d{8}',x) for x in a.cpv): raise ValueError('CPV: ocho dígitos, sin guion')
    if a.desde and a.hasta and a.desde>a.hasta: raise ValueError('Fechas invertidas')
    if not 1<=a.paginas<=500 or not 1<=a.limite_detalles<=10000: raise ValueError('Límites: páginas 1–500; detalles 1–10000')
    if a.cmd=='api-actualizar':
        if not 1<=a.dias<=366: raise ValueError('Días: 1–366')
        if not a.desde and not a.hasta:
            a.hasta=date.today(); a.desde=a.hasta-timedelta(days=a.dias-1)
        if not texts and not a.cpv:
            texts=list(PUBLIC_TERMS)
            a.texto=texts
            a.cpv=['48000000','72000000']
    if not (texts or a.cpv or a.canton): raise ValueError('Indica --texto, --cpv o --canton; no se hace un barrido general')
    common=[('orderAddressCantons',v) for v in dict.fromkeys(a.canton)]
    for k,v in [('newestPublicationFrom',a.desde),('newestPublicationUntil',a.hasta)]:
        if v: common.append((k,v.isoformat()))
    # Unión: cada texto y cada CPV se consulta por separado; las fechas/cantones limitan todas las consultas.
    return [common+[(key,x)] for key,vals in [('search',texts),('cpvCodes',list(dict.fromkeys(a.cpv)))] for x in vals] or [common]

def public_search(a,c,report):
    seen={}; count=0; report.update(consultas=[],filas=[],errores=[],detalles_solicitados=0,nuevas=0,
                                    actualizadas=0,ya_verificadas=0,completo=True)
    for params in public_queries(a):
        q={'parametros':dict(params),'paginas':[],'completo':False}; report['consultas'].append(q)
        cursor=None; cursors=set()
        for i in range(a.paginas):
            page=public_get(PUBLIC_SEARCH,a.pausa,params+([('lastItem',cursor)] if cursor else []))
            q['paginas'].append(page)
            for row in public_rows(page):
                key=(row['proyecto_uuid'],row['publicacion_uuid'])
                if key in seen:
                    if seen[key]['referencia']!=row['referencia']: raise ValueError('Referencias discordantes para un UUID')
                    continue
                row['estado']='lista'; seen[key]=row; report['filas'].append(row)
                if c is None: continue
                try:
                    d=None if a.forzar else public_cached(c,*key,row['referencia'],row['lote_uuid'])
                    if d:
                        row['estado']='ya_verificada'; report['ya_verificadas']+=1
                    elif count>=a.limite_detalles:
                        row['estado']='pendiente_limite'; report['completo']=False
                        continue
                    else:
                        count+=1; report['detalles_solicitados']=count
                        d=public_get(public_path(*key),a.pausa)
                        ref,new=public_import(c,d,*key,row['referencia'],row['lote_uuid'])
                        row['estado']='nueva' if new else 'actualizada'
                        report['nuevas' if new else 'actualizadas']+=1
                    row['documentos_indicados']=d.get('hasProjectDocuments')
                    row['cpv'],row['descripcion'],row['adjudicatarios'],row['importes'],row['duracion']=extract(d)
                    row.update(public_signals(d,row['titulo']))
                except (ValueError,RuntimeError,sqlite3.Error) as e:
                    row['estado']='error'; report['completo']=False; report['errores'].append({'referencia':row['referencia'],'error':str(e)})
                    if isinstance(e,RuntimeError): raise  # incluidos 429 y errores de conexión: parar
            pages=page.get('pagination')
            if not isinstance(pages,dict): raise ValueError('Respuesta sin pagination')
            size=pages.get('itemsPerPage')
            if not isinstance(size,int) or size<1: raise ValueError('Tamaño de página inválido')
            if len(page['projects'])<size:
                q['completo']=True; break
            cursor=pages.get('lastItem')
            if not isinstance(cursor,str) or not cursor or cursor in cursors: raise ValueError('Cursor ausente o repetido')
            cursors.add(cursor)
        if not q['completo']: report['completo']=False
    return report['completo']

def public_history(a,c,project,report):
    if not 1<=a.limite_detalles<=10000: raise ValueError('Límite de detalles: 1–10000')
    header=public_get('/publications/v2/project/'+project+'/project-header',a.pausa)
    report.update(cabecera=header,historiales=[],filas=[],errores=[],completo=True,detalles_solicitados=0)
    if public_uuid(header.get('id'))!=project: raise ValueError('Cabecera de otro proyecto')
    groups=header.get('lots') or []
    if not isinstance(groups,list): raise ValueError('Cabecera: lotes inválidos')
    if header.get('lotsType')=='with' and not groups: raise ValueError('Cabecera sin lotes')
    heads=[(public_uuid(x.get('id')),x.get('latestPublication')) for x in groups] if groups else [('',header.get('latestPublication'))]
    found={}
    def add(h,lot=None):
        if not isinstance(h,dict): raise ValueError('Cabecera de publicación inválida')
        pub=public_uuid(h.get('id')); ref=str(h.get('publicationNumber') or '').lstrip('#')
        if not re.fullmatch(r'\d+-\d+',ref) or ref.split('-')[0]!=str(header.get('projectNumber')):
            raise ValueError('Referencia histórica incoherente')
        row=found.setdefault(pub,{'referencia':ref,'proyecto_uuid':project,'publicacion_uuid':pub,
                         'titulo':public_label(h.get('title')),'tipo_api':h.get('pubType'),
                         'fecha':h.get('publicationDate') or (h.get('dates') or {}).get('publicationDate'),
                         'lotes':[],'estado':'lista','url_api':API+public_path(project,pub)})
        if row['referencia']!=ref: raise ValueError('Referencias discordantes en historial')
        if lot and lot not in row['lotes']: row['lotes'].append(lot)
        return pub
    for lot,head in heads:
        pub=add(head,lot)
        hist=public_get('/publications/v1/publication/'+pub+'/past-publications',a.pausa,[('lotId',lot)] if lot else [])
        report['historiales'].append({'publicacion_uuid':pub,'lote_uuid':lot,'respuesta':hist})
        items=hist.get('pastPublications')
        if not isinstance(items,list): raise ValueError('Respuesta sin pastPublications[]')
        for h in items: add(h,lot)
    for pub,row in found.items():
        row['lote_uuid']='; '.join(row['lotes'])
        report['filas'].append(row)
        if c is None: continue
        try:
            d=None if a.forzar else public_cached(c,project,pub,row['referencia'],row['lote_uuid'])
            if d: row['estado']='ya_verificada'
            elif report['detalles_solicitados']>=a.limite_detalles:
                row['estado']='pendiente_limite'; report['completo']=False; continue
            else:
                report['detalles_solicitados']+=1
                d=public_get(public_path(project,pub),a.pausa)
                _,new=public_import(c,d,project,pub,row['referencia'],row['lote_uuid'])
                row['estado']='nueva' if new else 'actualizada'
            row['titulo']=public_label(d['base'].get('title'))
            row['documentos_indicados']=d.get('hasProjectDocuments')
            row['cpv'],row['descripcion'],row['adjudicatarios'],row['importes'],row['duracion']=extract(d)
            row.update(public_signals(d,row['titulo']))
        except (ValueError,RuntimeError,sqlite3.Error) as e:
            row['estado']='error';report['completo']=False
            report['errores'].append({'referencia':row['referencia'],'error':str(e)})
            if isinstance(e,RuntimeError): raise
    return report['completo']


def public_command(a):
    report={'version':VERSION,'fecha':datetime.now().astimezone().isoformat(),'modo':'publico_anonimo','completo':False}
    c=None; status=1; can_export=False
    try:
        if not math.isfinite(a.pausa) or a.pausa<1: raise ValueError('Pausa mínima: un segundo')
        outputs=[Path(x).expanduser().resolve() for x in (a.json,a.csv) if x]
        protected={Path(a.db).expanduser().resolve(),Path(__file__).resolve(),Path(__file__).resolve().with_name('simapmanual.txt')}
        if len(set(outputs))!=len(outputs) or any(x in protected for x in outputs):
            raise ValueError('Rutas de exportación en conflicto')
        if a.json and Path(a.json).suffix.lower()!='.json': raise ValueError('La salida JSON debe terminar en .json')
        if a.csv and Path(a.csv).suffix.lower()!='.csv': raise ValueError('La salida CSV debe terminar en .csv')
        if a.cmd=='api-proyecto' and a.csv: raise ValueError('api-proyecto genera JSON, no CSV')
        can_export=True
        if a.cmd in ('api-buscar','api-actualizar'):
            public_queries(a)  # validar antes de abrir o modificar SQLite
            store=(a.importar or a.cmd=='api-actualizar') and not getattr(a,'solo_listar',False)
            if store: c=db(a.db)
            status=0 if public_search(a,c,report) else 2
        else:
            ref=None; pub=None
            if a.id:
                with contextlib.closing(readonly_db(a.db)) as local:
                    row=local.execute('select * from publicaciones where id=?',(a.id.lstrip('#'),)).fetchone()
                    if not row: raise ValueError('Referencia local no encontrada')
                    project=public_uuid(row['uuid_proyecto']); ref=row['id']
                    if a.cmd=='api-detalle':
                        d=verified(row)
                        if not d: raise ValueError('Sin detalle verificado: usa api-proyecto o enriquecer')
                        pub=public_uuid(d['base']['id'])
                if getattr(a,'publicacion',None): raise ValueError('Con --id no se usa --publicacion')
            else: project=public_uuid(a.proyecto)
            if a.cmd=='api-historial':
                if a.importar: c=db(a.db)
                status=0 if public_history(a,c,project,report) else 2
            elif a.cmd=='api-proyecto':
                data=public_get('/publications/v2/project/'+project+'/project-header',a.pausa)
                if public_uuid(data.get('id'))!=project: raise ValueError('Cabecera de otro proyecto')
                report.update(respuesta=data,proyecto_uuid=project,completo=True)
            else:
                pub=pub or public_uuid(a.publicacion)
                data=public_get(public_path(project,pub),a.pausa)
                ref=public_identity(data,project,pub,ref)
                b=data['base']
                report.update(respuesta=data,referencia=ref,completo=True)
                values=extract(data)
                report['filas']=[dict(zip(('cpv','descripcion','adjudicatarios','importes','duracion'),values),
                                     referencia=ref,proyecto_uuid=project,publicacion_uuid=pub,titulo=public_label(b.get('title')),
                                     tipo_api=b.get('type'),fecha=b.get('publicationDate'),url_api=API+public_path(project,pub),
                                     documentos_indicados=data.get('hasProjectDocuments'),**public_signals(data,public_label(b.get('title'))))]
                if a.importar:
                    c=db(a.db); public_import(c,data,project,pub,ref)
            if a.cmd!='api-historial': status=0
    except (ValueError,RuntimeError,OSError,sqlite3.Error,TypeError,KeyError,AttributeError) as e:
        report['completo']=False; report.setdefault('errores',[]).append({'error':str(e)})
        print('ERROR API pública:',e,file=sys.stderr)
    except KeyboardInterrupt:
        report['completo']=False; status=130
    finally:
        if c: c.close()
    try:
        if not can_export: return status
        if a.json: Path(a.json).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        rows=report.get('filas',[])
        if a.csv:
            if a.cmd=='api-proyecto': raise ValueError('api-proyecto genera JSON, no CSV')
            headers='referencia proyecto_uuid publicacion_uuid lote_uuid fecha tipo_api titulo organismo canton_ejecucion estado cpv descripcion adjudicatarios importes duracion documentos_indicados temas indicios_tecnicos evidencia_tecnica url_api'.split()
            emit_rows(headers,[tuple(r.get(k) for k in headers) for r in rows],a.csv)
        if a.cmd in ('api-buscar','api-actualizar'):
            for r in rows: print(r['referencia'],r['tipo_api'],r['estado'],r['titulo'],r['publicacion_uuid'])
            print('Encontradas:',len(rows),'Nuevas:',report.get('nuevas',0),'Actualizadas:',report.get('actualizadas',0),
                  'Ya verificadas:',report.get('ya_verificadas',0),'Completo:',report['completo'])
            if not report['completo']: print('INCOMPLETO: revisar errores/límites y repetir; no implica ausencia de publicaciones.')
        elif a.cmd=='api-historial':
            for r in rows: print(r['referencia'],r['tipo_api'],r['estado'],r['publicacion_uuid'],r['titulo'])
            print('Publicaciones del historial:',len(rows),'Completo:',report['completo'])
        else: print(json.dumps(report,ensure_ascii=False,indent=2))
    except (OSError,ValueError) as e: print('ERROR al exportar:',e,file=sys.stderr); return 1
    return status


if __name__=='__main__': sys.exit(main())
