import io,json,tempfile
from pathlib import Path
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.core.management import call_command,CommandError
from django.test import TestCase,override_settings
from ledger.models import Organization,Membership,Workspace,WorkspaceMembership,PlatformAdministrator
from ledger.permissions import effective_memberships,platform_admin

@override_settings(WORKSPACES_ENABLED=False)
class WorkspaceMappingTest(TestCase):
 def setUp(self):
    U=get_user_model();self.a=U.objects.create_user(username='owner-a',password='synthetic-A1');self.b=U.objects.create_user(username='shared',password='synthetic-B1');self.c=U.objects.create_user(username='owner-c',password='synthetic-C1')
    self.p=U.objects.create_superuser(username='platform',password='synthetic-P1');self.oa=Organization.objects.create(name='A');self.ob=Organization.objects.create(name='B');self.oc=Organization.objects.create(name='C')
    Membership.objects.bulk_create([Membership(organization=self.oa,user=self.a,role='owner'),Membership(organization=self.ob,user=self.a,role='owner'),Membership(organization=self.oc,user=self.c,role='owner'),Membership(organization=self.oa,user=self.b,role='editor'),Membership(organization=self.oc,user=self.b,role='viewer')])
    self.wa,self.wc=uuid4(),uuid4();self.data={'workspaces':[{'id':str(self.wa),'name':'A account','owner':'owner-a','organizations':[str(self.oa.pk),str(self.ob.pk)]},{'id':str(self.wc),'name':'C account','owner':'owner-c','organizations':[str(self.oc.pk)]}],'platform_administrators':['platform']}
    self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/'map.json'
 def write(self):self.path.write_text(json.dumps(self.data))
 def dry(self):
    self.write();out=io.StringIO();call_command('mini_workspace_map',mapping=str(self.path),stdout=out)
    return dict(x.split(' ',1) for x in out.getvalue().splitlines() if x.startswith(('MAP_SHA256','STATE_SHA256')))
 def apply(self,keys):
    call_command('mini_workspace_map',mapping=str(self.path),apply=True,confirm_sha256=keys['MAP_SHA256'],confirm_state_sha256=keys['STATE_SHA256'],stdout=io.StringIO())
 def test_explicit_map_shared_accountant_unchanged(self):
    keys=self.dry();self.assertEqual(Workspace.objects.count(),0);before=list(Membership.objects.order_by('id').values())
    self.apply(keys);self.assertEqual(Workspace.objects.count(),2);self.assertEqual(list(Membership.objects.order_by('id').values()),before);self.assertEqual(Organization.objects.get(pk=self.oa.pk).workspace_id,self.wa)
    self.assertFalse(effective_memberships(self.b).exists())
    with override_settings(WORKSPACES_ENABLED=True):
      self.assertEqual(set(effective_memberships(self.b).values_list('organization_id',flat=True)),{self.oa.pk,self.oc.pk})
      self.assertTrue(platform_admin(self.p));self.assertFalse(effective_memberships(self.p).exists())
    with self.assertRaises(CommandError):self.apply(keys)
 def test_omitted_duplicate_and_nonowner(self):
    self.data['workspaces'][0]['organizations'].pop()
    with self.assertRaises(CommandError):self.dry()
    self.data['workspaces'][0]['organizations'].extend([str(self.ob.pk),str(self.oc.pk)])
    with self.assertRaises(CommandError):self.dry()
    self.data['workspaces'][0]['organizations'].pop();self.data['workspaces'][0]['owner']='shared'
    with self.assertRaises(CommandError):self.dry()
    self.assertFalse(Workspace.objects.exists())
 def test_state_change_and_wrong_digest(self):
    keys=self.dry()
    with self.assertRaises(CommandError):self.apply(dict(keys,MAP_SHA256='0'*64))
    Membership.objects.filter(organization=self.oa,user=self.b).update(role='viewer')
    with self.assertRaises(CommandError):self.apply(keys)
    self.assertFalse(Workspace.objects.exists())
 def test_platform_foreign_membership_rejected(self):
    Membership.objects.create(organization=self.oc,user=self.p,role='viewer')
    with self.assertRaises(CommandError):self.dry()
    self.assertFalse(Workspace.objects.exists())
 def test_owner_identity_recreation_and_empty_workspace(self):
    U=get_user_model();u=U.objects.create_user(username='empty-owner',password='synthetic')
    self.data['workspaces'].append({'id':str(uuid4()),'name':'Empty','owner':'empty-owner','organizations':[]})
    keys=self.dry();u.delete();U.objects.create_user(username='empty-owner',password='synthetic')
    with self.assertRaises(CommandError):self.apply(keys)
    self.assertFalse(Workspace.objects.exists())
 def test_existing_owner_platform_and_separate_empty_real_workspace(self):
    from ledger.models import Party
    from ledger.permissions import effective_workspace_memberships
    # Match the user's deployment: explicitly existing test organization + untouched owner and grants.
    self.data['platform_administrators']=['owner-a']
    new=uuid4()
    self.data['workspaces'].append({'id':str(new),'name':'Real work','owner':'owner-a','organizations':[]})
    legacy=Party.objects.create(organization=self.oa,name='Synthetic historical test record')
    old=list(Party.objects.values())
    keys=self.dry()
    self.assertEqual(Workspace.objects.count(),0)
    self.assertEqual(list(Party.objects.values()),old)
    self.apply(keys)
    self.assertEqual(list(Party.objects.values()),old)
    self.assertEqual(Organization.objects.get(pk=self.oa.pk).workspace_id,self.wa)
    self.assertFalse(Organization.objects.filter(workspace_id=new).exists())
    with override_settings(WORKSPACES_ENABLED=True):
      self.assertTrue(platform_admin(self.a))
      self.assertEqual(set(effective_workspace_memberships(self.a).values_list('workspace_id',flat=True)),{self.wa,new})
      self.assertEqual(set(effective_memberships(self.a).values_list('organization_id',flat=True)),{self.oa.pk,self.ob.pk})
      self.assertFalse(effective_memberships(self.a).filter(organization_id=self.oc.pk).exists())
      self.assertFalse(effective_workspace_memberships(self.b).filter(workspace_id=new).exists())
    self.assertEqual(legacy.organization_id,self.oa.pk)
