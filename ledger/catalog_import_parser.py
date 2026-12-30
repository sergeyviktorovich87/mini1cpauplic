"""Bounded, intentionally narrow CSV/OOXML/1C XLS reader; no formulas.
Normal visible tables and explicit mappings; exact legacy XLS profile scoped to
1C pending source identity only. No MXL, external targets, macros, or implicit
price/ID conversion.
"""
import csv
import io
import re
import stat
import struct
import zlib
import unicodedata
import zipfile
from collections import Counter
from decimal import Decimal
from uuid import UUID
from xml.etree import ElementTree as ET

MAX_BYTES = 2 * 1024 * 1024
MAX_EXPANDED = 8 * 1024 * 1024
MAX_ROWS = 1000
MAX_COLS = 48
MAX_CELLS = 24000
MAX_CELL = 512
FIELDS = {
    'catalog': {'name': 190, 'unit': 12, 'price': 0, 'code': 30, 'kind': 8, 'group': 0},
    'catalog_1c_pending': {'name': 190, 'source_uuid': 36, 'article': 30, 'unit': 12},
    'party': {'name': 150, 'inn': 12, 'kpp': 9, 'address': 190, 'phone': 50, 'email': 120, 'contract': 130, 'group': 0},
}
REQUIRED = {'catalog': {'name', 'unit', 'price', 'code', 'kind'}, 'party': {'name', 'inn'}, 'catalog_1c_pending': {'name', 'source_uuid', 'article', 'unit'}}
PENDING_HEADERS = {
    'name':'Наименование', 'source_uuid':'Уникальный идентификатор номенклатуры',
    'article':'Артикул', 'unit':'Единица измерения',
}
PENDING_KIND = 'catalog_1c_pending'
XLS_PENDING_MAPPING = {'name':0,'source_uuid':1,'article':2,'unit':3}
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'

class ParseError(ValueError):
    pass

def fail(code):
    raise ParseError(code)

def check_options(options):
    if type(options) is not dict:fail('import_options')
    kind=options.get('kind')
    option_keys={'kind','format','mapping','header','sheet','encoding','separator'}
    if kind==PENDING_KIND:option_keys|={'source_key','ambiguous_policy'}
    if set(options)!=option_keys:fail('import_options')
    if kind==PENDING_KIND:
        if type(options['source_key']) is not str or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}',options['source_key']):fail('import_source_key')
        if options['ambiguous_policy'] not in ('skip','create'):fail('import_ambiguous_policy')
    mapping=options['mapping']
    if type(kind) is not str or kind not in FIELDS or type(mapping) is not dict or not REQUIRED[kind] <= set(mapping) <= set(FIELDS[kind]):
        fail('import_mapping')
    if not all(type(v) is int and 0 <= v < MAX_COLS for v in mapping.values()) or len(set(mapping.values())) != len(mapping):
        fail('import_mapping')
    if type(options['header']) is not int or not 1 <= options['header'] <= 20:
        fail('import_header')
    if type(options['sheet']) is not int or not 0 <= options['sheet'] < 20:
        fail('import_sheet')
    if options['format']=='csv':
        if options['sheet']!=0 or options['encoding'] not in ('utf-8-sig','cp1251') or options['separator'] not in (';',',','\t'):
            fail('import_csv_settings')
    elif options['format']=='xlsx':
        if options['encoding']!='' or options['separator']!='':fail('import_xlsx_settings')
    elif options['format']=='xls':
        # Legacy XLS can never be selected for ordinary catalog or party data.
        if (kind!=PENDING_KIND or mapping!=XLS_PENDING_MAPPING or options['header']!=1
                or options['sheet']!=0 or options['encoding']!='' or options['separator']!=''):
            fail('import_xls_unsupported')
    else:fail('import_unsupported_format')
    return options

def tag(x):return '{'+NS+'}'+x

def excel_number(v):
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',v) or len(v)>32:fail('import_numeric_format')
    return v

def xml_bytes(data):
    # Reject UTF-16/32 and entity/DTD declarations before ElementTree sees them.
    s=data.decode('utf-8-sig',errors='strict')
    if '\x00' in s or '<!DOCTYPE' in s.upper() or '<!ENTITY' in s.upper():fail('import_xlsx_dtd')
    return ET.fromstring(s)

