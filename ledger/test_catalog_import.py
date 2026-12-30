"""Synthetic directory import, live-style HTTP + strict parser regression tests."""
import io
import json
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED, ZIP_BZIP2, ZIP_LZMA
from django.test import TestCase, TransactionTestCase, SimpleTestCase, Client, override_settings
from django.contrib.sessions.backends.db import SessionStore
from django.db import close_old_connections
from . import test_workspace_routes as fixture
from .catalog_import_parser import parse, ParseError, MAX_BYTES
from .models import CatalogItem, Party, PartyDetails, Operation, Membership, WorkspaceMembership, Organization, Invoice, Movement

CAT = dict(kind='catalog',format='csv',mapping=dict(name=0,unit=1,price=2,code=3,kind=4,group=5),header=1,sheet=0,encoding='utf-8-sig',separator=';')
PART = dict(kind='party',format='csv',mapping=dict(name=0,inn=1,kpp=2,address=3,phone=4,email=5,contract=6,group=7),header=1,sheet=0,encoding='utf-8-sig',separator=';')
CH='Наименование;Ед.;Цена;Код;Тип;Группа\n'
PH='Наименование;ИНН;КПП;Адрес;Телефон;Email;Договор;Группа\n'
RAW=(CH+'Запчасть;шт.;1 234,50;0007;Товар;нет\nМонтаж;шт.;0;0008;Услуга;0\nРаздел;;;;;Группа\n').encode('utf-8-sig')
PRAW=(PH+'ООО Тест;7707083893;000000001;Тестовый адрес;;test@example.invalid;Тест;\nИП Тест;123456789047;;Тест;; ; ;\n').encode()

def workbook(rows,*,sheetstate='',prefix='',styles=None,shared=None,extra=None,relationships='',compression=ZIP_STORED,streamed=False):
    parts={
        '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>',
        'xl/workbook.xml':f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Тест" sheetId="1" r:id="rId1" {sheetstate}/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>{relationships}</Relationships>',
        'xl/worksheets/sheet1.xml':f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">{prefix}<sheetData>{rows}</sheetData></worksheet>',
    }
    if styles:parts['xl/styles.xml']=styles
    if shared:parts['xl/sharedStrings.xml']=shared
    parts.update(extra or {})
    class Nonseekable(io.BytesIO):
        def seek(self,*args):raise OSError('synthetic nonseekable output')
    b=Nonseekable() if streamed else io.BytesIO()
    with ZipFile(b,'w',compression=compression) as z:
        for k,v in parts.items():z.writestr(k,v)
    return b.getvalue()

def t(c,v):return f'<c r="{c}" t="inlineStr"><is><t>{v}</t></is></c>'
XHEAD='<row r="1">'+''.join(t(c+'1',v) for c,v in zip('ABCDEF',['Name','Unit','Price','Code','Kind','Group']))+'</row>'
XROW='<row r="2">'+t('A2','Тест')+t('B2','шт.')+'<c r="C2"><v>12.50</v></c><c r="D2" s="1"><v>7</v></c>'+t('E2','Товар')+'</row>'
XSTYLE='<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts><numFmt numFmtId="164" formatCode="0000"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="164"/></cellXfs></styleSheet>'
XOPT=dict(CAT,format='xlsx',encoding='',separator='')

