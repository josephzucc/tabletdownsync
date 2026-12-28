#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
duck.py v1.4 - Busca en DuckDuckGo, Google, Bing y otros, usa Duck.ai y exporta tus chats de Duck.ai desde Termux,
manejando Mozilla Firefox (Android) mediante la extensión "Duck Bridge" 1.3.0 (duck.xpi).  Solo librería estándar.

  duck.py buscar "texto" [--pais es|ninguno|fr,de,it] [--periodo mes] [--paginas 3]
  duck.py buscar "texto" --motores ddg,google,bing | generales | todos   (varios buscadores en una lista unificada)
  duck.py ia "pregunta" [--web si|no|auto]
  duck.py chats [--origen auto|duckai|ddg|ambos] [--destino CARPETA] [--descargas] [--depurar] [--dias N] [--titulos]
  duck.py motores | paises | ver | historial | local TEXTO | abrir N | estado | ai-diag | shell
Manual: duckManualBono.txt
"""
import argparse, glob, json, os, re, shlex, shutil, sqlite3, subprocess, sys, textwrap, threading, time, unicodedata, uuid
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote_plus

VERSION = "1.4"
# Todo (resultados, diagnósticos, errores, base de datos, config) se guarda en la MISMA carpeta que duck.py
HOME = os.environ.get("DUCK_HOME") or os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HOME, "duck.db")
CFG = os.path.join(HOME, "config.json")
DEFAULT_CFG = {
    "puerto": 8771,                  # la extensión prueba 8771, 8772, 8773
    "firefox": "auto",               # paquete Android: auto | org.mozilla.firefox | org.mozilla.fenix | org.mozilla.firefox_beta
    "pais_defecto": "es",
    "retardo": 2,                    # segundos entre páginas / países
    "timeout": 30,                   # segundos esperando resultados
    "traer_firefox": True,           # poner Firefox en primer plano al empezar
    "volver_termux": True,           # volver a Termux al terminar
    "cerrar_pestana": True,          # cerrar la pestaña de DuckDuckGo al terminar
    "paginas_defecto": 3,            # páginas que carga "buscar" si no pones --paginas
    "ia_timeout": 150,
    "motores_defecto": "ddg",         # ddg | google,bing,... | todos | generales
    "cfg_version": 2
}

# ------------------------------------------------------------------ utilidades
def now(): return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()
def slug(s, n=40):
    s = re.sub(r"[^a-z0-9]+", "_", norm(s)).strip("_")
    return (s[:n] or "x")
def ts_file(t=None):
    """Formato de nombre de archivo: AAAA-MM-DD-HH-MM-SS (mes, ..., minuto, segundo)"""
    return (datetime.fromtimestamp(t) if t else datetime.now()).strftime("%Y-%m-%d-%H-%M-%S")
def camel(s, n=40):
    """'registro ADIF 2026' -> 'registroAdif2026' (sin tildes ni símbolos)"""
    w = re.findall(r"[a-z0-9]+", norm(s))
    out = "".join(x if i == 0 else x.capitalize() for i, x in enumerate(w))
    return out[:n] or "busqueda"
def nuevo_archivo(sufijo, ext="txt", st=None, carpeta=None):
    """Ruta nueva en la carpeta del programa: AAAA-MM-DD-HH-MM-SS<sufijo>.<ext> (no pisa archivos existentes).
    st: sello fecha-hora ya calculado (para que varios archivos de una misma ejecución compartan fecha); carpeta: otra carpeta."""
    carpeta = carpeta or HOME
    os.makedirs(carpeta, exist_ok=True)
    base = (st or ts_file()) + sufijo; fn = os.path.join(carpeta, f"{base}.{ext}"); k = 2
    while os.path.exists(fn): fn = os.path.join(carpeta, f"{base}-{k}.{ext}"); k += 1
    return fn
_loglock = threading.Lock()
_files = {"log": None, "err": None}
def log(msg, show=False):
    line = f"{now()} {msg}"
    with _loglock:
        try:
            if not _files["log"]: _files["log"] = nuevo_archivo("duckLog")
            with open(_files["log"], "a", encoding="utf-8") as f: f.write(line + "\n")
        except Exception: pass
        if show: print(msg, flush=True)
def err(msg, exc=False):
    """Registra un error: en el log, en el archivo de errores de esta ejecución y en pantalla."""
    import traceback
    txt = f"{now()} ERROR: {msg}" + ("\n" + traceback.format_exc() if exc else "")
    with _loglock:
        try:
            if not _files["err"]: _files["err"] = nuevo_archivo("duckErrores")
            with open(_files["err"], "a", encoding="utf-8") as f: f.write(txt + "\n")
        except Exception: pass
    log(f"ERROR: {msg}", False)
    print(f"ERROR: {msg}", flush=True)
def finalizar():
    """Renombra los archivos de log/errores a la fecha-hora de su última escritura."""
    for k in ("log", "err"):
        fn = _files[k]
        if fn and os.path.exists(fn):
            suf = "duckLog" if k == "log" else "duckErrores"
            new = os.path.join(HOME, f"{ts_file(os.path.getmtime(fn))}{suf}.txt"); n = 2
            while os.path.exists(new) and new != fn: new = new[:-4] + f"-{n}.txt"; n += 1
            if new != fn:
                try: os.rename(fn, new); fn = new
                except Exception: pass
            _files[k] = fn
    if _files["log"]: print(f"Log: {_files['log']}")
    if _files["err"]: print(f"Errores: {_files['err']}")

def load_cfg():
    os.makedirs(HOME, exist_ok=True)
    old = os.path.join(os.path.expanduser("~"), "duck")      # versión anterior guardaba en ~/duck
    if old != HOME and not os.path.exists(DB) and os.path.exists(os.path.join(old, "duck.db")):
        for f in ("duck.db", "config.json"):
            if os.path.exists(os.path.join(old, f)) and not os.path.exists(os.path.join(HOME, f)): shutil.copy2(os.path.join(old, f), HOME)
    cfg = dict(DEFAULT_CFG)
    if os.path.exists(CFG):
        try:
            cfg.update(json.load(open(CFG, encoding="utf-8")))
            if cfg.get("cfg_version", 1) < 2:      # migración: nuevos valores por defecto (v1.0.3)
                cfg["cerrar_pestana"] = True; cfg["cfg_version"] = 2
                json.dump(cfg, open(CFG, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        except Exception as e: log(f"config.json ilegible: {e}", True)
    else:
        json.dump(DEFAULT_CFG, open(CFG, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return cfg

# ------------------------------------------------------------------ países / fechas
# Región de DuckDuckGo (parámetro kl). wt-wt = sin región.
PAISES = {
    "es": "es-es", "espana": "es-es", "mx": "mx-es", "mexico": "mx-es", "ar": "ar-es", "argentina": "ar-es",
    "cl": "cl-es", "chile": "cl-es", "co": "co-es", "colombia": "co-es", "pe": "pe-es", "peru": "pe-es",
    "ve": "ve-es", "venezuela": "ve-es", "uy": "uy-es", "uruguay": "uy-es", "latam": "xl-es",
    "us": "us-en", "eeuu": "us-en", "usa": "us-en", "uk": "uk-en", "gb": "uk-en", "reinounido": "uk-en",
    "ie": "ie-en", "irlanda": "ie-en", "ca": "ca-en", "canada": "ca-en", "au": "au-en", "australia": "au-en",
    "fr": "fr-fr", "francia": "fr-fr", "de": "de-de", "alemania": "de-de", "it": "it-it", "italia": "it-it",
    "pt": "pt-pt", "portugal": "pt-pt", "br": "br-pt", "brasil": "br-pt", "ch": "ch-de", "suiza": "ch-de",
    "ch-fr": "ch-fr", "at": "at-de", "austria": "at-de", "nl": "nl-nl", "paisesbajos": "nl-nl", "holanda": "nl-nl",
    "be": "be-fr", "belgica": "be-fr", "be-nl": "be-nl", "se": "se-sv", "suecia": "se-sv", "no": "no-no",
    "noruega": "no-no", "dk": "dk-da", "dinamarca": "dk-da", "fi": "fi-fi", "finlandia": "fi-fi",
    "pl": "pl-pl", "polonia": "pl-pl", "gr": "gr-el", "grecia": "gr-el", "tr": "tr-tr", "turquia": "tr-tr",
    "jp": "jp-jp", "japon": "jp-jp", "cn": "cn-zh", "china": "cn-zh", "in": "in-en", "india": "in-en",
    "ru": "ru-ru", "rusia": "ru-ru", "za": "za-en", "sudafrica": "za-en",
}
SIN_PAIS = {"", "ninguno", "ninguna", "sin", "none", "no", "mundo", "wt", "todos", "cualquiera"}
NOMBRE_KL = {"wt-wt": "Sin país"}
def kl_list(pais, cfg):
    """pais: None -> defecto; 'ninguno' -> wt-wt; 'fr,de,it' -> varios; también acepta códigos kl crudos (xx-yy)."""
    if pais is None: pais = cfg.get("pais_defecto", "es")
    out = []
    for p in re.split(r"[,; ]+", pais.strip()):
        k = norm(p).replace(" ", "")
        if k in SIN_PAIS: kl = "wt-wt"
        elif k in PAISES: kl = PAISES[k]
        elif re.fullmatch(r"[a-z]{2}-[a-z]{2}", k): kl = k
        else: raise SystemExit(f"País no reconocido: '{p}'. Usa códigos como es, fr, de, it, mx, us, uk... o 'ninguno'. Ver: duck.py paises")
        if kl not in out: out.append(kl)
    return out or ["wt-wt"]

def parse_fecha(s):
    s = norm(s)
    if s in ("hoy",): return date.today()
    if s in ("ayer",): return date.today() - timedelta(days=1)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try: return datetime.strptime(s, fmt).date()
        except ValueError: pass
    raise SystemExit(f"Fecha no válida: '{s}'. Formato: AAAA-MM-DD o DD/MM/AAAA")
def df_param(a):
    """Devuelve (df, etiqueta). df: d,w,m,y o AAAA-MM-DD..AAAA-MM-DD"""
    if getattr(a, "ultimo_mes", False): return "m", "último mes"
    per = norm(getattr(a, "periodo", None) or "")
    if per in ("dia", "d", "24h", "hoy"): return "d", "último día"
    if per in ("semana", "w", "7d"): return "w", "última semana"
    if per in ("mes", "m", "30d"): return "m", "último mes"
    if per in ("ano", "año", "y", "anio", "365d"): return "y", "último año"
    if per not in ("", "todo", "siempre", "cualquiera"): raise SystemExit(f"--periodo desconocido: {per} (dia, semana, mes, año, todo)")
    f, d, h = getattr(a, "fecha", None), getattr(a, "desde", None), getattr(a, "hasta", None)
    if f:
        x = parse_fecha(f); return f"{x}..{x}", f"el {x}"
    if d or h:
        x = parse_fecha(d) if d else date(2000, 1, 1); y = parse_fecha(h) if h else date.today()
        if x > y: x, y = y, x
        return f"{x}..{y}", f"{x} a {y}"
    return None, "cualquier fecha"

def build_url(q, kl, df, segura=None):
    u = f"https://duckduckgo.com/?q={quote_plus(q)}&kl={kl}&ia=web"
    if df: u += f"&df={df}"
    if segura: u += "&kp=" + {"estricta": "1", "moderada": "-1", "off": "-2", "no": "-2"}.get(norm(segura), "-1")
    return u

# ------------------------------------------------------------------ motores de búsqueda
# estado: "verificado" = probado con una página real guardada; "heurístico" = selectores/URL de mi conocimiento del sitio,
# sin poder probarlos en un móvil real: si fallan, el diagnóstico (duckDiag.txt) permite corregirlos rápido.
def cc_lang(kl):
    if not kl or kl == "wt-wt": return None, None
    a, b = kl.split("-"); return a, b
def df_tipo(df):
    """df: None | 'd'|'w'|'m'|'y' | 'AAAA-MM-DD..AAAA-MM-DD'  ->  ('rel', v) | ('rango', date, date) | None"""
    if not df: return None
    if ".." in df:
        x, y = df.split(".."); return ("rango", datetime.strptime(x, "%Y-%m-%d").date(), datetime.strptime(y, "%Y-%m-%d").date())
    return ("rel", df)
def _rango_de(t):
    if t[0] == "rango": return t[1], t[2]
    dias = {"d": 1, "w": 7, "m": 30, "y": 365}[t[1]]; hoy = date.today(); return hoy - timedelta(days=dias), hoy
def _epoch_dias(d): return (d - date(1970, 1, 1)).days
def _q(s): return quote_plus(s)

def u_ddg(q, kl, df, p, seg): return build_url(q, kl, df, seg)
def u_google(q, kl, df, p, seg):
    cc, lg = cc_lang(kl); u = f"https://www.google.com/search?q={_q(q)}&pws=0&start={10*(p-1)}"
    if cc: u += f"&hl={lg}&gl={cc}"
    t = df_tipo(df)
    if t:
        if t[0] == "rel": u += f"&tbs=qdr:{t[1]}"
        else: u += f"&tbs=cdr:1,cd_min:{t[1].month}/{t[1].day}/{t[1].year},cd_max:{t[2].month}/{t[2].day}/{t[2].year}"
    return u
def u_bing(q, kl, df, p, seg):
    cc, lg = cc_lang(kl); u = f"https://www.bing.com/search?q={_q(q)}&first={1+10*(p-1)}"
    if cc: u += f"&cc={cc.upper()}&setlang={lg}-{cc.upper()}"
    t = df_tipo(df)
    if t:
        a, b = _rango_de(t)
        if t[0] == "rel" and t[1] in ("d", "w", "m"): f = {"d": "ez1", "w": "ez2", "m": "ez3"}[t[1]]
        else: f = f"ez5_{_epoch_dias(a)}_{_epoch_dias(b)}"
        u += "&filters=" + quote_plus(f'ex1:"{f}"')
    return u
def u_brave(q, kl, df, p, seg):
    cc, lg = cc_lang(kl); u = f"https://search.brave.com/search?q={_q(q)}&source=web&offset={p-1}"
    if cc: u += f"&country={cc}"
    t = df_tipo(df)
    if t: u += "&tf=" + ({"d": "pd", "w": "pw", "m": "pm", "y": "py"}[t[1]] if t[0] == "rel" else f"{t[1]}to{t[2]}")
    return u
def u_yahoo(q, kl, df, p, seg):
    cc, lg = cc_lang(kl); u = f"https://search.yahoo.com/search?p={_q(q)}&b={1+10*(p-1)}"
    if lg: u += f"&vl=lang_{lg}"
    t = df_tipo(df)
    if t and t[0] == "rel" and t[1] in ("d", "w", "m"): u += f"&btf={t[1]}"
    return u
def u_startpage(q, kl, df, p, seg):
    u = f"https://www.startpage.com/do/search?query={_q(q)}&page={p}"
    t = df_tipo(df)
    if t and t[0] == "rel": u += f"&with_date={t[1]}"
    return u
def u_mojeek(q, kl, df, p, seg):
    cc, lg = cc_lang(kl); u = f"https://www.mojeek.com/search?q={_q(q)}&s={1+10*(p-1)}"
    if cc: u += f"&arc={cc}"
    return u
def u_ecosia(q, kl, df, p, seg): return f"https://www.ecosia.org/search?q={_q(q)}&p={p-1}"
def u_searchch(q, kl, df, p, seg): return f"https://search.ch/web/?q={_q(q)}&pg={p}"
def u_swisscows(q, kl, df, p, seg): return f"https://swisscows.com/en/web?query={_q(q)}&offset={10*(p-1)}&region=de-CH"
def u_webde(q, kl, df, p, seg): return f"https://suche.web.de/web?q={_q(q)}&pg={p}"
def u_gmx(q, kl, df, p, seg): return f"https://suche.gmx.net/web?q={_q(q)}&pg={p}"
def u_metager(q, kl, df, p, seg): return f"https://metager.de/meta/meta.ger3?eingabe={_q(q)}&page={p}"

# id: (nombre, función URL, paginación, solo-países (None = en todas partes), filtros de fecha admitidos, estado)
ENGINES = {
    "ddg":       ("DuckDuckGo",   u_ddg,       "scroll", None,   {"rel", "rango"}, "verificado"),
    "google":    ("Google",       u_google,    "url",    None,   {"rel", "rango"}, "heurístico"),
    "bing":      ("Bing",         u_bing,      "url",    None,   {"rel", "rango"}, "heurístico"),
    "brave":     ("Brave Search", u_brave,     "url",    None,   {"rel", "rango"}, "heurístico"),
    "yahoo":     ("Yahoo",        u_yahoo,     "url",    None,   {"rel"},          "heurístico"),
    "startpage": ("Startpage",    u_startpage, "url",    None,   {"rel"},          "heurístico"),
    "mojeek":    ("Mojeek",       u_mojeek,    "url",    None,   set(),            "heurístico"),
    "ecosia":    ("Ecosia",       u_ecosia,    "url",    None,   set(),            "heurístico"),
    "searchch":  ("search.ch",    u_searchch,  "url",    {"ch"},       set(),      "heurístico"),
    "swisscows": ("Swisscows",    u_swisscows, "url",    {"ch"},       set(),      "heurístico"),
    "webde":     ("web.de",       u_webde,     "url",    {"de"},       set(),      "heurístico"),
    "gmx":       ("GMX Suche",    u_gmx,       "url",    {"de"},       set(),      "heurístico"),
    "metager":   ("MetaGer",      u_metager,   "url",    {"de"},       set(),      "heurístico"),
}
GENERALES = [k for k, v in ENGINES.items() if v[3] is None]
LOCALES = [k for k, v in ENGINES.items() if v[3] is not None]

def seleccionar_motores(spec, kls, cfg, forzar=False):
    """Devuelve (lista de (motor, kl), avisos). Los motores locales (CH/DE) solo se usan para esos países."""
    spec = spec or cfg.get("motores_defecto", "ddg")
    ids = []
    for t in re.split(r"[,; ]+", norm(spec).strip()):
        if not t: continue
        if t in ("todos", "todo", "all"): ids += GENERALES + LOCALES
        elif t in ("generales", "general"): ids += GENERALES
        elif t in ("locales", "local"): ids += LOCALES
        elif t in ("duckduckgo", "duck"): ids.append("ddg")
        elif t in ("web.de",): ids.append("webde")
        elif t in ("search.ch", "searchch"): ids.append("searchch")
        elif t in ENGINES: ids.append(t)
        else: raise SystemExit(f"Motor desconocido: '{t}'. Motores: {', '.join(ENGINES)} | grupos: todos, generales, locales. Ver: duck.py motores")
    ids = list(dict.fromkeys(ids)); pares = []; avisos = []
    for m in ids:
        solo = ENGINES[m][3]
        for kl in kls:
            cc, _ = cc_lang(kl)
            if solo and not forzar and cc not in solo:
                aviso = f"{ENGINES[m][0]} solo se usa en {'/'.join(sorted(x.upper() for x in solo))}: no aplicable a {kl} (usa --forzar-local para obligarlo)"
                if aviso not in avisos: avisos.append(aviso)
                continue
            pares.append((m, kl))
    return pares, avisos

def construir_runs(q, pares, df, seg, npag, minres):
    runs = []; avisos = []; tdf = df_tipo(df)
    for m, kl in pares:
        nombre, fn, pag, solo, filtros, estado = ENGINES[m]
        df_m = df
        if tdf and tdf[0] not in filtros:
            # y/rango en motores que solo admiten d/w/m: se busca sin filtro y se avisa
            avisos.append(f"{nombre}: no admite este filtro de fecha ({ {'d':'último día','w':'última semana','m':'último mes','y':'último año'}.get(df, df) }); se busca SIN filtrar fecha")
            df_m = None
        elif tdf and tdf[0] == "rel" and m in ("yahoo",) and tdf[1] == "y":
            avisos.append(f"{nombre}: no admite 'último año'; se busca SIN filtrar fecha"); df_m = None
        if pag == "scroll":
            runs.append({"motor": m, "kl": kl, "url": fn(q, kl, df_m, 1, seg), "pag": "scroll"})
        else:
            n = 30 if minres else max(npag, 1)
            urls = [fn(q, kl, df_m, i, seg) for i in range(1, n + 1)]
            runs.append({"motor": m, "kl": kl, "url": urls[0], "urls": urls, "pag": "url"})
    return runs, list(dict.fromkeys(avisos))

def urlkey(u):
    try:
        from urllib.parse import urlsplit, parse_qsl, urlencode
        s = urlsplit(u.strip()); host = s.netloc.lower()
        host = host[4:] if host.startswith("www.") else host
        path = s.path.rstrip("/") or ""
        qs = [(k, v) for k, v in parse_qsl(s.query) if not k.lower().startswith(("utm_", "fbclid", "gclid", "ref"))]
        return host + path + (("?" + urlencode(sorted(qs))) if qs else "")
    except Exception: return u

def unificar(res_runs, desde_pagina=1):
    """Une los resultados de todos los motores/países: sin duplicados, puntuación por rango (RRF) y lista de motores."""
    g = {}; orden = 0
    for run in res_runs:
        motor, kl = run.get("motor", "ddg"), run.get("kl"); rango = 0; vistos_run = set()
        for pg in sorted(run.get("pages", []), key=lambda x: x["page"]):
            for it in pg.get("items", []):
                k = urlkey(it["url"])
                if k in vistos_run: continue
                vistos_run.add(k); rango += 1
                if pg["page"] < desde_pagina: continue
                if k not in g:
                    orden += 1; g[k] = dict(it, orden0=orden, motores={}, kls=[], score=0.0, pagina=pg["page"])
                e = g[k]
                e["motores"][motor] = min(e["motores"].get(motor, 10**6), rango)
                if kl and kl not in e["kls"]: e["kls"].append(kl)
                e["score"] += 1.0 / (60 + rango)
                e["pagina"] = min(e["pagina"], pg["page"])
                if len(it.get("extracto") or "") > len(e.get("extracto") or ""): e["extracto"] = it["extracto"]
                if not e.get("titulo") and it.get("titulo"): e["titulo"] = it["titulo"]
                if not e.get("fecha_rel") and it.get("fecha_rel"): e["fecha_rel"] = it["fecha_rel"]
    return sorted(g.values(), key=lambda e: (-e["score"], e["orden0"]))

# ------------------------------------------------------------------ base de datos
def db():
    os.makedirs(HOME, exist_ok=True)
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.create_function("norm", 1, norm)
    c.executescript("""
    CREATE TABLE IF NOT EXISTS busquedas(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, consulta TEXT, enviada TEXT, paises TEXT, fecha TEXT,
      paginas INTEGER, total INTEGER, estado TEXT, urls TEXT, filtros TEXT);
    CREATE TABLE IF NOT EXISTS resultados(
      id INTEGER PRIMARY KEY AUTOINCREMENT, busqueda_id INTEGER, kl TEXT, pagina INTEGER, pos INTEGER, orden INTEGER,
      titulo TEXT, url TEXT, sitio TEXT, url_mostrada TEXT, fecha_rel TEXT, extracto TEXT, ts TEXT,
      UNIQUE(busqueda_id, url));
    CREATE TABLE IF NOT EXISTS ia(
      id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, prompt TEXT, modelo TEXT, web_pedida TEXT, web_usada INTEGER,
      respuesta TEXT, razonamiento TEXT, consultas TEXT, fuentes TEXT, segundos INTEGER, interruptor TEXT);
    """)
    def col(t, n, tipo):
        if n not in [r[1] for r in c.execute(f"PRAGMA table_info({t})")]: c.execute(f"ALTER TABLE {t} ADD COLUMN {n} {tipo}")
    col("resultados", "motor", "TEXT"); col("resultados", "puntuacion", "REAL"); col("busquedas", "motores", "TEXT")
    return c

# ------------------------------------------------------------------ servidor local
class State:
    def __init__(self):
        self.job = None; self.delivered = False; self.result = None
        self.last_poll = 0.0; self.polls = 0; self.cv = threading.Condition()
        self.show_logs = True; self.ext_version = None

S = State()
SHELL_MODE = [False]   # en el shell las pestañas se mantienen abiertas para "mas"
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def do_OPTIONS(self):
        self.send_response(204)
        for k, v in (("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Methods", "GET,POST,OPTIONS"), ("Access-Control-Allow-Headers", "Content-Type")):
            self.send_header(k, v)
        self.end_headers()
    def do_GET(self):
        if self.path.startswith("/ping"): return self._send({"app": "duck", "version": VERSION})
        if self.path.startswith("/poll"):
            try:
                from urllib.parse import urlsplit, parse_qs
                v = (parse_qs(urlsplit(self.path).query).get("v") or [None])[0]
                if v: S.ext_version = v
            except Exception: pass
            with S.cv:
                S.last_poll = time.time(); S.polls += 1
                if S.job and not S.delivered:
                    S.delivered = True; return self._send(S.job)
            return self._send({})
        self._send({"error": "ruta"}, 404)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try: data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception: data = {}
        if self.path.startswith("/log"):
            log(f"[ext] {data.get('msg')}", S.show_logs); return self._send({"ok": True})
        if self.path.startswith("/result"):
            with S.cv:
                S.result = data; S.cv.notify_all()
            return self._send({"ok": True})
        self._send({"error": "ruta"}, 404)

def start_server(cfg):
    port = int(cfg["puerto"])
    for p in (port, port + 1, port + 2):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), H)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            log(f"servidor local en 127.0.0.1:{p}")
            return srv, p
        except OSError: continue
    raise SystemExit(f"No puedo abrir el puerto {port} (¿otra copia de duck.py abierta?). Cierra la otra o cambia 'puerto' en {CFG}")

# ------------------------------------------------------------------ Firefox / Android
def sh(cmd, timeout=15):
    try: return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except Exception as e: return None
def firefox_pkg(cfg):
    p = cfg.get("firefox", "auto")
    if p and p != "auto": return p
    r = sh(["pm", "list", "packages"])
    pk = []
    if r and r.stdout:
        pk = [l.split(":", 1)[1].strip() for l in r.stdout.splitlines() if re.search(r"mozilla|fenix|firefox", l, re.I)]
    for pref in ("org.mozilla.firefox", "org.mozilla.fenix", "org.mozilla.firefox_beta", "org.mozilla.fennec_aurora"):
        if pref in pk: return pref
    return pk[0] if pk else "org.mozilla.firefox"
def traer_firefox(cfg):
    pkg = firefox_pkg(cfg)
    r = sh(["am", "start", "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", "-p", pkg])
    if not r: log("am no disponible (¿no estás en Termux?)")
    return pkg
def abrir_url_firefox(url, cfg):
    pkg = firefox_pkg(cfg)
    r = sh(["am", "start", "-a", "android.intent.action.VIEW", "-d", url, "-p", pkg])
    if r is None or r.returncode != 0:
        r2 = sh(["termux-open-url", url])
        if r2 is None or r2.returncode != 0:
            print(f"No pude abrir Firefox automáticamente. Abre a mano:\n  {url}"); return False
    return True
def volver_termux():
    sh(["am", "start", "-n", "com.termux/com.termux.app.TermuxActivity"])

# ------------------------------------------------------------------ ejecutar trabajo
def _ver(v): return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)
def ext_admite_motores(): return _ver(S.ext_version) >= (1, 3, 0)

def esperar_extension(cfg, espera=45):
    if time.time() - S.last_poll < 8: return True
    print("Esperando a la extensión Duck Bridge en Firefox...", flush=True)
    pkg = traer_firefox(cfg)
    t0 = time.time()
    while time.time() - t0 < espera:
        if time.time() - S.last_poll < 8: return True
        time.sleep(0.5)
    err(f"La extensión no responde (Firefox: {pkg}). ¿Está instalada duck.xpi y Firefox abierto? Ver 'duck.py estado' y el manual.")
    return False

def _res_sin_chats(res):
    """Copia del resultado de export_chats sin el TEXTO de los chats (el diagnóstico y el log no deben guardarlos)."""
    out = {k: v for k, v in res.items() if k != "origenes"}; out["origenes"] = []
    for o in res.get("origenes", []):
        o2 = {k: v for k, v in o.items() if k not in ("savedAIChats", "otras", "idb")}
        sc = o.get("savedAIChats"); o2["savedAIChats"] = {"n_chats": len(lista_chats(sc))} if sc is not None else None
        o2["otras"] = sorted((o.get("otras") or {}).keys())
        idb = o.get("idb") or {}
        o2["idb"] = {"error": idb.get("error"), "bases": [{"nombre": b.get("nombre"), "error": b.get("error"),
                     "almacenes": [{k: v for k, v in st.items() if k != "datos"} | {"con_datos": bool(st.get("datos"))} for st in b.get("almacenes") or []]}
                     for b in idb.get("bases") or []]}
        out["origenes"].append(o2)
    return out

def run_job(job, cfg, limite=None):
    if not esperar_extension(cfg): return None
    if cfg.get("traer_firefox", True): traer_firefox(cfg)
    job["id"] = uuid.uuid4().hex[:8]
    with S.cv:
        S.result = None; S.delivered = False; S.job = job
    log(f"trabajo {job['id']}: {json.dumps({k: v for k, v in job.items() if k != 'prompt'}, ensure_ascii=False)[:600]}")
    t0 = time.time(); limite = limite or 900
    with S.cv:
        while S.result is None and time.time() - t0 < limite:
            S.cv.wait(timeout=1.0)
        res = S.result; S.job = None
    if cfg.get("volver_termux", True): volver_termux()
    if res is None:
        err("Tiempo agotado esperando a la extensión."); return None
    res_diag = _res_sin_chats(res) if job.get("type") == "export_chats" else res
    log("resultado crudo: " + json.dumps(res_diag, ensure_ascii=False)[:1500])
    try:
        fn = nuevo_archivo("duckDiag")
        with open(fn, "w", encoding="utf-8") as f:
            f.write(f"DIAGNÓSTICO duck.py v{VERSION} ({now()})  extensión: {S.ext_version or 'anterior a 1.3.0 (no informa de su versión)'}\n\nTRABAJO ENVIADO A LA EXTENSIÓN:\n")
            f.write(json.dumps({k: v for k, v in job.items() if k != "prompt"}, ensure_ascii=False, indent=2))
            f.write("\n\nRESULTADO CRUDO DE LA EXTENSIÓN:\n" + json.dumps(res_diag, ensure_ascii=False, indent=2) + "\n")
        print(f"Diagnóstico: {fn}")
    except Exception as e: log(f"no pude escribir el diagnóstico: {e!r}")
    return res

# ------------------------------------------------------------------ búsqueda
def _g(r, k):
    try: return r[k]
    except (IndexError, KeyError): return None
def fmt_lista(rows, ancho=100):
    out = []
    for i, r in enumerate(rows, 1):
        titulo = textwrap.shorten(r["titulo"] or "(sin título)", ancho, placeholder="...")
        out.append(f"{i:>3}. {titulo}")
        out.append(f"     {r['url']}")
        mot = _g(r, "motor") or ""
        meta = " | ".join(x for x in (r["sitio"], r["fecha_rel"], f"pág {r['pagina']}", r["kl"], (f"motores: {mot}" if mot else "")) if x)
        if meta: out.append(f"     [{meta}]")
        if r["extracto"]: out.extend("     " + l for l in textwrap.wrap(r["extracto"], 92)[:3])
        out.append("")
    return "\n".join(out)

def guardar_txt(bid, c, termino, resumen="", por_motor=""):
    b = c.execute("SELECT * FROM busquedas WHERE id=?", (bid,)).fetchone()
    rows = c.execute("SELECT * FROM resultados WHERE busqueda_id=? ORDER BY orden", (bid,)).fetchall()
    fn = nuevo_archivo(camel(termino))          # AAAA-MM-DD-HH-MM-SS<terminoDeBusqueda>.txt
    cab = [f"BÚSQUEDA {bid}  ({b['ts']})", f"Consulta : {b['consulta']}", f"Motores  : {_g(b, 'motores') or 'ddg'}",
           f"Países   : {b['paises']}", f"Fecha    : {b['fecha']}", f"Páginas  : {b['paginas']}   Resultados únicos: {len(rows)}",
           f"Filtros vistos: {b['filtros']}", "=" * 100, "RESULTADOS UNIFICADOS (sin duplicados; orden por coincidencia entre motores y posición)", "=" * 100, ""]
    cola = ""
    if resumen: cola += "\n" + "=" * 100 + "\nRESUMEN POR MOTOR\n" + "=" * 100 + "\n" + resumen + "\n"
    if por_motor: cola += "\n" + "=" * 100 + "\nORDEN ORIGINAL EN CADA MOTOR\n" + "=" * 100 + "\n" + por_motor + "\n"
    open(fn, "w", encoding="utf-8").write("\n".join(cab) + fmt_lista(rows) + cola)
    return fn

def cmd_buscar(a, cfg):
    q = " ".join(a.consulta).strip()
    if not q: raise SystemExit("Falta el texto a buscar.")
    if a.sitio: q += " site:" + a.sitio.replace("https://", "").replace("http://", "").strip("/")
    if a.sin_pais: pais = "ninguno"
    elif a.paises: pais = a.paises
    else: pais = a.pais
    kls = kl_list(pais, cfg)
    df, df_txt = df_param(a)
    npag = max(1, a.paginas or cfg.get('paginas_defecto', 3)); a.paginas = npag
    minres = max(0, a.resultados or 0)
    pares, avisos = seleccionar_motores(a.motores, kls, cfg, a.forzar_local)
    if not pares: raise SystemExit("Ningún motor aplicable. " + " | ".join(avisos))
    if any(m != "ddg" for m, _ in pares):
        if not esperar_extension(cfg): return None            # el error ya se ha registrado
        if not ext_admite_motores():
            quitados = sorted({ENGINES[m][0] for m, _ in pares if m != "ddg"})
            pares = [(m, kl) for m, kl in pares if m == "ddg"]
            avisos.append(f"Tu extensión Duck Bridge es anterior a 1.3.0 y solo sabe DuckDuckGo: se omiten {', '.join(quitados)}. Instala Duck Bridge 1.3.0 o superior (ver manual).")
            if not pares: raise SystemExit("Ningún motor aplicable con esta extensión. " + avisos[-1])
    runs, av2 = construir_runs(q, pares, df, a.segura, npag, minres); avisos += av2
    motores_txt = ",".join(dict.fromkeys(m for m, _ in pares))
    print(f"Buscando: {q}\n  Motores: {motores_txt} | País/región: {', '.join(NOMBRE_KL.get(k, k) for k in kls)} | Fecha: {df_txt} | Páginas: {npag}" + (f" | Mínimo de resultados: {minres}" if minres else ""), flush=True)
    for x in avisos: print("  AVISO:", x); log("AVISO: " + x)
    job = {"type": "search", "runs": runs, "pages": npag, "delay": cfg["retardo"], "timeout": cfg["timeout"], "diag": bool(a.diag),
           "min_results": minres, "close_tab": cfg.get("cerrar_pestana", True) and not SHELL_MODE[0], "continue": bool(getattr(a, "_continuar", False))}
    res = run_job(job, cfg, limite=300 + 120 * len(runs) * max(1, npag))
    if not res: return None
    if res.get("error"): err("Error de la extensión: " + str(res["error"]) + " " + str(res.get("stack", ""))); return None
    c = db(); filt = []; estados = []; resumen = []; por_motor = []
    for run in res.get("runs", []):
        motor, kl = run.get("motor", "ddg"), run["kl"]; nombre = ENGINES.get(motor, (motor,))[0]
        n = sum(len(pg.get("items", [])) for pg in run.get("pages", []))
        f = run.get("filtros") or {}
        filt.append(f"{motor}/{kl}: " + (f"región='{f.get('region','?')}' fecha='{f.get('fecha','?')}'" if motor == "ddg" else (f.get("url") or run.get("url") or "")[:110]))
        est = run.get("status", "ok")
        if est != "ok":
            estados.append(f"{motor}/{kl}:{est}"); err(f"[{motor}/{kl}] búsqueda no completada: {est} {run.get('error') or ''}")
        elif n == 0:
            err(f"[{motor}/{kl}] 0 resultados extraídos (¿cambió la página del motor? revisa duckDiag.txt)")
        resumen.append(f"{nombre:<14} {kl:<6} {n:>4} resultados  páginas: {len(run.get('pages', []))}  estado: {est}" + (f"  método: {run.get('metodo')}" if run.get("metodo") else "") + (f"  ({run.get('error')})" if run.get("error") else ""))
        por_motor.append(f"--- {nombre} [{kl}] ---")
        i = 0
        for pg in sorted(run.get("pages", []), key=lambda x: x["page"]):
            for it in pg.get("items", []):
                i += 1; por_motor.append(f"{i:>3}. {textwrap.shorten(it.get('titulo') or '', 80, placeholder='...')}  {it['url']}")
    unidos = unificar(res.get("runs", []), a.desde_pagina)
    cur = c.execute("INSERT INTO busquedas(ts,consulta,enviada,paises,fecha,paginas,total,estado,urls,filtros,motores) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (now(), q, q, ",".join(kls), df_txt, npag, len(unidos), "ok" if not estados else ";".join(estados), json.dumps([r["url"] for r in runs]), " | ".join(filt), motores_txt))
    bid = cur.lastrowid
    for i, e in enumerate(unidos, 1):
        mot = " ".join(f"{m}#{r}" for m, r in sorted(e["motores"].items(), key=lambda x: x[1]))
        try:
            c.execute("INSERT INTO resultados(busqueda_id,kl,pagina,pos,orden,titulo,url,sitio,url_mostrada,fecha_rel,extracto,ts,motor,puntuacion) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (bid, ",".join(e["kls"]), e["pagina"], e.get("pos"), i, e["titulo"], e["url"], e.get("sitio"), e.get("url_mostrada"), e.get("fecha_rel"), e.get("extracto"), now(), mot, round(e["score"], 5)))
        except sqlite3.IntegrityError: pass
    c.commit()
    rows = c.execute("SELECT * FROM resultados WHERE busqueda_id=? ORDER BY orden", (bid,)).fetchall()
    fn = guardar_txt(bid, c, " ".join(a.consulta), "\n".join(resumen), "\n".join(por_motor))
    print()
    if rows: print(fmt_lista(rows))
    print("Resumen por motor:"); [print("  " + x) for x in resumen]
    print(f"\nGuardados {len(rows)} resultados únicos en la base local (búsqueda nº {bid}).\nFiltros -> {' | '.join(filt)}\nTXT: {fn}")
    if estados:
        print("Avisos:", ", ".join(estados), "(captcha = resuélvelo en Firefox y repite; sin_resultados = nada para esos filtros o la página del motor cambió)")
    if a.abrir and rows:
        for n in a.abrir: abrir_n(c, bid, n, cfg)
    return bid

# ------------------------------------------------------------------ consultas locales
def ultima_busqueda(c):
    r = c.execute("SELECT id FROM busquedas ORDER BY id DESC LIMIT 1").fetchone()
    return r["id"] if r else None
def cmd_historial(a, cfg):
    c = db()
    rows = c.execute("SELECT * FROM busquedas ORDER BY id DESC LIMIT ?", (a.n,)).fetchall()
    if not rows: print("Sin búsquedas guardadas."); return
    print(f"{'ID':>4}  {'Fecha':<19}  {'Res':>4}  {'Países':<12} {'Fecha filtro':<18} Consulta")
    for r in rows:
        print(f"{r['id']:>4}  {r['ts']:<19}  {r['total']:>4}  {textwrap.shorten(r['paises'],12):<12} {textwrap.shorten(r['fecha'],18):<18} {r['consulta']}")
    ia = c.execute("SELECT id, ts, prompt FROM ia ORDER BY id DESC LIMIT 5").fetchall()
    if ia:
        print("\nÚltimas consultas a Duck.ai (duck.py ia-ver ID):")
        for r in ia: print(f"{r['id']:>4}  {r['ts']:<19}  {textwrap.shorten(r['prompt'], 70)}")
def cmd_ver(a, cfg):
    c = db(); bid = a.id or ultima_busqueda(c)
    if not bid: print("No hay búsquedas."); return
    q = "SELECT * FROM resultados WHERE busqueda_id=?"; p = [bid]
    if a.pagina: q += " AND pagina=?"; p.append(a.pagina)
    rows = c.execute(q + " ORDER BY orden", p).fetchall()
    b = c.execute("SELECT * FROM busquedas WHERE id=?", (bid,)).fetchone()
    print(f"Búsqueda {bid}: {b['consulta']}  [{b['paises']} | {b['fecha']}]  {len(rows)} resultados\n")
    print(fmt_lista(rows))
def cmd_local(a, cfg):
    c = db(); terms = [norm(t) for t in " ".join(a.texto).split()]
    q = "SELECT r.*, b.consulta FROM resultados r JOIN busquedas b ON b.id=r.busqueda_id WHERE " + " AND ".join(["norm(coalesce(r.titulo,'')||' '||coalesce(r.extracto,'')||' '||r.url||' '||coalesce(r.sitio,'')) LIKE ?"] * len(terms))
    rows = c.execute(q + " ORDER BY r.id DESC LIMIT ?", [f"%{t}%" for t in terms] + [a.limite]).fetchall()
    print(f"{len(rows)} coincidencias en la base local:\n")
    for r in rows:
        print(f"[búsq {r['busqueda_id']} nº{r['orden']}] {r['titulo']}\n     {r['url']}\n     (consulta: {r['consulta']})\n")
    ia = c.execute("SELECT id, prompt, respuesta FROM ia WHERE " + " AND ".join(["norm(prompt||' '||respuesta) LIKE ?"] * len(terms)) + " ORDER BY id DESC LIMIT 10", [f"%{t}%" for t in terms]).fetchall()
    for r in ia: print(f"[Duck.ai {r['id']}] {textwrap.shorten(r['prompt'], 80)}")
def abrir_n(c, bid, n, cfg):
    r = c.execute("SELECT url, titulo FROM resultados WHERE busqueda_id=? AND orden=?", (bid, n)).fetchone()
    if not r: print(f"No existe el resultado {n} en la búsqueda {bid}."); return
    print(f"Abriendo en Firefox: {r['titulo']}\n  {r['url']}"); abrir_url_firefox(r["url"], cfg)
def cmd_abrir(a, cfg):
    c = db()
    for x in a.destino:
        if re.match(r"^(https?://|about:)", x): print("Abriendo", x); abrir_url_firefox(x, cfg)
        elif re.fullmatch(r"\d+", x): abrir_n(c, a.busqueda or ultima_busqueda(c), int(x), cfg)
        elif "." in x and " " not in x: abrir_url_firefox("https://" + x, cfg)
        else: print(f"No entiendo '{x}': número de resultado o URL.")
def cmd_abrir_busqueda(a, cfg):
    c = db(); b = c.execute("SELECT * FROM busquedas WHERE id=?", (a.id or ultima_busqueda(c),)).fetchone()
    for u in json.loads(b["urls"]): abrir_url_firefox(u, cfg)

# ------------------------------------------------------------------ Duck.ai
def cmd_ia(a, cfg, diag=False):
    prompt = " ".join(a.pregunta).strip() if not diag else ""
    web = {"si": "on", "sí": "on", "on": "on", "no": "off", "off": "off", "auto": None}.get(norm(a.web), "on")
    job = {"type": "ai", "url": "https://duck.ai/", "prompt": prompt, "web": web, "new_chat": True,
           "timeout": cfg["ia_timeout"], "diag": diag, "close_tab": cfg.get("cerrar_pestana", True)}
    print(f"Duck.ai ({'diagnóstico' if diag else 'consulta'}): {prompt[:100]}  | búsqueda web: {a.web if not diag else '-'}", flush=True)
    res = run_job(job, cfg, limite=cfg["ia_timeout"] + 120)
    if not res: return
    if diag:
        print(json.dumps(res.get("web_interruptor"), ensure_ascii=False, indent=2))
        fn = nuevo_archivo("duckAiDiag", "json")
        json.dump(res, open(fn, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("Diagnóstico completo guardado en", fn, "(envíaselo a Claude si falla el interruptor web)"); return
    if res.get("error") and not res.get("respuesta"):
        err("Duck.ai: " + str(res["error"])); print(json.dumps({k: v for k, v in res.items() if k in ("titulo", "texto_pagina", "web_interruptor")}, ensure_ascii=False, indent=2)); return
    w = res.get("web_interruptor") or {}
    print(f"\nModelo: {res.get('modelo') or '?'} | Tiempo: {res.get('segundos')} s")
    est = f"interruptor 'búsqueda web': antes={w.get('estado_antes')}, después={w.get('estado_despues')}, pulsado={w.get('clic')}"
    print(est + (f" ({w['aviso']})" if w.get("aviso") else ""))
    usada = (res.get("web") or {}).get("usada")
    print("Búsqueda web usada en esta respuesta:", "SÍ" if usada else "NO")
    for cq in (res.get("web") or {}).get("consultas", []): print("  consulta web:", cq.get("consulta"))
    if res.get("aviso"): print("AVISO:", res["aviso"])
    print("\n" + "=" * 80 + "\n" + (res.get("respuesta") or "(vacía)") + "\n" + "=" * 80)
    if res.get("fuentes"):
        print("\nFuentes:")
        for i, f in enumerate(res["fuentes"], 1): print(f"{i:>3}. {f['titulo']}\n     {f['url']}")
    c = db()
    cur = c.execute("INSERT INTO ia(ts,prompt,modelo,web_pedida,web_usada,respuesta,razonamiento,consultas,fuentes,segundos,interruptor) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                    (now(), prompt, res.get("modelo"), a.web, 1 if usada else 0, res.get("respuesta"), res.get("razonamiento"),
                     json.dumps((res.get("web") or {}).get("consultas", []), ensure_ascii=False), json.dumps(res.get("fuentes", []), ensure_ascii=False),
                     res.get("segundos"), json.dumps(w, ensure_ascii=False)))
    c.commit(); iid = cur.lastrowid
    fn = nuevo_archivo(camel(prompt))
    with open(fn, "w", encoding="utf-8") as f:
        f.write(f"DUCK.AI {iid} ({now()})\nModelo: {res.get('modelo')}\nBúsqueda web usada: {'sí' if usada else 'no'}\n\nPREGUNTA:\n{prompt}\n\nRESPUESTA:\n{res.get('respuesta')}\n\n")
        if res.get("fuentes"): f.write("FUENTES:\n" + "\n".join(f"{i}. {x['titulo']} - {x['url']}" for i, x in enumerate(res["fuentes"], 1)) + "\n")
    print(f"\nGuardado como Duck.ai nº {iid}: {fn}")
def cmd_ia_ver(a, cfg):
    c = db(); r = c.execute("SELECT * FROM ia WHERE id=?", (a.id,)).fetchone() if a.id else c.execute("SELECT * FROM ia ORDER BY id DESC LIMIT 1").fetchone()
    if not r: print("No hay consultas a Duck.ai guardadas."); return
    print(f"Duck.ai {r['id']} ({r['ts']}) modelo {r['modelo']} web_usada={bool(r['web_usada'])}\n\nPREGUNTA: {r['prompt']}\n\n{r['respuesta']}\n")
    for i, f in enumerate(json.loads(r["fuentes"] or "[]"), 1): print(f"{i:>3}. {f['titulo']}\n     {f['url']}")

# ------------------------------------------------------------------ exportar chats de Duck.ai
URL_DUCKAI = "https://duck.ai/"
URL_DDG_CHAT = "https://duckduckgo.com/?q=DuckDuckGo+AI+Chat&ia=chat&duckai=1"

def lista_chats(sc):
    """savedAIChats puede ser {"chats":[...]} o directamente una lista."""
    if isinstance(sc, dict):
        for k in ("chats", "savedChats", "conversations"):
            if isinstance(sc.get(k), list): return sc[k]
    return sc if isinstance(sc, list) else []

def id_chat(c, i):
    return str(c.get("chatId") or c.get("id") or c.get("uuid") or f"{c.get('title','')}|{i}")


# ------------------------------------------------------------------ depuración de chats
CAMPOS_FECHA = ("lastEdit", "updatedAt", "createdAt", "timestamp", "date", "created", "modified", "time", "ts")
def parse_ts(v):
    """Convierte epoch (s o ms), ISO-8601 o cadena numérica en datetime local sin zona. None si no puede."""
    if v is None or v == "" or isinstance(v, (dict, list, bool)): return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{9,14}(\.\d+)?", v.strip())):
            x = float(v)
            if x > 1e11: x /= 1000.0
            return datetime.fromtimestamp(x)
        d = datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        if d.tzinfo: d = d.astimezone().replace(tzinfo=None)
        return d
    except Exception:
        return None

def fecha_real_chat(c):
    """(datetime, campo) con la fecha más reciente que se encuentre en el chat o en sus mensajes."""
    cands = []
    for k in CAMPOS_FECHA:
        d = parse_ts(c.get(k))
        if d: cands.append((d, k))
    for m in (c.get("messages") or []):
        if isinstance(m, dict):
            for k in CAMPOS_FECHA:
                d = parse_ts(m.get(k))
                if d: cands.append((d, "messages." + k))
    return max(cands, key=lambda x: x[0]) if cands else (None, None)

def buscar_chats_idb(x, prof=0, out=None):
    """Recorre datos de IndexedDB y devuelve los dicts que parecen chats (tienen 'messages' como lista)."""
    out = [] if out is None else out
    if prof > 8: return out
    if isinstance(x, dict):
        if isinstance(x.get("messages"), list): out.append(x)
        else:
            for v in x.values(): buscar_chats_idb(v, prof + 1, out)
    elif isinstance(x, list):
        for v in x: buscar_chats_idb(v, prof + 1, out)
    return out

def resumen_chats(lista, limite, con_titulos=False, top=40):
    fechas = []
    for i, c in enumerate(lista):
        if not isinstance(c, dict): continue
        d, campo = fecha_real_chat(c)
        fechas.append((d, campo, c, i))
    con = [f for f in fechas if f[0]]
    r = {"total": len(fechas), "con_fecha": len(con), "sin_fecha": len(fechas) - len(con),
         "mas_antiguo": min(con, key=lambda f: f[0])[0].isoformat(sep=" ", timespec="seconds") if con else None,
         "mas_reciente": max(con, key=lambda f: f[0])[0].isoformat(sep=" ", timespec="seconds") if con else None,
         "recientes_en_ventana": sum(1 for f in con if f[0] >= limite),
         "ids_con_fallback": sum(1 for f in fechas if not (f[2].get("chatId") or f[2].get("id") or f[2].get("uuid")))}
    ult = sorted(con, key=lambda f: f[0], reverse=True)[:top]
    r["ultimos"] = [{"fecha": f[0].isoformat(sep=" ", timespec="seconds"), "campo_fecha": f[1],
                     "id": id_chat(f[2], f[3])[:60], "mensajes": len(f[2].get("messages") or []),
                     "modelo": f[2].get("model"),
                     "titulo": (str(f[2].get("title") or "")[:40] if con_titulos else f"({len(str(f[2].get('title') or ''))} car.)")}
                    for f in ult]
    return r

def depurar_chats(res, chats, dups, a, carpeta, st, origen_efectivo):
    dias = int(getattr(a, "dias", 15) or 15)
    limite = datetime.now() - timedelta(days=dias)
    tit = bool(getattr(a, "titulos", False))
    rep = {"fecha": now(), "ventana_dias": dias, "limite": limite.isoformat(sep=" ", timespec="seconds"),
           "origen_pedido": origen_efectivo, "claves_respuesta_extension": {k: type(v).__name__ for k, v in res.items()},
           "error_extension": res.get("error"), "origenes": [], "duplicados_descartados": dups[:200],
           "n_duplicados_descartados": len(dups)}
    ids_final = {id_chat(c, i) for i, c in enumerate(chats)}
    hay_idb_reciente = False; hay_ls_reciente = False
    for o in res.get("origenes", []):
        sc = o.get("savedAIChats"); lc = lista_chats(sc)
        info = {"url_pedida": o.get("url_pedida"), "origen": o.get("origen"), "ok": o.get("ok"), "error": o.get("error"),
                "claves_origen": {k: (type(v).__name__ + (f"[{len(v)}]" if isinstance(v, (list, dict, str)) else "")) for k, v in o.items()},
                "localStorage_claves": o.get("claves"), "otras_claves": sorted((o.get("otras") or {}).keys()),
                "savedAIChats": resumen_chats(lc, limite, tit)}
        if info["savedAIChats"]["recientes_en_ventana"]: hay_ls_reciente = True
        # IndexedDB: ¿hay chats que NO están en el JSON final?
        idb = o.get("idb") or {}
        idb_info = {"error": idb.get("error"), "bases": []}
        for b in idb.get("bases") or []:
            bi = {"nombre": b.get("nombre"), "error": b.get("error"), "almacenes": []}
            for stn in b.get("almacenes") or []:
                datos = stn.get("datos")
                cand = buscar_chats_idb(datos) if datos else []
                ai = {k: v for k, v in stn.items() if k != "datos"}
                ai["tipo_datos"] = type(datos).__name__
                ai["registros"] = len(datos) if isinstance(datos, (list, dict)) else None
                ai["parecen_chats"] = len(cand)
                if cand:
                    rs = resumen_chats(cand, limite, tit); ai["resumen"] = rs
                    ai["no_estan_en_json_final"] = sum(1 for i, c in enumerate(cand) if id_chat(c, i) not in ids_final)
                    if rs["recientes_en_ventana"]: hay_idb_reciente = True
                elif datos:
                    ai["muestra_estructura"] = json.dumps(datos, ensure_ascii=False, default=str)[:300] if tit else \
                        (sorted(datos[0].keys())[:20] if isinstance(datos, list) and datos and isinstance(datos[0], dict) else None)
                bi["almacenes"].append(ai)
            idb_info["bases"].append(bi)
        info["indexedDB"] = idb_info
        rep["origenes"].append(info)
    rep["json_final"] = resumen_chats(chats, limite, tit, top=15)
    # Conclusiones automáticas
    conc = []
    n_or = len(res.get("origenes", []))
    if origen_efectivo == "auto" and n_or < 2:
        conc.append("MODO AUTO: la extensión solo consultó 1 origen (se detiene en cuanto encuentra chats). Los chats recientes pueden estar en el otro origen (duckduckgo.com). Prueba --origen ambos o --depurar.")
    if hay_idb_reciente and not rep["json_final"]["recientes_en_ventana"]:
        conc.append("CAUSA PROBABLE: los chats de los últimos %d días están en IndexedDB y el script los DESCARTA porque ya había chats en localStorage (línea 'if idb_datos and not chats')." % dias)
    elif hay_idb_reciente:
        falta = sum(al.get("no_estan_en_json_final", 0) for o in rep["origenes"] for b in o["indexedDB"]["bases"] for al in b["almacenes"])
        conc.append("Los chats recientes están en IndexedDB y " + ("SÍ han llegado al JSON final (correcto)." if not falta else f"{falta} NO han llegado al JSON final: revisa 'no_estan_en_json_final' en cada almacén."))
    if rep["n_duplicados_descartados"]:
        conc.append("Se descartaron %d chats por tener el mismo id (revisa 'duplicados_descartados': si el id es de fallback 'titulo|posicion' puede haberse perdido un chat distinto)." % rep["n_duplicados_descartados"])
    if sum(o["savedAIChats"]["ids_con_fallback"] for o in rep["origenes"]):
        conc.append("Hay chats sin chatId/id/uuid: se identifican por 'título|posición' y pueden colisionar entre orígenes o exportaciones.")
    if sum(o["savedAIChats"]["sin_fecha"] for o in rep["origenes"]):
        conc.append("Hay chats sin fecha reconocible: mira 'campos_chat' del diag y añade ese campo a CAMPOS_FECHA.")
    if not hay_ls_reciente and not hay_idb_reciente:
        nuevo = rep["json_final"]["mas_reciente"]
        conc.append("NINGÚN origen tiene chats de los últimos %d días (el más reciente es %s). Entonces el script no los pierde: Firefox no los tiene. Causas típicas: se usó Duck.ai en otro navegador/perfil/pestaña privada, historial de chats desactivado, 'Guardar chats' en el servidor/sincronización cifrada, o se limpiaron datos del sitio." % (dias, nuevo))
    rep["conclusiones"] = conc
    fn = nuevo_archivo("duckaidebug", "json", st=st, carpeta=carpeta)
    json.dump(rep, open(fn, "w", encoding="utf-8"), ensure_ascii=False, indent=2, default=str)
    print(f"\n===== DEPURACIÓN (ventana: últimos {dias} días, desde {rep['limite']}) =====")
    for o in rep["origenes"]:
        r = o["savedAIChats"]
        print(f"[{o['origen'] or o['url_pedida']}] ok={o['ok']} error={o['error']}")
        print(f"   localStorage: {r['total']} chats | rango {r['mas_antiguo']} -> {r['mas_reciente']} | recientes: {r['recientes_en_ventana']} | sin fecha: {r['sin_fecha']}")
        for b in o["indexedDB"]["bases"]:
            for al in b["almacenes"]:
                if al.get("parecen_chats"):
                    print(f"   IndexedDB {b['nombre']}/{al.get('nombre')}: {al['parecen_chats']} chats | recientes: {al['resumen']['recientes_en_ventana']} | no incluidos en el JSON: {al['no_estan_en_json_final']}")
    jf = rep["json_final"]
    print(f"JSON final: {jf['total']} chats | más reciente: {jf['mas_reciente']} | recientes: {jf['recientes_en_ventana']}")
    for c in conc: print(" * " + c)
    print(f"Informe de depuración: {fn}   -> pásaselo a Claude")
    log(f"depuración en {fn}")
    return rep


# ------------------------------------------------------------------ chats de IndexedDB (Duck.ai actual)
# Duck.ai guarda hoy los chats en IndexedDB "savedAIChatData": almacén 'saved-chats' (canónico) y
# 'pre-canonical-chats' (copias antiguas envueltas en {chatId, record:{...}}). localStorage 'savedAIChats' quedó congelado.
ALM_PRIO = {"saved-chats": 0, "pre-canonical-chats": 2}   # 1 = localStorage; menor número = más fiable

def texto_contenido(x):
    """Aplana el 'content' de un mensaje (cadena o lista de partes) a texto."""
    if isinstance(x, str): return x
    if isinstance(x, list): return "".join(texto_contenido(p) for p in x)
    if isinstance(x, dict):
        for k in ("text", "content", "value", "message"):
            if k in x: return texto_contenido(x[k])
        return ""
    return ""

def normalizar_chat(c):
    """Si los mensajes traen 'content' como lista de partes, deja 'content' en texto y guarda el original en 'content_partes'."""
    for m in (c.get("messages") or []):
        if isinstance(m, dict) and not isinstance(m.get("content"), str) and m.get("content") is not None:
            t = texto_contenido(m["content"])
            if t: m["content_partes"] = m["content"]; m["content"] = t
    return c

def chats_de_almacen(nombre, datos):
    """Devuelve (chats, omitidos) de un almacén de IndexedDB."""
    out, omit = [], []
    for r in (datos if isinstance(datos, list) else []):
        if not isinstance(r, dict): omit.append(type(r).__name__); continue
        rec = r["record"] if isinstance(r.get("record"), dict) and isinstance(r["record"].get("messages"), list) else r
        if isinstance(rec.get("messages"), list):
            c = dict(rec)
            if not c.get("chatId") and r.get("chatId"): c["chatId"] = r["chatId"]
            out.append(c)
        else: omit.append(sorted(r.keys())[:8])
    return out, omit

def clave_version(c, prio):
    d = fecha_real_chat(c)[0] or datetime.min
    return (d, len(c.get("messages") or []), -prio)

def fusionar_chats(cands):
    """cands: [(prio, fuente, chat)] -> (lista final, descartados). Por cada id gana la versión con lastEdit más reciente."""
    mejor, descartados = {}, []
    for n, (prio, fuente, c) in enumerate(cands):
        k = id_chat(c, n)
        if k not in mejor: mejor[k] = (prio, fuente, c); continue
        a = mejor[k]
        if clave_version(c, prio) > clave_version(a[2], a[0]): mejor[k] = (prio, fuente, c); viejo = a
        else: viejo = (prio, fuente, c)
        descartados.append({"origen": viejo[1], "id": k[:60], "mensajes": len(viejo[2].get("messages") or []),
                            "fecha": str(fecha_real_chat(viejo[2])[0]), "motivo": "versión más antigua/duplicada del mismo chat"})
    out = []
    for prio, fuente, c in mejor.values():
        c = normalizar_chat(c); c["_fuente"] = fuente; out.append(c)
    out.sort(key=lambda c: fecha_real_chat(c)[0] or datetime.min, reverse=True)
    return out, descartados

def cmd_chats(a, cfg):
    origen = norm(a.origen or "auto")
    if getattr(a, "depurar", False) and origen == "auto":
        origen = "ambos"; print("[depurar] origen forzado a 'ambos' para no parar en el primero con chats.")
    urls = {"duckai": [URL_DUCKAI], "ddg": [URL_DDG_CHAT]}.get(origen, [URL_DUCKAI, URL_DDG_CHAT])
    job = {"type": "export_chats", "urls": urls, "parar_si_hay": origen == "auto", "espera_ms": 2500,
           "max_bytes": 40 * 1024 * 1024, "close_tab": cfg.get("cerrar_pestana", True)}
    print(f"Exportando los chats de Duck.ai guardados en Firefox ({', '.join(urls)})...", flush=True)
    res = run_job(job, cfg, limite=240)
    if not res: return
    if res.get("error"): print("Error de la extensión:", res["error"])
    chats, origenes, idb_datos, dups, cands, omitidos = [], [], [], [], [], []
    diag = {"fecha": now(), "version_duck": VERSION, "origenes": []}
    for o in res.get("origenes", []):
        sc = o.get("savedAIChats")
        lc = lista_chats(sc)
        org = o.get("origen") or o.get("url_pedida")
        for c in lc:
            if isinstance(c, dict): cands.append((1, "localStorage", c))
        if lc: origenes.append(org)
        idb = o.get("idb") or {}
        n_idb = 0
        for b in idb.get("bases") or []:
            for st in b.get("almacenes") or []:
                if st.get("datos"):
                    idb_datos.append({"base": b.get("nombre"), "almacen": st.get("nombre"), "datos": st["datos"]})
                    lcs, om = chats_de_almacen(st.get("nombre"), st["datos"])
                    for c in lcs: cands.append((ALM_PRIO.get(st.get("nombre"), 3), f"indexedDB:{b.get('nombre')}/{st.get('nombre')}", c))
                    n_idb += len(lcs); omitidos += [{"almacen": st.get("nombre"), "registro": x} for x in om]
                    if lcs and f"IndexedDB:{org}" not in origenes: origenes.append(f"IndexedDB:{org}")
        lc_idb = n_idb
        diag["origenes"].append({
            "url": o.get("url_pedida"), "origen": o.get("origen"), "ok": o.get("ok"), "error": o.get("error"),
            "savedAIChats": ("lista" if isinstance(sc, list) else type(sc).__name__) if sc is not None else None,
            "claves_savedAIChats": sorted(sc.keys()) if isinstance(sc, dict) else None,
            "chats": len(lc), "chats_indexeddb": lc_idb,
            "campos_chat": sorted({k for c in lc[:50] if isinstance(c, dict) for k in c}),
            "campos_mensaje": sorted({k for c in lc[:50] if isinstance(c, dict) for m in (c.get("messages") or [])[:20]
                                      if isinstance(m, dict) for k in m}),
            "localStorage": o.get("claves"), "otras_claves": sorted((o.get("otras") or {}).keys()),
            "indexedDB": {"error": idb.get("error"), "bases": [{"nombre": b.get("nombre"), "error": b.get("error"),
                          "almacenes": [{k: v for k, v in st.items() if k != "datos"} for st in b.get("almacenes") or []]}
                          for b in idb.get("bases") or []]}})
    chats, dups = fusionar_chats(cands)
    if omitidos: log(f"chats: registros de IndexedDB sin 'messages' omitidos: {json.dumps(omitidos, ensure_ascii=False, default=str)[:600]}")
    por_fuente = {}
    for c in chats: por_fuente[c.get("_fuente")] = por_fuente.get(c.get("_fuente"), 0) + 1
    diag["chats_por_fuente"] = por_fuente; diag["registros_idb_omitidos"] = omitidos[:20]
    carpeta = os.path.expanduser(a.destino) if a.destino else HOME
    os.makedirs(carpeta, exist_ok=True)
    st = ts_file()
    fdiag = nuevo_archivo("duckaidiag", "json", st=st, carpeta=carpeta)
    diag["total_chats"] = len(chats); diag["indexeddb_con_datos"] = len(idb_datos)
    json.dump(diag, open(fdiag, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if getattr(a, "depurar", False):
        try: depurar_chats(res, chats, dups, a, carpeta, st, origen)
        except Exception as e: log(f"EXCEPCION depurar: {e!r}", True)
    if not chats and not idb_datos:
        print("\nNo he encontrado chats guardados en Firefox.")
        print("  - ¿Usas Duck.ai en ESTE Firefox con el historial activado (Ajustes de Duck.ai > historial de chats)?")
        print("  - Firefox borra estos datos si limpias datos de navegación o usas pestañas privadas.")
        print(f"Diagnóstico (sin el texto de tus chats): {fdiag}  -> envíaselo a Claude si crees que debería haber chats.")
        log(f"chats: 0 chats; diagnóstico {fdiag}"); return
    # comparar con la exportación anterior
    previos = sorted(glob.glob(os.path.join(carpeta, "????-??-??-??-??-??duckaichats*.json")), key=os.path.getmtime)
    antes = {}
    if previos:
        try:
            for i, c in enumerate(lista_chats(json.load(open(previos[-1], encoding="utf-8")))):
                if isinstance(c, dict): antes[id_chat(c, i)] = len(c.get("messages") or [])
        except Exception: pass
    salida = {"exportado": datetime.now().astimezone().isoformat(), "herramienta": f"duck.py {VERSION}",
              "origenes": origenes, "chats": chats}
    if idb_datos and not chats: salida["indexeddb"] = idb_datos
    fn = nuevo_archivo("duckaichats", "json", st=st, carpeta=carpeta)
    json.dump(salida, open(fn, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    nuevos = [c for i, c in enumerate(chats) if id_chat(c, i) not in antes]
    cambiados = [c for i, c in enumerate(chats) if id_chat(c, i) in antes and len(c.get("messages") or []) != antes[id_chat(c, i)]]
    def fecha_chat(c): return str(c.get("lastEdit") or c.get("updatedAt") or c.get("createdAt") or "")[:16].replace("T", " ")
    print(f"\n{len(chats)} chats exportados" + (f" ({len(nuevos)} nuevos y {len(cambiados)} con mensajes nuevos desde la exportación anterior)" if previos else "") + ":")
    for c in sorted(chats, key=fecha_chat, reverse=True)[:15]:
        print(f"  {fecha_chat(c):<16}  {textwrap.shorten(str(c.get('title') or '(sin título)'), 60):<60}  {len(c.get('messages') or []):>3} mensajes  {c.get('model') or ''}")
    if len(chats) > 15: print(f"  ... y {len(chats) - 15} más")
    print("  Por fuente:", ", ".join(f"{k}: {v}" for k, v in sorted(por_fuente.items())))
    meses = {}
    for c in chats:
        d = fecha_real_chat(c)[0]; k = d.strftime("%Y-%m") if d else "sin fecha"; meses[k] = meses.get(k, 0) + 1
    print("  Chats por mes:", ", ".join(f"{k}: {v}" for k, v in sorted(meses.items())))
    if idb_datos and not chats: print(f"(datos de IndexedDB guardados: {len(idb_datos)} almacenes)")
    print(f"\nGuardado: {fn}\nDiagnóstico: {fdiag}")
    if a.descargas:
        for d in (os.path.expanduser("~/storage/downloads"), os.path.expanduser("~/storage/shared/Download")):
            if os.path.isdir(d):
                shutil.copy2(fn, d); print(f"Copia en Descargas: {os.path.join(d, os.path.basename(fn))}"); break
    print("Para buscar en ellos:  python buscarai.py " + carpeta)
    log(f"chats: {len(chats)} exportados en {fn}")

# ------------------------------------------------------------------ estado / paises
def cmd_estado(a, cfg):
    print(f"duck.py v{VERSION} | datos en {HOME}\nFirefox (paquete): {firefox_pkg(cfg)}")
    t0 = time.time()
    while time.time() - t0 < 25 and not S.polls:
        if not hasattr(S, "_t"): S._t = 1; traer_firefox(cfg); print("Esperando a la extensión (hasta 25 s)...", flush=True)
        time.sleep(0.5)
    print("Extensión Duck Bridge:", ("CONECTADA, versión " + S.ext_version if S.ext_version else "CONECTADA, versión anterior a 1.3.0 (solo DuckDuckGo y Duck.ai)") if S.polls else "NO responde (¿instalada? ¿Firefox abierto?)")
    if S.polls and not ext_admite_motores(): print("  AVISO: con esta extensión solo funcionan 'ddg', 'ia' y 'chats'. Para Google, Bing, etc. instala Duck Bridge 1.3.0 o superior.")
    c = db(); print("Búsquedas guardadas:", c.execute("select count(*) from busquedas").fetchone()[0], "| resultados:", c.execute("select count(*) from resultados").fetchone()[0], "| Duck.ai:", c.execute("select count(*) from ia").fetchone()[0])
def cmd_motores(a, cfg):
    print("Motores disponibles (usa --motores id1,id2 | todos | generales | locales):\n")
    print(f"{'id':<10} {'motor':<14} {'solo en':<8} {'filtro fecha':<22} {'estado'}")
    for k, (nombre, fn, pag, solo, filtros, estado) in ENGINES.items():
        ft = "d/w/m/año/rango" if filtros == {"rel", "rango"} else ("d/w/m(/año)" if filtros == {"rel"} else "ninguno")
        print(f"{k:<10} {nombre:<14} {('/'.join(sorted(x.upper() for x in solo)) if solo else 'todos'):<8} {ft:<22} {estado}")
    print("\nPor defecto: " + str(cfg.get("motores_defecto", "ddg")) + "  (cámbialo en config.json: motores_defecto)")
    print("Los motores 'locales' (CH/DE) solo se usan si el país elegido es ese: --pais ch  /  --pais de")
def cmd_paises(a, cfg):
    print("Códigos de país admitidos (región kl de DuckDuckGo):")
    vistos = {}
    for k, v in sorted(PAISES.items()): vistos.setdefault(v, []).append(k)
    for v, ks in sorted(vistos.items()): print(f"  {v:<6} <- {', '.join(ks)}")
    print("  wt-wt  <- ninguno (sin país)\nTambién vale cualquier código kl crudo (p.ej. fr-fr).")

# ------------------------------------------------------------------ parser
def build_parser():
    p = argparse.ArgumentParser(prog="duck.py", description="Buscadores, Duck.ai y exportación de chats desde Termux con Firefox. Manual: duckManualBono.txt")
    sp = p.add_subparsers(dest="cmd")
    b = sp.add_parser("buscar", aliases=["b"], help="buscar en DuckDuckGo y otros buscadores")
    b.add_argument("consulta", nargs="+")
    b.add_argument("--pais", default=None, help="es (defecto) | ninguno | lista: fr,de,it")
    b.add_argument("--paises", default=None, help="lista de países: fr,de,it")
    b.add_argument("--sin-pais", action="store_true", help="sin región")
    b.add_argument("--periodo", help="dia | semana | mes | año | todo")
    b.add_argument("--ultimo-mes", action="store_true")
    b.add_argument("--fecha", help="un día concreto AAAA-MM-DD (también hoy/ayer)")
    b.add_argument("--desde", help="inicio del rango"); b.add_argument("--hasta", help="fin del rango")
    b.add_argument("--sitio", help="limitar a un dominio (site:)")
    b.add_argument("--paginas", type=int, default=None, help="páginas a cargar pulsando 'Más resultados' (defecto 3, ver config.json)")
    b.add_argument("--resultados", type=int, default=0, help="seguir cargando páginas hasta tener al menos N resultados (máx. 30 páginas)")
    b.add_argument("--desde-pagina", type=int, default=1, help="guardar solo desde esta página (carga todas igualmente)")
    b.add_argument("--segura", help="estricta | moderada | off")
    b.add_argument("--motores", default=None, help="ddg,google,bing,brave,yahoo,startpage,mojeek,ecosia | todos | generales | locales (defecto: ddg)")
    b.add_argument("--forzar-local", action="store_true", help="usar motores de CH/DE aunque el país no sea ese")
    b.add_argument("--diag", action="store_true", help="guardar en el diagnóstico una muestra del HTML de cada página")
    b.add_argument("--abrir", type=int, nargs="*", help="abrir en Firefox estos números de resultado al acabar")
    h = sp.add_parser("historial", aliases=["h"]); h.add_argument("-n", type=int, default=20)
    v = sp.add_parser("ver"); v.add_argument("id", nargs="?", type=int); v.add_argument("--pagina", type=int)
    l = sp.add_parser("local", help="buscar en lo guardado"); l.add_argument("texto", nargs="+"); l.add_argument("--limite", type=int, default=50)
    o = sp.add_parser("abrir", help="abrir en Firefox: nº de resultado o URL"); o.add_argument("destino", nargs="+"); o.add_argument("--busqueda", type=int)
    ob = sp.add_parser("abrir-busqueda", help="abrir la búsqueda en DuckDuckGo en Firefox"); ob.add_argument("id", nargs="?", type=int)
    i = sp.add_parser("ia", help="preguntar a Duck.ai"); i.add_argument("pregunta", nargs="+"); i.add_argument("--web", default="si", help="si (defecto, la activa) | no | auto (no toca)")
    iv = sp.add_parser("ia-ver"); iv.add_argument("id", nargs="?", type=int)
    d = sp.add_parser("ai-diag", help="volcar el menú de Herramientas de Duck.ai"); d.add_argument("--web", default="auto")
    ch = sp.add_parser("chats", aliases=["ia-exportar"], help="exportar a JSON los chats de Duck.ai guardados en Firefox")
    ch.add_argument("--origen", default="auto", help="auto (duck.ai y, si no hay chats, duckduckgo.com) | duckai | ddg | ambos")
    ch.add_argument("--destino", help="carpeta donde guardar (defecto: la carpeta donde está duck.py)")
    ch.add_argument("--descargas", action="store_true", help="copiar también el JSON a Descargas")
    ch.add_argument("--depurar", action="store_true", help="genera AAAA-MM-DD-HH-MM-SSduckaidebug.json y explica por qué faltan chats recientes (fuerza --origen ambos)")
    ch.add_argument("--dias", type=int, default=15, help="ventana de días para la depuración (defecto 15)")
    ch.add_argument("--titulos", action="store_true", help="incluir los títulos (recortados) en el informe de depuración")
    sp.add_parser("estado"); sp.add_parser("paises"); sp.add_parser("motores"); sp.add_parser("shell")
    return p

def dispatch(a, cfg):
    c = a.cmd
    if c in ("buscar", "b"): return cmd_buscar(a, cfg)
    if c in ("historial", "h"): return cmd_historial(a, cfg)
    if c == "ver": return cmd_ver(a, cfg)
    if c == "local": return cmd_local(a, cfg)
    if c == "abrir": return cmd_abrir(a, cfg)
    if c == "abrir-busqueda": return cmd_abrir_busqueda(a, cfg)
    if c == "ia": return cmd_ia(a, cfg)
    if c == "ia-ver": return cmd_ia_ver(a, cfg)
    if c == "ai-diag": return cmd_ia(a, cfg, diag=True)
    if c in ("chats", "ia-exportar"): return cmd_chats(a, cfg)
    if c == "estado": return cmd_estado(a, cfg)
    if c == "paises": return cmd_paises(a, cfg)
    if c == "motores": return cmd_motores(a, cfg)

SHELL_HELP = """Comandos (como en la línea de órdenes, sin 'duck.py'):
  buscar TEXTO [--motores ddg,google,bing|todos] [--pais fr,de] [--periodo mes] [--paginas 3] [--sitio dominio]
  motores         lista de buscadores y países donde se usan
  mas [N]         cargar N páginas más de la última búsqueda (misma pestaña de Firefox)
  ver [ID]  historial  local TEXTO  abrir N|URL  abrir-busqueda
  ia PREGUNTA [--web si|no|auto]   ia-ver [ID]   ai-diag
  chats [--depurar] [--origen auto|duckai|ddg|ambos]   exportar tus chats de Duck.ai a JSON
  estado   ayuda   salir"""
def cmd_shell(p, cfg):
    SHELL_MODE[0] = True
    print("duck.py shell. 'ayuda' para ver comandos, 'salir' para terminar.")
    if not esperar_extension(cfg): print("(seguirás sin extensión: solo consultas locales)")
    last = None
    while True:
        try: line = input("duck> ").strip()
        except (EOFError, KeyboardInterrupt): print(); break
        if not line: continue
        if line in ("salir", "exit", "q"): break
        if line in ("ayuda", "help", "?"): print(SHELL_HELP); continue
        try: parts = shlex.split(line)
        except ValueError as e: print("Comillas sin cerrar:", e); continue
        try:
            if parts[0] == "mas":
                if not last: print("Primero haz una búsqueda."); continue
                n = int(parts[1]) if len(parts) > 1 else 1
                a = last; a.paginas = a.paginas + n; a.desde_pagina = a.paginas - n + 1; a._continuar = True
                cmd_buscar(a, cfg); continue
            a = p.parse_args(parts)
            if a.cmd in ("buscar", "b"):
                a._continuar = False; r = cmd_buscar(a, cfg)
                if r: last = a
            elif a.cmd == "shell": print("Ya estás en el shell.")
            elif a.cmd: dispatch(a, cfg)
        except SystemExit as e:
            if e.code not in (0, None): print(e if isinstance(e.code, str) else "")
        except Exception as e:
            err(f"excepción en el shell: {e!r}", exc=True)

def main():
    cfg = load_cfg(); p = build_parser(); a = p.parse_args()
    if not a.cmd: p.print_help(); return
    if a.cmd in ("historial", "h", "ver", "local", "ia-ver", "paises"): return dispatch(a, cfg)
    log(f"== duck.py v{VERSION} args={sys.argv[1:]} carpeta={HOME}")
    if a.cmd in ("abrir", "abrir-busqueda"):
        try: return dispatch(a, cfg)
        except Exception as e: err(f"excepción: {e!r}", exc=True)
        finally: finalizar()
        return
    srv = None
    try:
        srv, port = start_server(cfg)
        if a.cmd == "shell": cmd_shell(p, cfg)
        else: dispatch(a, cfg)
    except KeyboardInterrupt: print("\nInterrumpido.")
    except SystemExit as e:
        if e.code not in (0, None): err(str(e.code))
    except Exception as e: err(f"excepción no controlada: {e!r}", exc=True)
    finally:
        if srv: srv.shutdown()
        finalizar()

if __name__ == "__main__":
    main()
