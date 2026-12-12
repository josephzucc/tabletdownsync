# -*- coding: utf-8 -*-
"""
CLASIFICACION, HORAS Y LOTE
===========================
Recibe la ficha de un archivo (lo que han encontrado office.py / access.py y analisis.py) y decide:

  categoria   la mas grave de todas las que obligan sus hallazgos:
                funciona tal cual < adaptar < reescribir < sustituir
              Cada hallazgo "sube" la categoria si es mas grave que la actual (nunca la baja).
  motivos     por que (una linea por hallazgo, la mas grave primero).
  horas       estimacion con las tablas de ajustes.py (ESTIMACIONES para calibrar).
  recomendacion  normalmente igual a la categoria; pasa a "retirar" si nadie ha tocado el archivo en
                 ANOS_SIN_CAMBIOS_RETIRAR anos (es solo una propuesta: hay que confirmarla con el departamento).
  lote        el orden de migracion (ajustes.LOTES).
  coexistencia  True si el archivo deberia seguir en Microsoft Office mientras se sustituye.
"""
import datetime

from . import ajustes as A
from .reglas import REGLAS_CODIGO, REGLAS_ESTRUCTURA

_REGLA = {r["id"]: r for r in REGLAS_CODIGO}


def clasifica(f):
    estado = {"cat": "funciona tal cual", "motivos": [], "extra": 0.0}

    def sube(nivel, texto, horas=0.0):
        if nivel in A.ORDEN_CATEGORIAS:
            if A.ORDEN_CATEGORIAS.index(nivel) > A.ORDEN_CATEGORIAS.index(estado["cat"]):
                estado["cat"] = nivel
        estado["motivos"].append((nivel, texto))
        estado["extra"] += horas

    lineas = f.get("lineas", 0)
    if lineas:
        sube("adaptar", f"Tiene {lineas} lineas de VBA en {f.get('n_modulos', 0)} modulo(s).")
    if lineas > A.LINEAS_MAX_ADAPTAR:
        sube("reescribir", f"Mas de {A.LINEAS_MAX_ADAPTAR} lineas de VBA: no basta con retocar.")
    if lineas > A.LINEAS_APLICACION:
        sube("sustituir", f"Mas de {A.LINEAS_APLICACION} lineas: es una aplicacion; conviene rehacerla aparte.")

    for rid, n in sorted(f.get("hits", {}).items()):
        r = _REGLA.get(rid)
        if r:
            sube(r["nivel"], f"[{rid} x{n}] {r['explicacion']}", r["horas"] + r["horas_cada"] * n)

    for ref, nivel, expl in f.get("refs_marcadas", []):
        sube(nivel, f"[REFERENCIA] {expl}: {ref}")

    forms = max(f.get("userforms", 0), f.get("userforms_codigo", 0))
    f["userforms"] = forms
    if forms:
        e = REGLAS_ESTRUCTURA["USERFORM"]
        sube(e["nivel"], f"[USERFORM x{forms}] {e['explicacion']}", e["horas"])

    if f.get("ext") in A.EXT_COMPLEMENTO and "COMPLEMENTO" not in f.get("estructura", []):
        f.setdefault("estructura", []).append("COMPLEMENTO")

    obj = f.get("objetos") or {}
    if f.get("aplicacion") == "Access":
        app = obj.get("formulario", 0) + obj.get("informe", 0) + obj.get("modulo", 0) + obj.get("macro", 0)
        if app:
            f.setdefault("estructura", []).append("ACCESS_APLICACION")
        elif obj.get("tabla", 0) or obj.get("consulta", 0):
            f.setdefault("estructura", []).append("ACCESS_SOLO_DATOS")
        if f.get("vinculos") or f.get("consultas_paso"):
            f.setdefault("estructura", []).append("ACCESS_VINCULADA")
        if f.get("autoexec"):
            f.setdefault("estructura", []).append("ACCESS_AUTOEXEC")

    for eid in dict.fromkeys(f.get("estructura", [])):     # sin repetir, en orden
        e = REGLAS_ESTRUCTURA.get(eid)
        if e:
            sube(e["nivel"], f"[{eid}] {e['explicacion']}", e["horas"])

    cat = estado["cat"]
    h = A.HORAS[cat]
    horas = h["base"] + h["por_100_lineas"] * lineas / 100.0 + h["por_formulario"] * (forms + obj.get("formulario", 0))
    if cat != "funciona tal cual":
        horas += estado["extra"]
    if f.get("aplicacion") == "Access" and cat in ("reescribir", "sustituir"):
        HA = A.HORAS_ACCESS
        horas += (HA["por_informe"] * obj.get("informe", 0) + HA["por_consulta"] * obj.get("consulta", 0)
                  + HA["por_tabla_local"] * obj.get("tabla", 0)
                  + HA["por_tabla_vinculada"] * (obj.get("vinculada", 0) + obj.get("vinculada_odbc", 0))
                  + HA["por_macro_access"] * obj.get("macro", 0))
    elif f.get("aplicacion") == "Access" and cat == "adaptar":
        horas += A.HORAS_ACCESS["por_tabla_local"] * obj.get("tabla", 0) + \
            A.HORAS_ACCESS["por_consulta"] * obj.get("consulta", 0)

    f["categoria"] = cat
    f["horas_si_migra"] = round(horas, 1)
    f["motivos"] = [t for _, t in sorted(estado["motivos"], key=lambda x: -_peso(x[0]))]

    # Propuesta de retirar por antiguedad
    f["recomendacion"] = cat
    if A.ANOS_SIN_CAMBIOS_RETIRAR and f.get("modificado"):
        limite = datetime.datetime.now() - datetime.timedelta(days=365.25 * A.ANOS_SIN_CAMBIOS_RETIRAR)
        if f["modificado"] < limite:
            f["recomendacion"] = "retirar"
            f["motivos"].insert(0, f"Sin cambios desde {f['modificado']:%d-%m-%Y} (mas de {A.ANOS_SIN_CAMBIOS_RETIRAR} "
                                   f"anos): proponer retirarlo. Si se sigue usando, vale la categoria '{cat}'.")
    f["horas"] = round(A.HORAS["retirar"]["base"], 2) if f["recomendacion"] == "retirar" else f["horas_si_migra"]
    f["lote"] = A.LOTES[f["recomendacion"]]
    f["coexistencia"] = f["recomendacion"] == "sustituir"
    return f


def _peso(nivel):
    return A.ORDEN_CATEGORIAS.index(nivel) if nivel in A.ORDEN_CATEGORIAS else -1
