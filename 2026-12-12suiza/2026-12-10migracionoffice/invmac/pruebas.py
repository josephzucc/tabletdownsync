#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PRUEBAS DE INVMAC
=================
Comprueba, con codigo VBA inventado (no hace falta ningun archivo), que las reglas, la clasificacion y la
ocultacion de contrasenas siguen funcionando. Lanzalas despues de cambiar reglas.py o ajustes.py:

    python3 pruebas.py

Si todo va bien termina con "TODAS LAS PRUEBAS BIEN". Si una falla, dice cual y que esperaba.
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from partes import analisis, clasificar  # noqa: E402
from partes.access import oculta_claves  # noqa: E402

FALLOS = []


def compruebo(nombre, condicion, detalle=""):
    print(("  bien   " if condicion else "  FALLA  ") + nombre + ("" if condicion else f"  ->  {detalle}"))
    if not condicion:
        FALLOS.append(nombre)


def ficha(codigo, **extra):
    """Analiza un modulo inventado y lo clasifica como si fuera un .xlsm modificado hoy."""
    a = analisis.analiza_modulos([{"nombre": "Modulo1", "codigo": codigo}], extra.pop("referencias", []))
    f = {"rel": "prueba.xlsm", "nombre": "prueba.xlsm", "ext": ".xlsm", "aplicacion": "Excel",
         "modificado": datetime.datetime.now(), "estructura": extra.pop("estructura", [])}
    f.update(a)
    f.update(extra)
    return clasificar.clasifica(f)


SIMPLE = '''Attribute VB_Name = "Modulo1"
' Copia valores
Sub Copiar()
    Range("A1").Value = Range("B1").Value
End Sub
'''

CONEXION = '''Sub Leer()
    Dim cn As Object
    Set cn = CreateObject("ADODB.Connection")
    cn.Open "Provider=SQLOLEDB;Data Source=SRVFIN01;Initial Catalog=Presupuesto;User ID=jose;Password=secreto;"
    Workbooks.Open "\\\\srvcomun\\finanzas\\maestro.xlsx"
End Sub
'''

OUTLOOK = '''Sub Enviar()
    Dim o As Object
    Set o = CreateObject("Outlook.Application")
    o.CreateItem(0).Send
End Sub
'''

API = '''Private Declare PtrSafe Function GetTickCount Lib "kernel32" () As Long
Sub Medir()
    Debug.Print GetTickCount
End Sub
'''

print("Reglas y clasificacion:")
f = ficha(SIMPLE)
compruebo("macro corta y sencilla -> adaptar", f["categoria"] == "adaptar", f["categoria"])
compruebo("cuenta 3 lineas de codigo (sin comentarios ni Attribute)", f["lineas"] == 3, f["lineas"])
compruebo("cuenta 1 procedimiento", f["procedimientos"] == 1, f["procedimientos"])

f = ficha(CONEXION)
compruebo("ADO + cadena de conexion -> reescribir", f["categoria"] == "reescribir", f["categoria"])
compruebo("detecta ADO", "ADO" in f["hits"], f["hits"])
compruebo("detecta la cadena de conexion", "CADENA_CONEXION" in f["hits"], f["hits"])
deps = " ".join(d for _, d in f["dependencias"])
compruebo("apunta al servidor SRVFIN01 en dependencias", "SRVFIN01" in deps, deps)
compruebo("oculta la contrasena", "secreto" not in deps and "Password=***" in deps, deps)
compruebo("oculta el usuario", "jose" not in deps, deps)
compruebo("detecta la ruta de red \\\\srvcomun", "srvcomun" in deps, deps)
compruebo("anota maestro.xlsx como archivo referido", any("maestro.xlsx" in x for x in f["archivos_referidos"]),
          f["archivos_referidos"])

f = ficha(OUTLOOK)
compruebo("Outlook -> sustituir", f["categoria"] == "sustituir", f["categoria"])
compruebo("Outlook -> seguir en Office durante la convivencia", f["coexistencia"] is True, f["coexistencia"])

f = ficha(API)
compruebo("Declare (API de Windows) -> sustituir", f["categoria"] == "sustituir", f["categoria"])

f = ficha(SIMPLE, referencias=["Microsoft Outlook 16.0 Object Library"])
compruebo("referencia a la biblioteca de Outlook -> sustituir", f["categoria"] == "sustituir", f["categoria"])

f = ficha("", estructura=["POWER_QUERY"])
compruebo("libro sin VBA pero con Power Query -> sustituir", f["categoria"] == "sustituir", f["categoria"])

f = ficha("")
compruebo("libro sin VBA -> funciona tal cual", f["categoria"] == "funciona tal cual", f["categoria"])

viejo = datetime.datetime.now() - datetime.timedelta(days=365 * 8)
f = ficha(SIMPLE, modificado=viejo)
compruebo("sin cambios en 8 anos -> proponer retirar", f["recomendacion"] == "retirar", f["recomendacion"])
compruebo("... pero conserva su categoria tecnica", f["categoria"] == "adaptar", f["categoria"])

print("Access:")
f = {"rel": "a.accdb", "nombre": "a.accdb", "ext": ".accdb", "aplicacion": "Access",
     "modificado": datetime.datetime.now(), "estructura": [], "lineas": 0, "hits": {},
     "objetos": {"tabla": 5, "consulta": 3, "formulario": 0, "informe": 0, "macro": 0, "modulo": 0,
                 "vinculada": 2, "vinculada_odbc": 0},
     "vinculos": [{"tabla": "Clientes", "destino": "\\\\srvdatos\\comun\\clientes.mdb", "tipo": "archivo"}]}
clasificar.clasifica(f)
compruebo("Access solo datos con tablas vinculadas -> reescribir", f["categoria"] == "reescribir", f["categoria"])
f["objetos"]["formulario"] = 4
f["estructura"] = []
clasificar.clasifica(f)
compruebo("Access con formularios -> sustituir", f["categoria"] == "sustituir", f["categoria"])

print("Ocultar claves:")
t = oculta_claves("ODBC;DSN=Personal;UID=admin;PWD=1234;DATABASE=rrhh")
compruebo("ODBC: oculta UID y PWD", "1234" not in t and "admin" not in t and "DATABASE=rrhh" in t, t)

print()
if FALLOS:
    print(f"FALLAN {len(FALLOS)} PRUEBAS: " + "; ".join(FALLOS))
    sys.exit(1)
print("TODAS LAS PRUEBAS BIEN")