def unique_child(node,name,required=False):
    found=node.findall(tag(name))
    if len(found)>1 or (required and not found):fail('import_xlsx_structure')
    return found[0] if found else None

def text_node(node):
    # Simple and rich-text values, excluding phonetic annotations only.
    chunks=[];plain=0;rich=0
    for child in node:
        if child.tag==tag('t'):
            if len(child):fail('import_xlsx_structure')
            plain+=1;chunks.append(child.text or '')
        elif child.tag==tag('r'):
            rich+=1
            t=unique_child(child,'t',True)
            if len(t) or any(c.tag not in (tag('t'),tag('rPr')) for c in child) or len(child.findall(tag('rPr')))>1:fail('import_xlsx_structure')
            chunks.append(t.text or '')
        elif child.tag not in (tag('rPh'),tag('phoneticPr')):fail('import_xlsx_structure')
    if plain>1 or (plain and rich):fail('import_xlsx_structure')
    s=''.join(chunks)
    if len(s)>MAX_CELL:fail('import_cell_limit')
    return s

def only_sheet_file(target):
    path=target.lstrip('/') if target.startswith('/') else 'xl/'+target
    if not re.fullmatch(r'xl/worksheets/sheet[1-9][0-9]{0,2}\.xml',path):fail('import_xlsx_sheet_path')
    return path

def exact_zip_member(raw,z,f):
    """Verify actual compressed stream, not just attacker-controlled declared sizes.
    ZipExtFile.read(-1) may inflate a large DEFLATE block before truncation to
    declared file_size; even bounded read can accept a forged CRC of a prefix.
    Keep the local-header/name/overlap checks of ZipFile.open but do not read
    decompressed bytes via it. Inflate raw DEFLATE with at most declared+1.
    """
    if f.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):fail('import_xlsx_compression')
    if not (0<=f.header_offset<len(raw) and 0<=f.compress_size<=len(raw) and 0<=f.file_size<=MAX_EXPANDED):fail('import_xlsx_size')
    with z.open(f):pass # header/name/method/overlap checks; no decompression
    off=f.header_offset
    sig,version,flags,method,mtime,mdate,crc,compressed_size,size,n,e=struct.unpack_from('<4s5H3I2H',raw,off)
    if sig!=b'PK\x03\x04' or flags!=f.flag_bits or method!=f.compress_type:fail('import_xlsx_entry')
    expected=(f.CRC,f.compress_size,f.file_size)
    if flags&8:
        if any(v not in (0,x) for v,x in zip((crc,compressed_size,size),expected)):fail('import_xlsx_entry')
    elif (crc,compressed_size,size)!=expected:fail('import_xlsx_entry')
    start=off+30+n+e;end=start+f.compress_size
    if not off+30<=start<=end<=len(raw):fail('import_xlsx_size')
    if flags&8:
        # Ordinary 32-bit data descriptor, optionally with its signature. ZIP64
        # descriptors are outside this small-file import contract.
        pos=end+(4 if raw[end:end+4]==b'PK\x07\x08' else 0)
        if struct.unpack_from('<III',raw,pos)!=expected:fail('import_xlsx_entry')
    compressed=raw[start:end]
    if method==zipfile.ZIP_STORED:
        data=compressed
    else:
        inflater=zlib.decompressobj(-15)
        data=inflater.decompress(compressed,f.file_size+1)
        if not inflater.eof or inflater.unconsumed_tail or inflater.unused_data:fail('import_xlsx_size')
    if len(data)!=f.file_size or zlib.crc32(data)!=f.CRC:fail('import_xlsx_size')
    return data

