from django.test import TestCase, Client
from .tests import setup_org
from .models import CatalogItem, Membership, Invoice, InvoiceDraft, Operation

class CatalogPickerTests(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.c=Client()
        self.c.force_login(self.a)
        self.url=f"/api/v1/orgs/{self.oa.id}/catalog"
        def item(org,name,code,archived=False):
            return CatalogItem.objects.create(organization=org,name=name,unit="м",price=123456,code=code,kind="service",archived=archived)
        self.a1=item(self.oa,"Монтаж лифта","МОН-123")
        self.a2=item(self.oa,"Сервис 100%","СЕР%")
        self.archived=item(self.oa,"Монтаж архив","МОН-2",True)
        item(self.ob,"Монтаж другой","МОН-3")
    def fetch(self,**params):
        response=self.c.get(self.url,params,secure=True)
        self.assertEqual(response.status_code,200)
        return response.json()
    def test_scoped_active_unicode_search_and_archive(self):
        x=self.fetch(active="1",q="мОнТаж")
        self.assertEqual(x["count"],1)
        self.assertEqual(x["revision"],0)
        self.assertEqual(x["rows"][0],dict(id=str(self.a1.id),name="Монтаж лифта",unit="м",price=123456,code="МОН-123",kind="service",archived=False))
        self.assertEqual(self.fetch(active="1",q="мон-123")["count"],1)
        self.assertEqual(self.fetch(active="1",q="%")["count"],1)
        self.assertEqual(self.fetch(active="1",q="несуществующее")["count"],0)
        self.assertEqual(self.fetch()["count"],3)
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(InvoiceDraft.objects.exists())
        self.assertFalse(Operation.objects.exists())
    def test_pagination_applies_after_filter(self):
        CatalogItem.objects.bulk_create([CatalogItem(organization=self.oa,name=f"Элемент {i:03}",unit="шт",price=i,code="",kind="goods") for i in range(101)])
        self.assertEqual(len(self.fetch(active="1",q="элемент",page=1)["rows"]),100)
        x=self.fetch(active="1",q="элемент",page=2)
        self.assertEqual(x["count"],101)
        self.assertEqual(len(x["rows"]),1)
        self.assertEqual(x["rows"][0]["name"],"Элемент 100")
    def test_invalid_filters_and_revocation(self):
        self.assertEqual(self.c.get(self.url,{"active":"0"},secure=True).status_code,400)
        self.assertEqual(self.c.get(self.url,{"q":"x"*151},secure=True).status_code,400)
        self.assertEqual(self.c.get(f"/api/v1/orgs/{self.ob.id}/catalog",{"active":"1"},secure=True).status_code,404)
        Membership.objects.filter(user=self.a,organization=self.oa).delete()
        self.assertEqual(self.c.get(self.url,{"active":"1"},secure=True).status_code,404)
