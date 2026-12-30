"""Independent disposable HTTPS/browser/SQLite verification; no real workbook."""
import argparse,json,os,sqlite3,ssl,subprocess,sys,tempfile,time,urllib.request,hashlib
from pathlib import Path
from uuid import UUID
p=argparse.ArgumentParser();p.add_argument('--browser',choices=['chromium','webkit'],default='chromium');p.add_argument('--proof',type=Path,required=True);p.add_argument('--fixture-only',action='store_true');a=p.parse_args()
root=Path(__file__).resolve().parents[1];proof=a.proof.resolve();proof.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='mini1c-import-browser-') as td:
    work=Path(td);db=work/'ledger.sqlite3';cert=work/'cert.pem';key=work/'key.pem';log=work/'fixture.log'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=os.environ.copy();env.update(MINI_SECRET_KEY='synthetic-key-for-layout-test-long-0123456789-abcdefghijk',MINI_HOST='localhost',MINI_PRODUCTION='0',MINI_WORKSPACES_ENABLED='0',MINI_DB=str(db),MINI_BROWSER=a.browser,MINI_IMPORT_FIXTURE_DIR=str(work),MINI_IMPORT_SCREEN_DIR=str(proof),MINI_IMPORT_SIMULATE_LOST_SUCCESS='0' if a.fixture_only else '1')
    with log.open('wb') as out:
        proc=subprocess.Popen([sys.executable,str(root/'scripts/test_directory_import_fixture.py'),str(cert),str(key),str(work)],env=env,stdout=out,stderr=subprocess.STDOUT)
        try:
            port=None
            for i in range(120):
                for line in log.read_text().splitlines():
                    if line.startswith('DIRECTORY_IMPORT_FIXTURE_READY '):port=int(line.split()[-1]);break
                if port:break
                if proc.poll() is not None:raise RuntimeError('fixture exited: '+log.read_text())
                time.sleep(.25)
            else:raise RuntimeError('fixture startup timeout')
            env['MINI_IMPORT_PORT']=str(port)
            opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
            with opener.open(f'https://localhost:{port}/api/v1/session',timeout=10) as r:
                assert r.status==200 and json.load(r)=={'authenticated':False}
            assert all((work/x).stat().st_size>100 for x in ('synthetic.xls','synthetic.xlsx','synthetic.csv','synthetic-duplicates.xls'))
            print('DIRECTORY_IMPORT_FIXTURE_HTTPS_OK',flush=True)
            if not a.fixture_only:subprocess.run(['node',str(root/'scripts/test_directory_import_browser.cjs')],env=env,check=True)
            def expected_body(name,status):
                raw=(work/name).read_bytes();return (status,len(raw),hashlib.sha256(raw).hexdigest())
            recorded=[];events=[]
            for line in log.read_text().splitlines():
                if line.startswith('DIRECTORY_IMPORT_COMMIT_BYTES '):
                    _,status,length,sha=line.split();recorded.append((int(status),int(length),sha));events.append('commit:'+status)
                if line=='DIRECTORY_IMPORT_LOST_SUCCESS_SIMULATED':events.append('lost-success')
            assert events==([] if a.fixture_only else ['commit:201','lost-success','commit:200','commit:201']),events
            expected=[] if a.fixture_only else [expected_body('synthetic.xls',201),expected_body('synthetic.xls',200),expected_body('synthetic-duplicates.xls',201)]
            assert recorded==expected,('actual Django WSGI consumed bytes',recorded,expected)
            if not a.fixture_only:
                (proof/'commit-bytes.json').write_text(json.dumps([{'status':status,'length':length,'sha256':sha} for status,length,sha in recorded],indent=2)+'\n')
                print('DIRECTORY_IMPORT_LOST_SUCCESS_PROOF_OK',flush=True)
                print('DIRECTORY_IMPORT_BYTES_PROOF_OK',flush=True)
            with sqlite3.connect(db) as c:
                assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
                assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
                for table in ('ledger_invoice','ledger_invoicedraft','ledger_movement','ledger_realizationdocument'):assert c.execute(f'SELECT COUNT(*) FROM {table}').fetchone()==(0,)
                active=c.execute('SELECT name,price,kind,code,archived FROM ledger_catalogitem ORDER BY code').fetchall()
                rows=c.execute('SELECT source_uuid,source_key,source_name,source_unit,source_article,name,unit,code,pending_price,pending_kind,archived,catalog_item_id FROM ledger_catalogsourceentry ORDER BY source_uuid').fetchall()
                operations=c.execute('SELECT result FROM ledger_operation').fetchall()
                if a.fixture_only:
                    assert rows==[] and operations==[]
                    assert active==[('Синтетический исходный товар',100,'goods','SYNTH-BASE',0)]
                    assert c.execute('SELECT name,revision FROM ledger_organization ORDER BY name').fetchall()==[('A',0),('B',0)]
                else:
                    assert len(rows)==76
                    for i,row in enumerate(rows):
                        uid,key,name,unit,article,edited_name,edited_unit,code,price,kind,archive,item=row
                        expected_name='Синтетическая дополнительная' if i==75 else 'Тестовая позиция '+str(i if i<73 else i-73)
                        expected_unit='шт' if i<58 or i==75 else 'кг'
                        assert (uid,key,name,unit,article,edited_name,edited_unit,code,archive)==(UUID(int=i+1).hex,'1c-desktop-main',expected_name,expected_unit,'',expected_name,expected_unit,'',0),row
                        if i==10:assert price==0 and kind=='goods' and item is not None
                        else:assert price is None and kind is None and item is None
                    assert active==[('Тестовая позиция 10',0,'goods','',0),('Синтетический исходный товар',100,'goods','SYNTH-BASE',0),('Синтетический параллельный товар',200,'goods','SYNTH-RACE',0)],active
                    assert c.execute('SELECT name,revision FROM ledger_organization ORDER BY name').fetchall()==[('A',8),('B',0)]
                    assert len(operations)==8,operations
                    imported=[json.loads(r[0]) for r in operations if json.loads(r[0]).get('kind')=='catalog_1c_pending']
                    assert sorted(x['created'] for x in imported)==[1,75]
                    assert all(set(x)=={'kind','created','counts','revision','source_key'} for x in imported)
                    assert c.execute('SELECT ledger_organization.name,COUNT(ledger_catalogsourceentry.id) FROM ledger_organization LEFT JOIN ledger_catalogsourceentry ON ledger_catalogsourceentry.organization_id=ledger_organization.id GROUP BY ledger_organization.id ORDER BY ledger_organization.name').fetchall()==[('A',76),('B',0)]
            print('DIRECTORY_IMPORT_FIXTURE_DB_OK' if a.fixture_only else 'DIRECTORY_IMPORT_BROWSER_DB_OK',flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
