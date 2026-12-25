"""Synthetic migration/rollback rehearsal for both supported source versions.

Run from the alpha12 tree; specify exact source checkouts if not sibling dirs:
python scripts/test_alpha1_upgrade.py --old0 /path/to/0.1.0-alpha1 --old1 /path/to/0.1.1-alpha1
No live database or VPS. Tests a Python/Django entry point, not Docker.
"""
import argparse,json,os,sqlite3,subprocess,sys,tempfile
from pathlib import Path
new=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser()
parser.add_argument("--old0",type=Path,default=new.parent/"mini-deploy-draft")
parser.add_argument("--old1",type=Path,default=new.parent/"mini-passkey-draft")
parser.add_argument("--old2",type=Path,default=new.parent/"mini-redesign-candidate")
args=parser.parse_args()
old0=args.old0.resolve()
old1=args.old1.resolve()
old2=args.old2.resolve()
target="0.1.1-alpha12"
migration=("ledger","0015_passkeyaccount_passkey_passkeychallenge")
setup="from ledger.tests import setup_org; from ledger.models import Party,Movement; from django.utils import timezone; a,b,oa,ob=setup_org(); p=Party.objects.create(organization=oa,name='Synthetic'); Movement.objects.create(party=p,kind='pay',date=timezone.localdate(),value=30000,reference='Demo')"
passkey_setup="from ledger.models import PasskeyAccount,Passkey; from django.contrib.auth import get_user_model; a=PasskeyAccount.objects.create(user=get_user_model().objects.get(username='a')); Passkey.objects.create(account=a,credential_id=b'synthetic-id',public_key=b'synthetic-public-key',label='Test')"
def run(path,env,*args):
    return subprocess.check_output([sys.executable,"manage.py",*args],cwd=path,env=env,text=True)
def smoke(path,env,version):
    result=run(path,env,"shell","-c","from django.test import Client; from ledger.models import Movement; c=Client(); assert c.get('/healthz',secure=True).json()['version']=="+repr(version)+"; assert c.get('/api/v1/session',secure=True).json()['authenticated'] is False; assert c.post('/api/v1/login',{'username':'a','password':'test-demo-password-A1'},content_type='application/json',secure=True).status_code==200; assert Movement.objects.get().value==30000; print('APP_SMOKE_OK')")
    assert "APP_SMOKE_OK" in result
def migrations(db):
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
        assert not c.execute("PRAGMA foreign_key_check").fetchall()
        return {tuple(row) for row in c.execute("SELECT app,name FROM django_migrations")}
def scenario(original,original_version,already_migrated=False):
    with tempfile.TemporaryDirectory(prefix="mini-alpha12-upgrade-") as d:
        db=Path(d)/"trial.sqlite3"
        env=dict(os.environ,MINI_SECRET_KEY="synthetic-test-secret-key-0123456789-abcdefghijk-lmnop",MINI_HOST="testserver",MINI_DB=str(db),MINI_PRODUCTION="0")
        run(original,env,"migrate","--noinput")
        run(original,env,"shell","-c",setup)
        if already_migrated:
            # 0.1.0 code may have been restored after 0015 and a new passkey write.
            run(old1,env,"migrate","--noinput")
            run(old1,env,"shell","-c",passkey_setup)
        before=migrations(db)
        run(new,env,"migrate","--noinput")
        after=migrations(db)
        expected={migration,("ledger","0016_workspace_scope"),("ledger","0017_workspaceinvite"),("ledger","0018_realization_document"),("ledger","0019_realization_guards"),("ledger","0020_stamp_assets")}
        assert expected<=after and after-before==(expected-before) and not before-after
        smoke(new,env,target)
        smoke(original,env,original_version)  # old code with additive tables retained
        if already_migrated:
            run(new,env,"shell","-c","from ledger.models import Passkey; assert bytes(Passkey.objects.get().credential_id)==b'synthetic-id'")
        run(new,env,"migrate","--noinput")  # re-upgrade after old code rollback
        assert migrations(db)==after
        smoke(new,env,target)
        print(f"ALPHA12_UPGRADE_AND_ROLLBACK_OK {original_version} prior_0015={migration in before}")
scenario(old0,"0.1.0-alpha1")
scenario(old0,"0.1.0-alpha1",True)
scenario(old1,"0.1.1-alpha1",True)

scenario(old2,"0.1.1-alpha2",True)
