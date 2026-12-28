from django.test import TestCase,Client
from django.db import IntegrityError,transaction
from uuid import uuid4
from .tests import setup_org
from .models import Party,Movement,RealizationDocument,Membership,Organization
class Realizations(TestCase):
 def setUp(self):
    self.a,self.b,self.oa,self.ob=setup_org()
    self.pa=Party.objects.create(organization=self.oa,name="Покупатель")
    self.pb=Party.objects.create(organization=self.ob,name="Чужой")
    self.c=Client(enforce_csrf_checks=True)
    self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
    self.base=f"/api/v1/orgs/{self.oa.id}"
 def post(self,path,data,key=None):
    return self.c.post(self.base+path,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),**({"HTTP_X_MINI_ACTOR":str(self.a.pk)} if path=="/realizations/discard" else {}))
 def transfer(self,**changes):
    return dict(consignor="Вымышленный отправитель",consignor_address="Тестовый адрес 1",consignee="Вымышленный получатель",consignee_address="Тестовый адрес 2",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="Директор",buyer_responsible_name="Петров П.П.")|changes
 def rev(self):
    return Organization.objects.get(pk=self.oa.pk).revision
 def doc(self,**changes):
    return dict(party=str(self.pa.pk),invoice=None,kind="act",date="2026-12-22",event_date="2026-12-21",number=None,contract="Договор 1",vat="none",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="service")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="Директор",buyer_name="Петров П.П.")|changes
 def make(self,**changes):
    r=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=self.doc(**changes)))
    self.assertEqual(r.status_code,201,r.content);return r.json()["id"]
 def prepare(self,i,key=None,rev=None):return self.post("/realizations/prepare",dict(expected_revision=self.rev() if rev is None else rev,draft=i),key)
 def test_journal_explicit_links_survive_period_filter(self):
    invoice = self.post('/invoices', dict(expected_revision=0, party=str(self.pa.pk), number=1,
        date='2026-11-21', due='2026-12-29', vat='none', contract='Договор 1',
        lines=[dict(name='Монтаж', unit='усл', qty=230, price=395000)])).json()['id']

    def journal(kind, **filters):
        r = self.c.get(self.base+'/summary', dict(register=kind, **filters), secure=True)
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    unrelated = self.make()
    self.assertEqual(self.prepare(unrelated).status_code, 201)
    self.assertEqual(journal('invoices')['rows'][0]['links'], [])
    act = self.make(invoice=invoice)
    bill = journal('invoices', to='2026-11-30', missing=1)['rows'][0]
    self.assertEqual((bill['title'], bill['links'][0]['id'], bill['links'][0]['status']), ('Монтаж', act, 'draft'))
    self.assertEqual(self.prepare(act).status_code, 201)
    self.assertEqual(journal('invoices', missing=1)['count'], 0)
    self.assertEqual(journal('invoices', to='2026-11-30')['rows'][0]['links'][0]['status'], 'prepared')
    acts = journal('act', q='908,50 ₽', party=str(self.pa.pk))
    self.assertEqual(acts['count'], 2)
    self.assertEqual(next(r for r in acts['rows'] if r['id']==act)['invoice']['id'], invoice)
    self.assertIsNone(next(r for r in acts['rows'] if r['id']==unrelated)['invoice'])
    self.assertEqual(journal('upd2')['count'], 0)
    self.assertFalse(Movement.objects.exists())

 def test_journal_search_displayed_draft_number(self):
    exact = self.make(number=69)
    other = self.make(number=169)
    auto = self.make()
    def journal(q):
        r=self.c.get(self.base+'/summary', dict(register='act', q=q), secure=True)
        self.assertEqual(r.status_code,200,r.content)
        return r.json()
    def ids(q):return {row['id'] for row in journal(q)['rows']}
    self.assertEqual({row['id']:row['number'] for row in journal('')['rows']}, {exact:69,other:169,auto:None})
    self.assertEqual(ids('№ 69'),{exact})
    self.assertEqual(ids('69'),{exact,other})
    self.assertEqual(ids('null'),set())
    self.assertEqual(self.prepare(exact).status_code,201)
    self.assertEqual(ids('№ 69'),{exact})

 def test_journal_search_displayed_snapshot_buyer(self):
    prepared=self.make(); self.assertEqual(self.prepare(prepared).status_code,201)
    draft=self.make()
    self.pa.name='Новое имя'; self.pa.save(update_fields=['name'])
    def journal(q):
        r=self.c.get(self.base+'/summary', dict(register='act', q=q, party=str(self.pa.pk)), secure=True)
        self.assertEqual(r.status_code,200,r.content)
        return r.json()
    self.assertEqual({row['id']:row['buyer'] for row in journal('')['rows']},{prepared:'Покупатель',draft:'Новое имя'})
    self.assertEqual([row['id'] for row in journal('ПОКУПАТЕЛЬ')['rows']],[prepared])
    self.assertEqual([row['id'] for row in journal('новое ИМЯ')['rows']],[draft])
    self.assertEqual(journal('908,50 ₽')['count'],2)

 def test_journal_search_snapshot_literal_null_name(self):
    self.pa.name='null';self.pa.save(update_fields=['name'])
    prepared=self.make();self.assertEqual(self.prepare(prepared).status_code,201)
    self.pa.name='Новое имя';self.pa.save(update_fields=['name'])
    r=self.c.get(self.base+'/summary', dict(register='act', q='NULL'), secure=True)
    self.assertEqual(r.status_code,200,r.content)
    self.assertEqual([(row['id'],row['buyer']) for row in r.json()['rows']],[(prepared,'null')])

 def test_edit_finalize_replay_pdf(self):
    i=self.make()
    r=self.post("/realizations",dict(expected_revision=self.rev(),draft=i,document=self.doc(number=9)))
    self.assertEqual(r.status_code,201)
    key=uuid4();rev=self.rev()
    r=self.prepare(i,key,rev);self.assertEqual(r.status_code,201,r.content)
    self.assertEqual(r.json()["data"]["total"],90850)
    self.assertEqual(r.json()["number"],9)
    self.assertEqual(self.prepare(i,key,rev).status_code,200)
    self.assertEqual(self.prepare(i).status_code,409)
    self.assertEqual(self.post("/realizations",dict(expected_revision=self.rev(),draft=i,document=self.doc())).status_code,409)
    pdf=self.c.get(self.base+"/realizations/"+i+"/preview",{"revision":self.rev()},secure=True)
    self.assertEqual(pdf.status_code,200);self.assertTrue(pdf.content.startswith(b"%PDF"))
    self.assertEqual(Movement.objects.count(),0)
    with self.assertRaises(IntegrityError),transaction.atomic():RealizationDocument.objects.filter(pk=i).update(data={})
    with self.assertRaises(IntegrityError),transaction.atomic():RealizationDocument.objects.filter(pk=i).delete()
 def test_number_per_kind_year(self):
    self.assertEqual(self.prepare(self.make(number=9)).json()["number"],9)
    self.assertEqual(self.prepare(self.make()).json()["number"],10)
    r=self.prepare(self.make(number=9));self.assertEqual(r.status_code,409)
    self.assertEqual(self.prepare(self.make(date="2025-12-22",event_date="2025-12-21")).json()["number"],1)
    self.assertEqual(self.prepare(self.make(kind="upd2",transfer=self.transfer(),lines=[dict(name="Трос",unit="кг",qty=230,price=395000,kind="goods")])).json()["number"],1)
 def test_scope_and_roles(self):
    r=self.post("/realizations",dict(expected_revision=0,draft=None,document=self.doc(party=str(self.pb.pk))))
    self.assertEqual(r.status_code,404)
    i=self.make();self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
    self.assertEqual(self.c.get(self.base+"/realizations/"+i,secure=True).status_code,404)
    self.assertEqual(self.prepare(i).status_code,404)
    Membership.objects.create(user=self.b,organization=self.oa,role="viewer")
    self.assertEqual(self.c.get(self.base+"/realizations/"+i,secure=True).status_code,200)
    self.assertEqual(self.prepare(i).status_code,403)
    with self.assertRaises(IntegrityError),transaction.atomic():RealizationDocument.objects.filter(pk=i).update(party=self.pb)
 def test_invalid_no_revision(self):
    for changes in (dict(kind="act",lines=[dict(name="Товар",unit="кг",qty=1000,price=10,kind="goods")]),dict(kind="upd2"),dict(event_date="2026-12-23"),dict(number=True)):
        r=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=self.doc(**changes)))
        self.assertEqual(r.status_code,400,r.content)
    self.assertEqual(self.rev(),0)
    i=self.make(seller_name="");rev=self.rev();self.assertEqual(self.prepare(i).status_code,400);self.assertEqual(self.rev(),rev)
    self.assertEqual(RealizationDocument.objects.get(pk=i).status,"draft")
 def test_invoice_link_explicit_no_movements(self):
    invoice=self.post("/invoices",dict(expected_revision=0,party=str(self.pa.pk),number=1,date="2026-12-22",due="2026-12-29",vat="none",contract="Договор 1",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000)]))
    self.assertEqual(invoice.status_code,201,invoice.content)
    iid=invoice.json()["id"]
    key=uuid4()
    payload=dict(expected_revision=self.rev(),draft=None,document=self.doc(invoice=iid))
    first=self.post("/realizations",payload,key)
    self.assertEqual(first.status_code,201,first.content)
    i=first.json()["id"];rev=self.rev()
    self.assertEqual(self.post("/realizations",payload,key).json(),first.json())
    self.assertEqual(self.post("/realizations",payload).status_code,409) # stale revision
    for changes in ({},dict(kind="upd2",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="goods")])):
        duplicate=self.post("/realizations",dict(expected_revision=rev,draft=None,document=self.doc(invoice=iid,**changes)))
        self.assertEqual((duplicate.status_code,duplicate.json().get("error")),(409,"invoice_already_linked"))
    self.assertEqual(self.rev(),rev)
    self.assertEqual(RealizationDocument.objects.count(),1)
    # Retain regression coverage for historical duplicate drafts already in DB.
    original=RealizationDocument.objects.get(pk=i)
    from copy import deepcopy
    legacy=RealizationDocument.objects.create(organization=original.organization,party=original.party,invoice=original.invoice,date=original.date,year=original.year,kind=original.kind,data=deepcopy(original.data))
    self.assertEqual(self.post("/realizations",dict(expected_revision=self.rev(),draft=str(legacy.pk),document=self.doc(invoice=iid))).status_code,201)
    self.assertEqual(self.prepare(i).status_code,201)
    r=self.prepare(str(legacy.pk))
    self.assertEqual((r.status_code,r.json()["error"]),(409,"invoice_already_linked"))
    self.assertEqual(Movement.objects.count(),0)

 def test_invoice_link_filter_and_relink_scope(self):
    from .finance import create_invoice
    invdata=dict(number=15,date="2026-12-22",due="2026-12-29",vat="none",contract="Договор 1",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000)])
    invoice=self.post("/invoices",dict(expected_revision=self.rev(),party=str(self.pa.pk),**invdata))
    self.assertEqual(invoice.status_code,201,invoice.content)
    iid=invoice.json()["id"]
    unlinked=self.make()
    linked=self.make(invoice=iid)
    def get(**params):return self.c.get(self.base+"/realizations",params,secure=True)
    response=get(invoice=iid)
    self.assertEqual(response.status_code,200)
    self.assertEqual((response.json()["count"],[r["id"] for r in response.json()["rows"]]),(1,[linked]))
    self.assertEqual(get(invoice=iid,kind="upd2").json()["count"],0)
    self.assertEqual(get(invoice=str(uuid4())).status_code,404)
    self.assertEqual(get(invoice="bad").status_code,400)
    foreign=create_invoice(self.ob,dict(party=str(self.pb.pk),**invdata))["id"]
    self.assertEqual(get(invoice=foreign).status_code,404)
    rev=self.rev()
    r=self.post("/realizations",dict(expected_revision=rev,draft=unlinked,document=self.doc(invoice=iid)))
    self.assertEqual((r.status_code,r.json()["error"]),(409,"invoice_already_linked"))
    self.assertEqual(self.rev(),rev)
    self.assertIsNone(RealizationDocument.objects.get(pk=unlinked).invoice_id)
    for changes in (dict(contract="Другой договор"),dict(vat="22"),dict(lines=[dict(name="Монтаж",unit="усл",qty=231,price=395000,kind="service")])):
        mismatch=self.post("/realizations",dict(expected_revision=rev,draft=linked,document=self.doc(invoice=iid,**changes)))
        self.assertEqual((mismatch.status_code,mismatch.json().get("error")),(409,"invoice_mismatch"))
    self.assertEqual(self.rev(),rev)
    self.assertEqual(self.prepare(linked).status_code,201)
    prepared=get(invoice=iid).json()
    self.assertEqual((prepared["count"],prepared["rows"][0]["id"],prepared["rows"][0]["status"]),(1,linked,"prepared"))
    rev=self.rev()
    duplicate=self.post("/realizations",dict(expected_revision=rev,draft=None,document=self.doc(invoice=iid)))
    self.assertEqual((duplicate.status_code,duplicate.json().get("error")),(409,"invoice_already_linked"))
    self.assertEqual(self.rev(),rev)
    self.c.force_login(self.b);self.c.get("/api/v1/session",secure=True)
    self.assertEqual(get(invoice=iid).status_code,404)
    Membership.objects.create(user=self.b,organization=self.oa,role="viewer")
    self.assertEqual(get(invoice=iid).status_code,200)
    self.assertEqual(self.post("/realizations",dict(expected_revision=rev,draft=None,document=self.doc(invoice=iid))).status_code,403)
    self.assertEqual(Movement.objects.count(),0)

 def test_direct_invoice_link_keeps_existing_finance_exact(self):
    invoice=self.post("/invoices",dict(expected_revision=self.rev(),party=str(self.pa.pk),number=16,date="2026-12-22",due="2026-12-29",vat="none",contract="Договор 1",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000)]))
    self.assertEqual(invoice.status_code,201,invoice.content)
    iid=invoice.json()["id"]
    for kind,value in (("sale",90850),("pay",30000)):
        movement=self.post("/movements",dict(expected_revision=self.rev(),party=str(self.pa.pk),invoice=iid,kind=kind,date="2026-12-22",value=value,contract="Договор 1",reference="Синтетическое "+kind))
        self.assertEqual(movement.status_code,201,movement.content)
    def finance():
        invoice=self.c.get(self.base+"/invoices/"+iid,secure=True).json()
        statement=self.c.get(self.base+"/parties/"+str(self.pa.pk)+"/statement",{"from":"2026-12-01","to":"2026-12-29"},secure=True).json()
        return (tuple(invoice[k] for k in ("total","due","sold","paid")),
                {k:statement[k] for k in ("start","debit","credit","end","count","rows")},
                list(Movement.objects.order_by("pk").values()))
    before=finance()
    self.assertEqual(before[0],(90850,60850,90850,30000))
    self.assertEqual(len(before[2]),2)
    key=uuid4();payload=dict(expected_revision=self.rev(),draft=None,document=self.doc(invoice=iid))
    made=self.post("/realizations",payload,key)
    self.assertEqual(made.status_code,201,made.content)
    self.assertEqual(finance(),before)
    self.assertEqual(self.post("/realizations",payload,key).json(),made.json())
    retry=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=self.doc(invoice=iid)))
    self.assertEqual((retry.status_code,retry.json().get("error")),(409,"invoice_already_linked"))
    self.assertEqual(finance(),before)
    self.assertEqual(self.prepare(made.json()["id"]).status_code,201)
    self.assertEqual(finance(),before)

 def test_workspace_revocation_during_pdf(self):
    from django.test import override_settings
    from unittest.mock import patch
    from .models import Workspace,WorkspaceMembership
    w=Workspace.objects.create(name="Рабочее пространство",owner=self.a)
    self.oa.workspace=w;self.oa.save(update_fields=["workspace"])
    WorkspaceMembership.objects.create(workspace=w,user=self.a,role="owner")
    with override_settings(WORKSPACES_ENABLED=True):
        i=self.make();self.assertEqual(self.prepare(i).status_code,201)
        def revoke(_):
            WorkspaceMembership.objects.filter(workspace=w,user=self.a).update(active=False)
            return b"%PDF-PRIVATE-SYNTHETIC"
        with patch("ledger.realization.print_preview",side_effect=revoke):
            r=self.c.get(self.base+"/realizations/"+i+"/preview",{"revision":self.rev()},secure=True)
        self.assertEqual(r.status_code,404);self.assertNotIn(b"%PDF-PRIVATE",r.content)
        self.assertEqual(self.c.get(self.base+"/realizations/"+i,secure=True).status_code,404)

 def test_owner_discard_draft_only(self):
    i=self.make()
    key=uuid4();payload=dict(expected_revision=self.rev(),draft=i)
    Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
    self.assertEqual(self.post("/realizations/discard",payload,key).status_code,403)
    Membership.objects.filter(user=self.a,organization=self.oa).update(role="owner")
    self.assertEqual(self.post("/realizations/discard",payload,key).status_code,201)
    self.assertEqual(self.post("/realizations/discard",payload,key).status_code,200)
    self.assertFalse(RealizationDocument.objects.filter(pk=i).exists())
    i=self.make(number=12)
    self.assertEqual(self.prepare(i).status_code,201)
    self.assertEqual(self.post("/realizations/discard",dict(expected_revision=self.rev(),draft=i)).status_code,409)
    # Independent new document, no financial posting and no mutation of the old one.
    j=self.make(number=13,contract="Уточнение отдельного документа")
    self.assertEqual(self.prepare(j).status_code,201)
    self.assertEqual(RealizationDocument.objects.get(pk=i).number,12)
    self.assertEqual(Movement.objects.count(),0)

 def test_discard_rechecks_committed_session_and_actor(self):
    from django.test import RequestFactory
    from django.contrib.sessions.models import Session
    from .models import PasskeyAccount,Passkey,Operation
    from .realization import discard
    draft=self.make();payload={"expected_revision":self.rev(),"draft":draft};rev=self.rev()
    def cached(actor):
        kwargs={} if actor is None else {"HTTP_X_MINI_ACTOR":actor}
        req=RequestFactory().post(self.base+"/realizations/discard",payload,content_type="application/json",secure=True,HTTP_IDEMPOTENCY_KEY=str(uuid4()),**kwargs)
        req.user=self.a;req.session=self.c.session;req.session.get("_auth_user_id");return req
    for actor in (None,str(self.b.pk)):
        self.assertEqual(discard(cached(actor),self.oa.pk).status_code,401)
    req=cached(str(self.a.pk));Session.objects.filter(session_key=req.session.session_key).delete()
    self.assertEqual(discard(req,self.oa.pk).status_code,401)
    self.c.force_login(self.a)
    acc=PasskeyAccount.objects.create(user=self.a);key=Passkey.objects.create(account=acc,credential_id=b"synth",public_key=b"synth",label="test")
    session=self.c.session;session["mini_passkey_id"]=str(key.pk);session.save()
    req=cached(str(self.a.pk));Passkey.objects.filter(pk=key.pk).update(revoked=True)
    self.assertEqual(discard(req,self.oa.pk).status_code,401)
    self.assertTrue(RealizationDocument.objects.filter(pk=draft).exists())
    self.assertEqual(self.rev(),rev);self.assertEqual(Operation.objects.count(),1)
    self.assertEqual(Movement.objects.count(),0)

 def test_vat_by_event_date_and_transfer_validation(self):
    for changes in (dict(vat="20"),dict(date="2026-01-02",event_date="2025-12-31",vat="22"),dict(date="2024-12-22",event_date="2024-12-21"),dict(kind="act",transfer=self.transfer())):
        r=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=self.doc(**changes)))
        self.assertEqual(r.status_code,400,r.content)
    i=self.make(date="2026-01-02",event_date="2025-12-31",vat="20")
    self.assertEqual(self.prepare(i).json()["data"]["vat_total"],15142)
    goods=[dict(name="Трос",unit="кг",qty=230,price=395000,kind="goods",code="TR-23",unit_code="166")]
    i=self.make(kind="upd2",lines=goods)
    rev=self.rev();self.assertEqual(self.prepare(i).status_code,400);self.assertEqual(rev,self.rev())
    j=self.make(kind="upd2",lines=goods,transfer=self.transfer(received_date=None))
    r=self.prepare(j);self.assertEqual(r.status_code,201,r.content)
    self.assertEqual(r.json()["data"]["lines"][0]["unit_code"],"166")
    self.assertIsNone(r.json()["data"]["transfer"]["received_date"])
    self.assertEqual(r.json()["data"]["template"],"realization-preview-v2")

 def test_monthly_maintenance_prior_period_no_accounting_or_allocation(self):
    """Synthetic maintenance fixture; not a real price, address or obligation."""
    from datetime import date
    from unittest.mock import patch
    import subprocess
    from .models import OrganizationProfile,Invoice
    self.pa.name="Демо УК";self.pa.save(update_fields=["name"])
    profile=OrganizationProfile.objects.get(organization=self.oa)
    profile.data=dict(profile.data,name="Демо подрядчик")
    profile.save(update_fields=["data"])
    line=dict(name="ТО 4 лифтов, демо адрес, 01–31.12.2026",unit="усл.",qty=1000,price=4067830,kind="service")
    contract="Договор ТО № Д-1"
    common=dict(date="2027-01-04",event_date="2026-12-31",contract=contract,lines=[line],
                seller_position="Руководитель",seller_name="Иванов И.И.",
                buyer_position="Главный инженер по доверенности № 9",buyer_name="Петров П.П.")
    with patch("django.utils.timezone.localdate",return_value=date(2027,1,4)):
        inv=self.post("/invoices",dict(expected_revision=self.rev(),party=str(self.pa.pk),number=88,
                      date="2026-12-31",due="2027-01-15",vat="none",contract=contract,
                      lines=[{k:v for k,v in line.items() if k!="kind"}]))
        self.assertEqual(inv.status_code,201,inv.content);iid=inv.json()["id"]
        # Explicit pre-existing synthetic sale and unallocated payment. The act
        # must neither post another sale nor allocate the RKC payment.
        for kind,ref,amount,invoice in (("sale","Ранее проведенная реализация",4067830,iid),("pay","Синтетическое поступление РКЦ",100000,None)):
            r=self.post("/movements",dict(expected_revision=self.rev(),party=str(self.pa.id),invoice=invoice,kind=kind,date="2026-12-31",value=amount,contract=contract,reference=ref))
            self.assertEqual(r.status_code,201,r.content)
        def statement():
            r=self.c.get(self.base+"/parties/"+str(self.pa.pk)+"/statement",{"from":"2026-12-01","to":"2027-01-04"},secure=True)
            self.assertEqual(r.status_code,200);data=r.json();return {k:data[k] for k in ("start","debit","credit","end","count","rows")}
        before=statement()
        self.assertEqual((before["debit"],before["credit"],before["end"],before["count"]),(4067830,100000,3967830,2))
        for linked in (None,iid):
            with self.subTest(linked=bool(linked)):
                rid=self.make(invoice=linked,**common)
                res=self.prepare(rid);self.assertEqual(res.status_code,201,res.content)
                data=res.json()["data"]
                self.assertEqual((data["total"],data["date"],data["event_date"],data["invoice"]),(4067830,"2027-01-04","2026-12-31",linked))
                p=self.c.get(self.base+"/realizations/"+rid+"/preview",{"revision":self.rev()},secure=True)
                self.assertEqual(p.status_code,200);self.assertTrue(p.content.startswith(b"%PDF-"))
                out=subprocess.check_output(["pdftotext","-layout","-","-"],input=p.content).decode()
                out=" ".join(out.split())
                for text in ("ТО 4 лифтов","демо адрес","01–31.12.2026","04.01.2027","31.12.2026","Демо подрядчик","Демо УК","Руководитель","Главный инженер по доверенности № 9","Договор ТО № Д-1","40 678,30","ПРОЕКТ · НЕ ПОДПИСАН"):
                    self.assertIn(text,out)
                self.assertEqual("Счёт № 88" in out,bool(linked))
                self.assertEqual(statement(),before)
                self.assertEqual(Movement.objects.filter(party=self.pa).count(),2)
                self.assertEqual(Movement.objects.get(party=self.pa,kind="pay").invoice_id,None)
                self.assertEqual(Invoice.objects.get(pk=iid).total,4067830)
                detail=self.c.get(self.base+"/invoices/"+iid,secure=True).json()
                self.assertEqual((detail["paid"],detail["due"]),(0,4067830))
 def test_period_act_jan_metadata_and_filter(self):
    from unittest.mock import patch
    from datetime import date
    # Actual year transition: December service period, January document date.
    with patch("ledger.realization.timezone.localdate",return_value=date(2027,1,4)):
        i=self.make(date="2027-01-04",event_date="2026-12-31",period_from="2026-12-01",period_to="2026-12-31",location="Демо объект: 4 лифта",seller_authority="Доверенность 1",buyer_authority="Устав",lines=[dict(name="ТО 4 лифтов",unit="усл",qty=1000,price=4067830,kind="service")])
        r=self.prepare(i);self.assertEqual(r.status_code,201,r.content)
        d=r.json()["data"]
        self.assertEqual((d["template"],d["period_from"],d["period_to"],d["event_date"],d["date"],d["total"]),("realization-preview-v3","2026-12-01","2026-12-31","2026-12-31","2027-01-04",4067830))
        self.assertEqual(d["seller_authority"],"Доверенность 1")
    self.assertEqual(Movement.objects.count(),0)
    rows=self.c.get(self.base+"/realizations",{"kind":"act"},secure=True).json()["rows"]
    self.assertEqual(rows[0]["party_name"],"Покупатель")
    self.assertEqual(self.c.get(self.base+"/realizations",{"kind":"upd2"},secure=True).json()["count"],0)
    self.assertEqual(self.c.get(self.base+"/realizations",{"kind":"bad"},secure=True).status_code,400)
    # Reject inconsistent period and dates before mutation.
    for changes in (dict(period_from="2026-12-01"),dict(period_from="2026-12-22",period_to="2026-12-21"),dict(period_from="2026-12-01",period_to="2026-12-23")):
        r=self.post("/realizations",dict(expected_revision=self.rev(),draft=None,document=self.doc(**changes)))
        self.assertEqual(r.status_code,400,r.content)

 def test_historical_vat_invoice_draft_issue_link(self):
    """Explicit 20% before-2026 transaction, not inferred from invoice date."""
    from .models import Invoice,InvoiceDraft,OrganizationProfile
    from .finance import VAT
    line=dict(name="Работы декабря 2025",unit="усл.",qty=1000,price=12000)
    contract="Демо историческая реализация"
    # Normal payment invoice can be dated when the customer requests it,
    # after the actual operation. Do not select VAT by payment invoice date.
    for number,issue_date in ((1,"2025-12-20"),(2,"2026-01-02")):
        data=dict(party=str(self.pa.pk),number=number,date=issue_date,due="2026-01-30",vat="20",contract=contract,lines=[line])
        draft=self.post("/drafts",dict(expected_revision=self.rev(),draft=None,invoice=data))
        self.assertEqual(draft.status_code,201,draft.content)
        self.assertEqual(draft.json()["vat_total"],2000)
        self.assertEqual(InvoiceDraft.objects.get(pk=draft.json()["id"]).data["vat"],"20")
        issued=self.post("/drafts/issue",dict(expected_revision=self.rev(),draft=draft.json()["id"]))
        self.assertEqual(issued.status_code,201,issued.content)
        self.assertEqual(issued.json()["vat_total"],2000)
        iid=issued.json()["id"]
        i=self.make(invoice=iid,date="2026-01-02",event_date="2025-12-20",contract=contract,vat="20",lines=[dict(line,kind="service")])
        p=self.prepare(i);self.assertEqual(p.status_code,201,p.content)
        self.assertEqual(p.json()["data"]["vat_total"],2000)
        self.assertEqual(Invoice.objects.get(pk=iid).vat,"20")
        pdf=self.c.get(self.base+"/invoices/"+iid+"/pdf",{"revision":self.rev()},secure=True)
        self.assertEqual(pdf.status_code,200,pdf.content[:100])
        import subprocess
        printed=subprocess.check_output(["pdftotext","-layout","-","-"],input=pdf.content).decode()
        self.assertIn("НДС 20%",printed)
        self.assertIn("20,00",printed)
    direct=self.post("/invoices",dict(expected_revision=self.rev(),party=str(self.pa.pk),number=3,date="2025-12-20",due="2026-01-30",vat="20",contract=contract,lines=[line]))
    self.assertEqual(direct.status_code,201,direct.content)
    self.assertEqual(direct.json()["vat_total"],2000)
    self.assertNotIn("20",VAT) # current profile/import and realization 2026 stay unchanged
    self.assertEqual(Movement.objects.count(),0)

 def test_historical_vat_stale_client_cannot_replace(self):
    from .models import InvoiceDraft,Operation
    data=dict(party=str(self.pa.pk),number=1,date="2025-12-20",due="2026-01-30",vat="20",contract="",lines=[dict(name="Работы",unit="усл",qty=1000,price=12000)])
    created=self.post("/drafts",dict(expected_revision=self.rev(),draft=None,invoice=data))
    self.assertEqual(created.status_code,201,created.content)
    did=created.json()["id"];rev=self.rev();n=Operation.objects.count()
    modified=dict(expected_revision=rev,draft=did,invoice=data|{"vat":"none"})
    for value in (None,False,1,"true"):
        payload=modified if value is None else modified|{"confirm_historical_vat_change":value}
        r=self.post("/drafts",payload)
        self.assertEqual(r.status_code,409,r.content)
        self.assertEqual(r.json()["error"],"historical_vat_confirmation_required")
        self.assertEqual(self.rev(),rev);self.assertEqual(Operation.objects.count(),n)
        self.assertEqual(InvoiceDraft.objects.get(pk=did).data["vat"],"20")
    # The current editor can still save unrelated edits without changing VAT.
    r=self.post("/drafts",dict(expected_revision=rev,draft=did,invoice=data|{"note":"Уточнение"}));self.assertEqual(r.status_code,201,r.content)
    key=uuid4();payload=modified|{"expected_revision":self.rev(),"confirm_historical_vat_change":True}
    r=self.post("/drafts",payload,key);self.assertEqual(r.status_code,201,r.content)
    self.assertEqual(r.json()["vat_total"],0)
    self.assertEqual(self.post("/drafts",payload,key).status_code,200)
    self.assertEqual(InvoiceDraft.objects.get(pk=did).data["vat"],"none")
    self.assertNotIn("confirm_historical_vat_change",InvoiceDraft.objects.get(pk=did).data)
    self.assertEqual(Movement.objects.count(),0)