def extract_xlsx(raw,sheet_index):
    try:
        if not raw.startswith(b'PK\x03\x04'):fail('import_xlsx_invalid')
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            infos=z.infolist()
            if len(infos)>128 or sum(f.file_size for f in infos)>MAX_EXPANDED:fail('import_xlsx_size')
            seen=set(); parsed={}; tags=0
            for f in infos:
                n=f.filename
                if n in seen or n.startswith('/') or '\\' in n or '..' in n.split('/') or f.flag_bits&1 or stat.S_ISLNK(f.external_attr>>16):fail('import_xlsx_entry')
                seen.add(n)
                if f.file_size>MAX_EXPANDED or (f.file_size>1024*1024 and f.file_size>200*max(f.compress_size,1)):fail('import_xlsx_ratio')
                if re.search(r'vba|activex|embedding|externallink|connection|\.bin$|macro',n,re.I):fail('import_xlsx_unsafe')
                if f.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):fail('import_xlsx_compression')
                if f.is_dir():
                    if f.file_size or f.compress_size:fail('import_xlsx_entry')
                    continue
                if not n.endswith(('.xml','.rels')):fail('import_xlsx_unsupported_part')
                xml=exact_zip_member(raw,z,f); n_tags=xml.count(b'<'); tags+=n_tags
                if n_tags>160000 or tags>250000:fail('import_xlsx_size')
                root=xml_bytes(xml)
                for node in root.iter():
                    if node.attrib.get('TargetMode','').lower()=='external' or any('macroenabled' in s.lower() for s in node.attrib.values()):fail('import_xlsx_unsafe')
                if n in ('xl/workbook.xml','xl/_rels/workbook.xml.rels','xl/sharedStrings.xml','xl/styles.xml','[Content_Types].xml') or re.fullmatch(r'xl/worksheets/sheet[1-9][0-9]{0,2}\.xml',n):parsed[n]=root
            types=parsed.get('[Content_Types].xml'); workbook=parsed.get('xl/workbook.xml'); rels=parsed.get('xl/_rels/workbook.xml.rels')
            if types is None or workbook is None or rels is None or workbook.tag!=tag('workbook') or rels.tag!='{'+PKG+'}Relationships':fail('import_xlsx_structure')
            if types.tag!='{http://schemas.openxmlformats.org/package/2006/content-types}Types':fail('import_xlsx_structure')
            type_matches=[n for n in types if n.attrib.get('PartName')=='/xl/workbook.xml']
            if len(type_matches)!=1 or type_matches[0].attrib.get('ContentType')!='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml':fail('import_xlsx_structure')
            sheets=unique_child(workbook,'sheets',True)
            if sheets is None or not 1<=len(sheets)<=20 or sheet_index>=len(sheets):fail('import_sheet')
            chosen=sheets[sheet_index]
            if chosen.tag!=tag('sheet') or chosen.attrib.get('state','visible')!='visible':fail('import_hidden_sheet')
            rid=chosen.attrib.get('{'+REL+'}id')
            if not rid:fail('import_xlsx_structure')
            matches=[n for n in rels if n.attrib.get('Id')==rid]
            if len(matches)!=1 or matches[0].attrib.get('Type')!=REL+'/worksheet':fail('import_xlsx_structure')
            root=parsed.get(only_sheet_file(matches[0].attrib.get('Target','')))
            if root is None or root.tag!=tag('worksheet'):fail('import_xlsx_structure')
            # Layout ambiguity requires a reviewed export; do not infer merged titles or hidden data.
            if root.find(tag('mergeCells')) is not None:fail('import_xlsx_merged_cells')
            cols=unique_child(root,'cols')
            if cols is not None and any(x.attrib.get('hidden','0') not in ('0','false') for x in cols):fail('import_xlsx_hidden_column')
            strings=parsed.get('xl/sharedStrings.xml')
            if strings is not None and (strings.tag!=tag('sst') or len(strings)>MAX_CELLS or any(n.tag!=tag('si') for n in strings)):fail('import_xlsx_strings')
            shared=[text_node(n) for n in strings] if strings is not None else []
            formats={}; style_ids=['General']
            styles=parsed.get('xl/styles.xml')
            if styles is not None:
                if styles.tag!=tag('styleSheet'):fail('import_xlsx_styles')
                custom=unique_child(styles,'numFmts'); xfs=unique_child(styles,'cellXfs')
                if custom is not None:
                    if len(custom)>512:fail('import_xlsx_styles')
                    for n in custom:
                        num=n.attrib['numFmtId'];fmt=n.attrib['formatCode']
                        if num in formats or len(fmt)>256:fail('import_xlsx_styles')
                        formats[num]=fmt
                if xfs is not None:
                    if len(xfs)>512:fail('import_xlsx_styles')
                    style_ids=[('disabled_format' if n.attrib.get('applyNumberFormat') in ('0','false') else formats.get(n.attrib.get('numFmtId','0'),'General' if n.attrib.get('numFmtId','0')=='0' else 'builtin:'+n.attrib['numFmtId'])) for n in xfs]
            data=unique_child(root,'sheetData',True)
            if data is None:fail('import_xlsx_structure')
            total_cells=0;last=0
            for row in data:
                if row.tag!=tag('row') or not re.fullmatch(r'[1-9][0-9]{0,3}',row.attrib.get('r','')):fail('import_xlsx_row')
                n=int(row.attrib['r'])
                if not last<n<=MAX_ROWS+20:fail('import_row_limit')
                if row.attrib.get('hidden','0') not in ('0','false'):fail('import_xlsx_hidden_row')
                last=n; values={}; last_col=-1
                for c in row:
                    if c.tag!=tag('c'):fail('import_xlsx_structure')
                    total_cells+=1
                    if total_cells>MAX_CELLS:fail('import_cell_limit')
                    coord=re.fullmatch(r'([A-Z]{1,2})([1-9][0-9]{0,3})',c.attrib.get('r',''))
                    if not coord or int(coord[2])!=n:fail('import_xlsx_cell')
                    col=0
                    for ch in coord[1]:col=26*col+ord(ch)-64
                    col-=1
                    if not last_col<col<MAX_COLS:fail('import_column_limit')
                    last_col=col
                    if c.find(tag('f')) is not None or c.attrib.get('t') in ('e','str'):fail('import_formula_or_error')
                    if any(ch.tag not in (tag('v'),tag('is')) for ch in c):fail('import_xlsx_structure')
                    typ=c.attrib.get('t','n');v=unique_child(c,'v');inline=unique_child(c,'is')
                    if v is not None and len(v):fail('import_xlsx_structure')
                    val=v.text if v is not None else ''
                    if typ=='inlineStr':
                        if inline is None or v is not None:fail('import_xlsx_cell')
                        values[col]=(text_node(inline),None)
                    elif inline is not None:fail('import_xlsx_cell')
                    elif typ=='s':
                        if not val or not re.fullmatch(r'[0-9]{1,5}',val) or int(val)>=len(shared):fail('import_xlsx_strings')
                        values[col]=(shared[int(val)],None)
                    elif typ=='n':
                        sid=c.attrib.get('s','0')
                        if not re.fullmatch(r'[0-9]{1,3}',sid) or int(sid)>=len(style_ids):fail('import_xlsx_styles')
                        # Keep exact lexical decimal value; never pass through float.
                        values[col]=(None if not val else excel_number(val),('number',style_ids[int(sid)]))
                    else:fail('import_xlsx_unsupported_cell')
                if values:yield n,[values.get(i,('',None)) for i in range(last_col+1)]
    except (zipfile.BadZipFile,OSError,struct.error,zlib.error,ET.ParseError,UnicodeError,KeyError,IndexError,NotImplementedError,RuntimeError,ValueError) as e:
        if isinstance(e,ParseError):raise
        fail('import_xlsx_invalid')

