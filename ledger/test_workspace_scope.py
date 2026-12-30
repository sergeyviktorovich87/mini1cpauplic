from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase,Client,override_settings
from django.db import IntegrityError,transaction
from ledger.models import Organization,Membership,Workspace,WorkspaceMembership,PlatformAdministrator,Party
from ledger.permissions import workspace_owner,platform_admin

@override_settings(WORKSPACES_ENABLED=True)
class WorkspaceScopeTests(TestCase):
 def setUp(self):
    U=get_user_model()
    self.a=U.objects.create_user(username='owner-a',password='synthetic-A1')
    self.b=U.objects.create_user(username='shared-accountant',password='synthetic-B1')
    self.c=U.objects.create_user(username='owner-c',password='synthetic-C1')
    self.p=U.objects.create_superuser(username='platform',password='synthetic-P1')
    self.wa=Workspace.objects.create(name='Account A',owner=self.a);self.wc=Workspace.objects.create(name='Account C',owner=self.c)
    WorkspaceMembership.objects.bulk_create([WorkspaceMembership(workspace=self.wa,user=self.a,role='owner'),WorkspaceMembership(workspace=self.wa,user=self.b),WorkspaceMembership(workspace=self.wc,user=self.c,role='owner'),WorkspaceMembership(workspace=self.wc,user=self.b)])
    self.oa=Organization.objects.create(name='A',workspace=self.wa);self.oa2=Organization.objects.create(name='A2',workspace=self.wa);self.oc=Organization.objects.create(name='C',workspace=self.wc);self.legacy=Organization.objects.create(name='legacy-unassigned')
    Membership.objects.bulk_create([Membership(organization=self.oa,user=self.a,role='owner'),Membership(organization=self.oa2,user=self.a,role='owner'),Membership(organization=self.oc,user=self.c,role='owner'),Membership(organization=self.oa,user=self.b,role='editor'),Membership(organization=self.oc,user=self.b,role='viewer'),Membership(organization=self.legacy,user=self.a,role='owner')])
    PlatformAdministrator.objects.create(user=self.p)
 def client_for(self,user):
    c=Client(enforce_csrf_checks=True);c.force_login(user);c.get('/api/v1/session',secure=True);return c
 def session_ids(self,c):return {x['id'] for x in c.get('/api/v1/session',secure=True).json()['organizations']}
 def parties(self,c,org):return c.get(f'/api/v1/orgs/{org.id}/parties',secure=True)
 def post_party(self,c,user,org):return c.post(f'/api/v1/orgs/{org.id}/parties',{'expected_revision':0,'name':'Synthetic customer'},content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_X_MINI_ACTOR=str(user.pk),HTTP_IDEMPOTENCY_KEY=str(uuid4()))
 def test_explicit_grants_and_inactive_membership(self):
    c=self.client_for(self.b);self.assertEqual(self.session_ids(c),{str(self.oa.id),str(self.oc.id)})
    self.assertEqual(self.parties(c,self.oa2).status_code,404);self.assertEqual(self.post_party(c,self.b,self.oa2).status_code,404)
    self.assertEqual(self.post_party(c,self.b,self.oc).status_code,403);self.assertEqual(self.post_party(c,self.b,self.oa).status_code,201)
    WorkspaceMembership.objects.filter(workspace=self.wa,user=self.b).update(active=False)
    self.assertEqual(self.parties(c,self.oa).status_code,404);self.assertEqual(self.parties(c,self.oc).status_code,200);self.assertEqual(self.session_ids(c),{str(self.oc.id)})
    self.assertEqual(Party.objects.count(),1)
 def test_platform_no_finance_and_explicit_operator(self):
    c=self.client_for(self.p);self.assertTrue(platform_admin(self.p));self.assertFalse(workspace_owner(self.p,self.wa));self.assertEqual(self.session_ids(c),set())
    for o in (self.oa,self.oc,self.legacy):self.assertEqual(self.parties(c,o).status_code,404)
    self.assertTrue(workspace_owner(self.a,self.wa));self.assertFalse(workspace_owner(self.b,self.wa))
    rogue=get_user_model().objects.create_superuser(username='unassigned-superuser',password='synthetic-password');self.assertFalse(platform_admin(rogue))
    # Even accidental operator grants to a foreign workspace cannot read books.
    WorkspaceMembership.objects.create(workspace=self.wa,user=self.p)
    Membership.objects.create(organization=self.oa,user=self.p,role='owner')
    self.assertEqual(self.parties(c,self.oa).status_code,404);self.assertEqual(self.session_ids(c),set())
 def test_disabled_workspace_and_legacy_gate(self):
    c=self.client_for(self.a);self.assertEqual(self.session_ids(c),{str(self.oa.id),str(self.oa2.id)})
    self.assertEqual(self.parties(c,self.legacy).status_code,404)
    Workspace.objects.filter(pk=self.wa.pk).update(active=False);self.assertEqual(self.parties(c,self.oa).status_code,404)
    with override_settings(WORKSPACES_ENABLED=False):self.assertEqual(self.session_ids(c),{str(self.legacy.id)});self.assertEqual(self.parties(c,self.oa).status_code,404);self.assertEqual(self.parties(c,self.legacy).status_code,200)
 def test_mapped_organization_scope_immutable(self):
    with self.assertRaises(IntegrityError),transaction.atomic():
      Organization.objects.filter(pk=self.oa.pk).update(workspace=self.wc)
    self.assertEqual(Organization.objects.get(pk=self.oa.pk).workspace_id,self.wa.pk)

 def test_pdf_revocation_during_render_returns_no_document(self):
    from unittest.mock import patch
    from ledger.models import OrganizationProfile
    from django.utils import timezone
    OrganizationProfile.objects.create(organization=self.oa,demo=True,data={"name":"A","inn":"","kpp":"","address":"","bank":"","bic":"","acc":"","corr":"","vat":"none","days":7,"sign":""})
    party=Party.objects.create(organization=self.oa,name="Synthetic buyer")
    c=self.client_for(self.b);today=timezone.localdate().isoformat()
    def render(_):
      WorkspaceMembership.objects.filter(workspace=self.wa,user=self.b).update(active=False)
      return b"%PDF-PRIVATE-SYNTHETIC"
    path=f"/api/v1/orgs/{self.oa.id}/parties/{party.id}/statement/pdf"
    with patch("ledger.print_forms_2026.statement_document_v2",side_effect=render) as intercepted:
      r=c.get(path,{"revision":0,"from":today,"to":today},secure=True)
    intercepted.assert_called_once()
    self.assertEqual(r.status_code,404);self.assertNotIn(b"%PDF-PRIVATE",r.content);self.assertNotIn("Content-Disposition",r)

 def test_saved_v1_pdf_revocation_preserves_original_renderer(self):
    from unittest.mock import patch
    from ledger.models import StatementDocument
    from django.utils import timezone
    party=Party.objects.create(organization=self.oa,name="Synthetic buyer")
    today=timezone.localdate()
    d=dict(from_=today.isoformat(),to=today.isoformat(),seller="Synthetic seller",buyer=party.name,contract="",demo=True,start=0,debit=0,credit=0,end=0,rows=[])
    d["from"]=d.pop("from_")
    doc=StatementDocument.objects.create(organization=self.oa,party=party,date=today,year=today.year,number=1,data=d,template="statement-v1")
    c=self.client_for(self.b)
    def render(_):
      WorkspaceMembership.objects.filter(workspace=self.wa,user=self.b).update(active=False)
      return b"%PDF-PRIVATE-SYNTHETIC"
    path=f"/api/v1/orgs/{self.oa.id}/statement-documents/{doc.id}/pdf"
    with patch("ledger.pdf.statement_document",side_effect=render) as intercepted:
      r=c.get(path,{"revision":0},secure=True)
    intercepted.assert_called_once()
    self.assertEqual(r.status_code,404);self.assertNotIn(b"%PDF-PRIVATE",r.content);self.assertNotIn("Content-Disposition",r)
