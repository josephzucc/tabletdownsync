# -*- coding: utf-8 -*-
"""
ANALISIS DE EXCEL, WORD Y POWERPOINT
===================================
Dos tipos de archivo:
  - Formato nuevo (.xlsm, .docm, .xlsx...): es un ZIP con XML dentro. El VBA va en un archivo interno vbaProject.bin.
  - Formato antiguo (.xls, .doc, .ppt): un "archivo compuesto" OLE, con carpetas y flujos dentro.

Que se hace:
  1. oletools (olevba) extrae el codigo de cada modulo VBA. Es la parte mas probada y soporta muchos formatos.
  2. olefile abre el proyecto VBA para leer las bibliotecas referenciadas (vbadir.py) y contar los UserForms
     (cada formulario tiene un flujo llamado "\\x03VBFrame").
  3. En los ZIP se miran las partes internas que no son codigo pero complican la migracion: controles ActiveX,
     Power Query, conexiones de datos, vinculos a otros libros, cinta propia, firma del VBA, plantilla adjunta (Word).
"""
import io
import logging
import re
import zipfile

import olefile
from oletools.olevba import VBA_Parser

from . import vbadir
from .access import oculta_claves

logging.getLogger("olevba").setLevel(logging.CRITICAL)   # oletools escribe avisos que no nos interesan

FIRMA_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
FIRMA_ZIP = b"PK\x03\x04"


def analiza(ruta, ext):
    res = {"modulos": [], "referencias": [], "userforms": 0, "estructura": [], "dependencias": [],
           "archivos_referidos": [], "avisos": [], "cifrado": False}
    with open(ruta, "rb") as fh:
        cabecera = fh.read(8)

    if cabecera.startswith(FIRMA_ZIP):
        _partes_zip(ruta, res)
    elif cabecera.startswith(FIRMA_OLE):
        _partes_ole(ruta, res)

    _codigo_olevba(ruta, res)
    return res


# ----------------------------------------------------------------------------------------------------------------
def _codigo_olevba(ruta, res):
    p = None
    try:
        p = VBA_Parser(ruta)
        if p.detect_is_encrypted():
            res["cifrado"] = True
            res["estructura"].append("CIFRADO")
            return
        if p.detect_vba_macros():
            for (_sub, _flujo, nombre, codigo) in p.extract_macros():
                if codigo is None:
                    continue
                res["modulos"].append({"nombre": re.sub(r"\.(bas|cls|frm)$", "", nombre or "?"),
                                       "codigo": codigo, "error": None})
        try:
            if p.detect_xlm_macros():
                res["estructura"].append("MACROS_XLM")
        except Exception:
            pass
    except Exception as e:
        texto = str(e)
        if "encrypt" in texto.lower():
            res["cifrado"] = True
            res["estructura"].append("CIFRADO")
        else:
            res["avisos"].append(f"oletools no pudo leer el archivo: {texto[:160]}")
            if res["referencias"] or res["userforms"]:
                res["estructura"].append("VBA_ILEGIBLE")
    finally:
        if p is not None:
            try:
                p.close()
            except Exception:
                pass


# ----------------------------------------------------------------------------------------------------------------
def _proyecto_vba(ole, res):
    """Busca la carpeta VBA dentro de un archivo OLE: referencias y numero de UserForms."""
    entradas = ole.listdir(streams=True, storages=False)
    for e in entradas:
        if len(e) >= 2 and e[-2].upper() == "VBA" and e[-1].lower() == "dir":
            raiz = e[:-2]
            try:
                info = vbadir.lee_dir(ole.openstream(e).read())
                res["referencias"] += [r for r in info["referencias"] if r not in res["referencias"]]
            except Exception as ex:
                res["avisos"].append(f"No se pudieron leer las referencias VBA: {ex}")
            formularios = {tuple(x[:-1]) for x in entradas
                           if x[-1] == "\x03VBFrame" and list(x[:len(raiz)]) == list(raiz)}
            res["userforms"] += len(formularios)
            break