def extract_pending_xls(raw):
    """Read exact 1C-shaped legacy text table, never display hidden source ID
    as a business field. The hidden-ID opt-in is server-side, not client input.
    Validate the approved schema for both hidden and fully visible profiles.
    """
    from .strict_xls import parse as parse_xls, StrictXlsError
    try:
        rows=parse_xls(raw,allow_hidden_1c_id=True)
        if (not 2<=len(rows)<=MAX_ROWS+1 or any(len(row)!=4 for row in rows)
                or rows[0]!=list(PENDING_HEADERS.values())
                or not any(any(row) for row in rows[1:])):
            raise StrictXlsError('xls_profile')
        for row in rows[1:]:
            if any(row) and canonical_source_uuid(row[1])!=row[1]:
                raise StrictXlsError('xls_uuid')
    except (ValueError,TypeError,IndexError,struct.error,OverflowError):
        # Never pass internal parser exception data or raw worksheet content
        # outside this narrow adapter, through logs or through the error reply.
        raise ParseError('import_xls_unsupported') from None
    for idx,row in enumerate(rows,1):yield idx,[(v,None) for v in row]

def read(raw,options):
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:fail('import_file_size')
    if options['format']=='xlsx':yield from extract_xlsx(raw,options['sheet']);return
    if options['format']=='xls':
        check_options(options) # retain narrow format gate even on a direct reader call
        yield from extract_pending_xls(raw);return
    try:
        for idx,row in enumerate(csv.reader(io.StringIO(raw.decode(options['encoding']),newline=''),delimiter=options['separator'],strict=True),1):
            if idx>MAX_ROWS+20 or len(row)>MAX_COLS:fail('import_row_limit')
            if any(len(v)>MAX_CELL for v in row):fail('import_cell_limit')
            yield idx,[(v,None) for v in row]
    except (UnicodeError,csv.Error):fail('import_csv_invalid')

