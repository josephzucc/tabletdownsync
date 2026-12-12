# -*- coding: utf-8 -*-
"""
RECORRIDO DE CARPETAS
=====================
Busca los archivos de Office y Access dentro de una carpeta (y sus subcarpetas) y decide su tipo REAL mirando los
primeros bytes, porque a veces la extension engana (un .xls que en realidad es HTML, un .doc que es RTF...).
"""
import datetime
import os

from . import ajustes as A

FIRMA_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
FIRMA_ZIP = b"PK\x03\x04"


def aplicacion_de(ext):
    if ext in A.EXT_EXCEL:
        return "Excel"
    if ext in A.EXT_WORD:
        return "Word"
    if ext in A.EXT_POWERPOINT:
        return "PowerPoint"
    if ext in A.EXT_ACCESS:
        return "Access"
    return "Otro"


def formato_real(ruta):
    """Devuelve 'ole', 'zip', 'access' u 'otro' segun los primeros bytes."""
    try:
        with open(ruta, "rb") as fh:
            cab = fh.read(24)
    except OSError:
        return "ilegible"
    if cab.startswith(FIRMA_OLE):
        return "ole"
    if cab.startswith(FIRMA_ZIP):
        return "zip"
    if cab[4:19] in (b"Standard Jet DB", b"Standard ACE DB"):
        return "access"
    return "otro"


def busca(origen):
    """Genera fichas basicas: ruta, rel, carpeta (primer nivel, sirve como 'departamento'), ext, aplicacion,
    tamano, modificado, formato."""
    origen = os.path.abspath(origen)
    if os.path.isfile(origen):
        yield _ficha(origen, os.path.dirname(origen))
        return
    for raiz, dirs, archivos in os.walk(origen):
        dirs.sort()
        for nombre in sorted(archivos):
            if nombre.startswith("~$"):            # archivos de bloqueo de Office
                continue
            ext = os.path.splitext(nombre)[1].lower()
            if ext in A.EXT_TODAS:
                yield _ficha(os.path.join(raiz, nombre), origen)


def _ficha(ruta, base):
    ext = os.path.splitext(ruta)[1].lower()
    st = os.stat(ruta)
    rel = os.path.relpath(ruta, base)
    partes = rel.split(os.sep)
    return {"ruta": ruta, "rel": rel, "carpeta": partes[0] if len(partes) > 1 else "(raiz)",
            "nombre": os.path.basename(ruta), "ext": ext, "aplicacion": aplicacion_de(ext),
            "tamano": st.st_size, "modificado": datetime.datetime.fromtimestamp(st.st_mtime),
            "formato": formato_real(ruta)}
