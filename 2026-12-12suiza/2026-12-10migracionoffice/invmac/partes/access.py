# -*- coding: utf-8 -*-
"""
ANALISIS DE BASES DE DATOS ACCESS (.mdb, .accdb, .mde, .accde)
=============================================================
No necesita Access: usa los programas de mdbtools (en Termux: pkg install mdbtools).
  - mdb-ver     -> version del formato (JET3 = Access 97 o anterior, JET4 = 2000-2003, ACE = 2007 o posterior)
  - mdb-export  -> lee tablas, incluidas las internas:
      MSysObjects        lista de TODOS los objetos (tablas, consultas, formularios, informes, macros, modulos)
                         y, para las tablas vinculadas, a que archivo o servidor apuntan.
      MSysAccessStorage  (Access 2000 y posterior) "carpetas" internas; dentro esta el proyecto VBA, que se lee
                         con vbadir.py igual que el de un Excel.

Tipos de objeto en MSysObjects (columna Type), segun la documentacion publica de la comunidad Access:
    1 tabla local   4 tabla vinculada por ODBC   6 tabla vinculada a otro archivo   5 consulta
    -32768 formulario   -32764 informe   -32766 macro de Access   -32761 modulo VBA
"""
import csv
import io
import re
import shutil
import subprocess

from . import vbadir

csv.field_size_limit(2 ** 31 - 1)

TIPOS = {"1": "tabla", "4": "vinculada_odbc", "6": "vinculada", "5": "consulta",
         "-32768": "formulario", "-32764": "informe", "-32766": "macro", "-32761": "modulo"}


def mdbtools_disponible():
    return all(shutil.which(p) for p in ("mdb-ver", "mdb-export"))


def _exporta(ruta, tabla, binario_hex=False):
    orden = ["mdb-export"] + (["-b", "hex"] if binario_hex else []) + [ruta, tabla]
    r = subprocess.run(orden, capture_output=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"mdb-export {tabla}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    texto = r.stdout.decode("utf-8", "replace")
    return list(csv.DictReader(io.StringIO(texto)))


def version(ruta):
    r = subprocess.run(["mdb-ver", ruta], capture_output=True, timeout=60)
    return r.stdout.decode("utf-8", "replace").strip() or "desconocida"


def analiza(ruta, ext):
    """Devuelve un dict con lo encontrado. Las claves las usa clasificar.py."""
    res = {"version_access": version(ruta), "objetos": {}, "vinculos": [], "consultas_paso": [],
           "autoexec": False, "modulos": [], "referencias": [], "avisos": [], "estructura": []}
    filas = _exporta(ruta, "MSysObjects")
    cuenta = {v: 0 for v in TIPOS.values()}
    for f in filas:
        tipo = TIPOS.get(f.get("Type", ""))
        nombre = f.get("Name", "")
        if not tipo:
            continue
        if tipo == "tabla" and nombre.lower().startswith(("msys", "usys", "~")):
            continue                       # tablas internas o temporales
        if tipo == "consulta" and nombre.startswith("~"):
            continue                       # consultas que Access crea solo para formularios e informes
        cuenta[tipo] += 1
        if tipo in ("vinculada", "vinculada_odbc"):
            destino = f.get("Database") or ""
            conexion = f.get("Connect") or ""
            res["vinculos"].append({"tabla": nombre, "destino": oculta_claves(destino or conexion),
                                    "tipo": "ODBC" if tipo == "vinculada_odbc" or "odbc" in conexion.lower()
                                    else "archivo"})
        if tipo == "consulta" and (f.get("Connect") or ""):
            res["consultas_paso"].append({"consulta": nombre, "destino": oculta_claves(f["Connect"])})
        if tipo == "macro" and nombre.lower() == "autoexec":
            res["autoexec"] = True
    res["objetos"] = cuenta

    if ext in (".mde", ".accde"):
        res["estructura"].append("ACCESS_COMPILADO")

    # Proyecto VBA (solo Access 2000 o posterior)
    if "JET3" in res["version_access"]:
        if cuenta["modulo"] or cuenta["formulario"] or cuenta["informe"]:
            res["avisos"].append("Access 97 o anterior: el codigo VBA no se extrae (formato antiguo).")
            res["estructura"].append("VBA_ILEGIBLE")
    else:
        try:
            res["modulos"], res["referencias"] = _vba_access(ruta)
        except Exception as e:
            res["avisos"].append(f"No se pudo leer el proyecto VBA: {e}")
            if cuenta["modulo"] or cuenta["formulario"]:
                res["estructura"].append("VBA_ILEGIBLE")
    return res


def _vba_access(ruta):
    """Reconstruye la carpeta VBA desde MSysAccessStorage. Cada fila es una carpeta (Type 1) o un flujo (Type 2), con
    Id, ParentId, Name y el contenido en Lv (en hexadecimal gracias a 'mdb-export -b hex')."""
    filas = _exporta(ruta, "MSysAccessStorage", binario_hex=True)
    por_id = {f["Id"]: f for f in filas}

    def ruta_de(f):
        partes, x, vueltas = [], f, 0
        while x and x["Id"] != x["ParentId"] and vueltas < 50:
            partes.append(x["Name"])
            x = por_id.get(x["ParentId"])
            vueltas += 1
        return "/".join(reversed(partes))

    flujos = {}
    for f in filas:
        if f.get("Type") == "2":
            flujos[ruta_de(f)] = bytes.fromhex(f.get("Lv") or "")
    carpeta = "VBA/VBAProject/VBA"
    if carpeta + "/dir" not in flujos:
        return [], []
    return vbadir.codigo_modulos(flujos[carpeta + "/dir"], lambda n: flujos.get(f"{carpeta}/{n}"))


def oculta_claves(texto):
    """Quita contrasenas y usuarios de las cadenas de conexion antes de escribirlas en el informe."""
    t = re.sub(r"(?i)\b(pwd|password|passwort|kennwort)\s*=\s*[^;\"]*", r"\1=***", texto or "")
    t = re.sub(r"(?i)\b(uid|user id|user)\s*=\s*[^;\"]*", r"\1=***", t)
    return t
