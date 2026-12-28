# -*- coding: utf-8 -*-
"""
PROGRAMA PRINCIPAL
==================
Ordenes:
  analizar CARPETA   recorre la carpeta, analiza cada archivo y escribe informe .txt, hoja .csv y diagnostico.
  comprobar          dice si estan instalados oletools y mdbtools.
  reglas             lista las reglas de deteccion (reglas.py) con lo que significan.

Flujo de 'analizar' (cada paso es un archivo de la carpeta partes/):
  recorrer.py  -> lista de archivos con su tipo real
  office.py    -> codigo VBA y partes internas de Excel/Word/PowerPoint
  access.py    -> objetos, vinculos y VBA de Access
  analisis.py  -> lineas, procedimientos, reglas que aparecen, dependencias
  clasificar.py-> categoria, horas, lote
  informe.py   -> .txt y .csv
La salida normal va a la pantalla (stdout); los errores, a stderr y al archivo de diagnostico.
"""
import argparse
import datetime
import os
import platform
import re
import sys
import time
import traceback

from . import ajustes as A
from . import access, analisis, clasificar, informe, office, recorrer
from .reglas import REGLAS_CODIGO, REGLAS_ESTRUCTURA
from .texto import Texto

VERSION = "1.0.0"


def out(t=""):
    print(t, flush=True)


def err(t):
    print(t, file=sys.stderr, flush=True)


def sello():
    return datetime.datetime.now().strftime("%Y-%m-%d-%H-%M-%S")


# ----------------------------------------------------------------------------------------------------------------
def analiza_archivo(f):
    """Rellena la ficha de un archivo. Si algo falla, lanza la excepcion (la recoge cmd_analizar)."""
    if f["tamano"] > A.TAMANO_MAXIMO_MB * 1024 * 1024:
        raise RuntimeError(f"mas de {A.TAMANO_MAXIMO_MB} MB: no se abre (cambia TAMANO_MAXIMO_MB en ajustes.py)")
    if f["formato"] == "otro":
        raise RuntimeError("no es un archivo de Office por dentro (puede ser HTML, RTF o CSV con otra extension)")
    if f["formato"] == "ilegible":
        raise RuntimeError("no se pudo leer (permisos o archivo en uso)")

    if f["aplicacion"] == "Access" or f["formato"] == "access":
        if not access.mdbtools_disponible():
            raise RuntimeError("falta mdbtools (en Termux: pkg install mdbtools)")
        f["aplicacion"] = "Access"
        r = access.analiza(f["ruta"], f["ext"])
    else:
        r = office.analiza(f["ruta"], f["ext"])
    f.update({k: v for k, v in r.items() if k not in ("modulos",)})
    a = analisis.analiza_modulos(r.get("modulos", []), r.get("referencias", []))
    f["dependencias"] = r.get("dependencias", []) + a["dependencias"]
    f["archivos_referidos"] = list(dict.fromkeys(r.get("archivos_referidos", []) + a["archivos_referidos"]))
    for k in ("lineas", "procedimientos", "n_modulos", "userforms_codigo", "hits", "refs_marcadas",
              "detalle_modulos"):
        f[k] = a[k]
    f["_modulos"] = r.get("modulos", [])
    return clasificar.clasifica(f)


def exporta_codigo(f, carpeta):
    """Guarda el codigo de cada modulo en carpeta/<ruta del archivo>/<modulo>.bas para leerlo con calma."""
    if not f.get("_modulos"):
        return 0
    destino = os.path.join(carpeta, re.sub(r"[^\w.-]+", "_", f["rel"]))
    os.makedirs(destino, exist_ok=True)
    n = 0
    for m in f["_modulos"]:
        if m.get("codigo"):
            nombre = re.sub(r"[^\w.-]+", "_", m.get("nombre") or f"modulo{n}") + ".bas"
            with open(os.path.join(destino, nombre), "w", encoding="utf-8") as fh:
                fh.write(m["codigo"])
            n += 1
    return n


def cmd_analizar(args):
    t0 = time.time()
    origen = os.path.abspath(args.carpeta)
    if not os.path.exists(origen):
        err(f"Error: no existe {origen}")
        return 2
    if args.anos_retirar is not None:
        A.ANOS_SIN_CAMBIOS_RETIRAR = args.anos_retirar
    salida = os.path.abspath(args.salida or os.getcwd())
    os.makedirs(salida, exist_ok=True)
    diag = {"inicio": datetime.datetime.now(), "orden": " ".join(sys.argv), "errores": [], "tiempos": []}

    out(f"invmac {VERSION}: analizando {origen}")
    fichas, errores = [], []
    carpeta_codigo = None
    if args.exportar_codigo:
        carpeta_codigo = os.path.join(salida, sello() + "codigoVBA")
    for i, f in enumerate(recorrer.busca(origen), 1):
        t1 = time.time()
        try:
            analiza_archivo(f)
            fichas.append(f)
            out(f"  {i:5d}  {f['recomendacion']:<17} {f['horas']:7.1f} h  {f['rel']}")
            if carpeta_codigo:
                exporta_codigo(f, carpeta_codigo)
        except Exception as e:
            f["error"] = str(e)[:300]
            errores.append(f)
            fichas.append(f)
            err(f"  {i:5d}  NO ANALIZADO: {f['rel']}: {f['error']}")
            diag["errores"].append((f["rel"], traceback.format_exc()))
        diag["tiempos"].append((f["rel"], time.time() - t1))
        if args.max_archivos and i >= args.max_archivos:
            out(f"  (parado en {i} archivos por --max-archivos)")
            break

    if not fichas:
        out("No se encontro ningun archivo de Office o Access en esa carpeta.")
    s = sello()
    txt = os.path.join(salida, f"{s}inventarioMacros.txt")
    csv_ = os.path.join(salida, f"{s}inventarioMacros.csv")
    informe.escribe_txt(fichas, errores, origen, txt, VERSION, s)
    informe.escribe_csv(fichas, errores, csv_)
    ok = [f for f in fichas if "categoria" in f]
    out("")
    out(f"Archivos analizados: {len(ok)}; no analizados: {len(errores)}; horas estimadas: "
        f"{sum(f['horas'] for f in ok):.1f}")
    out(f"Informe: {txt}")
    out(f"Hoja:    {csv_}")
    if carpeta_codigo:
        out(f"Codigo:  {carpeta_codigo}")
    diag["fin"] = datetime.datetime.now()
    d = escribe_diagnostico(diag, salida, origen, len(ok), len(errores), time.time() - t0)
    out(f"Diagnostico: {d}")
    return 0 if not errores else 1


