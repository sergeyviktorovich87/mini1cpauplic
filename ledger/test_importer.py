import json
from pathlib import Path
from unittest.mock import patch
from django.test import TestCase
from django.db import IntegrityError
from django.contrib.auth import get_user_model
from .models import Organization,OrganizationProfile,Party,PartyDetails,CatalogItem,Invoice,InvoiceDraft,InvoiceSnapshot,InvoiceMemo,Movement,Membership,LegacyImport,LegacyIdentity
from .importer import preview,apply,parse_plan,Reject

RAW=(Path(__file__).resolve().parent.parent/"fixtures"/"browser-demo.json").read_bytes()
SOURCE=json.loads(RAW)["orgs"][0]["id"]
OTHER=json.loads(RAW)["orgs"][1]["id"]
class Import(TestCase):
    def setUp(self):
        User=get_user_model()
        self.a=User.objects.create_user(username="a",password="test-demo-password-A1")
        self.b=User.objects.create_user(username="b",password="test-demo-password-B2")
        self.target=Organization.objects.create(name="Empty")
        self.other=Organization.objects.create(name="Untouched")
        Membership.objects.create(user=self.a,organization=self.target,role="owner")
        Membership.objects.create(user=self.b,organization=self.other,role="owner")
        self.existing=Party.objects.create(organization=self.other,name="Untouched")
    def reject(self,fn,code):
        with self.assertRaises(Reject) as cm:fn()
        self.assertEqual(cm.exception.error,code)
    def test_preview_no_write_and_exact_browser_totals(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        self.assertEqual((p["people"],p["catalog"],p["issued"],p["draft"],p["movements"]),(10,12,13,1,22))
        self.assertEqual((p["issued_total"],p["linked_paid"],p["invoice_due"],p["ledger_balance"]),(598326,308048,290278,290278))
        self.assertEqual(Party.objects.count(),1);self.assertEqual(Invoice.objects.count(),0);self.assertEqual(LegacyImport.objects.count(),0)
        self.assertEqual(Organization.objects.get(id=self.target.id).revision,0)
        self.reject(lambda:preview(RAW,SOURCE,self.b,self.target.id),"not_found")
    def test_apply_only_selected_and_repeat(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        r=apply(RAW,SOURCE,self.a,self.target.id,p["target_revision"],p["digest"])
        self.assertEqual(r["invoice_due"],290278)
        self.assertEqual(Party.objects.filter(organization=self.target).count(),10)
        self.assertEqual(Party.objects.filter(organization=self.other).count(),1)
        self.assertEqual(Invoice.objects.filter(organization=self.target).count(),13)
        self.assertEqual(InvoiceDraft.objects.filter(organization=self.target).count(),1)
        self.assertEqual(InvoiceSnapshot.objects.filter(invoice__organization=self.target).count(),13)
        self.assertEqual(Movement.objects.filter(party__organization=self.target).count(),22)
        self.assertEqual(LegacyIdentity.objects.count(),10+12+14+22)
        self.assertEqual(LegacyIdentity.objects.filter(source_id=self.existing.id).count(),0)
        self.assertEqual(apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),r)
        self.assertEqual(Movement.objects.count(),22)
        self.reject(lambda:apply(RAW,OTHER,self.a,self.target.id,1,p["digest"]),"target_not_empty")
        Membership.objects.filter(user=self.a,organization=self.target).update(role="viewer")
        self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),"not_found")
    def test_digest_revision_and_nonempty(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        self.reject(lambda:apply(RAW+b" ",SOURCE,self.a,self.target.id,0,p["digest"]),"digest_mismatch")
        self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,1,p["digest"]),"digest_mismatch")
        Organization.objects.filter(id=self.target.id).update(revision=1)
        self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),"revision_conflict")
        Organization.objects.filter(id=self.target.id).update(revision=0)
        Party.objects.create(organization=self.target,name="Already present")
        self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),"target_not_empty")
        self.assertEqual(LegacyImport.objects.count(),0)
    def test_transaction_rolls_back(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        with patch("ledger.importer.Movement.objects.create",side_effect=IntegrityError("synthetic")),self.assertRaises(IntegrityError):
            apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"])
        self.assertFalse(Party.objects.filter(organization=self.target).exists())
        self.assertEqual(Invoice.objects.count(),0);self.assertEqual(LegacyImport.objects.count(),0);self.assertEqual(LegacyIdentity.objects.count(),0)
        self.assertFalse(OrganizationProfile.objects.filter(organization=self.target).exists())
        self.assertEqual(Organization.objects.get(id=self.target.id).name,"Empty")
        self.assertEqual(Organization.objects.get(id=self.target.id).revision,0)
    def test_malformed_backup(self):
        for fn,code in [
            (lambda d:d["orgs"][0]["moves"][0].update(party=d["orgs"][1]["people"][0]["id"]),"invalid_movement_scope"),
            (lambda d:d["orgs"][0]["moves"][0].update(value=999999999999),"invoice_limit"),
            (lambda d:d["orgs"][0]["moves"][0].update(ref=""),"invalid_text"),
            (lambda d:d["orgs"][0]["docs"][0].update(demo=False),"invalid_invoice_scope"),
            (lambda d:d["orgs"][0]["docs"][0]["buyer"].update(id=d["orgs"][0]["people"][1]["id"]),"invalid_buyer_snapshot"),
            (lambda d:d["orgs"][0]["docs"][1].update(no=d["orgs"][0]["docs"][0]["no"]),"duplicate_invoice_number")
        ]:
            d=json.loads(RAW);fn(d)
            self.reject(lambda:parse_plan(json.dumps(d).encode(),SOURCE),code)
        self.reject(lambda:parse_plan(b'{"version":1,"version":1}',SOURCE),"duplicate_json_key")
    def test_note_and_snapshot_preserved(self):
        d=json.loads(RAW);q=d["orgs"][0]["docs"][0];old=q["id"]
        q["note"]="Original note\nsecond line"; q["buyer"]["name"]="Old buyer";q["seller"]["name"]="Old seller"
        raw=json.dumps(d).encode();p=preview(raw,SOURCE,self.a,self.target.id)
        apply(raw,SOURCE,self.a,self.target.id,0,p["digest"])
        mapping=LegacyIdentity.objects.get(kind="invoice",source_id=old)
        i=Invoice.objects.get(id=mapping.target_id)
        self.assertEqual(i.memo.note,"Original note\nsecond line")
        self.assertEqual(i.snapshot.seller["name"],"Old seller")
        self.assertEqual(i.snapshot.buyer["name"],"Old buyer")
        self.assertEqual(i.buyer_name,"Old buyer")

    def test_contract_whitespace_never_merges_balances(self):
        d=json.loads(RAW);o=d["orgs"][0]
        doc=o["docs"][0];doc["contract"]+=" "
        for m in o["moves"]:
            if m["invoice"]==doc["id"]:m["contract"]=doc["contract"]
        self.reject(lambda:parse_plan(json.dumps(d).encode(),SOURCE),"legacy_whitespace_requires_review")

    def test_preview_confirmation_bound_to_source_target_actor_and_expiry(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        target2=Organization.objects.create(name="Empty 2")
        Membership.objects.create(user=self.a,organization=target2,role="owner")
        Membership.objects.create(user=self.b,organization=self.target,role="owner")
        for source,target,actor in [(OTHER,self.target.id,self.a),(SOURCE,target2.id,self.a),(SOURCE,self.target.id,self.b)]:
            self.reject(lambda:apply(RAW,source,actor,target,0,p["digest"]),"digest_mismatch")
        from django.core import signing
        with patch("django.core.signing.time.time",return_value=2000000000):
            self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),"digest_mismatch")
        self.assertEqual(LegacyImport.objects.count(),0)

    def test_working_source_cannot_import_twice_to_two_targets(self):
        from .records import account_valid
        d=json.loads(RAW);o=d["orgs"][0]
        digits="123456789";weights=[2,4,10,3,5,9,4,6,8]
        inn=digits+str(sum(int(a)*b for a,b in zip(digits,weights))%11%10)
        bic="123456789"
        acc=next("1"*19+str(i) for i in range(10) if account_valid(bic,"1"*19+str(i)))
        corr=next("2"*19+str(i) for i in range(10) if account_valid(bic,"2"*19+str(i),True))
        bank={"name":"Synthetic only","inn":inn,"kpp":"123456789","address":"","bank":"Synthetic only","bic":bic,"acc":acc,"corr":corr,"vat":"none","days":7,"sign":""}
        o.update(demo=False,profile=bank)
        for p in o["people"]:p.update(inn="",kpp="")
        for i in o["docs"]:
            i.update(demo=False,seller=bank)
            i["buyer"].update(inn="",kpp="")
        raw=json.dumps(d).encode()
        target2=Organization.objects.create(name="Second blank")
        Membership.objects.create(user=self.a,organization=target2,role="owner")
        p1=preview(raw,SOURCE,self.a,self.target.id);p2=preview(raw,SOURCE,self.a,target2.id)
        apply(raw,SOURCE,self.a,self.target.id,0,p1["digest"])
        self.reject(lambda:preview(raw,SOURCE,self.a,target2.id),"source_import_not_allowed")
        self.reject(lambda:apply(raw,SOURCE,self.a,target2.id,0,p2["digest"]),"source_import_not_allowed")
        self.assertEqual(LegacyImport.objects.count(),1)

    def test_inactive_owner_stale_object_is_blocked(self):
        p=preview(RAW,SOURCE,self.a,self.target.id)
        get_user_model().objects.filter(id=self.a.id).update(is_active=False)
        self.assertTrue(self.a.is_active) # stale Python object
        self.reject(lambda:apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"]),"not_found")
        self.assertEqual(LegacyImport.objects.count(),0)

    def test_roundtrip_per_contract_and_invoice_balance(self):
        from django.test import Client
        p=preview(RAW,SOURCE,self.a,self.target.id);apply(RAW,SOURCE,self.a,self.target.id,0,p["digest"])
        src=json.loads(RAW)["orgs"][0]
        side={"sale":1,"pay":-1,"debit":1,"credit":-1,"refund":1,"back":-1}
        c=Client();c.force_login(self.a)
        for old in src["people"]:
            new=LegacyIdentity.objects.get(kind="party",source_id=old["id"]).target_id
            related=[m for m in src["moves"] if m["party"]==old["id"]]
            contracts={m["contract"] for m in related}
            for contract in contracts:
                totals=sum(side[m["kind"]]*m["value"] for m in related if m["contract"]==contract)
                r=c.get(f"/api/v1/orgs/{self.target.id}/parties/{new}/statement",{"from":"2025-01-01","to":"2027-01-01","contract":contract},secure=True)
                self.assertEqual(r.status_code,200)
                self.assertEqual(r.json()["end"],totals)
        for old in src["docs"]:
            if old["status"]=="draft":continue
            i=Invoice.objects.get(id=LegacyIdentity.objects.get(kind="invoice",source_id=old["id"]).target_id)
            r=c.get(f"/api/v1/orgs/{self.target.id}/invoices/{i.id}",secure=True).json()
            total=sum((l["qty"]*l["price"]+500)//1000 for l in old["lines"])
            paid=sum(m["value"] for m in src["moves"] if m["invoice"]==old["id"] and m["kind"]=="pay")
            self.assertEqual((r["total"],r["paid"],r["due"]),(total,paid,total-paid))
