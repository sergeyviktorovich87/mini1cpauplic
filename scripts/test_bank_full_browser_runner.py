"""Run the browser test on a fresh synthetic SQLite HTTPS fixture per engine."""
import argparse,http.cookiejar,json,os,ssl,sqlite3,subprocess,sys,tempfile,time,urllib.request,uuid
from pathlib import Path
parser=argparse.ArgumentParser();parser.add_argument('--browser',choices=['chromium','webkit'],default='chromium');parser.add_argument('--proof',required=True,type=Path);parser.add_argument('--fixture-only',action='store_true');args=parser.parse_args()
root=Path(__file__).resolve().parents[1];args.proof=args.proof.resolve();args.proof.mkdir(parents=True,exist_ok=True)
with tempfile.TemporaryDirectory(prefix='mini1c-bank-full-') as tmp:
    work=Path(tmp);cert=work/'cert.pem';key=work/'key.pem';db=work/'fixture.sqlite3';files=work/'statements';log=work/'fixture.log'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    env=os.environ.copy();env.update(MINI_SECRET_KEY='synthetic-key-for-http-proof-0123456789-abcdefghijk-lmnop',MINI_HOST='localhost',MINI_DB=str(db),MINI_PRODUCTION='0',MINI_WORKSPACES_ENABLED='0',MINI_BROWSER=args.browser,BANK_UI_FILES=str(files),BANK_UI_PROOF=str(args.proof))
    with log.open('wb') as stdout:
        proc=subprocess.Popen([sys.executable,str(root/'scripts/test_bank_full_fixture.py'),str(cert),str(key),str(files)],env=env,stdout=stdout,stderr=subprocess.STDOUT)
        try:
            for i in range(120):
                if 'BANK_FULL_UI_READY' in log.read_text():break
                if proc.poll() is not None:raise RuntimeError('fixture exited: '+log.read_text())
                time.sleep(.25)
            else:raise RuntimeError('fixture did not start: '+log.read_text())
            # Actual TLS fixture smoke before launching the browser. Restrict trust
            # to this fixture certificate. No other networks or persistent data.
            jar=http.cookiejar.CookieJar();opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))),urllib.request.HTTPCookieProcessor(jar));origin='https://localhost:18447'
            def call(path,payload=None,actor=None,extra=None):
                h={'Accept':'application/json'}
                if actor:h['X-Mini-Actor']=actor
                if payload is not None:h.update(Origin=origin,**{'Content-Type':'application/octet-stream' if isinstance(payload,bytes) else 'application/json','X-CSRFToken':next(c.value for c in jar if c.name=='csrftoken')})
                h.update(extra or {})
                if payload is not None and not isinstance(payload,bytes):payload=json.dumps(payload).encode()
                with opener.open(urllib.request.Request(origin+path,data=payload,headers=h),timeout=10) as r:
                    assert r.headers.get('Cache-Control')=='private, no-store';return r.read() if r.headers.get_content_type()=='application/pdf' else json.load(r)
            assert call('/api/v1/session')=={'authenticated':False}
            assert call('/api/v1/login',{'username':'owner','password':'synthetic-test-password-2026'})=={'authenticated':True}
            session=call('/api/v1/session');assert len(session['organizations'])==1
            base='/api/v1/orgs/'+session['organizations'][0]['id'];actor=session['actor'];accounts=call(base+'/bank/accounts',actor=actor)['accounts'];assert len(accounts)==2 and sum(x['active'] for x in accounts)==1
            historic=next(x for x in accounts if not x['active']);journal=call(base+'/bank/journal?account='+historic['account']+'&from=2026-01-01&to=2026-01-04',actor=actor);assert (journal['total'],journal['opening'],journal['closing'],journal['coverage_complete'])==(0,20000,20000,True)
            assert {x.name for x in files.iterdir()}=={'first.txt','repeat.txt','overlap.txt','conflict.txt'}
            print('BANK_FULL_FIXTURE_HTTPS_OK',flush=True)
            if args.fixture_only:
                # Validate expected fixture arithmetic and supported JSON shapes via
                # actual HTTPS as a fallback. This does not claim DOM execution.
                active=next(x for x in accounts if x['active'])['account'];bank=base+'/bank';rr=bank+'/reconciliation'
                for fn,n in [('first.txt',2),('overlap.txt',1)]:
                    raw=(files/fn).read_bytes();p=call(bank+'/preview?account='+active,raw,actor);assert p['new_count']==n
                    c=call(bank+'/commit?account='+active,raw,actor,{'X-Mini-Bank-Preview':p['preview_token'],'X-Mini-Bank-Revision':str(p['revision'])});assert c['new_count']==n
                q=call(base+'/buyers?page=1',actor=actor);party=q['rows'][0]['id'];inv=call(rr+'/inventory?party='+party+'&baseline=2026-01-01&from=2026-01-01&to=2026-01-04',actor=actor)
                assert len(inv['accounts'])==2 and len(inv['operations'])==3 and not inv['realizations'] and not inv['legacy']
                allocated=[];payments=[x for x in inv['operations'] if x['direction']=='in'];refunds=[x for x in inv['operations'] if x['direction']=='out'];assert len(payments)==2 and len(refunds)==1
                for op in payments+refunds:
                    kind='pay' if op['direction']=='in' else 'refund';allocated.append(dict(id=str(uuid.uuid4()),operation=op['id'],party=party,kind=kind,value=op['amount'],evidence='Synthetic review',contract='',legacy=None,refund_against=allocated[0]['id'] if kind=='refund' else None))
                payload=dict(party=party,baseline='2026-01-01',**{'from':'2026-01-01','to':'2026-01-04'},source_digest=inv['source_digest'],opening_balance=500,opening_evidence='Synthetic opening',account_inventory_evidence='Synthetic accounts',realization_evidence='Synthetic completeness',legacy_evidence='Synthetic legacy',bank_evidence=[dict(account=x['id'],evidence='Synthetic coverage') for x in inv['accounts']],realization_reviews=[],allocated=allocated,standalone=[],expected_revision=inv['revision'])
                r=call(rr+'/review',payload,actor,{'Idempotency-Key':str(uuid.uuid4())});read=call(rr+'/review/'+r['id'],actor=actor);assert not read['stale']
                saved=call(rr+'/snapshot',dict(review=r['id'],snapshot_digest=r['snapshot_digest'],expected_revision=read['ready_revision']),actor,{'Idempotency-Key':str(uuid.uuid4())})
                detail=call(rr+'/snapshot/'+saved['id'],actor=actor)['data'];assert tuple(detail[k] for k in ('start','debit','credit','end','count'))==(500,100,200,400,3)
                pdf=call(rr+'/snapshot/'+saved['id']+'/preview.pdf',actor=actor);assert pdf.startswith(b'%PDF-');txt=subprocess.run(['pdftotext','-layout','-','-'],input=pdf,check=True,stdout=subprocess.PIPE).stdout.decode();assert 'НЕ АКТ · НЕ ПОДПИСАН' in txt and 'Сальдо на конец: 4,00' in txt
                (args.proof/'fixture-only-preliminary.pdf').write_bytes(pdf);print('BANK_FULL_FIXTURE_RECONCILIATION_HTTPS_OK',flush=True)
            else:
                subprocess.run(['node',str(root/'scripts/test_bank_full_browser.cjs')],env=env,check=True)
            with sqlite3.connect(db) as c:
                def count(table):return c.execute('SELECT COUNT(*) FROM '+table).fetchone()[0]
                assert count('ledger_bankoperation')==3 and count('ledger_bankstatementimport')==3
                assert count('ledger_bankreconciliationreview')==1 and count('ledger_bankreconciliationsnapshot')==1
                assert count('ledger_movement')==0 and count('ledger_invoice')==0 and count('ledger_statementdocument')==0
                assert count('ledger_bankstatementitem')==5
                imports=c.execute('SELECT count,opening,closing,incoming,outgoing FROM ledger_bankstatementimport ORDER BY count').fetchall()
                assert imports==[(0,20000,20000,0,0),(2,10000,10200,200,0),(3,10000,10100,200,100)],imports
                ops=c.execute('SELECT direction,amount,occurrence FROM ledger_bankoperation ORDER BY direction,occurrence').fetchall()
                assert ops==[('in',100,1),('in',100,2),('out',100,1)],ops
                frozen=json.loads(c.execute('SELECT data FROM ledger_bankreconciliationsnapshot').fetchone()[0]);assert tuple(frozen[k] for k in ('start','debit','credit','end','count'))==(500,100,200,400,3)
                assert c.execute('PRAGMA integrity_check').fetchall()==[('ok',)] and c.execute('PRAGMA foreign_key_check').fetchall()==[]
            print('BANK_FULL_FIXTURE_DB_OK' if args.fixture_only else 'BANK_FULL_BROWSER_DB_OK',flush=True)
        finally:
            proc.terminate();proc.wait(timeout=10)
            (args.proof/f'fixture-{args.browser}.log').write_text(log.read_text())
