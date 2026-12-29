"""Loopback-only HTTPS WSGI browser fixture; never use with real data."""
import os,sys,ssl
from wsgiref.simple_server import make_server,WSGIRequestHandler
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
from django.core.wsgi import get_wsgi_application
app=get_wsgi_application()
from django.core.management import call_command
from ledger.tests import setup_org
call_command("migrate",verbosity=0)
a,b,oa,ob=setup_org()
from django.contrib.auth import get_user_model
from ledger.models import Membership
viewer=get_user_model().objects.create_user(username="viewer",password="test-demo-password-V3")
Membership.objects.create(user=viewer,organization=oa,role="viewer")
if os.environ.get("MINI_STAMP_FIXTURE")=="1":
    # Deterministic PDF byte comparisons only for this disposable fixture.
    from reportlab import rl_config
    rl_config.invariant=1
    from ledger.test_stamp_assets import acct,number
    from ledger.models import OrganizationProfile,Party,PartyDetails
    pr=OrganizationProfile.objects.get(organization=oa);bic="123456789"
    pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True));pr.save()
    editor=get_user_model().objects.create_user(username="editor",password="test-demo-password-E4")
    Membership.objects.create(user=editor,organization=oa,role="editor")
    party=Party.objects.create(organization=oa,name="Покупатель")
    PartyDetails.objects.create(party=party,data={k:"" for k in ("name","inn","kpp","address","phone","email","contract")})
if os.environ.get("MINI_COPY_FIXTURE")=="1":
    # Separate synthetic scenario; no real images, documents or identifiers.
    from reportlab import rl_config
    rl_config.invariant=1
    from ledger.test_stamp_assets import acct,number,png
    from ledger.models import OrganizationProfile,Party,PartyDetails
    from ledger.realization import save_draft,reserve_paper
    from ledger.stamp_assets import save
    from django.utils import timezone
    from django.db import transaction
    pr=OrganizationProfile.objects.get(organization=oa);bic="123456789"
    pr.demo=False;pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",address="Адрес поставщика",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True));pr.save()
    party=Party.objects.create(organization=oa,name="Покупатель")
    PartyDetails.objects.create(party=party,data=dict(name="Покупатель",inn=number("987654321",[2,4,10,3,5,9,4,6,8]),kpp="",address="Адрес покупателя",phone="",email="",contract=""))
    today=timezone.localdate().isoformat()
    with transaction.atomic():
        for kind in ("act","upd2"):
            d=dict(party=str(party.pk),invoice=None,kind=kind,date=today,event_date=today,number=None,contract="Договор 1",vat="none",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="service" if kind=="act" else "goods")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="",buyer_name="")
            if kind=="upd2":d["transfer"]=dict(consignor="Поставщик",consignor_address="Адрес поставщика",consignee="Покупатель",consignee_address="Адрес покупателя",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="",buyer_responsible_name="")
            i=save_draft(oa,{"draft":None,"document":d})["id"];reserve_paper(oa,{"document":i})
        save(oa,dict(kind="stamp",mime="image/png",image=png("red",size=(100,100))))
        save(oa,dict(kind="signature",mime="image/png",image=png("blue",size=(300,45))))
if os.environ.get("MINI_REALIZATION_FIXTURE")=="1":
    from ledger.models import Party, CatalogItem
    from ledger.finance import create_invoice
    from django.db import transaction
    party=Party.objects.create(organization=oa,name="ДЕМО УК")
    CatalogItem.objects.create(organization=oa,name="ТО 4 лифтов за декабрь",unit="усл",price=4067830,kind="service",code="TO-4")
    CatalogItem.objects.create(organization=oa,name="Трос",unit="кг",price=395000,kind="goods",code="TR-23")
    Party.objects.create(organization=ob,name="Чужой контрагент")
    with transaction.atomic():
        create_invoice(oa,dict(party=str(party.pk),number=12,date="2026-01-02",due="2026-01-10",vat="none",contract="Договор 12",lines=[dict(name="ТО 4 лифтов за декабрь",unit="усл",qty=1000,price=4067830)]))
        create_invoice(oa,dict(party=str(party.pk),number=11,date="2025-12-29",due="2026-01-10",vat="none",contract="Договор 11",lines=[dict(name="ТО 4 лифтов за декабрь",unit="усл",qty=1000,price=4067830)]))
        create_invoice(oa,dict(party=str(party.pk),number=13,date="2026-02-02",due="2026-02-10",vat="none",contract="Договор 13",lines=[dict(name="Трос",unit="кг",qty=230,price=395000)]))