class ParserTests(SimpleTestCase):
    def test_csv_locales_groups_and_integer_price(self):
        h,r=parse(RAW,CAT);self.assertEqual(h['code'],'Код');self.assertEqual([x['status'] for x in r],['ready','ready','group_skipped']);self.assertEqual((r[0]['data']['code'],r[0]['data']['price'],r[1]['data']['price']),('0007',123450,0))
        self.assertEqual(parse((CH+'Тест;шт.;0,23;001;Товар;\n').encode('cp1251'),dict(CAT,encoding='cp1251'))[1][0]['data']['price'],23)
    def test_errors_duplicates_and_missing_identity(self):
        rows=parse((CH+'А;шт.;1;1;Товар;\nБ;шт.;1;1;Товар;\nВ;шт.;;2;Товар;\nГ;шт.;0;;Товар;\nД;шт.;1.001;3;Услуга;\nЕ;шт.;=1+2;4;Товар;\n').encode(),CAT)[1]
        self.assertEqual([v['status'] for v in rows],['duplicate_in_file','duplicate_in_file','error','manual_identity_review','error','error'])
    def test_party_checksums_missing_kpp_ip_and_formula_phone(self):
        r=parse(PRAW,PART)[1];self.assertEqual([x['status'] for x in r],['ready','ready']);self.assertEqual(r[0]['data']['kpp'],'000000001')
        r=parse((PH+'A;7707083893;;;;;;\nB;0000000000;000000001;;;;;\nC;123456789047;000000001;;;;;\nD;;;;+7 (123) 456-78-90;;;\n').encode(),PART)[1]
        self.assertEqual([x['status'] for x in r],['manual_identity_review','error','error','manual_identity_review'])
    def test_explicit_header_mapping_and_duplicate_labels(self):
        self.assertEqual(parse(('Из отчёта\n'+CH+'А;шт.;1;001;Товар;\n').encode(),dict(CAT,header=2))[1][0]['row'],3)
        with self.assertRaises(ParseError):parse(RAW,dict(CAT,mapping=dict(name=0,unit=1,price=2,code=2,kind=4)))
        with self.assertRaises(ParseError):parse(RAW.replace('Ед.'.encode(),'Наименование'.encode()),CAT)
    def test_xlsx_exact_mask_decimal_and_shared_strings(self):
        self.assertEqual(parse(workbook(XHEAD+XROW,styles=XSTYLE),XOPT)[1][0]['data'],dict(name='Тест',unit='шт.',price=1250,code='0007',kind='goods'))
        row=XROW.replace(t('A2','Тест'),'<c r="A2" t="s"><v>0</v></c>')
        shared='<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><r><t>Те</t></r><r><t>ст</t></r></si></sst>'
        self.assertEqual(parse(workbook(XHEAD+row,styles=XSTYLE,shared=shared),XOPT)[1][0]['data']['name'],'Тест')
    def test_xlsx_general_numeric_identity_and_date_price_rejected(self):
        r=parse(workbook(XHEAD+XROW.replace('s="1"','s="0"'),styles=XSTYLE),XOPT)[1][0];self.assertEqual(r['error'],'identifier_needs_text_or_exact_zero_mask')
        r=parse(workbook(XHEAD+XROW.replace('r="C2"','r="C2" s="1"'),styles=XSTYLE),XOPT)[1][0];self.assertEqual(r['error'],'price_format')
    def test_xlsx_reject_formula_macro_hidden_ambiguous_and_external(self):
        for blob in [workbook(XHEAD+XROW.replace('<v>12.50','<f>1+2</f><v>12.50'),styles=XSTYLE),workbook(XHEAD+XROW,styles=XSTYLE,sheetstate='state="hidden"'),workbook(XHEAD+XROW,prefix='<mergeCells/>',styles=XSTYLE),workbook(XHEAD+XROW.replace('<row r="2">','<row r="2" hidden="1">'),styles=XSTYLE),workbook(XHEAD+XROW,extra={'xl/vbaProject.bin':b'fake'}),workbook(XHEAD+XROW,relationships='<Relationship Id="rId2" Type="x" Target="https://example.invalid/" TargetMode="External"/>'),workbook(XHEAD+XROW.replace('D2','XFD2'),styles=XSTYLE),workbook(XHEAD+XROW.replace('r="2"','r="999999"'),styles=XSTYLE),workbook(XHEAD+XROW,extra={'xl/unsafe.xml':'<!DOCTYPE foo [<!ENTITY x "a">]><foo>&x;</foo>'})]:
            with self.subTest(length=len(blob)),self.assertRaises(ParseError):parse(blob,XOPT)
    def test_size_row_and_cell_limits(self):
        for blob in [b'a'*(MAX_BYTES+1),(CH+'A;шт.;1;001;Товар;\n'*1021).encode(),(CH+'A'*513+';шт.;1;001;Товар;\n').encode()]:
            with self.assertRaises(ParseError):parse(blob,CAT)

