from django.test import TestCase,Client
from uuid import uuid4
from .tests import setup_org
from .models import OrganizationProfile,Party,PartyDetails,CatalogItem,Invoice,InvoiceDraft,InvoiceSnapshot,Membership,Movement
from .records import valid_inn,account_valid

class Records(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.pa=Party.objects.create(organization=self.oa,name="A buyer")
        self.pb=Party.objects.create(organization=self.ob,name="B buyer")
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a);self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.base=f"/api/v1/orgs/{self.oa.id}"
    def post(self,path,data,key=None):
        return self.c.post(self.base+path,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),HTTP_X_MINI_ACTOR=str(self.a.pk))
    def profile(self,**changes):
        return OrganizationProfile.objects.get(organization=self.oa).data|changes
    def buyer(self,**changes):
        return {"name":"New buyer","inn":"","kpp":"","address":"","phone":"","email":"","contract":"Demo"}|changes
    def catalog(self,**changes):
        return {"name":"Service","unit":"pc","price":12200,"code":"CODE","kind":"service"}|changes
    def inv(self,**changes):
        return {"party":str(self.pa.id),"number":1,"date":"2026-12-22","due":"2026-12-29","vat":"22","contract":"Demo","lines":[{"name":"Service","unit":"pc","qty":1000,"price":12200}]}|changes
    def test_journal_direct_issue_retry_and_receipt(self):
        payload = self.inv(number=None, expected_revision=0)
        key = uuid4()
        first = self.post('/invoices', payload, key)
        self.assertEqual(first.status_code, 201, first.content)
        replay = self.post('/invoices', payload, key)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(first.json(), replay.json())
        self.assertEqual(self.post('/invoices', payload | {'contract': 'Other'}, key).status_code, 409)
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertFalse(InvoiceDraft.objects.exists())
        self.assertFalse(Movement.objects.exists())

        def register():
            return self.c.get(self.base+'/summary', {'register': 'invoices', 'q': 'unrelated'},
                              secure=True, HTTP_X_MINI_ISSUE_KEY=str(key)).json()
        self.assertEqual(register()['receipt']['id'], first.json()['id'])
        Membership.objects.create(user=self.b, organization=self.oa, role='viewer')
        self.c.force_login(self.b)
        self.assertNotIn('receipt', register())

    def test_edited_draft_issue_is_atomic_and_replayable(self):
        from unittest.mock import patch
        from .finance import Reject
        draft = self.post('/drafts', dict(expected_revision=0, draft=None, invoice=self.inv())).json()['id']
        data = dict(expected_revision=1, draft=draft, invoice=self.inv(number=2, note='Обновлено'))
        key = uuid4()
        with patch('ledger.drafts.create_invoice', side_effect=Reject('duplicate_number', 409)):
            self.assertEqual(self.post('/drafts/issue', data, key).status_code, 409)
        self.assertEqual(InvoiceDraft.objects.get(pk=draft).data['number'], 1)
        self.assertFalse(Invoice.objects.exists())
        first = self.post('/drafts/issue', data, key)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(self.post('/drafts/issue', data, key).json(), first.json())
        self.assertEqual(self.post('/drafts/issue', data | {'expected_revision': 2}).status_code, 409)
        invoice = Invoice.objects.get()
        self.assertEqual((invoice.number, invoice.memo.note), (2, 'Обновлено'))
        self.assertEqual(InvoiceDraft.objects.get(pk=draft).issued_invoice_id, invoice.pk)
        self.assertFalse(Movement.objects.exists())

    def test_edited_draft_issue_enforces_existing_scope(self):
        draft = self.post('/drafts', dict(expected_revision=0, draft=None, invoice=self.inv())).json()['id']
        data = dict(expected_revision=1, draft=draft, invoice=self.inv(party=str(self.pb.pk)))
        self.assertEqual(self.post('/drafts/issue', data).status_code, 404)
        Membership.objects.filter(organization=self.oa, user=self.a).update(role='viewer')
        self.assertEqual(self.post('/drafts/issue', data | {'invoice': self.inv()}).status_code, 403)
        self.assertFalse(Invoice.objects.exists())

    def test_issue_rechecks_session_and_actor_inside_mutation(self):
        from django.test import RequestFactory
        from django.contrib.sessions.models import Session
        from .models import Operation,Organization,PasskeyAccount,Passkey
        from .finance import invoices
        from .drafts import issue
        draft=self.post('/drafts',dict(expected_revision=0,draft=None,invoice=self.inv())).json()['id']
        payload=dict(expected_revision=1,draft=draft,invoice=self.inv(number=2))
        def cached(path,data,key=None,actor=None):
            req=RequestFactory().post(self.base+path,data,content_type='application/json',secure=True,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()),HTTP_X_MINI_ACTOR=str(self.a.pk if actor is None else actor))
            req.user=self.a;req.session=self.c.session;req.session.get('_auth_user_id')
            return req
        req=cached('/drafts/issue',payload)
        Session.objects.filter(session_key=req.session.session_key).delete()
        self.assertEqual(issue(req,self.oa.pk).status_code,401)
        self.assertEqual(InvoiceDraft.objects.get(pk=draft).data['number'],1)
        self.c.force_login(self.a)
        account=PasskeyAccount.objects.create(user=self.a)
        pk=Passkey.objects.create(account=account,credential_id=b'synth',public_key=b'synthetic',label='test')
        session=self.c.session;session['mini_passkey_id']=str(pk.pk);session.save()
        req=cached('/invoices',self.inv(number=2,expected_revision=1))
        Passkey.objects.filter(pk=pk.pk).update(revoked=True)
        self.assertEqual(invoices(req,self.oa.pk).status_code,401)
        self.c.logout();self.c.force_login(self.a)
        self.assertEqual(issue(cached('/drafts/issue',payload,actor=self.b.pk),self.oa.pk).status_code,401)
        self.assertFalse(Invoice.objects.exists())
        self.assertEqual(Organization.objects.get(pk=self.oa.pk).revision,1)
        self.assertEqual(Operation.objects.filter(organization=self.oa).count(),1)
        # A committed issue still cannot be replayed via a terminated session.
        key=uuid4();req=cached('/drafts/issue',payload,key)
        self.assertEqual(issue(req,self.oa.pk).status_code,201)
        req=cached('/drafts/issue',payload,key)
        Session.objects.filter(session_key=req.session.session_key).delete()
        self.assertEqual(issue(req,self.oa.pk).status_code,401)
        self.assertEqual(Invoice.objects.count(),1)
        self.assertFalse(Movement.objects.exists())

    def test_journal_receipt_rechecks_session_inside_read_transaction(self):
        from django.test import RequestFactory
        from django.contrib.sessions.models import Session
        from .dashboard import summary
        key=uuid4();r=self.post('/invoices',self.inv(expected_revision=0),key)
        self.assertEqual(r.status_code,201)
        req=RequestFactory().get(self.base+'/summary',{'register':'invoices'},secure=True,HTTP_X_MINI_ISSUE_KEY=str(key),HTTP_X_MINI_ACTOR=str(self.a.pk))
        req.user=self.a;req.session=self.c.session;req.session.get('_auth_user_id')
        Session.objects.filter(session_key=req.session.session_key).delete()
        result=summary(req,self.oa.pk)
        self.assertEqual(result.status_code,401,result.content)

    def test_profile_and_immutable_snapshot(self):
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(name="Old seller"),"demo":True}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":1,"party":str(self.pa.id),"details":self.buyer(name="Old buyer")}).status_code,201)
        r=self.post("/invoices",{"expected_revision":2,**self.inv()})
        self.assertEqual(r.status_code,201);i=r.json()["id"]
        self.assertEqual(self.post("/profile",{"expected_revision":3,"profile":self.profile(name="New seller"),"demo":True}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":4,"party":str(self.pa.id),"details":self.buyer(name="New buyer")}).status_code,201)
        detail=self.c.get(self.base+"/invoices/"+i,secure=True).json()
        self.assertEqual((detail["seller"]["name"],detail["buyer"]["name"],detail["payment_qr_available"]),("Old seller","Old buyer",False))
        from django.db import IntegrityError,transaction
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceSnapshot.objects.filter(invoice_id=i).update(seller={"name":"bad"})
    def test_demo_cannot_turn_live_or_use_bank(self):
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(acc="123"),"demo":True}).status_code,400)
        self.assertEqual(self.post("/profile",{"expected_revision":0,"profile":self.profile(),"demo":False}).status_code,400)
    def test_bank_checksums(self):
        # Create synthetic check digit values, not real bank details.
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        self.assertTrue(valid_inn(inn));self.assertFalse(valid_inn(inn[:-1]+str((int(inn[-1])+1)%10)))
        bic="123456789"
        for corr in (True,False):
            acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i),corr))
            self.assertTrue(account_valid(bic,acc,corr));self.assertFalse(account_valid(bic,acc[:-1]+str((int(acc[-1])+1)%10),corr))
    def test_buyer_and_catalog_isolation(self):
        self.assertEqual(self.post("/buyers",{"expected_revision":0,"party":str(self.pb.id),"details":self.buyer()}).status_code,404)
        self.assertEqual(self.post("/buyers",{"expected_revision":0,"party":str(self.pa.id),"details":self.buyer(inn="1234567890")}).status_code,201)
        self.assertEqual(self.post("/buyers",{"expected_revision":1,"party":None,"details":self.buyer(inn="1234567890")}).status_code,409)
        r=self.post("/catalog",{"expected_revision":1,"item":None,"details":self.catalog()})
        self.assertEqual(r.status_code,201);item=r.json()["id"]
        self.assertEqual(self.post("/catalog",{"expected_revision":2,"item":None,"details":self.catalog()}).status_code,409)
        self.assertEqual(self.post("/catalog",{"expected_revision":2,"item":item,"details":self.catalog(price=200)}).status_code,201)
        self.assertEqual(self.c.get(self.base+"/catalog",secure=True).json()["rows"][0]["price"],200)
    def test_active_catalog_type_filter_keeps_org_and_archive_scope(self):
        for rev,(name,kind) in enumerate([("Lift service","service"),("Lift part","goods"),("Archived service","service")]):
            r=self.post("/catalog",{"expected_revision":rev,"item":None,"details":self.catalog(name=name,kind=kind,code=str(rev))})
            self.assertEqual(r.status_code,201)
        archived=CatalogItem.objects.get(organization=self.oa,name="Archived service")
        self.assertEqual(self.post("/catalog/archive",{"expected_revision":3,"item":str(archived.id),"archived":True}).status_code,201)
        CatalogItem.objects.create(organization=self.ob,name="Lift secret",unit="pc",price=100,kind="service",code="secret")
        for kind,names in [("service",["Lift service"]),("goods",["Lift part"]),("",["Lift part","Lift service"])]:
            data=self.c.get(self.base+"/catalog",{"active":"1","kind":kind,"q":"lift"},secure=True)
            self.assertEqual(data.status_code,200)
            self.assertEqual([x["name"] for x in data.json()["rows"]],names)
            self.assertEqual(data.json()["count"],len(names))
        self.assertEqual(self.c.get(self.base+"/catalog",{"kind":"bad"},secure=True).status_code,400)

    def test_viewer_does_not_mutate_even_replay(self):
        key=uuid4()
        data={"expected_revision":0,"item":None,"details":self.catalog()}
        self.assertEqual(self.post("/catalog",data,key).status_code,201)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="viewer")
        self.assertEqual(self.post("/catalog",data,key).status_code,403)
        self.assertEqual(self.post("/parties",{"expected_revision":1,"name":"X"}).status_code,403)
        self.assertEqual(self.post("/invoices",{"expected_revision":1,**self.inv()}).status_code,403)
        self.assertEqual(self.c.get(self.base+"/catalog",secure=True).status_code,200)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        self.assertEqual(self.post("/profile",{"expected_revision":1,"profile":self.profile(),"demo":True}).status_code,403)
    def test_draft_edit_issue_once(self):
        r=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()})
        self.assertEqual(r.status_code,201);dr=r.json()["id"]
        self.assertEqual(Invoice.objects.count(),0);self.assertEqual(Movement.objects.count(),0)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":dr,"invoice":self.inv(number=2)}).status_code,201)
        key=uuid4()
        r=self.post("/drafts/issue",{"expected_revision":2,"draft":dr},key)
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.post("/drafts/issue",{"expected_revision":2,"draft":dr},key).status_code,200)
        self.assertEqual(self.post("/drafts/issue",{"expected_revision":3,"draft":dr}).status_code,409)
        self.assertEqual(Invoice.objects.count(),1);self.assertEqual(Invoice.objects.get().number,2)
        self.assertEqual(self.c.get(self.base+"/drafts",secure=True).json()["count"],0)
        self.assertEqual(self.post("/drafts",{"expected_revision":3,"draft":dr,"invoice":self.inv(number=3)}).status_code,409)
    def test_discard_draft_only_and_idempotent(self):
        issued=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()}).json()["id"]
        invoice=self.post("/drafts/issue",{"expected_revision":1,"draft":issued}).json()["id"]
        draft=self.post("/drafts",{"expected_revision":2,"draft":None,"invoice":self.inv(number=2)}).json()["id"]
        foreign=InvoiceDraft.objects.create(organization=self.ob,party=self.pb,data=self.inv(party=str(self.pb.pk)))
        from .models import Operation,Organization
        def state():return (list(Invoice.objects.values()),list(InvoiceSnapshot.objects.values()),list(Movement.objects.values()))
        before=state()
        for target,code in ((issued,409),(invoice,404),(str(foreign.id),404)):
            r=self.post("/drafts/discard",{"expected_revision":3,"draft":target});self.assertEqual(r.status_code,code,r.content)
        self.assertEqual(self.post("/drafts/discard",{"expected_revision":2,"draft":draft}).status_code,409)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="viewer")
        self.assertEqual(self.post("/drafts/discard",{"expected_revision":3,"draft":draft}).status_code,403)
        Membership.objects.filter(user=self.a,organization=self.oa).update(role="editor")
        payload={"expected_revision":3,"draft":draft};key=uuid4()
        r=self.post("/drafts/discard",payload,key);self.assertEqual(r.status_code,201,r.content)
        replay=self.post("/drafts/discard",payload,key);self.assertEqual((replay.status_code,replay.json()),(200,r.json()))
        self.assertEqual(self.post("/drafts/discard",{"expected_revision":4,"draft":draft}).status_code,404)
        self.assertEqual(Organization.objects.get(pk=self.oa.pk).revision,4)
        self.assertEqual(Operation.objects.filter(organization=self.oa).count(),4)
        self.assertFalse(InvoiceDraft.objects.filter(pk=draft).exists())
        self.assertTrue(InvoiceDraft.objects.filter(pk=issued,issued_invoice_id=invoice).exists())
        self.assertTrue(InvoiceDraft.objects.filter(pk=foreign.pk).exists())
        self.assertEqual(state(),before)
        self.assertEqual(self.post("/drafts",{"expected_revision":4,"draft":None,"invoice":self.inv(number=2)}).status_code,201)

    def test_discard_rechecks_committed_session_and_actor(self):
        from django.test import RequestFactory
        from django.contrib.sessions.models import Session
        from .models import PasskeyAccount,Passkey,Operation,Organization
        from .drafts import discard
        draft=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()}).json()["id"]
        payload={"expected_revision":1,"draft":draft}
        def cached_request(actor):
            kwargs={} if actor is None else {"HTTP_X_MINI_ACTOR":actor}
            req=RequestFactory().post(self.base+"/drafts/discard",payload,content_type="application/json",secure=True,HTTP_IDEMPOTENCY_KEY=str(uuid4()),**kwargs)
            req.user=self.a;req.session=self.c.session
            # Force loaded session dict to model the already-run middleware.
            req.session.get("_auth_user_id")
            return req
        for actor in (None,str(self.b.pk)):
            self.assertEqual(discard(cached_request(actor),self.oa.pk).status_code,401)
        req=cached_request(str(self.a.pk))
        Session.objects.filter(session_key=req.session.session_key).delete()
        self.assertEqual(discard(req,self.oa.pk).status_code,401)
        self.c.force_login(self.a)
        account=PasskeyAccount.objects.create(user=self.a)
        key=Passkey.objects.create(account=account,credential_id=b"synth",public_key=b"synthetic",label="test")
        session=self.c.session;session["mini_passkey_id"]=str(key.pk);session.save()
        req=cached_request(str(self.a.pk));Passkey.objects.filter(pk=key.pk).update(revoked=True)
        self.assertEqual(discard(req,self.oa.pk).status_code,401)
        self.assertTrue(InvoiceDraft.objects.filter(pk=draft).exists())
        self.assertEqual(Organization.objects.get(pk=self.oa.pk).revision,1)
        self.assertEqual(Operation.objects.filter(organization=self.oa).count(),1)

    def test_profile_required_and_scope(self):
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        self.assertEqual(self.post("/invoices",{"expected_revision":0,**self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv(party=str(self.pb.id))}).status_code,404)

    def test_no_profile_draft_and_legacy_draft_not_silently_live(self):
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        denied=self.post("/drafts",{"expected_revision":0,"draft":None,"invoice":self.inv()})
        self.assertEqual((denied.status_code,denied.json()["error"]),(409,"seller_profile_required"))
        self.assertFalse(InvoiceDraft.objects.filter(organization=self.oa).exists())
        # Legacy draft created by old version before configuring a seller.
        InvoiceDraft.objects.create(organization=self.oa,party=self.pa,data=self.inv(number=1))
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        bic="123456789"
        acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i)))
        corr=next("2"*19+str(i) for i in range(10) if account_valid(bic,"2"*19+str(i),True))
        data={"name":"Synthetic","inn":inn,"kpp":"123456789","address":"","bank":"Synthetic bank","bic":bic,"acc":acc,"corr":corr,"vat":"none","days":7,"sign":""}
        r=self.post("/profile",{"expected_revision":0,"profile":data,"demo":False})
        self.assertEqual((r.status_code,r.json()["error"]),(409,"legacy_financial_data_requires_review"))
        self.assertEqual(InvoiceDraft.objects.filter(organization=self.oa).count(),1)

    def test_legacy_invoice_cannot_silently_become_live(self):
        r=self.post("/invoices",{"expected_revision":0,**self.inv()})
        self.assertEqual(r.status_code,201)
        OrganizationProfile.objects.filter(organization=self.oa).delete()
        digits="123456789"; weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        bic="123456789"
        acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i)))
        corr=next("2"*19+str(i) for i in range(10) if account_valid(bic,"2"*19+str(i),True))
        data={"name":"Synthetic","inn":inn,"kpp":"123456789","address":"","bank":"Synthetic bank","bic":bic,"acc":acc,"corr":corr,"vat":"none","days":7,"sign":""}
        self.assertEqual(self.post("/profile",{"expected_revision":1,"profile":data,"demo":False}).status_code,409)
        self.assertFalse(OrganizationProfile.objects.filter(organization=self.oa).exists())

    def test_archive_keeps_old_debt_but_blocks_new_invoice(self):
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        self.assertEqual(self.post("/buyers/archive",{"expected_revision":1,"party":str(self.pa.id),"archived":True}).status_code,201)
        self.assertEqual(self.post("/invoices",{"expected_revision":2,**self.inv(number=2)}).status_code,404)
        move={"expected_revision":2,"party":str(self.pa.id),"invoice":i,"kind":"pay","date":"2026-12-22","value":100,"contract":"Demo","reference":"test"}
        self.assertEqual(self.post("/movements",move).status_code,201)
        self.assertEqual(self.c.get(self.base+"/invoices/"+i,secure=True).json()["paid"],100)
    def test_legacy_payment_rejected(self):
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        InvoiceSnapshot.objects.filter(invoice_id=i).delete()
        move={"expected_revision":1,"party":str(self.pa.id),"invoice":i,"kind":"pay","date":"2026-12-22","value":100,"contract":"Demo","reference":"test"}
        self.assertEqual(self.post("/movements",move).status_code,409)
        self.assertFalse(Movement.objects.exists())

    def test_owner_cli_explicit_and_last_owner_guard(self):
        from django.core.management import call_command,CommandError
        from io import StringIO
        out=StringIO()
        call_command("mini_create_organization",name="New synthetic",owner=self.a.username,stdout=out)
        new=out.getvalue().strip()
        self.assertEqual(Membership.objects.get(organization_id=new,user=self.a).role,"owner")
        with self.assertRaises(CommandError):call_command("mini_membership",organization=new,username=self.a.username,role="revoke",stdout=StringIO())
        call_command("mini_membership",organization=new,username=self.b.username,role="editor",stdout=StringIO())
        self.assertEqual(Membership.objects.get(organization_id=new,user=self.b).role,"editor")
        self.assertFalse(Membership.objects.filter(organization=self.oa,user=self.b).exists())
        call_command("mini_membership",organization=new,username=self.b.username,role="revoke",stdout=StringIO())
        self.assertFalse(Membership.objects.filter(organization_id=new,user=self.b).exists())

    def test_posted_invoice_and_lines_cannot_be_rewritten(self):
        from django.db import IntegrityError,transaction
        from .models import InvoiceLine
        i=self.post("/invoices",{"expected_revision":0,**self.inv()}).json()["id"]
        with self.assertRaises(IntegrityError),transaction.atomic():
            Invoice.objects.filter(id=i).update(total=1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLine.objects.filter(invoice_id=i).update(total=1)
        with self.assertRaises(IntegrityError),transaction.atomic():
            InvoiceLine.objects.create(invoice_id=i,position=2,name="bad",unit="pc",qty=1,price=0,total=0)
        self.assertEqual(self.post("/invoices/void",{"expected_revision":1,"invoice":i}).status_code,201)
        with self.assertRaises(IntegrityError),transaction.atomic():
            Invoice.objects.filter(id=i).update(status="issued")

    def test_draft_reserves_number_and_note_edit(self):
        data={"expected_revision":0,"draft":None,"invoice":self.inv(note="first\nline")}
        dr=self.post("/drafts",data).json()["id"]
        self.assertEqual(self.post("/invoices",{"expected_revision":1,**self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":None,"invoice":self.inv()}).status_code,409)
        self.assertEqual(self.post("/drafts",{"expected_revision":1,"draft":dr,"invoice":self.inv(note="")}).status_code,201)
        self.assertEqual(self.post("/drafts",{"expected_revision":2,"draft":dr,"invoice":self.inv(note="final\nline")}).status_code,201)
        r=self.post("/drafts/issue",{"expected_revision":3,"draft":dr})
        self.assertEqual(r.status_code,201)
        self.assertEqual(self.c.get(self.base+"/invoices/"+r.json()["id"],secure=True).json()["note"],"final\nline")
