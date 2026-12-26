"""Actual synthetic SQLite migration/guard tests. No Docker or production data."""
import os,sys,tempfile,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
sys.path.insert(0,str(Path(__file__).parent.parent))
from registry_bridge_guard import snapshot,compare,compare_rollback
from workspace_compatible_guard import snapshot as workspace_snapshot

def denied(fn):
    try:fn()
    except (ValueError,sqlite3.Error):return
    raise AssertionError("Unexpected migration compatibility")

def run(path):
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor
    from ledger.test_realization_paper import Paper
    from ledger.models import Organization,Membership,Workspace,WorkspaceMembership,PlatformAdministrator,RealizationPaper,PartyRegistryDetails,PartyDetails
    from ledger.test_counterparty_lookup import INN,OGRN
    from uuid import uuid4
    call_command("migrate","ledger","0021",verbosity=0)
    call_command("migrate","auth",verbosity=0)
    call_command("migrate","sessions",verbosity=0)
    fixture=Paper("test_act_without_contract_remains_printable");fixture.setUp()
    document=fixture.prepare(contract="")
    q=fixture.post("/paper",{"document":document})
    assert q.status_code==201
    paper_digest=RealizationPaper.objects.get(document_id=document).digest
    data=dict(party=str(fixture.pa.pk),number=91,date="2025-12-20",due="2026-01-30",vat="20",contract="",lines=[dict(name="Тест",unit="шт",qty=1000,price=12000)])
    q=fixture.c.post(fixture.base.rsplit("/",1)[0]+"/drafts",dict(expected_revision=fixture.rev(),draft=None,invoice=data),content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=fixture.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
    assert q.status_code==201
    for org,user in ((fixture.oa,fixture.a),(fixture.ob,fixture.b)):
        workspace=Workspace.objects.create(owner=user,name="Synthetic "+org.name)
        WorkspaceMembership.objects.create(workspace=workspace,user=user,role="owner")
        org.workspace=workspace;org.save(update_fields=["workspace"])
    PlatformAdministrator.objects.create(user=fixture.a)
    graph=workspace_snapshot(path,"1")
    before=snapshot(path,"pre")
    denied(lambda:snapshot(path,"post"))
    backup=path.with_name("backup.sqlite3")
    with sqlite3.connect(path) as src,sqlite3.connect(backup) as dst:src.backup(dst)
    assert snapshot(backup)==before
    executor=MigrationExecutor(connection);executor.loader.check_consistent_history(connection)
    targets=executor.loader.graph.leaf_nodes();plan=executor.migration_plan(targets)
    assert [(m.app_label,m.name,backwards) for m,backwards in plan]==[("ledger","0022_party_registry_details",False)]
    executor.migrate(targets,plan=plan)
    after=snapshot(path,"post")
    compare(before,after);compare_rollback(before,after)
    assert workspace_snapshot(path,"1")==graph
    assert RealizationPaper.objects.get(document_id=document).digest==paper_digest
    assert MigrationExecutor(connection).migration_plan(targets)==[]
    compare(after,snapshot(path,"post"))
    # New rows are valid on the expanded schema; never erase them by restoring
    # a pre-migration backup or silently serving old code after unexpected writes.
    registry={"ogrn":OGRN,"full_name":"Условное название","management_name":"Руководитель","management_post":"Директор","entrepreneur_name":""}
    metadata=PartyRegistryDetails.objects.create(party=fixture.pa,inn=INN,kpp="",data=registry)
    retained=snapshot(path,"post");assert retained["rows"]==1
    compare(retained,snapshot(path,"post"));denied(lambda:compare_rollback(before,retained))
    assert PartyRegistryDetails.objects.get(pk=metadata.pk).data==registry
    # Scope/legacy writes and tampered migration records cannot pass comparisons.
    PartyDetails.objects.filter(party=fixture.pa).update(data={"changed":"synthetic"})
    denied(lambda:compare_rollback(retained,snapshot(path,"post")))
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM django_migrations WHERE app='ledger' AND name='0022_party_registry_details'");db.commit()
    denied(lambda:snapshot(path))
    # Original backup still validates with all immutable and financial state.
    assert snapshot(backup)==before
    print("MINI_REGISTRY_GUARD_REAL_SQLITE_OK active workspaces, prepared paper, historical VAT, exact additive migration/retry, rollback denial on changed records or schema")

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="mini-registry-bridge-") as directory:
        path=Path(directory)/"state.sqlite3"
        os.environ.update(DJANGO_SETTINGS_MODULE="config.settings",MINI_DB=str(path),MINI_HOST="testserver",MINI_PRODUCTION="0",MINI_WORKSPACES_ENABLED="0",MINI_SECRET_KEY="synthetic-registry-bridge-only-secret-0123456789-abcdefghijk-lmnop")
        import django;django.setup()
        run(path)