@override_settings(WORKSPACES_ENABLED=True)
class APITests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.WorkspaceRoutesTests.setUpTestData.__func__(cls)
    client_for=fixture.WorkspaceRoutesTests.client_for
    def request(self,c,user,raw=RAW,opts=CAT,org=None,stage='preview',preview=None,key=None,skip='no',csrf=True,actor=True,extra=None):
        org=org or self.a
        h={'HTTP_ORIGIN':'https://testserver','HTTP_X_MINI_IMPORT_OPTIONS':json.dumps(opts,ensure_ascii=True)}
        if actor:h['HTTP_X_MINI_ACTOR']=str(user.pk)
        if csrf:h['HTTP_X_CSRFTOKEN']=c.cookies['csrftoken'].value
        if preview is not None:h.update(HTTP_X_MINI_IMPORT_PREVIEW=preview['preview_token'],HTTP_X_MINI_EXPECTED_REVISION=str(preview['revision']),HTTP_X_MINI_IMPORT_NEW_COUNT=str(preview['new_count']),HTTP_X_MINI_IMPORT_SKIP_CONFIRMED=skip,HTTP_IDEMPOTENCY_KEY=str(key or uuid4()))
        h.update(extra or {})
        return c.post(f'/api/v1/orgs/{org.pk}/directory-import/{stage}',raw,content_type='application/octet-stream',secure=True,**h)
    def go(self,c,user,raw=RAW,opts=CAT,org=None):
        r=self.request(c,user,raw,opts,org=org);self.assertEqual(r.status_code,200,r.content);return r.json()
    def test_preview_no_writes_commit_atomic_replay_and_new_preview(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner)
        self.assertEqual(p['new_count'],2);self.a.refresh_from_db();self.assertEqual(self.a.revision,0);self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists())
        key=uuid4();r=self.request(c,self.owner,stage='commit',preview=p,key=key);self.assertEqual(r.status_code,201,r.content);self.assertEqual(r.json()['created'],2)
        self.assertEqual(set(CatalogItem.objects.filter(organization=self.a).values_list('code','price','kind')),{('0007',123450,'goods'),('0008',0,'service')})
        r2=self.request(c,self.owner,stage='commit',preview=p,key=key);self.assertEqual(r2.status_code,200,r2.content);self.assertEqual(r.json(),r2.json());self.assertEqual(Operation.objects.count(),1)
        p2=self.go(c,self.owner);self.assertEqual(p2['counts'],{'group_skipped':1,'unchanged_skip':2});self.assertEqual(p2['new_count'],0)
        self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,1)
        self.assertEqual(set(Operation.objects.get().result),{'kind','created','counts','revision'})
    def test_conflicts_archive_and_incomplete_rows_require_explicit_skip(self):
        CatalogItem.objects.create(organization=self.a,name='Old',unit='шт.',price=1,code='0007',archived=True,kind='goods')
        raw=RAW+(('Новая;шт.;1;0009;Товар;\nБез кода;шт.;1;;Товар;\nОшибка;шт.;;0010;Товар;\n').encode())
        c=self.client_for(self.owner);p=self.go(c,self.owner,raw)
        self.assertEqual(p['counts'],{'archived_conflict':1,'error':1,'group_skipped':1,'manual_identity_review':1,'ready':2})
        r=self.request(c,self.owner,raw,stage='commit',preview=p);self.assertEqual(r.status_code,409,r.content);self.assertEqual(CatalogItem.objects.count(),1)
        self.assertEqual(self.request(c,self.owner,raw,stage='commit',preview=p,skip='yes').status_code,201)
        old=CatalogItem.objects.get(code='0007');self.assertTrue(old.archived);self.assertEqual((old.name,old.price),('Old',1));self.assertEqual(CatalogItem.objects.count(),3)
    def test_counterparty_stable_keys_no_foreign_access_and_conflict(self):
        c=self.client_for(self.owner);foreign=Party.objects.create(organization=self.c,name='Foreign')
        PartyDetails.objects.create(party=foreign,data=dict(name='Foreign',inn='7707083893',kpp='000000001',address='',phone='',email='',contract=''))
        p=self.go(c,self.owner,PRAW,PART);self.assertEqual(p['new_count'],2)
        self.assertEqual(self.request(c,self.owner,PRAW,PART,stage='commit',preview=p).status_code,201)
        self.assertEqual(Party.objects.filter(organization=self.a).count(),2);self.assertEqual(self.go(c,self.owner,PRAW,PART)['counts'],{'unchanged_skip':2})
        changed=PRAW.replace('ООО Тест'.encode(),'ООО Другое'.encode());p=self.go(c,self.owner,changed,PART);self.assertEqual(p['counts'],{'existing_conflict':1,'unchanged_skip':1})
        self.assertEqual(self.request(c,self.owner,PRAW,PART,org=self.c).status_code,404)
    def test_same_inn_different_kpp_allowed_but_incomplete_existing_needs_review(self):
        c=self.client_for(self.owner)
        existing=Party.objects.create(organization=self.a,name='A');PartyDetails.objects.create(party=existing,data=dict(name='A',inn='7707083893',kpp='000000002',address='',phone='',email='',contract=''))
        self.assertEqual(self.go(c,self.owner,PRAW,PART)['new_count'],2)
        existing.partydetails.data['kpp']='';existing.partydetails.save()
        p=self.go(c,self.owner,PRAW,PART);self.assertEqual(p['counts'],{'ambiguous_existing':1,'ready':1})
    def test_auth_csrf_roles_workspace_and_actor_required(self):
        c=self.client_for(self.owner);self.assertEqual(self.request(c,self.owner,csrf=False).status_code,403);self.assertEqual(self.request(c,self.owner,actor=False).status_code,401)
        for u in (self.other,self.platform,self.superuser):self.assertEqual(self.request(self.client_for(u),u).status_code,404)
        WorkspaceMembership.objects.create(workspace=self.w,user=self.staff,role='member',active=True)
        for role in ('viewer','editor','owner'):
            Membership.objects.update_or_create(organization=self.a,user=self.staff,defaults={'role':role});self.assertEqual(self.request(self.client_for(self.staff),self.staff).status_code,403)
    def test_preview_tamper_raw_options_actor_session_org_revision_skip_count_and_replay(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner);key=uuid4()
        for kw in [dict(raw=RAW.replace(b'0007',b'0009')),dict(extra={'HTTP_X_MINI_IMPORT_NEW_COUNT':'1'}),dict(extra={'HTTP_X_MINI_IMPORT_PREVIEW':p['preview_token']+'x'}),dict(org=self.b)]:
            self.assertEqual(self.request(c,self.owner,stage='commit',preview=p,key=key,**kw).status_code,409)
        c2=self.client_for(self.owner);self.assertEqual(self.request(c2,self.owner,stage='commit',preview=p,key=key).status_code,409)
        self.a.revision=1;self.a.save();self.assertEqual(self.request(c,self.owner,stage='commit',preview=p,key=key).status_code,409)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_untracked_existing_drift_rechecks_plan_and_never_overwrites(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner)
        CatalogItem.objects.create(organization=self.a,name='Externally created',unit='шт.',price=1,code='0007',kind='goods')
        self.assertEqual(self.request(c,self.owner,stage='commit',preview=p).status_code,409);self.assertEqual(CatalogItem.objects.count(),1)
    def test_revoke_membership_and_session_during_parse(self):
        from .catalog_import_parser import parse as real
        c=self.client_for(self.owner);key=c.session.session_key
        def revoke(*args):SessionStore(session_key=key).delete();return real(*args)
        with patch('ledger.catalog_import.parse',side_effect=revoke):self.assertEqual(self.request(c,self.owner).status_code,401)
        c=self.client_for(self.owner);p=self.go(c,self.owner)
        def revoke_member(*args):Membership.objects.filter(organization=self.a,user=self.owner).delete();return real(*args)
        with patch('ledger.catalog_import.parse',side_effect=revoke_member):self.assertEqual(self.request(c,self.owner,stage='commit',preview=p).status_code,404)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_service_failure_rolls_back_first_insert_revision_and_receipt(self):
        from .records import save_item as real
        from .finance import Reject
        c=self.client_for(self.owner);p=self.go(c,self.owner)
        def issue(org,data):
            if data['details']['code']=='0008':raise Reject('synthetic_fault',409)
            return real(org,data)
        with patch('ledger.catalog_import.save_item',side_effect=issue):self.assertEqual(self.request(c,self.owner,stage='commit',preview=p).status_code,409)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,0)
    def test_xlsx_http_and_request_media_size(self):
        c=self.client_for(self.owner);blob=workbook(XHEAD+XROW,styles=XSTYLE);p=self.go(c,self.owner,blob,XOPT)
        self.assertEqual(p['new_count'],1);self.assertEqual(self.request(c,self.owner,blob,XOPT,stage='commit',preview=p).status_code,201)
        self.assertEqual(CatalogItem.objects.get().code,'0007')
        self.assertEqual(self.request(c,self.owner,raw=b'a'*(MAX_BYTES+1)).status_code,413)
        self.assertEqual(self.request(c,self.owner,extra={'HTTP_CONTENT_ENCODING':'gzip'}).status_code,415)
    def test_expired_preview_and_changed_mapping_do_not_write(self):
        import time
        c=self.client_for(self.owner);p=self.go(c,self.owner)
        changed=dict(CAT,mapping=dict(CAT['mapping'],**{'kind':5,'group':4}))
        self.assertEqual(self.request(c,self.owner,opts=changed,stage='commit',preview=p).status_code,409)
        with patch('django.core.signing.time.time',return_value=time.time()+901):
            self.assertEqual(self.request(c,self.owner,stage='commit',preview=p).status_code,409)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_existing_financial_records_untouched(self):
        from datetime import date
        p=Party.objects.create(organization=self.a,name='Synthetic previous party')
        m=Movement.objects.create(party=p,kind='debit',date=date(2026,1,1),value=1234,contract='Synthetic contract',reference='Synthetic reference')
        before=Movement.objects.filter(id=m.id).values().get()
        c=self.client_for(self.owner);review=self.go(c,self.owner,PRAW,PART)
        self.assertEqual(self.request(c,self.owner,PRAW,PART,stage='commit',preview=review).status_code,201)
        self.assertEqual(Movement.objects.filter(id=m.id).values().get(),before);self.assertEqual(Movement.objects.count(),1)
        self.assertEqual(Party.objects.get(id=p.id).name,'Synthetic previous party')
    def test_same_idempotency_key_different_request_rejected(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner);key=uuid4()
        self.assertEqual(self.request(c,self.owner,stage='commit',preview=p,key=key).status_code,201)
        self.assertEqual(self.request(c,self.owner,stage='commit',preview=p,key=key,skip='yes').status_code,409)

