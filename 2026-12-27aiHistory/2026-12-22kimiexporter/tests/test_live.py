#!/usr/bin/env python3
"""Verify a real archive after a user-initiated export; not a network collector."""
import argparse
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys

ap=argparse.ArgumentParser(description=__doc__)
ap.add_argument('buscarai',type=Path);ap.add_argument('--archive',type=Path,default=Path(__file__).resolve().parent.parent/'kimi.json')
ap.add_argument('--title',required=True);ap.add_argument('--question',required=True);ap.add_argument('--answer',required=True)
a=ap.parse_args()
spec=importlib.util.spec_from_file_location('buscarai',a.buscarai.resolve());b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
opts=SimpleNamespace(desde=None,hasta=None,detalles=False,razonamiento=False,adjuntos=False,todas_ramas=False)
cv,_=b.construir(b.cargar(str(a.archive.expanduser())),opts)
for c in cv:
    if c.fuente=='Kimi' and c.voz=='KIMI' and a.title.casefold() in c.titulo.casefold():
        if any(a.question in i.preg.texto and a.answer in i.resp.texto for i in c.inter):
            print('PASS: real archive parsed by buscarai.py; matching Kimi title, question and answer found in one exchange.')
            sys.exit(0)
sys.exit('FAIL: matching title/question/answer exchange not found. Check export warnings, exact snippets, and archive path.')