def _partes_ole(ruta, res):
    try:
        with olefile.OleFileIO(ruta) as ole:
            _proyecto_vba(ole, res)
            nombres = {"/".join(x) for x in ole.listdir()}
            if "Ctls" in nombres:                       # controles ActiveX en un .xls
                res["estructura"].append("ACTIVEX")
    except Exception as e:
        res["avisos"].append(f"No se pudo abrir como archivo OLE: {e}")


def _partes_zip(ruta, res):
    try:
        z = zipfile.ZipFile(ruta)
    except zipfile.BadZipFile as e:
        res["avisos"].append(f"ZIP danado: {e}")
        return
    with z:
        nombres = z.namelist()
        bajos = [n.lower() for n in nombres]
        # proyecto VBA
        for n in nombres:
            if n.lower().endswith("vbaproject.bin"):
                try:
                    with olefile.OleFileIO(io.BytesIO(z.read(n))) as ole:
                        _proyecto_vba(ole, res)
                except Exception as e:
                    res["avisos"].append(f"vbaProject.bin no se pudo abrir: {e}")
        if any(re.search(r"^(xl|word|ppt)/activex/", n) for n in bajos):
            res["estructura"].append("ACTIVEX")
        if any(n.endswith("vbaprojectsignature.bin") or n.endswith("vbaprojectsignatureagile.bin") for n in bajos):
            res["estructura"].append("FIRMA_VBA")
        if any(n.startswith("customui/") for n in bajos):
            res["estructura"].append("CINTA_PROPIA")
        # Power Query: va en customXml como "DataMashup" o en connections.xml como Microsoft.Mashup
        mashup = False
        for n in nombres:
            nl = n.lower()
            if nl.startswith("customxml/item") and nl.endswith(".xml"):
                if b"DataMashup" in z.read(n)[:4000]:
                    mashup = True
        if "xl/connections.xml" in bajos:
            con = z.read(nombres[bajos.index("xl/connections.xml")]).decode("utf-8", "replace")
            if "Microsoft.Mashup" in con:
                mashup = True
            cadenas = re.findall(r'connection="([^"]+)"', con)
            fuera = [c for c in cadenas if "Microsoft.Mashup" not in c]
            if fuera:
                res["estructura"].append("CONEXIONES_DATOS")
                for c in fuera:
                    res["dependencias"].append(("conexion de datos", _resume_conexion(c)))
        if mashup:
            res["estructura"].append("POWER_QUERY")
        # Vinculos a otros libros (formulas tipo ='[otro.xlsx]Hoja1'!A1)
        enlaces = [n for n in nombres if re.match(r"(?i)xl/externallinks/_rels/.*\.rels$", n)]
        if enlaces:
            res["estructura"].append("VINCULOS_LIBROS")
            for n in enlaces:
                for destino in re.findall(r'Target="([^"]+)"', z.read(n).decode("utf-8", "replace")):
                    res["archivos_referidos"].append(_limpia_destino(destino))
        # Plantilla adjunta de Word (las macros pueden estar en la plantilla, no en el documento)
        for n in nombres:
            if n.lower() == "word/_rels/settings.xml.rels":
                t = z.read(n).decode("utf-8", "replace")
                for destino in re.findall(r'Type="[^"]*attachedTemplate"[^>]*Target="([^"]+)"', t) + \
                        re.findall(r'Target="([^"]+)"[^>]*Type="[^"]*attachedTemplate"', t):
                    res["archivos_referidos"].append(_limpia_destino(destino))
                    res["dependencias"].append(("plantilla adjunta", _limpia_destino(destino)))


def _limpia_destino(d):
    d = re.sub(r"^file:///?", "", d)
    return d.replace("%20", " ")


def _resume_conexion(c):
    """De una cadena de conexion deja solo lo que identifica el destino (proveedor, servidor, base, archivo)."""
    c = oculta_claves(c)
    trozos = []
    for clave in ("Provider", "Driver", "DSN", "Data Source", "Server", "Initial Catalog", "Database", "DBQ"):
        m = re.search(r"(?i)\b" + re.escape(clave) + r"\s*=\s*([^;\"]+)", c)
        if m:
            trozos.append(f"{clave}={m.group(1).strip()}")
    return "; ".join(trozos) or c[:120]