class AdditionalParserTests(SimpleTestCase):
    def test_bad_row_identity_still_blocks_other_duplicate(self):
        rows=parse((CH+'A;шт.;1;0001;Товар;\nB;шт.;;0001;Товар;\n').encode(),CAT)[1]
        self.assertEqual([x['status'] for x in rows],['duplicate_in_file','error'])
        rows=parse((PH+'A;7707083893;;;;;;\nB;7707083893;000000001;;;;;\n').encode(),PART)[1]
        self.assertEqual([x['status'] for x in rows],['manual_identity_review','ambiguous_in_file'])
    def test_structural_ambiguity_never_uses_first_arbitrary_cell_value(self):
        for blob in [workbook(XHEAD+XROW.replace('<v>12.50</v>','<v>12.50</v><v>99</v>'),styles=XSTYLE),workbook(XHEAD+XROW.replace('<t>Тест</t>','<t>Тест</t><t>Другое</t>'),styles=XSTYLE),workbook(XHEAD+XROW,prefix='<sheetData/>',styles=XSTYLE)]:
            with self.assertRaises(ParseError):parse(blob,XOPT)
    def test_unsupported_zip_compression_and_corrupt_deflate_fail_closed(self):
        for method in (ZIP_BZIP2,ZIP_LZMA):
            with self.assertRaises(ParseError):parse(workbook(XHEAD+XROW,styles=XSTYLE,compression=method),XOPT)
        raw=bytearray(workbook(XHEAD+XROW,styles=XSTYLE,compression=ZIP_DEFLATED))
        with ZipFile(io.BytesIO(raw)) as z:
            info=z.infolist()[0];n,e=struct.unpack_from('<HH',raw,info.header_offset+26);at=info.header_offset+30+n+e
        raw[at]=(raw[at]&0xF8)|7 # Reserved DEFLATE block type; tiny input, no expansion attack.
        with self.assertRaises(ParseError):parse(bytes(raw),XOPT)
    def test_declared_size_and_crc_prefix_lie_is_not_accepted(self):
        prefix=b'<safe/>';member='xl/ignored.xml'
        raw=bytearray(workbook(XHEAD+XROW,styles=XSTYLE,compression=ZIP_DEFLATED,extra={member:prefix+b' '*128}))
        with ZipFile(io.BytesIO(raw)) as z:
            info=z.getinfo(member);central=z.start_dir
        crc=zlib.crc32(prefix);struct.pack_into('<I',raw,info.header_offset+14,crc);struct.pack_into('<I',raw,info.header_offset+22,len(prefix))
        while raw[central:central+4]==b'PK\x01\x02':
            n,e,c=struct.unpack_from('<HHH',raw,central+28)
            if raw[central+46:central+46+n].decode()==member:
                struct.pack_into('<I',raw,central+16,crc);struct.pack_into('<I',raw,central+24,len(prefix));break
            central+=46+n+e+c
        else:self.fail('synthetic member missing')
        with self.assertRaises(ParseError):parse(bytes(raw),XOPT)
    def test_bounded_deflate_and_zip_data_descriptors_normal_workbooks(self):
        for streamed in (False,True):
            blob=workbook(XHEAD+XROW,styles=XSTYLE,compression=ZIP_DEFLATED,streamed=streamed)
            with ZipFile(io.BytesIO(blob)) as z:self.assertEqual(bool(z.infolist()[0].flag_bits&8),streamed)
            self.assertEqual(parse(blob,XOPT)[1][0]['data']['price'],1250)
    def test_precision_in_numeric_code_not_inferred(self):
        blob=workbook(XHEAD+XROW.replace('<v>7</v>','<v>1234567890123456</v>'),styles=XSTYLE.replace('0000','00000000000000000000'))
        self.assertEqual(parse(blob,XOPT)[1][0]['error'],'identifier_needs_text_or_exact_zero_mask')

