"""Own-organization INN lookup, synthetic data and mocked provider only."""
from unittest.mock import patch
from django.test import TestCase, override_settings
from django.contrib.sessions.backends.db import SessionStore
from . import test_workspace_routes as fixture
from .models import OrganizationProfile, WorkspaceMembership, Membership, LoginWindow, Operation, Party
from .test_counterparty_lookup import safe, INN

@override_settings(WORKSPACES_ENABLED=True,INN_LOOKUP_ENABLED=True)
class OwnProfileLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.WorkspaceRoutesTests.setUpTestData.__func__(cls)
    client_for=fixture.WorkspaceRoutesTests.client_for
    post=fixture.WorkspaceRoutesTests.post
    def setUp(self):
        self.path=f'orgs/{self.a.id}/profile-lookup'
    def check(self,c,user,path=None):
        return c.get('/api/v1/'+(path or self.path),secure=True,HTTP_X_MINI_ACTOR=str(user.pk))
    @patch('ledger.counterparty_lookup.provider_lookup',return_value=safe())
    def test_owner_new_profile_explicit_search_does_not_save(self,p):
        c=self.client_for(self.owner)
        self.assertTrue(self.check(c,self.owner).json()['enabled'])
        r=self.post(c,self.path,{'inn':INN},self.owner)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()['found'],safe()['found'])
        p.assert_called_once_with(INN,'')
        self.assertFalse(OrganizationProfile.objects.filter(organization=self.a).exists())
        self.a.refresh_from_db();self.assertEqual(self.a.revision,0)
        self.assertFalse(Operation.objects.exists());self.assertFalse(Party.objects.exists())
    @patch('ledger.counterparty_lookup.provider_lookup',return_value=safe())
    def test_workspace_role_cross_org_csrf_and_demo(self,p):
        c=self.client_for(self.owner)
        self.assertEqual(self.post(c,f'orgs/{self.c.id}/profile-lookup',{'inn':INN},self.owner).status_code,404)
        for u in (self.platform,self.superuser):
            self.assertEqual(self.post(self.client_for(u),self.path,{'inn':INN},u).status_code,404)
        WorkspaceMembership.objects.create(workspace=self.w,user=self.staff,role='member',active=True)
        for role in ('editor','owner'):
            Membership.objects.update_or_create(organization=self.a,user=self.staff,defaults={'role':role})
            self.assertEqual(self.post(self.client_for(self.staff),self.path,{'inn':INN},self.staff).status_code,403)
        self.assertEqual(self.post(c,self.path,{'inn':INN},self.owner,csrf=False).status_code,403)
        self.assertEqual(self.post(c,self.path,{'inn':INN},self.owner,actor=False).status_code,401)
        self.assertEqual(self.post(c,self.path,{'inn':'0000000000'},self.owner).status_code,400)
        with override_settings(INN_LOOKUP_ENABLED=False):
            self.assertFalse(self.check(c,self.owner).json()['enabled'])
            self.assertEqual(self.post(c,self.path,{'inn':INN},self.owner).status_code,503)
        OrganizationProfile.objects.create(organization=self.a,demo=True,data={'inn':INN})
        self.assertFalse(self.check(c,self.owner).json()['enabled'])
        self.assertEqual(self.post(c,self.path,{'inn':INN},self.owner).status_code,403)
        p.assert_not_called()
    @patch('ledger.counterparty_lookup.provider_lookup',return_value={'found':[{'name':'ИП ТЕСТ','inn':'123456789047','kpp':'','address':'','status':'ACTIVE','branch':'INDIVIDUAL'}],'limited':False})
    def test_ip_no_kpp_or_private_address_and_saved_identity(self,p):
        c=self.client_for(self.owner)
        r=self.post(c,self.path,{'inn':'123456789047'},self.owner)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()['found'][0]['address'],'')
        self.assertEqual(r.json()['found'][0]['kpp'],'')
        self.assertEqual(self.post(c,self.path,{'inn':'123456789047','kpp':'123456789'},self.owner).status_code,400)
        OrganizationProfile.objects.create(organization=self.a,demo=False,data={'inn':INN,'bank':'manual'})
        self.assertEqual(self.post(c,self.path,{'inn':'123456789047'},self.owner).status_code,409)
        self.assertEqual(OrganizationProfile.objects.get(organization=self.a).data,{'inn':INN,'bank':'manual'})
        p.assert_called_once_with('123456789047','')
    @patch('ledger.counterparty_lookup.provider_lookup')
    def test_revocation_and_identity_change_during_lookup(self,p):
        c=self.client_for(self.owner);key=c.session.session_key
        def revoke(*args):
            SessionStore(session_key=key).delete();return safe()
        p.side_effect=revoke
        r=self.post(c,self.path,{'inn':INN},self.owner)
        self.assertEqual(r.status_code,401,r.content);self.assertNotIn('found',r.json())
        c=self.client_for(self.owner)
        def edit(*args):
            OrganizationProfile.objects.create(organization=self.a,demo=False,data={'inn':'123456789047'})
            return safe()
        p.side_effect=edit
        r=self.post(c,self.path,{'inn':INN},self.owner)
        self.assertEqual(r.status_code,409,r.content);self.assertNotIn('found',r.json())
