#!/usr/bin/env python3
"""Offline integration test. Usage: python test_kimi.py /path/to/buscarai.py"""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent.parent

def conversation(id, title, texts, complete=True):
    return {'id': id, 'title': title, '__fuente__': 'Kimi', '__voz__': 'KIMI',
            'created_at': '2026-12-01T10:00:00Z', 'updated_at': '2026-12-02T10:00:00Z',
            'export_complete': complete, 'warnings': [],
            'messages': [{'id': f'{id}-{i}', 'role': 'user' if i%2==0 else 'assistant',
                          'created_at': f'2026-12-01T10:0{i}:00Z', 'content': t} for i,t in enumerate(texts)]}

def main():
    buscar = Path(sys.argv[1]).resolve()
    spec=importlib.util.spec_from_file_location('buscarai',buscar); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    opts=SimpleNamespace(desde=None,hasta=None,detalles=False,razonamiento=False,adjuntos=False,todas_ramas=False)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d); archive=d/'kimi.json'; src=d/'kimi-export-test.json'
        def write(cs): src.write_text(json.dumps({'format':'buscarai-kimi-v1','complete':True,'conversations':cs},ensure_ascii=False),encoding='utf-8')
        def run(): subprocess.run([sys.executable,str(HERE/'aichat.py'),'--archive',str(archive),'import',str(src)],check=True)
        a=conversation('a','Swiss digital sovereignty',['¿Qué es la soberanía digital?','Réponse: Zürich\n```python\nprint(42)\n```','Und was ist LibreOffice?','Eine Office-Suite.'])
        b=conversation('b','Cybersecurity',['What is a SBOM?','Software bill of materials.'])
        write([a,b]);run();run()
        write([conversation('a','Swiss digital sovereignty', ['¿Qué es la soberanía digital?','Short'],False)]);run()
        cv,reg=mod.construir(mod.cargar(str(archive)),opts)
        assert len(cv)==2 and all(c.fuente=='Kimi' and c.voz=='KIMI' for c in cv)
        c=next(c for c in cv if c.titulo==a['title']);assert len(c.inter)==2
        assert c.inter[0].preg.texto==a['messages'][0]['content']
        assert c.inter[0].resp.texto==a['messages'][1]['content']
        assert c.fecha is not None
        assert mod.normalizar('Zürich') in c.inter[0].resp.norm
        a['messages']+=conversation('a','Swiss digital sovereignty',['x','x','x','x','New question','New answer'])['messages'][4:]
        write([a]);run();cv,_=mod.construir(mod.cargar(str(archive)),opts)
        assert len(cv)==2 and len(next(c for c in cv if c.titulo==a['title']).inter)==3
        print('PASS: original buscarai.py reads two Kimi conversations, roles, dates, Unicode, code; reimport, partial protection and update passed.')

if __name__=='__main__': main()
