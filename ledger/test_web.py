from django.test import TransactionTestCase,Client
from .tests import setup_org
class WebTests(TransactionTestCase):
 def test_shell_assets_and_actor(self):
    a,b,oa,ob=setup_org()
    c=Client()
    for path in ("/","/server-ui.js","/manifest.webmanifest","/sw.js","/icon-192.png","/vendor/400Regular.woff","/login-brand.svg","/login-landscape.svg","/login-waterfront.webp"):
        r=c.get(path,secure=True)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r["Cache-Control"],"private, no-store")
        self.assertIn("frame-ancestors 'none'",r["Content-Security-Policy"])
        r.close()
    r=c.get("/login-waterfront.webp",secure=True)
    self.assertEqual(r["Content-Type"],"image/webp")
    raw=b"".join(r.streaming_content)
    r.close()
    self.assertEqual(raw[:4],b"RIFF")
    self.assertEqual(raw[8:12],b"WEBP")
    self.assertLess(len(raw),300_000)
    self.assertEqual(c.get("/ledger/models.py",secure=True).status_code,404)
    self.assertEqual(c.get("/api/v1/orgs/"+str(oa.id)+"/invoices",secure=True).status_code,401)
    c.force_login(a)
    actor=c.get("/api/v1/session",secure=True).json()["actor"]
    self.assertEqual(actor,str(a.pk))
    c.force_login(b)
    self.assertEqual(c.get("/api/v1/orgs/"+str(ob.id)+"/invoices",secure=True,HTTP_X_MINI_ACTOR=actor).status_code,401)
 def test_buyer_lookup_scoped(self):
    from .models import Party
    a,b,oa,ob=setup_org()
    mine=Party.objects.create(organization=oa,name="Unique A")
    theirs=Party.objects.create(organization=ob,name="Unique B")
    c=Client();c.force_login(a)
    url="/api/v1/orgs/"+str(oa.id)+"/buyers"
    self.assertEqual(c.get(url,{"q":"Unique"},secure=True).json()["count"],1)
    self.assertEqual(c.get(url,{"selected":str(mine.id)},secure=True).json()["rows"][0]["id"],str(mine.id))
    self.assertEqual(c.get(url,{"selected":str(theirs.id)},secure=True).json()["count"],0)
 def test_appearance_scope_is_local_partition_not_authorization(self):
    from django.contrib.auth import get_user_model
    from django.utils import timezone
    from datetime import timedelta
    a,b,oa,ob=setup_org(); c=Client()
    self.assertEqual(c.get('/api/v1/session',secure=True).json(),{'authenticated':False})
    c.force_login(a)
    r=c.get('/api/v1/session',secure=True); a_scope=r.json()['appearance_scope']
    self.assertRegex(a_scope,r'^[0-9a-f]{64}$');self.assertEqual(r['Cache-Control'],'private, no-store')
    self.assertEqual(c.get('/api/v1/session',secure=True).json()['appearance_scope'],a_scope)
    c.force_login(b);b_scope=c.get('/api/v1/session',secure=True).json()['appearance_scope'];self.assertNotEqual(a_scope,b_scope)
    # Simulate the same numeric id being re-created at another time. No stale appearance scope.
    get_user_model().objects.filter(pk=a.pk).update(date_joined=timezone.now()+timedelta(days=1))
    c.force_login(get_user_model().objects.get(pk=a.pk))
    data=c.get('/api/v1/session',secure=True).json();self.assertEqual(data['actor'],str(a.pk));self.assertNotEqual(data['appearance_scope'],a_scope)
    self.assertEqual(c.get('/api/v1/orgs/'+str(ob.id)+'/invoices',secure=True,HTTP_X_MINI_ACTOR=str(a.pk)).status_code,404)
