# -*- coding: utf-8 -*-
"""
ANALISIS DEL CODIGO VBA
=======================
Recibe la lista de modulos (nombre + codigo) y calcula:
  - lineas de codigo reales (sin vacias, comentarios ni lineas 'Attribute' que anade el editor);
  - numero de procedimientos (Sub, Function, Property);
  - que reglas de reglas.py aparecen y cuantas veces;
  - dependencias externas escritas en el codigo: cadenas de conexion, rutas de red, archivos de Office que abre.
"""
import re

from .reglas import REGLAS_CODIGO, REGLAS_REFERENCIAS
from .access import oculta_claves

RE_PROC = re.compile(r"(?im)^\s*(public\s+|private\s+|friend\s+)?(static\s+)?"
                     r"(sub|function|property\s+(get|let|set))\s+[a-z_]\w*")
RE_USERFORM = re.compile(r'(?i)attribute\s+vb_base\s*=\s*"0\{c62a69f0-16dc-11ce-9e98-00aa00574a4f\}')
# Cadena de conexion: un texto entre comillas con una clave tipica de conexion seguida de un valor y de ';'
RE_CONEXION = re.compile(r'(?i)"[^"\n]*\b(provider|driver|dsn|dbq|data source|initial catalog|server)\s*=\s*'
                         r'[^;"\n]+;[^"\n]*"')
# Ruta de red: \\servidor\recurso (se descartan \\.\ de WMI y las secuencias de escape tipo \\r\n)
RE_UNC = re.compile(r'(?<![\\\w])\\\\([a-z][\w.-]+)\\([\w$.-]+)(\\[^"\n]*)?', re.I)
RE_ARCHIVO_OFFICE = re.compile(r'(?i)"([^"\n*()]*\.(xls[xmb]?|xlt[mx]?|xla[m]?|doc[xm]?|dot[xm]?|mdb|accdb|ppt[xm]?))"')

_COMPILADAS = [(r, re.compile(r["patron"])) for r in REGLAS_CODIGO]


def limpia_codigo(codigo):
    """Quita lineas vacias, comentarios (' y Rem) y las lineas 'Attribute ...'. Devuelve lista de lineas."""
    utiles = []
    for linea in codigo.splitlines():
        s = linea.strip()
        if not s or s.startswith("'") or s.lower().startswith("rem ") or s.lower().startswith("attribute "):
            continue
        utiles.append(linea)
    return utiles


def analiza_modulos(modulos, referencias):
    """Devuelve dict con: lineas, procedimientos, n_modulos, userforms_codigo, hits {id: n},
    dependencias [(tipo, destino)], archivos_referidos [nombres], refs_marcadas [(ref, nivel, explicacion)],
    detalle_modulos [(nombre, lineas)]."""
    total_lineas, total_procs, n_forms = 0, 0, 0
    hits = {}
    dependencias, archivos = [], []
    detalle = []
    for m in modulos:
        codigo = m.get("codigo")
        if not codigo:
            continue
        if RE_USERFORM.search(codigo):
            n_forms += 1
        lineas = limpia_codigo(codigo)
        texto = "\n".join(lineas)
        n = len(lineas)
        if n == 0:
            continue                       # modulo vacio (p. ej. la hoja sin codigo)
        total_lineas += n
        total_procs += len(RE_PROC.findall(texto))
        detalle.append((m.get("nombre", "?"), n))
        for regla, rx in _COMPILADAS:
            k = len(rx.findall(texto))
            if k:
                hits[regla["id"]] = hits.get(regla["id"], 0) + k
        for c in RE_CONEXION.finditer(texto):
            dependencias.append(("conexion en el codigo", oculta_claves(c.group(0).strip('"'))[:150]))
        for u in RE_UNC.finditer(texto):
            dependencias.append(("ruta de red en el codigo", u.group(0)[:150]))
        for a in RE_ARCHIVO_OFFICE.finditer(texto):
            archivos.append(a.group(1))

    refs_marcadas = []
    for ref in referencias or []:
        for r in REGLAS_REFERENCIAS:
            if re.search(r["patron"], ref, re.I):
                refs_marcadas.append((ref, r["nivel"], r["explicacion"]))
                break
    return {"lineas": total_lineas, "procedimientos": total_procs, "n_modulos": len(detalle),
            "userforms_codigo": n_forms, "hits": hits, "dependencias": _unicos(dependencias),
            "archivos_referidos": _unicos(archivos), "refs_marcadas": refs_marcadas, "detalle_modulos": detalle}


def _unicos(lista):
    vistos, out = set(), []
    for x in lista:
        k = str(x).lower()
        if k not in vistos:
            vistos.add(k)
            out.append(x)
    return out
