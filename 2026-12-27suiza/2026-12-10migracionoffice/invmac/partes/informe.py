# -*- coding: utf-8 -*-
"""
INFORME (.txt) Y HOJA (.csv)
===========================
  - El informe .txt resume por categoria, aplicacion, lote y carpeta; lista dependencias externas, referencias
    cruzadas entre archivos y el detalle de cada archivo con sus motivos.
  - La hoja .csv tiene una fila por archivo con todos los datos y las horas. Separador ';' y decimales con coma,
    para que LibreOffice Calc y Excel en espanol la abran bien. Puedes cambiar horas o categorias en la hoja.
"""
import csv
import os

from . import ajustes as A
from .reglas import REGLAS_CODIGO, REGLAS_ESTRUCTURA
from .texto import Texto

CATEGORIAS = ["funciona tal cual", "adaptar", "reescribir", "sustituir", "retirar"]
APLICACIONES = ["Excel", "Word", "PowerPoint", "Access", "Otro"]


def _h(x):
    return f"{x:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")


def escribe_txt(fichas, errores, origen, ruta_salida, version, sello):
    T = Texto(A.ANCHO_INFORME)
    ok = [f for f in fichas if "categoria" in f]
    total_h = sum(f["horas"] for f in ok) or 0.0
    T.titulo("Inventario de macros y Access para migrar a LibreOffice")
    T.linea(f"Carpeta analizada: {origen}")
    T.linea(f"Fecha: {sello}   Programa: invmac {version}")
    T.linea(f"Archivos analizados: {len(ok)}   No analizados: {len(errores)}   Horas estimadas en total: {_h(total_h)}")
    T.linea()
    T.p("IMPORTANTE: las horas son una ESTIMACION INICIAL con los valores de ajustes.py; sirven para comparar archivos "
        "y planificar lotes, no como presupuesto cerrado. Calibralas con los primeros archivos que migres. La "
        "propuesta de 'retirar' solo mira la fecha de modificacion: confirmala siempre con quien usa el archivo.")

    # 1. Por recomendacion
    T.h1("1. Resumen por recomendacion")
    filas = []
    for c in CATEGORIAS:
        g = [f for f in ok if f["recomendacion"] == c]
        h = sum(f["horas"] for f in g)
        filas.append([c, len(g), _h(h), f"{(100 * h / total_h) if total_h else 0:.0f} %"])
    T.tabla(["Recomendacion", "Archivos", "Horas", "% de las horas"], filas, [0.40, 0.20, 0.20, 0.20])

    # 2. Por aplicacion
    T.h1("2. Resumen por aplicacion")
    filas = []
    for a in APLICACIONES:
        g = [f for f in ok if f["aplicacion"] == a]
        if not g:
            continue
        cuenta = {c: sum(1 for f in g if f["recomendacion"] == c) for c in CATEGORIAS}
        filas.append([a, len(g), sum(1 for f in g if f.get("lineas") or f.get("aplicacion") == "Access"
                                       and (f.get("objetos") or {}).get("modulo")),
                      sum(f.get("lineas", 0) for f in g)] + [cuenta[c] for c in CATEGORIAS] +
                     [_h(sum(f["horas"] for f in g))])
    T.tabla(["Aplicacion", "Archivos", "Con VBA", "Lineas VBA", "Tal cual", "Adaptar", "Reescribir", "Sustituir",
             "Retirar", "Horas"], filas, [0.12, 0.09, 0.08, 0.11, 0.09, 0.08, 0.115, 0.10, 0.08, 0.115])

    # 3. Lotes y convivencia
    T.h1("3. Lotes de migracion y convivencia con Microsoft Office")
    filas = []
    for lote in sorted(A.NOMBRE_LOTE):
        g = [f for f in ok if f["lote"] == lote]
        filas.append([A.NOMBRE_LOTE[lote], len(g), _h(sum(f["horas"] for f in g))])
    T.tabla(["Lote", "Archivos", "Horas"], filas, [0.70, 0.15, 0.15])
    conv = [f for f in ok if f["coexistencia"]]
    T.p(f"Archivos que conviene mantener en Microsoft Office mientras se sustituyen: {len(conv)} de {len(ok)} "
        f"({(100 * len(conv) / len(ok)) if ok else 0:.0f} %). Son los que fijan cuantos puestos necesitan seguir con "
        "Office durante la convivencia.")
    T.h2("Por carpeta de primer nivel (suele coincidir con el departamento)")
    carpetas = sorted({f["carpeta"] for f in ok})
    filas = []
    for c in carpetas:
        g = [f for f in ok if f["carpeta"] == c]
        filas.append([c, len(g), sum(1 for f in g if f.get("lineas") or f["aplicacion"] == "Access"),
                      sum(1 for f in g if f["coexistencia"]), _h(sum(f["horas"] for f in g))])
    filas.sort(key=lambda x: -float(x[4].replace(".", "").replace(",", ".")))
    T.tabla(["Carpeta", "Archivos", "Con VBA o Access", "Seguir en Office", "Horas"], filas,
            [0.44, 0.12, 0.16, 0.16, 0.12])

    # 4. Hallazgos mas frecuentes
    T.h1("4. Hallazgos mas frecuentes")
    conteo = {}
    for f in ok:
        for rid in f.get("hits", {}):
            conteo[rid] = conteo.get(rid, 0) + 1
        for eid in set(f.get("estructura", [])):
            conteo[eid] = conteo.get(eid, 0) + 1
        if f.get("userforms"):
            conteo["USERFORM"] = conteo.get("USERFORM", 0) + 1
    expl = {r["id"]: (r["nivel"], r["explicacion"]) for r in REGLAS_CODIGO}
    expl.update({k: (v["nivel"], v["explicacion"]) for k, v in REGLAS_ESTRUCTURA.items()})
    filas = [[k, n, expl.get(k, ("", ""))[0], expl.get(k, ("", ""))[1]] for k, n in
             sorted(conteo.items(), key=lambda x: -x[1])]
    if filas:
        T.tabla(["Hallazgo", "Archivos", "Obliga a", "Que significa"], filas, [0.18, 0.08, 0.11, 0.63])
    else:
        T.p("Ninguno.")

    # 5. Dependencias externas
    T.h1("5. Dependencias externas (bases de datos, servidores, rutas, plantillas)")
    T.p("Lo que estos archivos necesitan FUERA de ellos mismos. Es lo primero que hay que comprobar antes de migrar: "
        "si el servidor o la ruta no existira despues, el archivo deja de funcionar aunque su codigo migre bien. "
        "Las contrasenas y usuarios se han ocultado (***).")
    deps = {}
    for f in ok:
        for tipo, destino in f.get("dependencias", []):
            deps.setdefault((destino, tipo), []).append(f["nombre"])
        for v in f.get("vinculos", []):
            deps.setdefault((v["destino"], f"tabla vinculada ({v['tipo']})"), []).append(f["nombre"])
        for q in f.get("consultas_paso", []):
            deps.setdefault((q["destino"], "consulta de paso a servidor"), []).append(f["nombre"])
    filas = [[d, t, len(set(n)), ", ".join(sorted(set(n))[:6]) + (" ..." if len(set(n)) > 6 else "")]
             for (d, t), n in sorted(deps.items(), key=lambda x: -len(set(x[1])))]
    if filas:
        T.tabla(["Destino", "Tipo", "Archivos", "Cuales"], filas, [0.40, 0.18, 0.08, 0.34])
    else:
        T.p("No se encontraron.")

    # 6. Referencias cruzadas
    T.h1("6. Referencias cruzadas entre archivos")
    T.p("Archivos que abren, enlazan o usan como plantilla a otros. 'En el inventario' = se ha encontrado un archivo "
        "con ese nombre en la carpeta analizada. Si dice 'no', esta en otro sitio (otra unidad, otro servidor): hay que "
        "localizarlo, porque migrar uno sin el otro rompe la cadena.")
    nombres = {f["nombre"].lower() for f in fichas}
    filas = []
    for f in ok:
        for ref in f.get("archivos_referidos", []):
            base = os.path.basename(ref.replace("\\", "/")).lower()
            filas.append([f["rel"], ref, "si" if base in nombres else "no"])
    if filas:
        T.tabla(["Archivo", "Usa a", "En el inventario"], filas, [0.40, 0.48, 0.12])
    else:
        T.p("No se encontraron.")

    # 7. Detalle
    T.h1("7. Detalle por archivo (de mas a menos horas)")
    orden = sorted(ok, key=lambda f: -f["horas"])
    for f in orden[:A.MAX_ARCHIVOS_DETALLE]:
        T.h2(f["rel"])
        datos = [f"{f['aplicacion']} ({f['ext']}), {f['tamano'] // 1024} KB, modificado {f['modificado']:%d-%m-%Y}.",
                 f"Recomendacion: {f['recomendacion'].upper()} ({A.NOMBRE_LOTE[f['lote']]}). Horas: {_h(f['horas'])}"
                 + (f" (si se migra: {_h(f['horas_si_migra'])})" if f["recomendacion"] == "retirar" else "") + "."]
        if f.get("lineas"):
            datos.append(f"VBA: {f['lineas']} lineas, {f.get('procedimientos', 0)} procedimientos, "
                         f"{f.get('n_modulos', 0)} modulos, {f.get('userforms', 0)} UserForms.")
        if f["aplicacion"] == "Access":
            o = f.get("objetos") or {}
            datos.append(f"Access {f.get('version_access', '')}: {o.get('tabla', 0)} tablas, "
                         f"{o.get('vinculada', 0) + o.get('vinculada_odbc', 0)} vinculadas, {o.get('consulta', 0)} "
                         f"consultas, {o.get('formulario', 0)} formularios, {o.get('informe', 0)} informes, "
                         f"{o.get('macro', 0)} macros, {o.get('modulo', 0)} modulos.")
        if f.get("referencias"):
            datos.append("Bibliotecas referenciadas: " + "; ".join(f["referencias"]) + ".")
        if f.get("detalle_modulos"):
            mods = sorted(f["detalle_modulos"], key=lambda x: -x[1])
            datos.append("Modulos mas grandes: " + ", ".join(f"{n} ({k})" for n, k in mods[:8]) + ".")
        T.ul(datos)
        if f["motivos"]:
            T.ul(f["motivos"], "      * ")
    if len(orden) > A.MAX_ARCHIVOS_DETALLE:
        T.p(f"... y {len(orden) - A.MAX_ARCHIVOS_DETALLE} archivos mas: estan todos en la hoja .csv.")

    # 8. Avisos
    T.h1("8. Archivos no analizados y avisos")
    filas = [[e["rel"], e["error"]] for e in errores]
    filas += [[f["rel"], a] for f in ok for a in f.get("avisos", [])]
    if filas:
        T.tabla(["Archivo", "Aviso"], filas, [0.40, 0.60])
    else:
        T.p("Ninguno.")

    with open(ruta_salida, "w", encoding="utf-8") as fh:
        fh.write(T.texto())


