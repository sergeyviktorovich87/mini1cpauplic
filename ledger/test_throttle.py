from datetime import timedelta
from django.test import TestCase,Client
from django.utils import timezone
from .models import LoginWindow
from .tests import setup_org

class Throttle(TestCase):
    def test_limit_no_case_bypass_and_expiry(self):
        setup_org()
        c=Client(enforce_csrf_checks=True)
        c.get("/api/v1/session",secure=True)
        def login(username,password):
            return c.post("/api/v1/login",{"username":username,"password":password},content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        for i in range(5):self.assertEqual(login("a" if i%2 else "A","wrong").status_code,403)
        self.assertEqual(login("a","test-demo-password-A1").status_code,429)
        self.assertEqual(LoginWindow.objects.count(),1)
        LoginWindow.objects.update(window_start=timezone.now()-timedelta(minutes=16))
        self.assertEqual(login("a","test-demo-password-A1").status_code,200)
        self.assertEqual(LoginWindow.objects.count(),1)
