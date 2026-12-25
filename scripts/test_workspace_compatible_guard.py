"""Run against synthetic real migrated Django database, no deployment."""
import os,sys,tempfile
from pathlib import Path
from unittest import TestCase
sys.path.insert(0,str(Path(__file__).parent))
from workspace_compatible_guard import snapshot
import sqlite3

def run():
    from django.core.management import call_command
    from django.contrib.auth import get_user_model
    from ledger.models import Organization,Membership,Workspace,WorkspaceMembership,PlatformAdministrator,Party
    from django.db import connection
    call_command("migrate",verbosity=0)
    U=get_user_model()
    a=U.objects.create_user(username="synthetic-owner")
    b=U.objects.create_user(username="synthetic-accountant")
    c=U.objects.create_user(username="synthetic-other-owner")
    o=Organization.objects.create(name="Legacy test")
    record=Party.objects.create(organization=o,name="Synthetic unchanged record")
    Membership.objects.create(organization=o,user=a,role="owner")
    path=Path(connection.settings_dict["NAME"])
    assert snapshot(path,"0")
    def denied(mode):
        try:snapshot(path,mode)
        except ValueError:return
        raise AssertionError("Unexpected compatible state")
    denied("1")
    legacy=Workspace.objects.create(owner=a,name="Legacy")
    real=Workspace.objects.create(owner=a,name="Real")
    elsewhere=Workspace.objects.create(owner=c,name="Other")
    for w,u in ((legacy,a),(real,a),(elsewhere,c)):
        WorkspaceMembership.objects.create(workspace=w,user=u,role="owner")
    WorkspaceMembership.objects.create(workspace=elsewhere,user=b,role="member")
    PlatformAdministrator.objects.create(user=a)
    o.workspace=legacy;o.save(update_fields=["workspace"])
    z=Organization.objects.create(name="Real organization",workspace=real)
    x=Organization.objects.create(name="Other organization",workspace=elsewhere)
    Membership.objects.create(organization=z,user=a,role="owner")
    Membership.objects.create(organization=x,user=c,role="owner")
    Membership.objects.create(organization=x,user=b,role="editor")
    denied("0")
    original=snapshot(path,"1")
    assert snapshot(path,"1")==original
    copy=path.with_name("copy.sqlite3")
    with sqlite3.connect(path) as src,sqlite3.connect(copy) as dst:src.backup(dst)
    assert snapshot(copy,"1")==original
    assert Party.objects.get(pk=record.pk).organization_id==o.pk
    for flag in ('is_active','is_staff','is_superuser'):
        previous=getattr(b,flag)
        U.objects.filter(pk=b.pk).update(**{flag:not previous})
        assert snapshot(path,'1')!=original,flag
        U.objects.filter(pk=b.pk).update(**{flag:previous})
        assert snapshot(path,'1')==original,flag
    b.set_password('different-synthetic-password');b.save(update_fields=['password'])
    assert snapshot(path,'1')==original
    WorkspaceMembership.objects.filter(workspace=elsewhere,user=b).update(role="member",active=False)
    assert snapshot(path,"1")!=original
    unmapped=Organization.objects.create(name="Unexpected legacy")
    denied("1")
    unmapped.delete()
    print("MINI_WORKSPACE_COMPATIBLE_GRAPH_OK")

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(DJANGO_SETTINGS_MODULE="config.settings",MINI_DB=str(Path(temp)/"state.sqlite3"),MINI_HOST="localhost")
        sys.path.insert(0,str(Path(__file__).parent.parent))
        import django;django.setup()
        run()
