"""Synthetic 1C-shaped XLSX/CSV fixtures only; no real source contents."""
import csv
import io
from uuid import UUID, uuid4
from xml.sax.saxutils import escape
from unittest.mock import patch

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings

from . import test_workspace_routes as fixture
from .catalog_import_parser import parse, ParseError, PENDING_HEADERS, PENDING_KIND
from .models import CatalogItem, CatalogSourceEntry, Invoice, Movement, Operation, Membership, WorkspaceMembership
from . import test_catalog_import as previous_import_tests
from .test_catalog_import import workbook, t

FIELDS=('name','source_uuid','article','unit')
OPT=dict(kind=PENDING_KIND,format='csv',mapping=dict(zip(FIELDS,range(4))),header=1,sheet=0,encoding='utf-8-sig',separator=';',source_key='1c-desktop-main',ambiguous_policy='skip')
XOPT=dict(OPT,format='xlsx',encoding='',separator='')

def sample(n=75):
    return [['Тестовая позиция '+str(i if i<73 else i-73),str(UUID(int=i+1)),'','шт' if i<58 else 'кг'] for i in range(n)]

def csv_bytes(rows):
    b=io.StringIO(newline='');w=csv.writer(b,delimiter=';');w.writerow([PENDING_HEADERS[k] for k in FIELDS]);w.writerows(rows)
    return b.getvalue().encode('utf-8-sig')

def xlsx_bytes(rows):
    return workbook(''.join(f'<row r="{i}">'+''.join(t(c+str(i),escape(v)) for c,v in zip('ABCD',r))+'</row>' for i,r in enumerate([[PENDING_HEADERS[k] for k in FIELDS],*rows],1)))

class SourceParserTests(SimpleTestCase):
    def test_exact_shape_equivalent_formats(self):
        rows=sample();self.assertEqual(len(set(x[0].casefold() for x in rows)),73)
        a=parse(csv_bytes(rows),OPT);b=parse(xlsx_bytes(rows),XOPT);self.assertEqual(a,b)
        self.assertEqual(len(a[1]),75);self.assertTrue(all(r['status']=='ready_pending' for r in a[1]));self.assertEqual({k for r in a[1] for k in r['data']},set(FIELDS))
        self.assertEqual(sum(r['data']['unit']=='шт' for r in a[1]),58)
    def test_bad_uuid_and_duplicate_identity_in_invalid_row_fail_closed(self):
        good=sample(1)[0];bad=list(good);bad[0]='';bad[1]=bad[1].upper()
        rows=parse(csv_bytes([good,bad]),OPT)[1]
        self.assertEqual([r['status'] for r in rows],['duplicate_in_file','error'])
        for value in ('','0'*36,'00000000-0000-0000-0000-000000000000','{00000000-0000-0000-0000-000000000001}','00000000000000000000000000000001','00000000-0000-0000-0000-00000000000g'):
            r=parse(csv_bytes([[good[0],value,'','шт']]),OPT)[1][0]
            self.assertEqual(r.get('error'),'invalid_source_uuid')
        r=parse(csv_bytes([[good[0],'ABCDEF00-0000-0000-0000-000000000001','','шт']]),OPT)[1][0]
        self.assertEqual(r['data']['source_uuid'],'abcdef00-0000-0000-0000-000000000001')
    def test_no_header_or_type_guess_no_extra_options_no_unsafe_values(self):
        for opts in (dict(OPT,source_key=''),dict(OPT,source_key='../../x'),dict(OPT,ambiguous_policy='guess'),dict(OPT,mapping=dict(OPT['mapping'],price=4)),dict(OPT,format='xls')):
            with self.assertRaises(ParseError):parse(csv_bytes(sample(1)),opts)
        with self.assertRaises(ParseError):parse(csv_bytes(sample(1)).replace('Наименование'.encode(),'Название'.encode()),OPT)
        for name in ('=1+2','@x','\x00bad'):
            r=parse(csv_bytes([[name,str(uuid4()),'','шт']]),OPT)[1][0];self.assertEqual(r['status'],'error')
        with self.assertRaises(ParseError):parse(xlsx_bytes(sample(1)).replace(b'not_a_real_marker',b'x'),dict(XOPT,source_key='X'))