@override_settings(WORKSPACES_ENABLED=True)
class DirectoryImportConcurrencyTests(TransactionTestCase):
    def setUp(self):fixture.WorkspaceRoutesTests.setUpTestData.__func__(self)
    client_for=fixture.WorkspaceRoutesTests.client_for
    request=APITests.request
    go=APITests.go
    def parallel(self,callbacks):
        start=Barrier(len(callbacks))
        def run(fn):
            close_old_connections()
            try:start.wait(timeout=10);return fn()
            finally:close_old_connections()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:return [f.result(timeout=30) for f in [pool.submit(run,fn) for fn in callbacks]]
    def same_session_client(self,source):
        c=Client(enforce_csrf_checks=True);c.cookies=source.cookies.copy();return c
    def test_two_parallel_commit_different_keys_exactly_one_inserts(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner);c2=self.same_session_client(c)
        status=self.parallel([lambda:self.request(c,self.owner,stage='commit',preview=p,key=uuid4()).status_code,lambda:self.request(c2,self.owner,stage='commit',preview=p,key=uuid4()).status_code])
        self.assertEqual(sorted(status),[201,409]);self.assertEqual(CatalogItem.objects.count(),2);self.assertEqual(Operation.objects.count(),1)
    def test_two_parallel_commit_same_key_idempotent(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner);c2=self.same_session_client(c);key=uuid4()
        status=self.parallel([lambda:self.request(c,self.owner,stage='commit',preview=p,key=key).status_code,lambda:self.request(c2,self.owner,stage='commit',preview=p,key=key).status_code])
        self.assertEqual(sorted(status),[200,201]);self.assertEqual(CatalogItem.objects.count(),2);self.assertEqual(Operation.objects.count(),1)
    def test_parallel_manual_create_and_import_same_key(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner);c2=self.same_session_client(c)
        def manual():return c2.post(f'/api/v1/orgs/{self.a.pk}/catalog',{'expected_revision':0,'item':None,'details':dict(name='Manual',unit='шт.',price=1,code='0007',kind='goods')},content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c2.cookies['csrftoken'].value,HTTP_X_MINI_ACTOR=str(self.owner.pk),HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code
        status=self.parallel([lambda:self.request(c,self.owner,stage='commit',preview=p,key=uuid4()).status_code,manual]);self.assertEqual(sorted(status),[201,409]);self.assertEqual(CatalogItem.objects.filter(code='0007').count(),1);self.assertEqual(Operation.objects.count(),1)

@override_settings(WORKSPACES_ENABLED=False)
class LegacyOwnerTests(TestCase):
    request=APITests.request
    client_for=fixture.WorkspaceRoutesTests.client_for
    def test_legacy_owner_can_preview_and_commit(self):
        from django.contrib.auth import get_user_model
        user=get_user_model().objects.create_user(username='syntheticlegacy',password='synthetic-legacy-only-pw');self.a=Organization.objects.create(name='Synthetic')
        Membership.objects.create(organization=self.a,user=user,role='owner')
        c=self.client_for(user);r=self.request(c,user);self.assertEqual(r.status_code,200,r.content);r=self.request(c,user,stage='commit',preview=r.json());self.assertEqual(r.status_code,201,r.content);self.assertEqual(CatalogItem.objects.count(),2)

@override_settings(WORKSPACES_ENABLED=True)
class OptimizedBuyerTests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.WorkspaceRoutesTests.setUpTestData.__func__(cls)
    client_for=fixture.WorkspaceRoutesTests.client_for
    request=APITests.request
    go=APITests.go
    def parsed(self):return [r['data'] for r in parse(PRAW,PART)[1]]
    def test_independent_batched_duplicate_guard_matches_exact_manual_identity(self):
        from .catalog_import import append_confirmed_buyers
        from .finance import Reject
        parsed=self.parsed();p=Party.objects.create(organization=self.a,name='Synthetic prior')
        PartyDetails.objects.create(party=p,data=parsed[0])
        with self.assertRaises(Reject) as e:append_confirmed_buyers(self.a,parsed)
        self.assertEqual(e.exception.error,'duplicate_buyer');self.assertEqual(Party.objects.count(),1)
        # Same INN, different KPP from both prior and another candidate, is valid.
        different=dict(parsed[0],name='Synthetic other branch',kpp='000000002')
        append_confirmed_buyers(self.a,[different,parsed[1]])
        self.assertEqual(Party.objects.count(),3)
    def test_direct_helper_rejects_duplicate_and_invalid_incomplete_key_without_writes(self):
        from .catalog_import import append_confirmed_buyers
        from .finance import Reject
        parsed=self.parsed()
        for rows,reason in [([parsed[0],parsed[0]],'duplicate_buyer'),([dict(parsed[0],kpp='')],'import_invalid_identity')]:
            with self.assertRaises(Reject) as e:append_confirmed_buyers(self.a,rows)
            self.assertEqual(e.exception.error,reason)
        self.assertFalse(Party.objects.exists())
    def test_direct_helper_rejects_ambiguous_malformed_existing_branches(self):
        from .catalog_import import append_confirmed_buyers
        from .finance import Reject
        parsed=self.parsed();p=Party.objects.create(organization=self.a,name='Synthetic malformed')
        detail=PartyDetails.objects.create(party=p,data=dict(parsed[0],kpp=''))
        for malformed,new in [(dict(parsed[0],kpp=''),parsed[0]),(dict(parsed[0],kpp=['bad']),parsed[0]),(dict(parsed[1],kpp='000000001'),parsed[1])]:
            detail.data=malformed;detail.save()
            with self.assertRaises(Reject) as e:append_confirmed_buyers(self.a,[new])
            self.assertEqual(e.exception.error,'import_invalid_existing_identity');self.assertEqual(Party.objects.count(),1)
    def test_service_failure_in_optimized_party_batch_rolls_back_first_record(self):
        from .records import _insert_new_buyer as real
        from .finance import Reject
        c=self.client_for(self.owner);p=self.go(c,self.owner,PRAW,PART)
        def fail_second(org,d):
            if d['inn']=='123456789047':raise Reject('synthetic_fault',409)
            return real(org,d)
        with patch('ledger.catalog_import._insert_new_buyer',side_effect=fail_second):r=self.request(c,self.owner,PRAW,PART,stage='commit',preview=p)
        self.assertEqual(r.status_code,409,r.content);self.assertFalse(Party.objects.exists());self.assertFalse(PartyDetails.objects.exists());self.assertFalse(Operation.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,0)

@override_settings(WORKSPACES_ENABLED=True)
class OptimizedBuyerConcurrencyTests(TransactionTestCase):
    def setUp(self):fixture.WorkspaceRoutesTests.setUpTestData.__func__(self)
    client_for=fixture.WorkspaceRoutesTests.client_for
    request=APITests.request
    go=APITests.go
    parallel=DirectoryImportConcurrencyTests.parallel
    same_session_client=DirectoryImportConcurrencyTests.same_session_client
    def test_optimized_import_and_manual_buyer_same_key_race(self):
        c=self.client_for(self.owner);p=self.go(c,self.owner,PRAW,PART);c2=self.same_session_client(c);d=parse(PRAW,PART)[1][0]['data']
        def manual():return c2.post(f'/api/v1/orgs/{self.a.pk}/buyers',{'expected_revision':0,'party':None,'details':d},content_type='application/json',secure=True,HTTP_ORIGIN='https://testserver',HTTP_X_CSRFTOKEN=c2.cookies['csrftoken'].value,HTTP_X_MINI_ACTOR=str(self.owner.pk),HTTP_IDEMPOTENCY_KEY=str(uuid4())).status_code
        status=self.parallel([lambda:self.request(c,self.owner,PRAW,PART,stage='commit',preview=p,key=uuid4()).status_code,manual]);self.assertEqual(sorted(status),[201,409]);self.assertEqual(PartyDetails.objects.filter(party__organization=self.a,data__inn=d['inn'],data__kpp=d['kpp']).count(),1);self.assertEqual(Operation.objects.count(),1)
    def test_optimized_party_exact_parallel_retry_and_no_unlocked_append(self):
        from .catalog_import import append_confirmed_buyers
        from .finance import Reject
        with self.assertRaises(Reject) as e:append_confirmed_buyers(self.a,[parse(PRAW,PART)[1][0]['data']])
        self.assertEqual(e.exception.error,'import_write_lock_required');self.assertFalse(Party.objects.exists())
        c=self.client_for(self.owner);p=self.go(c,self.owner,PRAW,PART);c2=self.same_session_client(c);key=uuid4()
        status=self.parallel([lambda:self.request(c,self.owner,PRAW,PART,stage='commit',preview=p,key=key).status_code,lambda:self.request(c2,self.owner,PRAW,PART,stage='commit',preview=p,key=key).status_code]);self.assertEqual(sorted(status),[200,201]);self.assertEqual(Party.objects.count(),2);self.assertEqual(Operation.objects.count(),1)
