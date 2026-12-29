"""Synthetic old .34 DB -> provisional signer migration -> old binary compatibility.
Run from anywhere with old stable and new source roots as arguments, using common venv.
"""
import os,subprocess,sys,tempfile,sqlite3,json
from pathlib import Path
old,new=map(lambda x:Path(x).resolve(),sys.argv[1:3]);assert old!=new
with tempfile.TemporaryDirectory(prefix='mini-signer-upgrade-') as d:
    db=Path(d)/'data.sqlite3';env={**os.environ,'MINI_DB':str(db),'MINI_HOST':'testserver','MINI_PRODUCTION':'0','MINI_SECRET_KEY':'synthetic-upgrade-test-key-123456789012345678901234567890'}
    def run(root,*cmd):return subprocess.check_output([sys.executable,'manage.py',*cmd],cwd=root,env=env,text=True,stderr=subprocess.DEVNULL)
    def shell(root,code):return run(root,'shell','-c',code)
    def snapshot():
        c=sqlite3.connect(db)
        try:
            schema=c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()
            rows=c.execute("SELECT id,organization_id,data,demo FROM ledger_organizationprofile ORDER BY id").fetchall()
            cols=c.execute('PRAGMA table_info(ledger_organizationprofile)').fetchall()
            return schema,rows,cols
        finally:c.close()
    run(old,'migrate','--noinput')
    shell(old,'from ledger.tests import setup_org; setup_org()')
    old_before=snapshot();assert len(old_before[1])==2
    run(new,'migrate','ledger','0024','--noinput')
    before=snapshot();assert old_before[1]==before[1] and old_before[2]==before[2]
    old_schema={r[1]:r for r in old_before[0]};middle_schema={r[1]:r for r in before[0]}
    assert all(middle_schema.get(k)==v for k,v in old_schema.items())
    added=set(middle_schema)-set(old_schema)
    assert added and all(name.startswith(('mini_invoice_kind_','ledger_invoicelineclassification','sqlite_autoindex_ledger_invoicelineclassification')) for name in added)
    ddl=run(new,'sqlmigrate','ledger','0025');print(ddl)
    assert ddl.count('ALTER TABLE')==3 and 'CREATE TABLE' not in ddl.upper() and 'DROP TABLE' not in ddl.upper()
    run(new,'migrate','--noinput');after=snapshot();assert before[1]==after[1]
    assert [r for r in before[0] if r[1]!='ledger_organizationprofile']==[r for r in after[0] if r[1]!='ledger_organizationprofile']
    names=[r[1] for r in after[2][-3:]];assert names==['realization_seller_position','realization_seller_name','realization_seller_authority'];assert all(r[3]==1 and r[4]=="''" for r in after[2][-3:])
    shell(new,"from ledger.models import OrganizationProfile; p=OrganizationProfile.objects.get(organization__name='A'); assert p.realization_seller_name==''; p.realization_seller_name='Explicit signer'; p.realization_seller_position='Director'; p.save()")
    # Old binary columns remain known; profile update preserves new values and insert works via empty database defaults.
    shell(old,"from ledger.models import OrganizationProfile,Organization; p=OrganizationProfile.objects.get(organization__name='A'); p.data['sign']='Old invoice signer'; p.save(); o=Organization.objects.create(name='C'); OrganizationProfile.objects.create(organization=o,demo=True,data=p.data)")
    shell(new,"from ledger.models import OrganizationProfile; a=OrganizationProfile.objects.get(organization__name='A'); c=OrganizationProfile.objects.get(organization__name='C'); assert a.realization_seller_name=='Explicit signer' and a.realization_seller_position=='Director' and a.data['sign']=='Old invoice signer'; assert c.realization_seller_name==c.realization_seller_position==c.realization_seller_authority==''")
    print('SIGNER_DEFAULTS_UPGRADE_OK: old rows unchanged; three additive columns only; old binary preserves saved defaults and creates blank new profile')
