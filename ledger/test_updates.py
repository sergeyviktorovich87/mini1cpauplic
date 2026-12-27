"""Owner-authorized requests and fail-closed filesystem bridge tests."""
import datetime as dt
import json
import os
from pathlib import Path
import tempfile
from uuid import UUID, uuid4
from unittest.mock import patch
from django.test import Client, TestCase, override_settings
from . import updates
from .models import PlatformAdministrator
from .tests import setup_org


@override_settings(WORKSPACES_ENABLED=False)
class UpdatesTests(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.checked_id=str(uuid4())
        self.addCleanup(patch.stopall)
        patch.object(updates,"DATA_DIR",str(self.root)).start()
        patch.object(updates,"STATUS_UID",os.getuid()).start()
        self.owner=self.client_for(self.b)
        self.ordinary=self.client_for(self.a)

    def client_for(self,user):
        c=Client(enforce_csrf_checks=True)
        c.force_login(user)
        c.get("/api/v1/session",secure=True)
        return c

    def post(self,c,user,data,csrf=True,actor=True):
        if data == {"action":"apply"}: data={**data,"checked_request_id":self.checked_id}
        headers={"HTTP_ORIGIN":"https://testserver"}
        if csrf: headers["HTTP_X_CSRFTOKEN"]=c.cookies["csrftoken"].value
        if actor: headers["HTTP_X_MINI_ACTOR"]=str(user.pk)
        return c.post("/api/v1/updates",data,content_type="application/json",secure=True,**headers)

    def get(self,c):
        return c.get("/api/v1/updates",secure=True)

    def status(self,**changes):
        p={"state":"available","installed":updates.CURRENT_VERSION,"available":updates.CURRENT_VERSION.rsplit("alpha",1)[0]+"alpha"+str(int(updates.CURRENT_VERSION.rsplit("alpha",1)[1])+1),"request_id":self.checked_id,
           "checked_at":dt.datetime.now(dt.timezone.utc).isoformat(),"auto_enabled":True,"schedule":updates.SCHEDULE}
        p.update(changes)
        dest=self.root/updates.STATUS
        dest.write_text(json.dumps(p))
        dest.chmod(0o644)
        return dest

    def test_owner_only_and_csrf_actor(self):
        self.status()
        self.assertEqual(self.get(Client()).status_code,401)
        self.assertEqual(self.get(self.ordinary).status_code,403)
        self.assertEqual(self.post(self.ordinary,self.a,{"action":"apply"}).status_code,403)
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"},csrf=False).status_code,403)
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"},actor=False).status_code,401)
        self.assertFalse((self.root/updates.REQUEST).exists())
        self.assertTrue(self.owner.get("/api/v1/session",secure=True).json()["update_admin"])
        self.assertFalse(self.ordinary.get("/api/v1/session",secure=True).json()["update_admin"])

    def test_platform_only_when_workspaces_enabled(self):
        self.status()
        with override_settings(WORKSPACES_ENABLED=True):
            self.assertEqual(self.get(self.owner).status_code,403)
            PlatformAdministrator.objects.create(user=self.a)
            self.assertEqual(self.get(self.ordinary).status_code,200)
            self.assertTrue(self.ordinary.get("/api/v1/session",secure=True).json()["update_admin"])
            self.a.is_active=False
            self.a.save()
            self.assertIn(self.get(self.ordinary).status_code,(401,403))

    def test_check_publish_and_duplicate(self):
        self.status()
        p=self.get(self.owner)
        self.assertEqual(p["Cache-Control"],"private, no-store")
        self.assertTrue(p.json()["can_check"])
        self.assertTrue(p.json()["can_apply"])
        for bad in ({"action":"run"},{"action":"apply","version":"evil"},{"action":["apply"]},{}):
            self.assertEqual(self.post(self.owner,self.b,bad).status_code,400)
        r=self.post(self.owner,self.b,{"action":"check"})
        self.assertEqual(r.status_code,202)
        saved=self.root/updates.REQUEST
        data=json.loads(saved.read_text())
        self.assertEqual(data,{"action":"check","request_id":r.json()["request_id"]})
        self.assertEqual(UUID(data["request_id"]).version,4)
        self.assertEqual(saved.stat().st_mode&0o777,0o600)
        self.assertFalse(self.get(self.owner).json()["can_apply"])
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"}).status_code,409)
        self.assertEqual(json.loads(saved.read_text()),data)

    def test_apply_stale_and_wrong_version(self):
        self.status(checked_at=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=1)).isoformat())
        self.assertFalse(self.get(self.owner).json()["can_apply"])
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"}).status_code,409)
        self.status(installed="0.1.1-alpha17")
        self.assertFalse(self.get(self.owner).json()["can_apply"])
        self.status(auto_enabled=False)
        self.assertTrue(self.get(self.owner).json()["can_check"])
        self.assertFalse(self.get(self.owner).json()["auto_enabled"])
        self.status(state="applying")
        self.assertFalse(self.get(self.owner).json()["can_check"])
        self.status()
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply","checked_request_id":str(uuid4())}).status_code,409)
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply","checked_request_id":"invalid"}).status_code,400)
        self.assertEqual(self.post(self.owner,self.b,{"action":"check","checked_request_id":self.checked_id}).status_code,400)
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"}).status_code,202)
        self.assertEqual(json.loads((self.root/updates.REQUEST).read_text())["action"],"apply")
        self.assertEqual(json.loads((self.root/updates.REQUEST).read_text())["checked_request_id"],self.checked_id)

    def test_missing_invalid_owner_link_and_fifo(self):
        self.assertEqual(self.get(self.owner).json()["state"],"unconfigured")
        dest=self.status()
        with patch.object(updates,"STATUS_UID",999999):
            self.assertEqual(self.get(self.owner).json()["state"],"unavailable")
        dest.unlink()
        dest.symlink_to("/etc/passwd")
        self.assertEqual(self.get(self.owner).json()["state"],"unavailable")
        dest.unlink()
        os.mkfifo(dest)
        self.assertEqual(self.get(self.owner).json()["state"],"unavailable")
        dest.unlink()
        self.status()
        (self.root/updates.REQUEST).symlink_to("/etc/passwd")
        self.assertEqual(self.post(self.owner,self.b,{"action":"apply"}).status_code,409)
        self.assertTrue((self.root/updates.REQUEST).is_symlink())

    def test_malformed_status_never_echoes_content(self):
        dest=self.status()
        dest.write_text('{"state":"available","secret":"SENTINEL_SECRET"}')
        r=self.get(self.owner)
        self.assertEqual(r.json()["state"],"unavailable")
        self.assertNotContains(r,"SENTINEL_SECRET")

    def test_signed_changes_schema_and_stale(self):
        self.status(changes=["Исправление <b>текст</b>"])
        self.assertEqual(self.get(self.owner).json()["changes"],["Исправление <b>текст</b>"])
        self.status(changes=["a"],checked_at=(dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=1)).isoformat())
        self.assertEqual(self.get(self.owner).json()["changes"],[])
        self.status(changes=["bad\x01text"])
        self.assertEqual(self.get(self.owner).json()["state"],"unavailable")

    def advice(self, **changes):
        status=json.loads((self.root/updates.STATUS).read_text())
        a={"reason":"GITHUB_RATE_LIMITED","retry_at":int(dt.datetime.now(dt.timezone.utc).timestamp())+120,"checked_at":status["checked_at"],"request_id":status["request_id"],"installed":status["installed"]}
        a.update(changes)
        dest=self.root/updates.ADVICE;dest.write_text(json.dumps(a));dest.chmod(0o644)
        return dest

    def test_rate_advice_owner_gate_and_expiry(self):
        self.status(state="error",available=None)
        for reason in sorted(updates.ADVICE_REASONS):
            with self.subTest(reason=reason):
                d=self.advice(reason=reason);a=json.loads(d.read_text())
                p=self.get(self.owner).json()
                self.assertEqual(p["advice"],{"reason":reason,"retry_at":a["retry_at"]})
                self.assertEqual(p["state"],"error");self.assertFalse(p["can_check"]);self.assertFalse(p["can_apply"])
                self.assertEqual(self.post(self.owner,self.b,{"action":"check"}).status_code,409)
                self.assertEqual(self.post(self.owner,self.b,{"action":"apply","checked_request_id":self.checked_id}).status_code,409)
                self.assertEqual(self.get(self.ordinary).status_code,403)
                self.assertEqual(self.post(self.ordinary,self.a,{"action":"check"}).status_code,403)
        self.assertFalse((self.root/updates.REQUEST).exists())
        self.advice(retry_at=int(dt.datetime.now(dt.timezone.utc).timestamp())-1)
        p=self.get(self.owner).json();self.assertNotIn("advice",p);self.assertTrue(p["can_check"]);self.assertFalse(p["can_apply"])
        self.assertEqual(self.post(self.owner,self.b,{"action":"check"}).status_code,202)

    def test_advice_binding_invalid_values_and_no_remote_text(self):
        self.status(state="error",available=None)
        for changes in ({"reason":"UNTRUSTED_SENTINEL"},{"retry_at":True},{"retry_at":10**30},{"retry_at":"123"},{"message":"UNTRUSTED_SENTINEL"},{"request_id":str(uuid4())},{"installed":"0.1.1-alpha17"},{"checked_at":"2026-01-01T00:00:00Z"}):
            with self.subTest(changes=changes):
                self.advice(**changes);r=self.get(self.owner);p=r.json()
                self.assertEqual(p["state"],"error");self.assertNotIn("advice",p);self.assertTrue(p["can_check"]);self.assertFalse(p["can_apply"]);self.assertNotContains(r,"UNTRUSTED_SENTINEL")
        dest=self.advice();dest.write_text(dest.read_text()[:-1]+',"reason":"GITHUB_RATE_LIMITED"}')
        self.assertNotIn("advice",self.get(self.owner).json())
        dest=self.advice();dest.write_text("x"*(updates.ADVICE_BYTES+1));self.assertNotIn("advice",self.get(self.owner).json())
        self.advice();prior=json.loads((self.root/updates.STATUS).read_text());self.status(state="ready",available=None,checked_at=prior["checked_at"])
        p=self.get(self.owner).json();self.assertNotIn("advice",p);self.assertTrue(p["can_check"])
        self.status();p=self.get(self.owner).json();self.assertNotIn("advice",p);self.assertTrue(p["can_apply"])

    def test_advice_file_owner_permissions_links_fifo(self):
        self.status(state="error",available=None)
        dest=self.advice()
        for mode in (0o600,0o640,0o666):
            dest.chmod(mode);self.assertNotIn("advice",self.get(self.owner).json())
        dest.chmod(0o644);alias=self.root/"advice-link";os.link(dest,alias);self.assertNotIn("advice",self.get(self.owner).json());alias.unlink()
        trusted_status=json.loads((self.root/updates.STATUS).read_text());fd=os.open(self.root,os.O_RDONLY|os.O_DIRECTORY)
        try:
            with patch.object(updates,"STATUS_UID",999999):self.assertIsNone(updates._read_advice(fd,trusted_status))
        finally:os.close(fd)
        dest.unlink();dest.symlink_to("/etc/passwd");self.assertNotIn("advice",self.get(self.owner).json());self.assertTrue(dest.is_symlink())
        dest.unlink();os.mkfifo(dest);self.assertNotIn("advice",self.get(self.owner).json());dest.unlink()
        self.assertTrue(self.get(self.owner).json()["can_check"])