@override_settings(WORKSPACES_ENABLED=True)
class SourceAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.WorkspaceRoutesTests.setUpTestData.__func__(cls)
    client_for=fixture.WorkspaceRoutesTests.client_for
    request=previous_import_tests.APITests.request
    go=previous_import_tests.APITests.go
    post=fixture.WorkspaceRoutesTests.post
    get=fixture.WorkspaceRoutesTests.get
    def import_rows(self,rows=None,opts=OPT,org=None,user=None,c=None):
        user=user or self.owner;c=c or self.client_for(user);org=org or self.a
        raw=csv_bytes(rows if rows is not None else sample(1));p=self.go(c,user,raw,opts,org=org)
        r=self.request(c,user,raw,opts,org=org,stage='commit',preview=p);self.assertEqual(r.status_code,201,r.content)
        return c,p,r.json()
    def edit(self,c,entry,details=None,complete=False,org=None,user=None,key=None,revision=None,**kwargs):
        org=org or self.a;user=user or self.owner
        org.refresh_from_db();details=details if details is not None else {'name':entry.name,'unit':entry.unit,'code':entry.code,'price':entry.pending_price,'kind':entry.pending_kind}
        return self.post(c,f'orgs/{org.id}/catalog-import-pending',{'entry':str(entry.pk),'details':details,'complete':complete,'expected_revision':org.revision if revision is None else revision},user,key=key,**kwargs)
    def test_75_import_no_catalog_no_money_and_cross_format_replay(self):
        c=self.client_for(self.owner);raw=csv_bytes(sample());p=self.go(c,self.owner,raw,OPT)
        self.assertEqual(p['counts'],{'ready_pending':75});self.assertEqual(p['new_count'],75);self.assertEqual(p['source_key'],OPT['source_key']);self.assertEqual(p['ambiguous_policy'],'skip')
        self.assertEqual(sum(bool(x.get('duplicate_name')) for x in p['rows']),4)
        self.assertFalse(CatalogSourceEntry.objects.exists());key=uuid4()
        r=self.request(c,self.owner,raw,OPT,stage='commit',preview=p,key=key);self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.request(c,self.owner,raw,OPT,stage='commit',preview=p,key=key).json(),r.json())
        self.assertEqual(CatalogSourceEntry.objects.count(),75)
        self.assertFalse(CatalogSourceEntry.objects.exclude(pending_price=None,pending_kind=None,catalog_item=None).exists())
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists());self.assertEqual(Operation.objects.count(),1)
        self.assertEqual(set(Operation.objects.get().result),{'kind','created','counts','revision','source_key'})
        self.assertEqual(self.go(c,self.owner,xlsx_bytes(sample()),XOPT)['counts'],{'unchanged_skip':75})
        p2=self.go(c,self.owner,raw,OPT);self.assertEqual(self.request(c,self.owner,raw,OPT,stage='commit',preview=p2).status_code,400)
        result=self.get(c,f'orgs/{self.a.id}/catalog-import-pending').json();self.assertEqual(result['pending_count'],75);self.assertEqual(result['count'],75);self.assertTrue(all(set(r['missing'])=={'kind','price'} for r in result['rows']))
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog?active=1').json()['count'],0)
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog?active=1&kind=goods').json()['count'],0)
    def test_partial_values_zero_explicit_atomic_complete_and_stale_replay(self):
        c,_,_=self.import_rows();e=CatalogSourceEntry.objects.get();d={'name':'Локально','unit':'шт','code':'','price':None,'kind':'service'}
        r=self.edit(c,e,d);self.assertEqual(r.status_code,201,r.content);self.assertEqual(r.json()['missing'],['price']);self.assertFalse(CatalogItem.objects.exists())
        for bad in (None,'',False,'0',-1,1.25,10**12):
            r=self.edit(c,e,dict(d,price=bad),True);self.assertIn(r.status_code,(400,409),r.content)
        self.assertFalse(CatalogItem.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,2)
        # Explicit zero is valid, never inferred from null; promotion is explicit.
        z=dict(d,price=0);self.assertEqual(self.edit(c,e,z,complete=False).status_code,201);self.assertFalse(CatalogItem.objects.exists())
        self.a.refresh_from_db();rev=self.a.revision;k=uuid4();r=self.edit(c,e,z,True,key=k,revision=rev);self.assertEqual(r.status_code,201,r.content)
        same=self.edit(c,e,z,True,key=k,revision=rev);self.assertEqual(same.status_code,200);self.assertEqual(same.json(),r.json())
        self.assertEqual(self.edit(c,e,z,True,revision=rev).status_code,409);self.assertEqual(self.edit(c,e,z,True).status_code,409)
        self.assertEqual(self.edit(c,e,dict(z,price=1),True,key=k,revision=rev).status_code,409)
        e.refresh_from_db();item=e.catalog_item;self.assertEqual((item.name,item.price,item.kind),('Локально',0,'service'))
        self.assertNotEqual(item.id,e.source_uuid);self.assertEqual(item.code,'')
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog?active=1&kind=service').json()['count'],1)
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog-import-pending').json()['count'],0)
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog-import-pending?state=completed').json()['count'],1)
        # Ordinary catalog remains editable; repeat compares frozen source, not local changes.
        item.name='Локально правка';item.price=123;item.save(update_fields=['name','price'])
        self.assertEqual(self.go(c,self.owner,csv_bytes(sample(1)),OPT)['counts'],{'unchanged_skip':1})
        self.assertEqual(CatalogItem.objects.get().price,123)
        item.archived=True;item.save(update_fields=['archived']);self.assertEqual(self.go(c,self.owner,csv_bytes(sample(1)),OPT)['counts'],{'archived_conflict':1})
    def test_changed_source_archive_and_restore_preserve_uuid(self):
        c,_,_=self.import_rows();e=CatalogSourceEntry.objects.get();raw=csv_bytes([['Изменение',str(e.source_uuid),'','шт']])
        self.assertEqual(self.go(c,self.owner,raw,OPT)['counts'],{'existing_conflict':1});self.a.refresh_from_db()
        def arc(value):
            self.a.refresh_from_db();return self.post(c,f'orgs/{self.a.id}/catalog-import-pending/archive',{'entry':str(e.id),'archived':value,'expected_revision':self.a.revision},self.owner)
        self.assertEqual(arc(True).status_code,201);self.assertEqual(self.edit(c,e).status_code,409)
        self.assertEqual(self.go(c,self.owner,csv_bytes(sample(1)),OPT)['counts'],{'archived_conflict':1})
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog-import-pending?state=archived').json()['count'],1)
        self.assertEqual(arc(False).status_code,201);self.assertEqual(self.go(c,self.owner,csv_bytes(sample(1)),OPT)['counts'],{'unchanged_skip':1});self.assertFalse(CatalogItem.objects.exists())
    def test_ambiguous_explicit_create_bound_to_preview_and_duplicates(self):
        c=self.client_for(self.owner);row=sample(1)[0];existing=CatalogItem.objects.create(organization=self.a,name=row[0].lower(),unit=row[3],code='',kind='goods',price=51)
        raw=csv_bytes([row,['Другая запись',str(UUID(int=20)),'','кг']]);p=self.go(c,self.owner,raw,OPT)
        self.assertEqual(p['counts'],{'ambiguous_existing':1,'ready_pending':1})
        self.assertEqual(self.request(c,self.owner,raw,OPT,stage='commit',preview=p).status_code,409)
        changed=dict(OPT,ambiguous_policy='create');self.assertEqual(self.request(c,self.owner,raw,changed,stage='commit',preview=p,skip='yes').status_code,409)
        p=self.go(c,self.owner,raw,changed);self.assertEqual(p['new_count'],2);self.assertTrue(p['rows'][0]['ambiguous_existing'])
        self.assertEqual(self.request(c,self.owner,raw,changed,stage='commit',preview=p).status_code,201)
        self.assertEqual(CatalogSourceEntry.objects.count(),2);self.assertEqual(CatalogItem.objects.get().pk,existing.pk);self.assertEqual(CatalogItem.objects.get().price,51)
        other=dict(OPT,source_key='another');p=self.go(c,self.owner,raw,other);self.assertEqual(p['counts'],{'ambiguous_existing':2})
        third=dict(other,ambiguous_policy='create');p=self.go(c,self.owner,raw,third);self.assertEqual(p['new_count'],2)
        self.assertEqual(self.request(c,self.owner,raw,third,stage='commit',preview=p).status_code,201)
        self.assertEqual(CatalogSourceEntry.objects.filter(source_uuid=row[1]).count(),2)
        self.assertEqual(self.go(c,self.owner,raw,third)['counts'],{'unchanged_skip':2})
    def test_scope_and_roles_no_cross_org_or_namespace_collision(self):
        c,_,_=self.import_rows();e=CatalogSourceEntry.objects.get()
        self.import_rows(org=self.b);self.import_rows(org=self.c,user=self.other)
        self.assertEqual(CatalogSourceEntry.objects.count(),3)
        self.assertEqual(self.get(c,f'orgs/{self.c.id}/catalog-import-pending').status_code,404)
        self.assertEqual(self.edit(c,e,org=self.b).status_code,404)
        self.assertEqual(self.edit(c,e,actor=False).status_code,401);self.assertEqual(self.edit(c,e,csrf=False).status_code,403)
        WorkspaceMembership.objects.create(workspace=self.w,user=self.staff,role='member',active=True)
        Membership.objects.create(organization=self.a,user=self.staff,role='viewer');staff=self.client_for(self.staff)
        self.assertEqual(self.get(staff,f'orgs/{self.a.id}/catalog-import-pending').status_code,200)
        self.assertEqual(self.edit(staff,e,user=self.staff).status_code,403)
        Membership.objects.filter(organization=self.a,user=self.staff).update(role='editor')
        self.assertEqual(self.edit(staff,e,user=self.staff).status_code,201)
        self.assertEqual(self.request(staff,self.staff,csv_bytes(sample(1)),OPT).status_code,403)
    def test_pagination_state_and_existing_manual_catalog_unchanged(self):
        c,_,_=self.import_rows(sample(105));url=f'orgs/{self.a.id}/catalog-import-pending'
        pages=[self.get(c,url+'?page='+str(i)).json() for i in (1,2,3)]
        self.assertEqual([len(x['rows']) for x in pages],[100,5,0]);self.assertTrue(all(x['count']==105 and x['pending_count']==105 for x in pages))
        self.assertEqual(len({r['id'] for x in pages for r in x['rows']}),105)
        self.assertEqual(self.get(c,url+'?page=0').status_code,400);self.assertEqual(self.get(c,url+'?state=unknown').status_code,400)
        self.a.refresh_from_db();r=self.post(c,f'orgs/{self.a.id}/catalog',{'expected_revision':self.a.revision,'item':None,'details':{'name':'Обычная позиция','unit':'шт','code':'M01','price':123,'kind':'goods'}},self.owner)
        self.assertEqual(r.status_code,201,r.content);self.assertEqual(CatalogItem.objects.count(),1)
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog?active=1&kind=goods').json()['count'],1)
        self.assertEqual(self.get(c,url).json()['pending_count'],105)
    def test_source_key_revision_identity_drift_bound_to_preflight(self):
        c=self.client_for(self.owner);raw=csv_bytes(sample(1));p=self.go(c,self.owner,raw,OPT)
        self.assertEqual(self.request(c,self.owner,raw,dict(OPT,source_key='different'),stage='commit',preview=p).status_code,409)
        CatalogItem.objects.create(organization=self.a,name=sample(1)[0][0],unit='шт',price=1,code='',kind='goods')
        self.assertEqual(self.request(c,self.owner,raw,OPT,stage='commit',preview=p).status_code,409)
        p=self.go(c,self.owner,raw,dict(OPT,ambiguous_policy='create'));self.a.revision=1;self.a.save(update_fields=['revision'])
        self.assertEqual(self.request(c,self.owner,raw,dict(OPT,ambiguous_policy='create'),stage='commit',preview=p).status_code,409)
        self.assertFalse(CatalogSourceEntry.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_import_and_promotion_failure_are_atomic(self):
        c=self.client_for(self.owner);raw=csv_bytes(sample(2));p=self.go(c,self.owner,raw,OPT)
        real=CatalogSourceEntry.objects.create;calls=0
        def fail_second(**kwargs):
            nonlocal calls;calls+=1
            if calls==2:raise IntegrityError('synthetic fault')
            return real(**kwargs)
        with patch.object(CatalogSourceEntry.objects,'create',side_effect=fail_second):
            self.assertEqual(self.request(c,self.owner,raw,OPT,stage='commit',preview=p).status_code,409)
        self.assertFalse(CatalogSourceEntry.objects.exists());self.assertFalse(Operation.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,0)
        c,_,_=self.import_rows();e=CatalogSourceEntry.objects.get();d={'name':e.name,'unit':e.unit,'code':'x','price':1,'kind':'goods'}
        with patch.object(CatalogSourceEntry,'save',side_effect=IntegrityError('synthetic link fault')):
            self.assertEqual(self.edit(c,e,d,True).status_code,409)
        self.assertFalse(CatalogItem.objects.exists());e.refresh_from_db();self.assertIsNone(e.catalog_item_id);self.a.refresh_from_db();self.assertEqual(self.a.revision,1);self.assertEqual(Operation.objects.count(),1)
    def test_duplicate_code_rejected_and_scope_immutable_DB_guards(self):
        c,_,_=self.import_rows();e=CatalogSourceEntry.objects.get();other=CatalogItem.objects.create(organization=self.c,name=e.name,unit=e.unit,price=0,code='',kind='goods')
        for change in ({'source_uuid':uuid4()},{'source_name':'Перемена'},{'organization':self.b},{'source_key':'another'},{'catalog_item':other,'pending_price':0,'pending_kind':'goods'}):
            with self.assertRaises(IntegrityError),transaction.atomic():CatalogSourceEntry.objects.filter(pk=e.pk).update(**change)
        with self.assertRaises(IntegrityError),transaction.atomic():CatalogSourceEntry.objects.filter(pk=e.pk).delete()
        CatalogItem.objects.create(organization=self.a,name='Existing',unit='шт',price=8,code='ABC',kind='goods')
        d={'name':e.name,'unit':e.unit,'code':'ABC','price':0,'kind':'goods'}
        self.assertEqual(self.edit(c,e,d,True).status_code,409);self.assertEqual(CatalogItem.objects.filter(organization=self.a).count(),1)
        e.refresh_from_db();self.assertIsNone(e.catalog_item_id)
