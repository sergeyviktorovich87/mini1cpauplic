"""Synthetic legacy BIFF8 through existing 1C pending import parser and API.

No xlrd or Office runtime, external data, real workbook, or stored binary fixture.
"""
import struct
from uuid import uuid4
from django.test import SimpleTestCase, TestCase, override_settings
from .catalog_import_parser import parse, read, ParseError, PENDING_HEADERS, MAX_BYTES
from .strict_xls import OLE, FREE, END, FAT
from .test_catalog_source import sample, csv_bytes, xlsx_bytes, OPT, XOPT
from . import test_workspace_routes as fixture
from . import test_catalog_import as previous_import_tests
from .test_catalog_import import CAT, PART
from .models import CatalogSourceEntry, CatalogItem, Movement, Invoice, Operation, Membership, WorkspaceMembership

XLSOPT=dict(OPT,format='xls',encoding='',separator='')
p=lambda fmt,*args:struct.pack('<'+fmt,*args)
def rec(t,b=b''):return p('HH',t,len(b))+b
def bof(t):return rec(0x0809,p('HHHHII',0x600,t,0xdbb,0x7cc,0,6))
def u(s):return p('HB',len(s.encode('utf-16le'))//2,1)+s.encode('utf-16le')
HEAD=tuple(PENDING_HEADERS.values())
rows=[HEAD]+[tuple(r) for r in sample()]

def flat(rows=rows, *, globals_extra=b'', links_extra=b'', before_bounds=b'', sheet_extra=b'', visible=0, kind=0, duplicate=False, style='label', sstsplit=False, hiddenrow=False):
    g=bof(5)+rec(0x42,p('H',1200)); bsbody=p('IBBBB',0,visible,kind,1,0)+b'S'; bs=rec(0x85,bsbody)
    cells=[]; shared=[]; count=0
    for r,row in enumerate(rows):
        for c,v in enumerate(row):
            if v=='': cells.append(rec(0x0201,p('HHH',r,c,0)));continue
            if style=='sst':
                if v not in shared:shared.append(v)
                cells.append(rec(0xfd,p('HHHI',r,c,0,shared.index(v))));count+=1
            else:cells.append(rec(0x0204,p('HHH',r,c,0)+u(v)))
    if duplicate: cells.append(cells[0])
    sst=b''
    if style=='sst':
        vals=[u(s) for s in shared]; hdr=p('II',count,len(vals))
        payload=hdr+b''.join(vals)
        if sstsplit:
            # Split inside first string after 2 code units. Continue carries width marker.
            k=8+3+4;sst=rec(0xfc,payload[:k]);rest=b'\x01'+payload[k:]
            # More records split at string boundaries to stay <8224.
            # First record's continuation ends after complete first string and next 20.
            k2=1+len(vals[0])-7+sum(map(len,vals[1:21]));sst+=rec(0x3c,rest[:k2]);rest=rest[k2:]; vals=vals[21:]
            current=b''
            for v in vals:
                if len(current)+len(v)>8000:sst+=rec(0x3c,current);current=b''
                current+=v
            if current:sst+=rec(0x3c,current)
        else:
            # Record boundaries between strings.
            current=hdr; code=0xfc
            for v in vals:
                if len(current)+len(v)>8000:sst+=rec(code,current);current=b'';code=0x3c
                current+=v
            sst+=rec(code,current)
    end=rec(0xa); offset=len(g+before_bounds+bs+links_extra+sst+globals_extra+end);bs=rec(0x85,p('IBBBB',offset,visible,kind,1,0)+b'S')
    sh=bof(0x10)+rec(0x81,p('H',0))+rec(0x200,p('IIHHH',0,len(rows),0,4,0))
    if hiddenrow:sh+=rec(0x208,p('HHHHHHI',1,0,4,255,0,0,0x20))
    return g+before_bounds+bs+links_extra+sst+globals_extra+end+sh+b''.join(cells)+sheet_extra+end

def directory(name,typ,start,size,child=FREE,left=FREE,right=FREE):
    e=bytearray(128);n=(name+'\0').encode('utf-16le');e[:len(n)]=n;e[64:68]=p('HBB',len(n),typ,1);e[68:80]=p('III',left,right,child);e[116:128]=p('IQ',start,size);return bytes(e)

def ole(data, *, macro=False):
    data=data.ljust(max(4096,len(data)),b'\0');size=len(data);blocks=(size+511)//512;data=data.ljust(blocks*512,b'\0')
    n=2+blocks;assert n<128
    h=bytearray(512);h[:8]=OLE;h[24:34]=p('HHHHH',0x3e,3,0xfffe,9,6);h[40:76]=p('IIIIIIIII',0,1,1,0,4096,END,0,END,0);h[76:]=p('109I',0,*([FREE]*108))
    f=[FAT,END]+[i+1 for i in range(2,n-1)]+[END]+[FREE]*(128-n)
    d=directory('Root Entry',5,END,0,1)+directory('Workbook',2,2,size,right=2 if macro else FREE)
    if macro:d+=directory('_VBA_PROJECT_CUR',1,END,0)
    return bytes(h)+p('128I',*f)+d.ljust(512,b'\0')+data

def hidden_cols(hidden=1):
    return b''.join(rec(0x7d,p('HHHHHH',i,i,1024+i,0,int(i==hidden),0)) for i in range(4))

def xls_bytes(data=None, *, hidden=True, style='label', split=False, **kwargs):
    mapped=rows if data is None else [HEAD]+[tuple(r) for r in data]
    local=rec(0x1ae,p('HH',1,0x401))+rec(0x17,p('HHhh',1,0,0,0))
    local=kwargs.pop('links_extra',local)
    extra=kwargs.pop('sheet_extra',b'')+(hidden_cols() if hidden else b'')
    return ole(flat(rows=mapped,links_extra=local,sheet_extra=extra,style=style,sstsplit=split,**kwargs))

class XLSParserTests(SimpleTestCase):
    def test_exact_75_hidden_visible_and_cross_format(self):
        expected=parse(csv_bytes(sample()),OPT)
        self.assertEqual(expected,parse(xlsx_bytes(sample()),XOPT))
        for hidden in (True,False):
            for style,split in [('label',False),('sst',False),('sst',True)]:
                with self.subTest(hidden=hidden,style=style,split=split):
                    actual=parse(xls_bytes(hidden=hidden,style=style,split=split),XLSOPT)
                    self.assertEqual(actual,expected)
                    self.assertEqual(len(actual[1]),75)
                    self.assertTrue(all(r['status']=='ready_pending' for r in actual[1]))
                    self.assertEqual(sum(r['data']['unit']=='шт' for r in actual[1]),58)
                    self.assertEqual(sum(r['data']['unit']=='кг' for r in actual[1]),17)
                    self.assertTrue(all(r['data']['article']=='' and set(r['data'])=={'name','source_uuid','article','unit'} for r in actual[1]))
    def test_fixed_mapping_scope_and_no_permissive_fallback(self):
        raw=xls_bytes()
        for opts in (dict(CAT,format='xls',encoding='',separator=''),dict(PART,format='xls',encoding='',separator=''),
                     dict(XLSOPT,header=2),dict(XLSOPT,sheet=1),dict(XLSOPT,encoding='utf-8-sig'),
                     dict(XLSOPT,separator=';'),dict(XLSOPT,allow_hidden_1c_id=True),
                     dict(XLSOPT,mapping=dict(name=0,source_uuid=2,article=1,unit=3))):
            with self.assertRaises(ParseError):parse(raw,opts)
            with self.assertRaises(ParseError):list(read(raw,opts))
        for b in (csv_bytes(sample()),xlsx_bytes(sample()),b'not xls bytes'):
            with self.assertRaisesRegex(ParseError,'^import_xls_unsupported$'):parse(b,XLSOPT)
        for opts in (OPT,XOPT):
            with self.assertRaises(ParseError):parse(raw,opts)
        with self.assertRaisesRegex(ParseError,'^import_file_size$'):parse(bytes(MAX_BYTES+1),XLSOPT)
    def test_exact_header_order_count_and_canonical_uuid_all_profiles(self):
        for hidden in (True,False):
            extra=hidden_cols() if hidden else b''
            for wrong in (('Название',*HEAD[1:]),(HEAD[1],HEAD[0],HEAD[2],HEAD[3]),(HEAD[0]+' ',*HEAD[1:]),(HEAD[0],HEAD[1],HEAD[3],HEAD[2])):
                with self.assertRaisesRegex(ParseError,'^import_xls_unsupported$'):
                    parse(ole(flat(rows=[wrong,rows[1]],sheet_extra=extra)),XLSOPT)
            for empty in ([HEAD],[HEAD,('', '', '', '')]):
                with self.assertRaisesRegex(ParseError,'^import_xls_unsupported$'):parse(ole(flat(rows=empty,sheet_extra=extra)),XLSOPT)
            for invalid in ('','00000000-0000-0000-0000-000000000000','arbitrary hidden text','00000000-0000-0000-0000-00000000000A',' 00000000-0000-0000-0000-000000000001'):
                with self.assertRaisesRegex(ParseError,'^import_xls_unsupported$'):
                    parse(xls_bytes([['Synthetic name',invalid,'','шт']],hidden=hidden),XLSOPT)
        # A visible valid UUID remains auditable on an otherwise invalid row so
        # duplicate review still blocks a matching valid row, never auto-merges.
        valid=sample(1)[0];bad=['',valid[1],'','шт']
        self.assertEqual([x['status'] for x in parse(xls_bytes([valid,bad],hidden=False),XLSOPT)[1]],['duplicate_in_file','error'])
    def test_hidden_business_and_unsafe_records_generic_error(self):
        for b in (ole(flat(sheet_extra=hidden_cols(0))),ole(flat(sheet_extra=hidden_cols(2))),ole(flat(sheet_extra=hidden_cols(3))),
                  ole(flat(sheet_extra=hidden_cols(),hiddenrow=True)),ole(flat(),macro=True),
                  xls_bytes(sheet_extra=rec(0x06,b'\0'*20)),xls_bytes(sheet_extra=rec(0xe5,b'\0'*20)),
                  xls_bytes(links_extra=rec(0x1ae,p('HH',1,0x3a01))),xls_bytes(visible=1)):
            with self.assertRaisesRegex(ParseError,'^import_xls_unsupported$'):parse(b,XLSOPT)
    def test_duplicate_uuid_reported_not_collapsed(self):
        a,b=sample(2);actual=parse(xls_bytes([a,a,b]),XLSOPT)[1];self.assertEqual([v['status'] for v in actual],['duplicate_in_file','duplicate_in_file','ready_pending'])

@override_settings(WORKSPACES_ENABLED=True)
class PendingXLSAPITests(TestCase):
    @classmethod
    def setUpTestData(cls):fixture.WorkspaceRoutesTests.setUpTestData.__func__(cls)
    client_for=fixture.WorkspaceRoutesTests.client_for
    request=previous_import_tests.APITests.request
    go=previous_import_tests.APITests.go
    get=fixture.WorkspaceRoutesTests.get
    def assert_no_writes(self):
        self.assertFalse(CatalogSourceEntry.objects.exists());self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Operation.objects.exists());self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists());self.a.refresh_from_db();self.assertEqual(self.a.revision,0)
    def test_75_exact_realistic_hidden_profile_and_idempotency_cross_format(self):
        c=self.client_for(self.owner);raw=xls_bytes(style='sst',split=True);preview=self.go(c,self.owner,raw,XLSOPT)
        self.assertEqual(preview['counts'],{'ready_pending':75});self.assertEqual(preview['new_count'],75);self.assertEqual(preview['source_key'],XLSOPT['source_key'])
        self.assertEqual(sum(bool(x.get('duplicate_name')) for x in preview['rows']),4);self.assert_no_writes()
        key=uuid4();r=self.request(c,self.owner,raw,XLSOPT,stage='commit',preview=preview,key=key);self.assertEqual(r.status_code,201,r.content);self.assertEqual(r.json()['created'],75)
        repeated=self.request(c,self.owner,raw,XLSOPT,stage='commit',preview=preview,key=key);self.assertEqual(repeated.status_code,200);self.assertEqual(repeated.json(),r.json())
        self.assertEqual(CatalogSourceEntry.objects.count(),75)
        self.assertEqual(set(map(str,CatalogSourceEntry.objects.values_list('source_uuid',flat=True))),{row[1] for row in sample()})
        self.assertFalse(CatalogSourceEntry.objects.exclude(pending_price=None,pending_kind=None,catalog_item=None,source_article='',code='').exists())
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Invoice.objects.exists());self.assertFalse(Movement.objects.exists());self.assertEqual(Operation.objects.count(),1)
        self.assertEqual(set(Operation.objects.get().result),{'kind','created','counts','revision','source_key'})
        self.a.refresh_from_db();self.assertEqual(self.a.revision,1)
        for raw2,opts in ((xlsx_bytes(sample()),XOPT),(csv_bytes(sample()),OPT),(xls_bytes(hidden=False),XLSOPT)):
            p2=self.go(c,self.owner,raw2,opts);self.assertEqual(p2['counts'],{'unchanged_skip':75});self.assertEqual(p2['new_count'],0)
            self.assertEqual(self.request(c,self.owner,raw2,opts,stage='commit',preview=p2).status_code,400)
        result=self.get(c,f'orgs/{self.a.id}/catalog-import-pending').json();self.assertEqual(result['pending_count'],75);self.assertTrue(all(set(r['missing'])=={'kind','price'} for r in result['rows']))
        self.assertEqual(self.get(c,f'orgs/{self.a.id}/catalog?active=1').json()['count'],0)
        self.assertEqual(CatalogSourceEntry.objects.count(),75);self.assertEqual(Operation.objects.count(),1)
    def test_invalid_format_scope_generic_error_and_no_writes(self):
        c=self.client_for(self.owner);raw=xls_bytes()
        for opts in (dict(CAT,format='xls',encoding='',separator=''),dict(PART,format='xls',encoding='',separator=''),dict(XLSOPT,mapping=dict(name=0,source_uuid=2,article=1,unit=3)),dict(XLSOPT,allow_hidden_1c_id=True)):
            r=self.request(c,self.owner,raw,opts);self.assertEqual(r.status_code,400);self.assertEqual(r.json(),{'error':'import_options'})
        for invalid in (xls_bytes(sheet_extra=rec(0x06,b'\0'*20)),ole(flat(sheet_extra=hidden_cols(0))),ole(flat(rows=[('Иное',*HEAD[1:]),rows[1]])),xls_bytes([['Synthetic','not-uuid','','шт']],hidden=False),csv_bytes(sample())):
            r=self.request(c,self.owner,invalid,XLSOPT);self.assertEqual(r.status_code,400);self.assertEqual(r.json(),{'error':'import_xls_unsupported'})
        self.assertEqual(self.request(c,self.owner,bytes(MAX_BYTES+1),XLSOPT).status_code,413)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,actor=False).status_code,401)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,csrf=False).status_code,403)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,org=self.c).status_code,404)
        WorkspaceMembership.objects.create(workspace=self.w,user=self.staff,role='member',active=True)
        Membership.objects.create(organization=self.a,user=self.staff,role='editor')
        self.assertEqual(self.request(self.client_for(self.staff),self.staff,raw,XLSOPT).status_code,403)
        self.assert_no_writes()
    def test_xls_preview_commit_hash_bound_scope_and_revision(self):
        c=self.client_for(self.owner);raw=xls_bytes(sample(2));preview=self.go(c,self.owner,raw,XLSOPT);key=uuid4()
        changed=sample(2);changed[0][0]='Changed synthetic source name'
        self.assertEqual(self.request(c,self.owner,xls_bytes(changed),XLSOPT,stage='commit',preview=preview,key=key).status_code,409)
        self.assertEqual(self.request(c,self.owner,xlsx_bytes(sample(2)),XOPT,stage='commit',preview=preview,key=key).status_code,409)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,org=self.b,stage='commit',preview=preview,key=key).status_code,409)
        self.assertEqual(self.request(self.client_for(self.owner),self.owner,raw,XLSOPT,stage='commit',preview=preview,key=key).status_code,409)
        self.assert_no_writes();self.a.revision=1;self.a.save(update_fields=['revision'])
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,stage='commit',preview=preview,key=key).status_code,409)
        self.assertFalse(CatalogSourceEntry.objects.exists());self.assertFalse(Operation.objects.exists())
    def test_xls_source_uuid_scoped_independently_per_organization(self):
        c=self.client_for(self.owner);other=self.client_for(self.other);raw=xls_bytes(sample(1));source_id=sample(1)[0][1]
        for client,user,org in ((c,self.owner,self.a),(c,self.owner,self.b),(other,self.other,self.c)):
            review=self.go(client,user,raw,XLSOPT,org=org)
            self.assertEqual(review['counts'],{'ready_pending':1})
            self.assertEqual(self.request(client,user,raw,XLSOPT,org=org,stage='commit',preview=review).status_code,201)
            self.assertEqual(self.go(client,user,raw,XLSOPT,org=org)['counts'],{'unchanged_skip':1})
            self.assertEqual(CatalogSourceEntry.objects.filter(organization=org,source_uuid=source_id).count(),1)
        self.assertEqual(CatalogSourceEntry.objects.count(),3)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,org=self.c).status_code,404)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Movement.objects.exists());self.assertEqual(Operation.objects.count(),3)
    def test_duplicate_uuid_requires_skip_review_and_never_merged(self):
        c=self.client_for(self.owner);a,b=sample(2);raw=xls_bytes([a,a,b]);p1=self.go(c,self.owner,raw,XLSOPT)
        self.assertEqual(p1['counts'],{'duplicate_in_file':2,'ready_pending':1});self.assertEqual(p1['new_count'],1)
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,stage='commit',preview=p1).status_code,409);self.assert_no_writes()
        self.assertEqual(self.request(c,self.owner,raw,XLSOPT,stage='commit',preview=p1,skip='yes').status_code,201)
        self.assertEqual(str(CatalogSourceEntry.objects.get().source_uuid),b[1]);self.assertEqual(CatalogSourceEntry.objects.count(),1)
        self.assertFalse(CatalogItem.objects.exists());self.assertFalse(Movement.objects.exists())