COLUMNAS = ["ruta", "carpeta", "aplicacion", "extension", "tamano_kb", "modificado", "recomendacion",
            "categoria_tecnica", "lote", "horas", "horas_si_migra", "seguir_en_office", "lineas_vba", "procedimientos",
            "modulos", "userforms", "access_formularios", "access_informes", "access_consultas", "access_tablas",
            "access_vinculadas", "access_macros", "hallazgos", "bibliotecas", "dependencias", "archivos_referidos",
            "avisos"]


def escribe_csv(fichas, errores, ruta_salida):
    def num(x):
        return str(x).replace(".", ",")
    with open(ruta_salida, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(COLUMNAS)
        for f in fichas:
            if "categoria" not in f:
                continue
            o = f.get("objetos") or {}
            hall = list(f.get("hits", {}).keys()) + list(dict.fromkeys(f.get("estructura", [])))
            if f.get("userforms"):
                hall.append("USERFORM")
            deps = [d for _, d in f.get("dependencias", [])] + [v["destino"] for v in f.get("vinculos", [])]
            w.writerow([f["rel"], f["carpeta"], f["aplicacion"], f["ext"], f["tamano"] // 1024,
                        f"{f['modificado']:%Y-%m-%d}", f["recomendacion"], f["categoria"], f["lote"], num(f["horas"]),
                        num(f["horas_si_migra"]), "si" if f["coexistencia"] else "no", f.get("lineas", 0),
                        f.get("procedimientos", 0), f.get("n_modulos", 0), f.get("userforms", 0),
                        o.get("formulario", 0), o.get("informe", 0), o.get("consulta", 0), o.get("tabla", 0),
                        o.get("vinculada", 0) + o.get("vinculada_odbc", 0), o.get("macro", 0), " ".join(hall),
                        " | ".join(f.get("referencias", [])), " | ".join(deps),
                        " | ".join(f.get("archivos_referidos", [])), " | ".join(f.get("avisos", []))])
        for e in errores:
            w.writerow([e["rel"], e.get("carpeta", ""), e.get("aplicacion", ""), e.get("ext", ""), "", "",
                        "sin analizar", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "",
                        e["error"]])
