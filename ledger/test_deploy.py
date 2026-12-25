from django.test import TestCase,Client,override_settings
from django.utils import timezone
from .tests import setup_org
from .throttle import login_slot
from .models import LoginWindow
class DeployTests(TestCase):
 @override_settings(PRODUCTION=True,PROXY_IP="172.21.0.2")
 def test_edge(self):
    c=Client()
    valid={"secure":True,"REMOTE_ADDR":"172.21.0.2","HTTP_X_FORWARDED_PROTO":"https","HTTP_X_MINI_CLIENT_IP":"192.0.2.1"}
    self.assertEqual(c.get("/api/v1/session",**valid).status_code,200)
    self.assertEqual(c.get("/api/v1/session",**(valid|{"REMOTE_ADDR":"172.21.0.9"})).status_code,403)
    self.assertEqual(c.get("/api/v1/session",**(valid|{"secure":False})).status_code,403)
    self.assertEqual(c.get("/api/v1/session",**(valid|{"HTTP_X_MINI_CLIENT_IP":"bad"})).status_code,403)
    self.assertEqual(c.get("/healthz",REMOTE_ADDR="127.0.0.1").status_code,200)
    self.assertEqual(c.get("/api/v1/session",REMOTE_ADDR="127.0.0.1").status_code,403)
    self.assertEqual(c.post("/api/v1/login",b"x"*131073,content_type="application/json",**valid).status_code,413)
    self.assertEqual(c.post("/api/v1/login",b"{}",content_type="application/json",CONTENT_LENGTH="",**valid).status_code,411)
    self.assertEqual(c.get("/healthz",**valid).json()["service"],"Mini1C")
 def test_ip_limit_global_separate(self):
    for i in range(30):self.assertTrue(login_slot("u"+str(i),"192.0.2.1"))
    for i in range(400):self.assertFalse(login_slot("blocked"+str(i),"192.0.2.1"))
    self.assertTrue(login_slot("global-login","192.0.2.2"))
    self.assertTrue(login_slot("fresh","192.0.2.2"))
    self.assertEqual(LoginWindow.objects.count(),35)