# Synthetic updater status and marker only in this loopback test fixture.
import tempfile, datetime, json, uuid
from ledger import updates
synthetic_updater=tempfile.TemporaryDirectory(prefix="mini-update-fixture-")
updates.DATA_DIR=synthetic_updater.name
updates.STATUS_UID=os.getuid()
status_file=Path(updates.DATA_DIR)/updates.STATUS
status_file.write_text(json.dumps({"state":"available","installed":updates.CURRENT_VERSION,
    "available":updates.CURRENT_VERSION.rsplit("alpha",1)[0]+"alpha"+str(int(updates.CURRENT_VERSION.rsplit("alpha",1)[1])+1),"request_id":str(uuid.uuid4()),
    "checked_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "auto_enabled":True,"schedule":updates.SCHEDULE,"changes":["Синтетическое исправление <b>текст</b>"]}))
status_file.chmod(0o644)

# Synthetic lookup backend acceptance, explicitly opted in on the disposable loopback fixture.
lookup_fixture=os.environ.get("MINI_INN_FIXTURE")=="1"
if lookup_fixture:
    from django.conf import settings
    from ledger import counterparty_lookup
    from ledger.models import OrganizationProfile
    from ledger.test_counterparty_lookup import INN,KPP1,KPP2,safe
    OrganizationProfile.objects.filter(organization=oa).update(demo=False)
    settings.INN_LOOKUP_ENABLED=False
    def synthetic_provider(inn,kpp):
        assert inn==INN and kpp in ("",KPP1,KPP2)
        result=safe()
        if kpp: result["found"]=[r for r in result["found"] if r["kpp"]==kpp]
        return result
    counterparty_lookup.provider_lookup=synthetic_provider

def secure_app(environ,start_response):
    environ["wsgi.url_scheme"]="https"
    if (lookup_fixture and environ.get("REMOTE_ADDR")=="127.0.0.1"
        and environ.get("PATH_INFO")=="/__mini_test__/enable-lookup" and environ.get("REQUEST_METHOD")=="POST"):
        settings.INN_LOOKUP_ENABLED=True
        start_response("200 OK",[("Content-Type","text/plain"),("Cache-Control","no-store"),("Content-Length","7")]);return [b"ENABLED"]
    # Synthetic loopback fixture only: revoke actual demo membership out-of-band.
    if (os.environ.get("MINI_REALIZATION_FIXTURE")=="1" and environ.get("REMOTE_ADDR")=="127.0.0.1"
        and environ.get("PATH_INFO")=="/__mini_test__/revoke-viewer" and environ.get("REQUEST_METHOD")=="POST"):
        deleted,_=Membership.objects.filter(user=viewer,organization=oa,role="viewer").delete()
        assert deleted==1
        start_response("200 OK",[("Content-Type","text/plain"),("Cache-Control","no-store"),("Content-Length","7")]);return [b"REVOKED"]
    return app(environ,start_response)
port=int(os.environ.get("MINI_TEST_HTTPS_PORT","18443"))
assert port in (443,18443)
server=make_server("127.0.0.1",port,secure_app)
ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(sys.argv[1],sys.argv[2])
server.socket=ctx.wrap_socket(server.socket,server_side=True)
print("TEST_READY",flush=True)
server.serve_forever()