def scalar(cell,key):
    v,fmt=cell
    if v is None:return ''
    if fmt is not None:
        style=fmt[1]
        if key=='price':
            # General and explicit ordinary 0 / 0.00 styles only; dates, percent,
            # fractions/scientific/currency formats are not silently converted.
            if style not in ('General','builtin:1','builtin:2','0','0.00'):fail('price_format')
            return v
        if key=='group' and style=='General' and v in ('0','1'):return v
        if key in ('inn','kpp','code') and re.fullmatch(r'[0-9]+',v) and re.fullmatch(r'0{2,30}',style) and len(v)<=len(style) and len(v.lstrip('0'))<=15:return v.zfill(len(style))
        fail('identifier_needs_text_or_exact_zero_mask' if key in ('inn','kpp','code') else 'text_required')
    if not isinstance(v,str) or len(v)>MAX_CELL:fail('invalid_cell')
    if any(unicodedata.category(c) in ('Cc','Cf','Cs') for c in v):fail('control_character')
    if v.lstrip().startswith(('=','@','-','+')) and not (key=='phone' and re.fullmatch(r'\+[0-9 ()-]+',v.strip())):fail('formula_like_text')
    return v.strip()

def valid_inn(v):
    if not re.fullmatch(r'[0-9]{10}|[0-9]{12}',v) or not any(c!='0' for c in v):return False
    def chk(w):return sum(a*int(v[i]) for i,a in enumerate(w))%11%10==int(v[len(w)])
    return chk([2,4,10,3,5,9,4,6,8]) if len(v)==10 else chk([7,2,4,10,3,5,9,4,6,8]) and chk([3,7,2,4,10,3,5,9,4,6,8])

def canonical_source_uuid(v):
    # Strict 8-4-4-4-12 UUID text, including legacy 1C UUID versions; never coerce numbers.
    if type(v) is not str or not re.fullmatch(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}',v):fail('invalid_source_uuid')
    u=UUID(v)
    if u.int==0:fail('invalid_source_uuid')
    return str(u)

def identity(kind,v):
    if kind==PENDING_KIND:return ('source_uuid',canonical_source_uuid(v['source_uuid']))
    if kind=='catalog':return ('code',v['code']) if v['code'] else None
    if not v['inn']:return None
    return (v['inn'], '' if len(v['inn'])==12 else v['kpp'])

