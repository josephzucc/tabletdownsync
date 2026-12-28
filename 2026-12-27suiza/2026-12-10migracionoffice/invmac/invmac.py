#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
invmac - Inventario de macros VBA y bases Access para migrar a LibreOffice.

Uso rapido:
    python3 invmac.py comprobar
    python3 invmac.py analizar /ruta/a/la/carpeta
    python3 invmac.py analizar /ruta/a/la/carpeta --exportar-codigo -o /ruta/de/salida
    python3 invmac.py reglas

Este archivo solo arranca el programa. Las partes estan en la carpeta partes/ (ver el manual, apartado 'Como esta
hecho').
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from partes.principal import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
