from django.test import TestCase, Client
from uuid import uuid4
from .tests import setup_org
from .models import Organization, OrganizationProfile, Membership, Party, RealizationDocument, Movement

KEYS=('seller_position','seller_name','seller_authority')
EMPTY=dict.fromkeys(KEYS,'')
DEFAULT={'seller_position':'Директор','seller_name':'Тестовый подписант','seller_authority':'Устав'}

class RealizationSignerDefaults(TestCase):
    def setUp(self):
        self.a,self.b,self.oa,self.ob=setup_org()
        self.c=Client(enforce_csrf_checks=True)
        self.login(self.a)
        self.path=f'/api/v1/orgs/{self.oa.pk}'
    def login(self,user):
        self.actor=user
        self.c.force_login(user);self.c.get('/api/v1/session',secure=True)
    def get(self,path=None):return self.c.get((path or self.path)+'/profile',secure=True,HTTP_X_MINI_ACTOR=str(self.actor.pk))
    def post(self,path='/profile',**payload):
        return self.c.post(self.path+path,payload,content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=self.c.cookies['csrftoken'].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()),HTTP_X_MINI_ACTOR=str(self.actor.pk))
    def rev(self):return Organization.objects.get(pk=self.oa.pk).revision
    def edit(self,defaults=None,**profile_changes):
        p=OrganizationProfile.objects.get(organization=self.oa)
        data=dict(expected_revision=self.rev(),profile=p.data|profile_changes,demo=p.demo)
        if defaults is not None:data['realization_defaults']=defaults
        return self.post(**data)
    def test_explicit_defaults_and_legacy_profile_edit_preserve_snapshot(self):
        original=self.get().json()['profile'];self.assertEqual(self.get().json()['realization_defaults'],EMPTY)
        r=self.edit(DEFAULT);self.assertEqual(r.status_code,201,r.content);self.assertEqual(self.get().json()['realization_defaults'],DEFAULT)
        self.assertEqual(self.get().json()['profile'],original)
        r=self.edit(None,sign='Старый подписант счёта');self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.get().json()['realization_defaults'],DEFAULT)
        self.assertEqual(self.edit(EMPTY).status_code,201);self.assertEqual(self.get().json()['realization_defaults'],EMPTY)
    def test_scope_and_validation(self):
        for bad in (dict(DEFAULT,seller_name='x'*91),dict(DEFAULT,seller_authority='x'*191),dict(DEFAULT,seller_position=''),dict(DEFAULT,seller_authority='\n'),{'buyer_name':'Чужой'},dict(DEFAULT,extra='x')):
            self.assertEqual(self.edit(bad).status_code,400,bad);self.assertEqual(self.rev(),0)
        self.assertEqual(self.edit(DEFAULT).status_code,201)
        self.assertEqual(self.get(f'/api/v1/orgs/{self.ob.pk}').status_code,404)
        Membership.objects.filter(organization=self.oa,user=self.a).update(role='editor')
        self.assertEqual(self.get().json()['realization_defaults'],DEFAULT)
        self.assertEqual(self.edit(EMPTY).status_code,403)
        self.assertEqual(self.get().json()['realization_defaults'],DEFAULT)
        self.login(self.b);self.assertEqual(self.get().status_code,404)
    def test_document_data_manual_and_immutable(self):
        party=Party.objects.create(organization=self.oa,name='Синтетический покупатель')
        doc=dict(party=str(party.pk),invoice=None,kind='act',date='2026-12-29',event_date='2026-12-29',number=None,contract='Тест',vat='none',lines=[dict(name='Услуга',unit='шт',qty=1000,price=10000,kind='service')],seller_position='Старый',seller_name='Личное имя',buyer_position='Покупатель',buyer_name='Представитель',seller_authority='Доверенность')
        response=self.post('/realizations',expected_revision=self.rev(),draft=None,document=doc);self.assertEqual(response.status_code,201,response.content)
        pk=response.json()['id'];old=RealizationDocument.objects.get(pk=pk).data
        prepared=self.post('/realizations',expected_revision=self.rev(),draft=None,document=doc)
        self.assertEqual(prepared.status_code,201,prepared.content)
        prepared_id=prepared.json()['id']
        finalized=self.post('/realizations/prepare',expected_revision=self.rev(),draft=prepared_id)
        self.assertEqual(finalized.status_code,201,finalized.content)
        prepared_before=RealizationDocument.objects.get(pk=prepared_id).data
        from unittest.mock import patch
        def pdf():
            with patch('reportlab.rl_config.invariant',1):
                result=self.c.get(self.path+'/realizations/'+prepared_id+'/preview',{'revision':self.rev()},secure=True)
            self.assertEqual(result.status_code,200,result.content);return result.content
        pdf_before=pdf()
        self.assertEqual(self.edit(DEFAULT).status_code,201)
        self.assertEqual(RealizationDocument.objects.get(pk=pk).data,old)
        self.assertEqual(RealizationDocument.objects.get(pk=prepared_id).data,prepared_before)
        self.assertEqual(pdf(),pdf_before)
        # Server deliberately does not infer a signer when an explicit document payload is blank.
        changed=dict(doc,seller_position='',seller_name='',seller_authority='')
        response=self.post('/realizations',expected_revision=self.rev(),draft=pk,document=changed);self.assertEqual(response.status_code,201,response.content)
        saved=RealizationDocument.objects.get(pk=pk).data
        self.assertEqual({k:saved.get(k,'') for k in KEYS},EMPTY);self.assertFalse(Movement.objects.exists())
