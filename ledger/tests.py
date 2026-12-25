from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from django.test import Client, TestCase, TransactionTestCase
from .models import Organization, Membership, Party, Operation, OrganizationProfile

def setup_org():
    User=get_user_model()
    a=User.objects.create_user(username="a",password="test-demo-password-A1")
    b=User.objects.create_user(username="b",password="test-demo-password-B2",is_superuser=True)
    oa=Organization.objects.create(name="A")
    ob=Organization.objects.create(name="B")
    Membership.objects.create(user=a,organization=oa,role="owner")
    Membership.objects.create(user=b,organization=ob,role="owner")
    for org in (oa,ob):OrganizationProfile.objects.create(organization=org,demo=True,data={"name":org.name,"inn":"","kpp":"","address":"","bank":"","bic":"","acc":"","corr":"","vat":"none","days":7,"sign":""})
    return a,b,oa,ob

class AccessAndWrites(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.c=Client(enforce_csrf_checks=True)
        self.c.force_login(self.a)
        self.c.get("/api/v1/session",secure=True)
        self.csrf=self.c.cookies["csrftoken"].value
        self.url=f"/api/v1/orgs/{self.oa.id}/parties"
    def post(self,data,key=None,url=None):
        return self.c.post(url or self.url,data,content_type="application/json",secure=True,
                           HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
    def test_auth_csrf(self):
        self.assertEqual(Client().get(self.url,secure=True).status_code,401)
        self.assertEqual(self.c.post(self.url,{},content_type="application/json",secure=True).status_code,403)
        self.assertEqual(self.c.get(self.url,secure=True)["Cache-Control"],"private, no-store")
    def test_cross_origin_and_host(self):
        data={"expected_revision":0,"name":"Demo"}
        r=self.c.post(self.url,data,content_type="application/json",secure=True,HTTP_ORIGIN="https://other.invalid",HTTP_X_CSRFTOKEN=self.csrf,HTTP_IDEMPOTENCY_KEY=str(uuid4()))
        self.assertEqual(r.status_code,403)
        self.assertEqual(self.c.get(self.url,secure=True,HTTP_HOST="other.invalid").status_code,400)
        self.assertEqual(Party.objects.count(),0)
    def test_session_login(self):
        c=Client(enforce_csrf_checks=True)
        self.assertFalse(c.get("/api/v1/session",secure=True).json()["authenticated"])
        data={"username":"a","password":"test-demo-password-A1"}
        self.assertEqual(c.post("/api/v1/login",data,content_type="application/json",secure=True).status_code,403)
        r=c.post("/api/v1/login",data,content_type="application/json",secure=True,HTTP_ORIGIN="https://testserver",HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value)
        self.assertEqual(r.status_code,200)
        self.assertTrue(c.cookies["sessionid"]["secure"])
        self.assertTrue(c.cookies["sessionid"]["httponly"])
        orgs=c.get("/api/v1/session",secure=True).json()["organizations"]
        self.assertEqual([o["id"] for o in orgs],[str(self.oa.id)])
    def test_org_isolation(self):
        url=f"/api/v1/orgs/{self.ob.id}/parties"
        self.assertEqual(self.c.get(url,secure=True).status_code,404)
        self.assertEqual(self.post({"expected_revision":0,"name":"X"},url=url).status_code,404)
        self.c.force_login(self.b)
        self.assertEqual(self.c.get(self.url,secure=True).status_code,404)
    def test_idempotent(self):
        key=uuid4()
        data={"expected_revision":0,"name":"Demo"}
        r=self.post(data,key)
        self.assertEqual(r.status_code,201)
        r2=self.post(data,key)
        self.assertEqual(r2.status_code,200)
        self.assertEqual(r.json(),r2.json())
        self.assertEqual(Party.objects.count(),1)
        self.assertEqual(Operation.objects.count(),1)
        self.assertEqual(self.post({"expected_revision":0,"name":"Other"},key).status_code,409)
        self.assertEqual(self.post(data).status_code,409)
    def test_revoked_membership_blocks_replay(self):
        key=uuid4(); data={"expected_revision":0,"name":"Demo"}
        self.assertEqual(self.post(data,key).status_code,201)
        Membership.objects.filter(user=self.a,organization=self.oa).delete()
        self.assertEqual(self.post(data,key).status_code,404)
        self.assertEqual(self.c.get(self.url,secure=True).status_code,404)
    def test_replay_different_actor(self):
        Membership.objects.create(user=self.b,organization=self.oa,role="editor")
        data={"expected_revision":0,"name":"Demo"}
        key=uuid4()
        self.assertEqual(self.post(data,key).status_code,201)
        self.c.force_login(self.b)
        self.csrf=self.c.cookies["csrftoken"].value
        self.assertEqual(self.post(data,key).status_code,409)
    def test_allowlist(self):
        for data in [{"expected_revision":True,"name":"X"},{"expected_revision":0,"name":""},
                     {"expected_revision":0,"name":"X","organization":str(self.ob.id)},
                     {"expected_revision":-1,"name":"X"},{"expected_revision":0,"name":"\ud800"}]:
            self.assertEqual(self.post(data).status_code,400)
        self.assertEqual(Party.objects.count(),0)
    def test_rev_matches_data(self):
        self.post({"expected_revision":0,"name":"Demo"})
        d=self.c.get(self.url,secure=True).json()
        self.assertEqual(d["revision"],1)
        self.assertEqual(d["parties"][0]["name"],"Demo")

class ConcurrentWrites(TransactionTestCase):
    def check_concurrent(self,same_key=False):
        a,b,oa,ob=setup_org()
        key=uuid4()
        clients=[Client(),Client()]
        for c in clients:c.force_login(a)
        sync=Barrier(2)
        def run(i):
            try:
                sync.wait(10)
                return clients[i].post(f"/api/v1/orgs/{oa.id}/parties",{"expected_revision":0,"name":"repeat" if same_key else str(i)},
                                       content_type="application/json",secure=True,HTTP_IDEMPOTENCY_KEY=str(key if same_key else uuid4())).status_code
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=sorted(pool.map(run,range(2)))
        self.assertEqual(result,[200,201] if same_key else [201,409])
        self.assertEqual(Party.objects.count(),1)
        self.assertEqual(Operation.objects.count(),1)
        self.assertEqual(Organization.objects.get(id=oa.id).revision,1)

    def test_two_writes_same_revision(self):self.check_concurrent()
    def test_two_identical_writes(self):self.check_concurrent(same_key=True)
