# -*- coding: utf-8 -*-
"""
LECTURA DEL PROYECTO VBA (formato MS-OVBA)
==========================================
Un proyecto VBA guarda, dentro del archivo, una "carpeta" VBA con:
  - un flujo "dir" (comprimido) con la lista de modulos y de bibliotecas referenciadas;
  - un flujo por modulo, con el codigo fuente comprimido a partir de una posicion (offset) que indica "dir".
Esto es igual en Excel, Word, PowerPoint y Access; solo cambia DONDE esta la carpeta (en Access, en la tabla interna
MSysAccessStorage). Este modulo no sabe de donde vienen los bytes: recibe el contenido de "dir" y una funcion que
devuelve el contenido de un flujo por su nombre.

La descompresion la hace oletools (funcion decompress_stream), que ya esta probada.
Especificacion: [MS-OVBA] de Microsoft, apartados 2.3.4.2 (dir) y 2.4.1 (compresion).
"""
import re
import struct

from oletools.olevba import decompress_stream

# Identificadores de registro del flujo "dir" que nos interesan
ID_CODEPAGE = 0x0003
ID_VERSION = 0x0009          # caso especial: dice tamano 4 pero ocupa 6 bytes
ID_REF_REGISTERED = 0x000D
ID_REF_PROJECT = 0x000E
ID_REF_NAME = 0x0016
ID_REF_CONTROL = 0x002F
ID_MODULE_NAME = 0x0019
ID_MODULE_STREAM = 0x001A
ID_MODULE_OFFSET = 0x0031
ID_MODULE_PROCEDURAL = 0x0021   # modulo normal (.bas)
ID_MODULE_CLASS = 0x0022        # documento, clase o formulario
ID_MODULE_END = 0x002B


def descomprime(datos):
    """Descomprime un flujo VBA. Devuelve bytes."""
    return bytes(decompress_stream(bytearray(datos)))


def lee_dir(dir_comprimido):
    """Lee el flujo 'dir'. Devuelve dict con codepage, modulos [{nombre, flujo, offset, tipo}] y referencias [texto]."""
    d = descomprime(dir_comprimido)
    pos, n = 0, len(d)
    codepage = 1252
    modulos, refs = [], []
    actual = {}
    while pos + 6 <= n:
        ident, tam = struct.unpack_from("<HI", d, pos)
        pos += 6
        if ident == ID_VERSION:
            tam = 6
        datos = d[pos:pos + tam]
        pos += tam
        if ident == ID_CODEPAGE and tam == 2:
            codepage = struct.unpack("<H", datos)[0]
        elif ident == ID_MODULE_NAME:
            actual = {"nombre": _txt(datos, codepage), "flujo": None, "offset": 0, "tipo": "normal"}
        elif ident == ID_MODULE_STREAM and actual:
            actual["flujo"] = _txt(datos, codepage)
        elif ident == ID_MODULE_OFFSET and actual and tam == 4:
            actual["offset"] = struct.unpack("<I", datos)[0]
        elif ident == ID_MODULE_CLASS and actual:
            actual["tipo"] = "clase"
        elif ident == ID_MODULE_END and actual:
            modulos.append(actual)
            actual = {}
        elif ident in (ID_REF_REGISTERED, ID_REF_PROJECT, ID_REF_CONTROL):
            nombre = _nombre_referencia(datos, codepage)
            if nombre:
                refs.append(nombre)
    return {"codepage": codepage, "modulos": modulos, "referencias": _unicos(refs)}


def codigo_modulos(dir_comprimido, lee_flujo):
    """Devuelve (lista de modulos con su codigo, referencias).
    lee_flujo(nombre) debe devolver los bytes del flujo de ese nombre (dentro de la carpeta VBA) o None."""
    info = lee_dir(dir_comprimido)
    salida = []
    for m in info["modulos"]:
        bruto = lee_flujo(m["flujo"] or m["nombre"])
        if bruto is None:
            salida.append({**m, "codigo": None, "error": "no se encontro el flujo del modulo"})
            continue
        try:
            codigo = descomprime(bruto[m["offset"]:]).decode(_python_codepage(info["codepage"]), "replace")
            salida.append({**m, "codigo": codigo, "error": None})
        except Exception as e:  # flujo danado o con otro formato
            salida.append({**m, "codigo": None, "error": f"no se pudo descomprimir: {e}"})
    return salida, info["referencias"]


def _txt(datos, codepage):
    return datos.decode(_python_codepage(codepage), "replace").strip("\x00 ")


def _python_codepage(cp):
    return "utf-16-le" if cp == 1200 else ("cp%d" % cp if cp not in (65001,) else "utf-8")


def _nombre_referencia(datos, codepage):
    """Las referencias son textos tipo '*\\G{GUID}#8.7#0#C:\\...\\MSWORD.OLB#Microsoft Word 16.0 Object Library'.
    Nos quedamos con el ultimo trozo despues de '#', que es el nombre legible."""
    t = datos.decode(_python_codepage(codepage), "replace")
    trozos = re.findall(r"#([^#\x00]{3,120})", t)
    if trozos and len(re.findall(r"[A-Za-z]", trozos[-1])) >= 3:
        return trozos[-1].strip()
    return None


def _unicos(lista):
    vistos, out = set(), []
    for x in lista:
        if x.lower() not in vistos:
            vistos.add(x.lower())
            out.append(x)
    return out
