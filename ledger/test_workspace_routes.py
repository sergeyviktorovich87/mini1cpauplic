"""API admission and isolation regressions; no real records."""
import json
from datetime import timedelta
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase, Client, RequestFactory, override_settings
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from unittest.mock import patch
from django.utils import timezone
from .models import Organization, Membership, Workspace, WorkspaceMembership, PlatformAdministrator, LoginWindow
from .workspace_invite_model import WorkspaceInvite

@override_settings(WORKSPACES_ENABLED=True)
class WorkspaceRoutesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.platform = User.objects.create_user(username="platform",password="test-platform-pw-01")
        PlatformAdministrator.objects.create(user=cls.platform)
        cls.owner = User.objects.create_user(username="owner",password="test-owner-pw-01")
        cls.other = User.objects.create_user(username="other",password="test-other-pw-01")
        cls.staff = User.objects.create_user(username="staff",password="test-staff-pw-01")
        cls.superuser = User.objects.create_user(username="django_root",password="test-django-pw-01",is_superuser=True)
        cls.w = Workspace.objects.create(name="Account A",owner=cls.owner,active=True)
        cls.x = Workspace.objects.create(name="Account X",owner=cls.other,active=True)
        for w,u in ((cls.w,cls.owner),(cls.x,cls.other)):
            WorkspaceMembership.objects.create(workspace=w,user=u,role="owner",active=True)
        cls.a = Organization.objects.create(workspace=cls.w,name="A")
        cls.b = Organization.objects.create(workspace=cls.w,name="B")
        cls.c = Organization.objects.create(workspace=cls.x,name="C")
        for o,u in ((cls.a,cls.owner),(cls.b,cls.owner),(cls.c,cls.other)):
            Membership.objects.create(organization=o,user=u,role="owner")

    def client_for(self, user=None):
        c=Client(enforce_csrf_checks=True)
        if user:
            c.force_login(user)
        c.get("/api/v1/session",secure=True)
        return c

    def post(self,c,path,data,user=None,csrf=True,actor=True,key=None):
        h={"HTTP_ORIGIN":"https://testserver","HTTP_IDEMPOTENCY_KEY":str(key or uuid4())}
        if csrf:h["HTTP_X_CSRFTOKEN"]=c.cookies["csrftoken"].value
        if user and actor:h["HTTP_X_MINI_ACTOR"]=str(user.pk)
        return c.post("/api/v1/"+path,data,content_type="application/json",secure=True,**h)

    def get(self,c,path):
        return c.get("/api/v1/"+path,secure=True)

    def staff_invite(self,grants=None):
        c=self.client_for(self.owner)
        r=self.post(c,f"workspaces/{self.w.id}/invites",{"grants":grants or [{"org_id":str(self.a.id),"role":"editor"}]},self.owner)
        self.assertEqual(r.status_code,201,r.content)
        return r.json()

    def platform_invite(self):
        c=self.client_for(self.platform)
        r=self.post(c,"platform/invites",{},self.platform)
        self.assertEqual(r.status_code,201,r.content)
        return r.json()

    def test_platform_metadata_not_finance_no_django_bypass(self):
        c=self.client_for(self.platform)
        r=self.get(c,"platform/workspaces");self.assertEqual(r.status_code,200)
        names={x["name"] for x in r.json()["workspaces"]}
        self.assertEqual(names,{"Account A","Account X"})
        self.assertEqual(set(r.json()["workspaces"][0]),{"id","name","active","users","organizations","revision"})
        ms=self.get(c,f"platform/workspaces/{self.w.id}/members").json()["members"]
        self.assertEqual(set(ms[0]),{"user_id","username","active","role","revision"})
        self.assertEqual(self.get(c,f"orgs/{self.a.id}/summary?month=2026-12").status_code,404)
        self.assertEqual(self.get(c,f"workspaces/{self.w.id}/members").status_code,404)
        self.assertEqual(self.get(self.client_for(self.superuser),"platform/workspaces").status_code,404)
        self.assertEqual(self.get(self.client_for(self.owner),"platform/workspaces").status_code,404)

    def test_create_org_idempotent_owner_only(self):
        path=f"workspaces/{self.w.id}/organizations"
        c=self.client_for(self.owner)
        self.assertEqual(self.post(c,path,{"name":"New"},self.owner,csrf=False).status_code,403)
        self.assertEqual(self.post(c,path,{"name":"New"},self.owner,actor=False).status_code,401)
        key=uuid4()
        r=self.post(c,path,{"name":"New"},self.owner,key=key);self.assertEqual(r.status_code,201)
        r2=self.post(c,path,{"name":"new"},self.owner);self.assertEqual(r2.status_code,200)
        self.assertEqual(r.json()["id"],r2.json()["id"])
        o=Organization.objects.get(id=r.json()["id"])
        self.assertEqual(o.workspace,self.w);self.assertFalse(hasattr(o,"organizationprofile"))
        self.assertTrue(Membership.objects.filter(organization=o,user=self.owner,role="owner").exists())
        o.name="Renamed"
        o.save(update_fields=["name"])
        replay=self.post(c,path,{"name":"New"},self.owner,key=key)
        self.assertEqual(replay.status_code,200)
        self.assertEqual(replay.json()["id"],str(o.pk))
        self.assertEqual(self.post(c,path,{"name":"Other"},self.owner,key=key).status_code,409)
        self.assertFalse(Organization.objects.filter(workspace=self.w,name="New").exists())
        self.assertEqual(self.post(self.client_for(self.other),path,{"name":"Wrong"},self.other).status_code,404)
        self.assertEqual(self.post(self.client_for(self.platform),path,{"name":"Wrong"},self.platform).status_code,404)

    def test_invite_hash_preview_expiry_replay_and_new_owner(self):
        invite=self.platform_invite()
        token=invite["token"];self.assertEqual(invite["link"],"/#invite="+token)
        stored=WorkspaceInvite.objects.get(id=invite["id"])
        self.assertNotEqual(stored.digest,token)
        anonymous=self.client_for()
        self.assertEqual(self.get(anonymous,"invitations/preview").status_code,405)
        self.assertEqual(self.post(anonymous,"invitations/preview",{"token":token},csrf=False).status_code,403)
        for _ in range(2):
            r=self.post(anonymous,"invitations/preview",{"token":token});self.assertEqual(r.status_code,200)
            self.assertEqual(r.json()["kind"],"owner")
        stored.refresh_from_db();self.assertIsNone(stored.consumed_at)
        # Bad password doesn't mint a user or spend token.
        data={"token":token,"username":"new-owner","password":"short","workspace_name":"Independent"}
        self.assertEqual(self.post(anonymous,"invitations/accept",data).status_code,400)
        self.assertFalse(get_user_model().objects.filter(username="new-owner").exists())
        data["password"]="Secure-pass_8845-"
        r=self.post(anonymous,"invitations/accept",data);self.assertEqual(r.status_code,201,r.content)
        w=Workspace.objects.get(id=r.json()["workspace_id"])
        self.assertEqual(w.owner.username,"new-owner")
        self.assertEqual(Organization.objects.filter(workspace=w).count(),0)
        self.assertTrue(WorkspaceMembership.objects.filter(workspace=w,user=w.owner,role="owner",active=True).exists())
        self.assertEqual(self.post(self.client_for(),"invitations/accept",data).status_code,404)
        stored.refresh_from_db();self.assertIsNotNone(stored.consumed_at)

    def test_staff_existing_user_join_and_exact_organization_grants(self):
        invite=self.staff_invite()
        # Existing staff already owns a separate workspace's grant.
        WorkspaceMembership.objects.create(workspace=self.x,user=self.staff,role="member",active=True)
        Membership.objects.create(organization=self.c,user=self.staff,role="viewer")
        c=self.client_for(self.staff)
        r=self.post(c,"invitations/accept",{"token":invite["token"]},self.staff)
        self.assertEqual(r.status_code,201,r.content)
        self.assertTrue(Membership.objects.filter(organization=self.a,user=self.staff,role="editor").exists())
        self.assertFalse(Membership.objects.filter(organization=self.b,user=self.staff).exists())
        self.assertTrue(Membership.objects.filter(organization=self.c,user=self.staff,role="viewer").exists())
        self.assertEqual(self.post(c,"invitations/accept",{"token":invite["token"]},self.staff).status_code,404)
        self.assertEqual(self.get(c,f"workspaces/{self.w.id}/members").status_code,404)
        self.assertEqual(self.post(c,f"workspaces/{self.w.id}/organizations",{"name":"No"},self.staff).status_code,404)
        # Subsequent owner edit replaces only grants inside own workspace, including revoke all.
        o=self.client_for(self.owner)
        path=f"workspaces/{self.w.id}/members/{self.staff.pk}"
        r=self.post(o,path,{"active":True,"grants":[{"org_id":str(self.b.id),"role":"viewer"}],"expected_revision":0},self.owner)
        self.assertEqual(r.status_code,200,r.content)
        self.assertFalse(Membership.objects.filter(organization=self.a,user=self.staff).exists())
        self.assertTrue(Membership.objects.filter(organization=self.b,user=self.staff,role="viewer").exists())
        self.assertTrue(Membership.objects.filter(organization=self.c,user=self.staff,role="viewer").exists())
        self.assertEqual(self.post(o,path,{"active":False,"grants":[],"expected_revision":1},self.owner).status_code,200)
        stale=self.post(o,path,{"active":True,"grants":[{"org_id":str(self.a.id),"role":"editor"}],"expected_revision":1},self.owner)
        self.assertEqual(stale.status_code,409);self.assertEqual(stale.json()["error"],"revision_conflict")
        self.assertFalse(WorkspaceMembership.objects.get(workspace=self.w,user=self.staff).active)
        self.assertFalse(Membership.objects.filter(organization__workspace=self.w,user=self.staff).exists())
        self.assertEqual(self.get(c,"workspaces").json()["workspaces"],[{"id":str(self.x.id),"name":self.x.name,"active":True,"role":"member","can_manage":False,"revision":0}])
        self.assertTrue(Membership.objects.filter(organization=self.c,user=self.staff).exists())

    def test_grant_tampering_owner_not_editable_and_platform_cannot_join_other(self):
        c=self.client_for(self.owner);path=f"workspaces/{self.w.id}/invites"
        for grants in ([{"org_id":str(self.c.id),"role":"editor"}],[{"org_id":str(self.a.id),"role":"owner"}],[]):
            self.assertEqual(self.post(c,path,{"grants":grants},self.owner).status_code,400)
        self.assertEqual(self.post(c,f"workspaces/{self.w.id}/members/{self.owner.pk}",{"active":False,"grants":[],"expected_revision":0},self.owner).status_code,404)
        invite=self.staff_invite()
        p=self.client_for(self.platform)
        self.assertEqual(self.post(p,"invitations/accept",{"token":invite["token"]},self.platform).status_code,404)
        self.assertFalse(Membership.objects.filter(user=self.platform).exists())
        self.assertIsNone(WorkspaceInvite.objects.get(id=invite["id"]).consumed_at)

    def test_workspace_disable_revokes_invites_and_blocks_only_that_workspace(self):
        invite=self.staff_invite()
        WorkspaceMembership.objects.create(workspace=self.w,user=self.staff,role="member",active=True)
        WorkspaceMembership.objects.create(workspace=self.x,user=self.staff,role="member",active=True)
        Membership.objects.create(organization=self.a,user=self.staff,role="editor")
        Membership.objects.create(organization=self.c,user=self.staff,role="viewer")
        p=self.client_for(self.platform);s=self.client_for(self.staff)
        path=f"platform/workspaces/{self.w.id}"
        self.assertEqual(self.post(p,path,{"active":False,"expected_revision":0},self.platform).status_code,200)
        self.assertEqual(self.get(s,f"orgs/{self.a.id}/summary?month=2026-12").status_code,404)
        self.assertEqual(self.get(s,f"orgs/{self.c.id}/summary?month=2026-12").status_code,200)
        self.assertIsNotNone(WorkspaceInvite.objects.get(id=invite["id"]).revoked_at)
        stale=self.post(p,path,{"active":True,"expected_revision":0},self.platform)
        self.assertEqual(stale.status_code,409);self.assertEqual(stale.json()["error"],"revision_conflict")
        self.assertFalse(Workspace.objects.get(id=self.w.id).active)
        self.assertEqual(self.post(p,path,{"active":True,"expected_revision":1},self.platform).status_code,200)
        self.assertEqual(self.post(self.client_for(),"invitations/preview",{"token":invite["token"]}).status_code,404)
        self.assertEqual(self.get(s,f"orgs/{self.a.id}/summary?month=2026-12").status_code,200)

    def test_revoke_and_expired_invite_and_flag(self):
        invite=self.platform_invite()
        p=self.client_for(self.platform)
        self.assertEqual(self.get(p,"platform/invites").json()["invitations"][0]["id"],invite["id"])
        self.assertNotIn("token",self.get(p,"platform/invites").json()["invitations"][0])
        self.assertEqual(self.post(p,f"platform/invites/{invite['id']}/revoke",{},self.platform).status_code,200)
        self.assertEqual(self.post(self.client_for(),"invitations/preview",{"token":invite["token"]}).status_code,404)
        invite2=self.platform_invite()
        WorkspaceInvite.objects.filter(id=invite2["id"]).update(created_at=timezone.now()-timedelta(days=2),expires_at=timezone.now()-timedelta(days=1))
        self.assertEqual(self.post(self.client_for(),"invitations/preview",{"token":invite2["token"]}).status_code,404)
        with override_settings(WORKSPACES_ENABLED=False):
            self.assertEqual(self.get(p,"platform/workspaces").status_code,503)

    def test_invite_lost_response_idempotency_metadata_only(self):
        c=self.client_for(self.owner); key=uuid4()
        path=f"workspaces/{self.w.id}/invites"
        data={"grants":[{"org_id":str(self.a.id),"role":"editor"}]}
        issued=self.post(c,path,data,self.owner,key=key)
        self.assertEqual(issued.status_code,201)
        retry=self.post(c,path,data,self.owner,key=key)
        self.assertEqual(retry.status_code,409)
        self.assertEqual(retry.json(),{"error":"invite_response_lost","invitation_id":issued.json()["id"]})
        self.assertEqual(WorkspaceInvite.objects.filter(workspace=self.w).count(),1)
        self.assertEqual(self.post(c,path,{"grants":[{"org_id":str(self.b.id),"role":"viewer"}]},self.owner,key=key).status_code,409)
        self.assertNotContains(retry,issued.json()["token"],status_code=409)
        # Revoke the lost token; new request requires a new key.
        self.assertEqual(self.post(c,path+"/"+issued.json()["id"]+"/revoke",{},self.owner).status_code,200)
        self.assertEqual(self.post(c,path,data,self.owner,key=key).status_code,409)
        replacement=self.post(c,path,data,self.owner)
        self.assertEqual(replacement.status_code,201)
        self.assertNotEqual(replacement.json()["token"],issued.json()["token"])

    def test_cached_session_does_not_authorize_after_logout(self):
        from .workspace_routes import create_organization
        c=self.client_for(self.owner)
        key=c.cookies["sessionid"].value
        request=RequestFactory().post("/api/v1/workspaces/x/organizations",
            {"name":"MUST_NOT_EXIST"},content_type="application/json",secure=True,
            HTTP_X_MINI_ACTOR=str(self.owner.pk),HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        request.user=self.owner
        request.session=SessionStore(session_key=key)
        self.assertIn("_auth_user_id",request.session)  # load cached session exactly before revocation
        Session.objects.filter(session_key=key).delete()
        r=create_organization(request,self.w.id)
        self.assertEqual(r.status_code,401,r.content)
        self.assertFalse(Organization.objects.filter(workspace=self.w,name="MUST_NOT_EXIST").exists())

    def test_expiry_crossed_during_accept_rolls_back(self):
        invite=self.platform_invite()
        c=self.client_for()
        # Freeze the time used by the final consumption check, after genuine authentication.
        t=timezone.now()
        def now():
            return t+timedelta(days=2) if get_user_model().objects.filter(username="late-owner").exists() else t
        data={"token":invite["token"],"username":"late-owner","password":"Secure-pass_8845-","workspace_name":"Too late"}
        with patch("ledger.workspace_routes.timezone.now",side_effect=now):
            r=self.post(c,"invitations/accept",data)
        self.assertEqual(r.status_code,404,r.content)
        self.assertFalse(get_user_model().objects.filter(username="late-owner").exists())
        self.assertFalse(Workspace.objects.filter(name="Too late").exists())
        self.assertIsNone(WorkspaceInvite.objects.get(id=invite["id"]).consumed_at)

    def test_preview_rate_global_ip_and_issued_token_independent(self):
        from .workspace_routes import INVITE_RATE_LIMITS,rate_key,token_digest
        invite=self.platform_invite();token=invite["token"]
        c=self.client_for()
        with patch.dict(INVITE_RATE_LIMITS,{"preview":(3,3,2)}):
            for _ in range(2):
                self.assertEqual(self.post(c,"invitations/preview",{"token":token}).status_code,200)
            denied=self.post(c,"invitations/preview",{"token":token})
            self.assertEqual(denied.status_code,429)
            self.assertEqual(denied.headers["Retry-After"],"900")
            self.assertEqual(self.post(c,"invitations/preview",{"token":"x"*43}).status_code,429)
        self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("preview","global","all")).attempts,3)
        self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("preview","token",token_digest(token))).attempts,2)
        self.assertFalse(LoginWindow.objects.filter(fingerprint=rate_key("preview","token",token_digest("x"*43))).exists())
        self.assertIsNone(WorkspaceInvite.objects.get(id=invite["id"]).consumed_at)

    def test_invalid_token_random_ip_row_growth_bounded(self):
        import secrets
        from .workspace_routes import INVITE_RATE_LIMITS,invite_slot,rate_key
        before=LoginWindow.objects.count()
        with patch.dict(INVITE_RATE_LIMITS,{"preview":(3,1,1)}):
            for i in range(12):
                request=RequestFactory().post("/")
                request.mini_client_ip="192.0.2."+str(i)
                allowed=invite_slot(request,"preview",secrets.token_urlsafe(32))
                self.assertEqual(allowed,i<3)
        self.assertEqual(LoginWindow.objects.count()-before,4) # global+3 IPs, no token rows
        self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("preview","global","all")).attempts,3)

    def test_blocked_ip_cannot_exhaust_global_budget(self):
        from .workspace_routes import INVITE_RATE_LIMITS,invite_slot,rate_key
        with patch.dict(INVITE_RATE_LIMITS,{"preview":(3,1,1)}):
            r=RequestFactory().post("/");r.mini_client_ip="192.0.2.1"
            self.assertTrue(invite_slot(r,"preview",None))
            for _ in range(10):
                self.assertFalse(invite_slot(r,"preview",None))
            self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("preview","global","all")).attempts,1)
            r.mini_client_ip="192.0.2.2"
            self.assertTrue(invite_slot(r,"preview",None))

    def test_invalid_accept_rate_persists_and_duplicate_skips_pbkdf2(self):
        from .workspace_routes import INVITE_RATE_LIMITS,rate_key,token_digest
        invite=self.platform_invite();token=invite["token"]
        c=self.client_for()
        with patch.dict(INVITE_RATE_LIMITS,{"accept":(4,4,2)}):
            data={"token":token,"username":"staff","password":"Secure-pass_8845-","workspace_name":"No"}
            with patch.object(get_user_model(),"set_password",side_effect=AssertionError("duplicate must not hash")):
                self.assertEqual(self.post(c,"invitations/accept",data).status_code,400)
            data["username"]="unused";data["password"]="short"
            self.assertEqual(self.post(c,"invitations/accept",data).status_code,400)
            data["password"]="Secure-pass_8845-"
            self.assertEqual(self.post(c,"invitations/accept",data).status_code,429)
        self.assertFalse(get_user_model().objects.filter(username="unused").exists())
        self.assertIsNone(WorkspaceInvite.objects.get(id=invite["id"]).consumed_at)
        self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("accept","token",token_digest(token))).attempts,2)

    def test_replay_attempt_budget_not_rolled_back(self):
        from .workspace_routes import rate_key,token_digest
        invite=self.platform_invite();token=invite["token"]
        c=self.client_for()
        data={"token":token,"username":"new-replay","password":"Secure-pass_8845-","workspace_name":"Replay"}
        self.assertEqual(self.post(c,"invitations/accept",data).status_code,201)
        self.assertEqual(self.post(self.client_for(),"invitations/accept",data).status_code,404)
        self.assertEqual(LoginWindow.objects.get(fingerprint=rate_key("accept","token",token_digest(token))).attempts,2)