# ----------------------------------------------------------------------------------------------------------------
def versiones():
    v = {"python": platform.python_version(), "sistema": f"{platform.system()} {platform.machine()}",
         "termux": "si" if "com.termux" in sys.prefix else "no"}
    try:
        import oletools
        from importlib.metadata import version as _v
        v["oletools"] = _v("oletools")
        del oletools
    except Exception:
        v["oletools"] = "NO INSTALADO"
    v["mdbtools"] = "si" if access.mdbtools_disponible() else "NO INSTALADO"
    return v


def escribe_diagnostico(diag, salida, origen, n_ok, n_err, segundos):
    T = Texto(A.ANCHO_INFORME)
    T.titulo(f"Diagnostico de invmac {VERSION}")
    T.linea(f"Orden: {diag['orden']}")
    T.linea(f"Carpeta: {origen}")
    T.linea(f"Inicio: {diag['inicio']:%Y-%m-%d %H:%M:%S}   Fin: {diag['fin']:%Y-%m-%d %H:%M:%S}   "
            f"Duracion: {segundos:.1f} s")
    T.linea(f"Analizados: {n_ok}   No analizados: {n_err}")
    T.linea()
    T.h2("Entorno")
    T.ul([f"{k}: {v}" for k, v in versiones().items()])
    T.h2("Archivos mas lentos")
    T.ul([f"{s:6.1f} s  {r}" for r, s in sorted(diag["tiempos"], key=lambda x: -x[1])[:10]] or ["(ninguno)"])
    T.h2("Errores (con la traza de Python)")
    if diag["errores"]:
        for rel, tb in diag["errores"]:
            T.linea(rel)
            for l in tb.rstrip().splitlines()[-8:]:
                T.linea("    " + l.strip())
            T.linea()
    else:
        T.linea("Ninguno.")
    nombre = os.path.join(salida, f"{sello()}diagInvmac.txt")   # hora de la ultima escritura
    with open(nombre, "w", encoding="utf-8") as fh:
        fh.write(T.texto())
    return nombre


def cmd_comprobar(_args):
    v = versiones()
    for k, x in v.items():
        out(f"{k:10s} {x}")
    falta = [k for k in ("oletools", "mdbtools") if v[k] == "NO INSTALADO"]
    if falta:
        err("Falta: " + ", ".join(falta) + ". En Termux: pkg install python-cryptography mdbtools && pip install "
            "oletools")
        return 1
    out("Todo listo.")
    return 0


def cmd_reglas(_args):
    out("REGLAS SOBRE EL CODIGO (reglas.py, REGLAS_CODIGO)")
    for r in REGLAS_CODIGO:
        out(f"  {r['id']:<26} {r['nivel']:<11} +{r['horas']} h  {r['explicacion']}")
    out("")
    out("REGLAS SOBRE LA ESTRUCTURA DEL ARCHIVO (reglas.py, REGLAS_ESTRUCTURA)")
    for k, r in REGLAS_ESTRUCTURA.items():
        out(f"  {k:<26} {r['nivel']:<11} +{r['horas']} h  {r['explicacion']}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="invmac.py",
                                description="Inventario de macros VBA y bases Access para migrar a LibreOffice.")
    p.add_argument("--version", action="version", version=f"invmac {VERSION}")
    sub = p.add_subparsers(dest="orden")
    a = sub.add_parser("analizar", help="analiza una carpeta (o un archivo)")
    a.add_argument("carpeta")
    a.add_argument("-o", "--salida", help="carpeta donde se escriben informe, hoja y diagnostico (por defecto, la "
                                          "carpeta actual)")
    a.add_argument("--exportar-codigo", action="store_true", dest="exportar_codigo",
                   help="guarda el codigo de cada modulo en archivos .bas para leerlo")
    a.add_argument("--anos-retirar", type=int, dest="anos_retirar",
                   help=f"anos sin cambios para proponer retirar (0 = nunca). Por defecto {A.ANOS_SIN_CAMBIOS_RETIRAR}")
    a.add_argument("--max-archivos", type=int, dest="max_archivos", help="parar tras N archivos (para probar)")
    sub.add_parser("comprobar", help="comprueba que oletools y mdbtools estan instalados")
    sub.add_parser("reglas", help="lista las reglas de deteccion")
    args = p.parse_args(argv)
    if args.orden == "analizar":
        return cmd_analizar(args)
    if args.orden == "comprobar":
        return cmd_comprobar(args)
    if args.orden == "reglas":
        return cmd_reglas(args)
    p.print_help()
    return 0