def parse(raw,options):
    opts=check_options(options);kind=opts['kind'];mapping=opts['mapping']
    results=[];header=None
    for n,row in read(raw,opts):
        if n<opts['header']:continue
        if n==opts['header']:
            if max(mapping.values())>=len(row):fail('import_mapping')
            header={k:scalar(row[j],k) for k,j in mapping.items()}
            if not all(header.values()) or len(set(v.casefold() for v in header.values()))!=len(header):fail('import_header')
            if kind==PENDING_KIND and header!=PENDING_HEADERS:fail('import_1c_header')
            continue
        if n>opts['header']+MAX_ROWS:fail('import_row_limit')
        if not any(v is not None and v!='' for v,_ in row):continue
        record={'row':n}
        try:
            if kind==PENDING_KIND:
                # Preserve a valid identity even if the remaining cells are bad.
                # A valid duplicate must not bypass an invalid row with that identity.
                j=mapping['source_uuid'];source_uuid=canonical_source_uuid(scalar(row[j] if j<len(row) else ('',None),'source_uuid'))
                record['key']=('source_uuid',source_uuid)
                v={k:scalar(row[j] if j<len(row) else ('',None),k) for k,j in mapping.items()}
                v['source_uuid']=source_uuid
                for k,lim in FIELDS[kind].items():
                    if len(v[k])>lim:fail('length_'+k)
                if not v['name']:fail('name_required')
                if not v['unit']:fail('unit_required')
                record.update(data=v,status='ready_pending')
                results.append(record);continue
            # Confirmed group wins without interpreting unrelated fields of a group.
            j=mapping.get('group');group=scalar(row[j] if j is not None and j<len(row) else ('',None),'group').casefold()
            if group in ('да','1','истина','группа','true'):results.append(dict(record,status='group_skipped'));continue
            # Preserve the identity of an otherwise invalid row, so a valid
            # row with the same key cannot slip through as the sole candidate.
            id_fields=('code',) if kind=='catalog' else ('inn','kpp')
            id_data={k:scalar(row[mapping[k]] if k in mapping and mapping[k]<len(row) else ('',None),k) for k in id_fields}
            if kind=='catalog':
                if id_data['code'] and len(id_data['code'])<=30:record['key']=identity(kind,id_data)
            elif valid_inn(id_data['inn']) and (not id_data['kpp'] or (len(id_data['inn'])==10 and re.fullmatch('[0-9]{9}',id_data['kpp']))):record['key']=identity(kind,id_data)
            if group not in ('','нет','0','ложь','элемент','false'):fail('unknown_group')
            v={k:scalar(row[j] if j<len(row) else ('',None),k) for k,j in mapping.items() if k!='group'}
            for k,lim in FIELDS[kind].items():
                if k!='group':v.setdefault(k,'')
                if k!='group' and lim and len(v[k])>lim:fail('length_'+k)
            if not v['name']:fail('name_required')
            if kind=='catalog':
                if not v['unit']:fail('unit_required')
                v['kind']={'товар':'goods','услуга':'service','goods':'goods','service':'service'}.get(v['kind'].casefold(),'')
                if not v['kind']:fail('kind_required')
                p=v['price'].replace('\u00a0',' ').replace('\u202f',' ')
                if not p:fail('price_missing')
                if not re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?: [0-9]{3})+)(?:[,.][0-9]{1,2})?',p) or len(p)>24:fail('price_invalid_or_ambiguous')
                money=int(Decimal(p.replace(' ','').replace(',','.'))*100)
                if not 0<=money<=999999999999:fail('price_range')
                v['price']=money
            else:
                if v['inn'] and not valid_inn(v['inn']):fail('invalid_inn')
                if v['kpp'] and (not re.fullmatch('[0-9]{9}',v['kpp']) or not v['inn']):fail('invalid_kpp')
                if len(v['inn'])==12 and v['kpp']:fail('ip_kpp')
            key=identity(kind,v);status='ready'
            if key is None or (kind=='party' and len(v['inn'])==10 and not v['kpp']):status='manual_identity_review'
            record.update(data=v,status=status,key=key)
        except ParseError as e:record.update(status='error',error=str(e))
        results.append(record)
    if header is None:fail('import_header')
    if len(results)>MAX_ROWS:fail('import_row_limit')
    counts=Counter(x['key'] for x in results if x.get('key') is not None)
    incomplete={r['key'][0] for r in results if kind=='party' and r.get('key') and len(r['key'][0])==10 and not r['key'][1]}
    for r in results:
        if r['status']=='error' or r.get('key') is None:continue
        if counts[r['key']]>1:r['status']='duplicate_in_file'
        elif r['status']=='ready' and kind=='party' and r['key'][0] in incomplete:r['status']='ambiguous_in_file'
    return header,results