@override_settings(WORKSPACES_ENABLED=True)
class InvitationHashTransactionTest(TransactionTestCase):
    def test_pbkdf2_runs_without_writer_transaction(self):
        from django.db import connection
        User=get_user_model()
        platform=User.objects.create_user(username="platform_tx",password="test-platform-pw-01")
        PlatformAdministrator.objects.create(user=platform)
        p=Client(enforce_csrf_checks=True);p.force_login(platform);p.get("/api/v1/session",secure=True)
        headers={"HTTP_ORIGIN":"https://testserver","HTTP_X_CSRFTOKEN":p.cookies["csrftoken"].value,
                 "HTTP_X_MINI_ACTOR":str(platform.pk),"HTTP_IDEMPOTENCY_KEY":str(uuid4())}
        issued=p.post("/api/v1/platform/invites",{},content_type="application/json",secure=True,**headers)
        self.assertEqual(issued.status_code,201,issued.content)
        c=Client(enforce_csrf_checks=True);c.get("/api/v1/session",secure=True)
        original=User.set_password
        called=[]
        def checked(self,password):
            called.append(connection.in_atomic_block)
            return original(self,password)
        with patch.object(User,"set_password",checked):
            r=c.post("/api/v1/invitations/accept",{"token":issued.json()["token"],"username":"tx_new","password":"Secure-pass_8845-","workspace_name":"Tx"},content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(called,[False])
