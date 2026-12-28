"""Pruebas offline del observatorio SIMAP 3.6.0; datos ficticios."""
import contextlib
import csv
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import simap as m

P='00000000-0000-4000-8000-000000000001'
U='00000000-0000-4000-8000-000000000002'
V='00000000-0000-4000-8000-000000000003'
L='00000000-0000-4000-8000-000000000004'
M='00000000-0000-4000-8000-000000000005'
REF='12345-01'

def detail(pub=U,ref=REF,project=P,lots=()):
    return {'id':pub,'base':{'id':pub,'projectId':project,'publicationNumber':ref,
            'projectNumber':ref.split('-')[0],'title':{'de':'Ablösung einer VBA Anwendung'},
            'type':'tender','publicationDate':'2026-12-20','lots':[{'id':x} for x in lots]},
            'procurement':{'orderDescription':{'de':'Microsoft Access und VBA werden migriert.'},
                           'cpvCode':{'code':'72000000'},'contractDays':90},
            'project-info':{'procOfficeAddress':{'name':{'de':'Testamt'},'cantonId':'ZH'}},
            'dates':{'offerDeadline':'2027-01-21T12:00:00+01:00'},'hasProjectDocuments':True}

def project(pub=U,ref=REF,lots=()):
    return {'id':P,'title':{'de':'Test'},'publicationId':pub,'publicationNumber':ref,
            'pubType':'tender','publicationDate':'2026-12-20','lotsType':'with' if lots else 'without',
            'lots':[{'lotId':l,'publicationId':pub,'publicationNumber':ref,'lotTitle':{'de':l}} for l in lots]}

def page(projects,size=20,cursor=''):
    return {'projects':projects,'pagination':{'itemsPerPage':size,'lastItem':cursor}}

class PublicTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.db=self.root/'simap.sqlite'
        self.out=self.root/'out.json'
        self.csv=self.root/'out.csv'
    def tearDown(self):
        self.temp.cleanup()
    def cli(self,*args):
        with patch.object(m.sys,'argv',['simap.py','--db',str(self.db),*map(str,args)]),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):
            return m.main()
    def test_pagination_and_dedup_without_db(self):
        pages=[page([project()],1,'c1'),page([project(),project(V,'12345-02')],3)]
        with patch.object(m,'public_get',side_effect=pages) as get:
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--json',self.out,'--csv',self.csv),0)
            self.assertIn(('lastItem','c1'),get.call_args_list[1].args[2])
        self.assertFalse(self.db.exists())
        self.assertEqual(len(json.loads(self.out.read_text())['filas']),2)
        with self.csv.open(encoding='utf-8-sig',newline='') as f:self.assertEqual(len(list(csv.DictReader(f))),2)
    def test_multiple_lots_single_publication_import_and_cache(self):
        found=page([project(lots=(L,M))])
        with patch.object(m,'public_get',side_effect=[found,detail(lots=(L,M))]):
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--importar','--json',self.out),0)
        self.assertEqual(json.loads(self.out.read_text())['filas'][0]['lote_uuid'],L+'; '+M)
        with patch.object(m,'public_get',return_value=found) as get:
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--importar','--json',self.out),0)
            self.assertEqual(get.call_count,1)
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('select count(*) from publicaciones').fetchone()[0],1)
            self.assertEqual(c.execute('select count(*) from api_publica_origen').fetchone()[0],1)
            self.assertEqual(c.execute('select count(*) from fuentes').fetchone()[0],0)
            self.assertEqual(c.execute('pragma integrity_check').fetchone()[0],'ok')
        self.assertEqual(json.loads(self.out.read_text())['ya_verificadas'],1)
        self.assertIn('VBA',json.loads(self.out.read_text())['filas'][0]['indicios_tecnicos'])
    def test_wrong_identity_no_insert(self):
        with patch.object(m,'public_get',side_effect=[page([project()]),detail(pub=V)]):
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--importar','--json',self.out),2)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('select count(*) from publicaciones').fetchone()[0],0)
    def test_existing_email_preserved(self):
        with contextlib.closing(m.db(self.db)) as c:
            with c:
                c.execute('insert into correos(id) values(?)',('example',))
                c.execute('insert into publicaciones(id,proyecto,titulo,uuid_proyecto) values(?,?,?,?)',(REF,'12345','Original',P))
                c.execute('insert into fuentes values(?,?)',(REF,'example'))
            self.assertEqual(m.public_import(c,detail(),P,U),(REF,False))
            self.assertEqual(c.execute('select titulo from publicaciones').fetchone()[0],'Original')
            self.assertEqual(c.execute('select count(*) from fuentes').fetchone()[0],1)
            with self.assertRaises(ValueError):m.public_import(c,detail(pub=V),P,V)
            self.assertEqual(c.execute('select id_api from publicaciones').fetchone()[0],U)
    def test_limits_and_http_error(self):
        with patch.object(m,'public_get',return_value=page([project()],1,'c1')):
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--paginas','1','--json',self.out),2)
        self.assertFalse(json.loads(self.out.read_text())['completo'])
        with patch.object(m,'public_get',side_effect=RuntimeError('HTTP 429')):
            self.assertEqual(self.cli('api-buscar','--texto','VBA','--json',self.out),1)
        self.assertFalse(json.loads(self.out.read_text())['completo'])
    def test_only_allowed_anonymous_get(self):
        with patch.object(m,'secure_json',return_value={}) as secure,patch.object(m.time,'sleep'):
            m.public_get(m.PUBLIC_SEARCH,1,[('search','VB6')])
            secure.assert_called_once_with(m.API+m.PUBLIC_SEARCH+'?search=VB6')
            with self.assertRaises(ValueError):m.public_get('/vendors/v1/my/projects/'+P+'/documents',1)
        self.assertEqual(self.cli('api-buscar','--texto','x'),1)
        self.assertEqual(self.cli('api-buscar','--texto','VBA','--json',self.db),1)
        self.assertFalse(self.db.exists())
    def test_default_queries(self):
        with patch.object(m,'public_get',return_value=page([])) as call:
            self.assertEqual(self.cli('api-actualizar','--solo-listar','--json',self.out),0)
        queries=[tuple(x.args[2]) for x in call.call_args_list]
        self.assertEqual(len(queries),len(m.PUBLIC_TERMS)+2)
        self.assertTrue(any(('search','VB6') in q for q in queries))
        self.assertTrue(any(('cpvCodes','72000000') in q for q in queries))
        self.assertFalse(self.db.exists())
    def test_detail_and_header(self):
        with patch.object(m,'public_get',return_value=detail()):
            self.assertEqual(self.cli('api-detalle','--proyecto',P,'--publicacion',U,'--importar','--csv',self.csv),0)
            self.assertEqual(self.cli('api-detalle','--id',REF),0)
        with patch.object(m,'public_get',return_value={'id':P}):
            self.assertEqual(self.cli('api-proyecto','--id',REF,'--json',self.out),0)
        with sqlite3.connect(self.db) as c:self.assertEqual(c.execute('select count(*) from publicaciones').fetchone()[0],1)

    def test_history(self):
        h={'id':P,'projectNumber':'12345','latestPublication':{'id':V,'publicationNumber':'12345-02'},'lots':[]}
        hist={'pastPublications':[{'id':U,'publicationNumber':REF}]}
        with patch.object(m,'public_get',side_effect=[h,hist,detail(pub=V,ref='12345-02'),detail()]):
            self.assertEqual(self.cli('api-historial','--proyecto',P,'--importar','--json',self.out),0)
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute('select count(*) from publicaciones').fetchone()[0],2)


if __name__=='__main__': unittest.main()
