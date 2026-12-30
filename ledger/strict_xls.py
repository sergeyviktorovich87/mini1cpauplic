"""Prototype: strict text-table subset of CFB v3 / BIFF8. No Office, xlrd or IO.
MS-CFB Header/DirEntry/Sector Types; MS-XLS BoundSheet8, SST, LabelSst.
Not a general Excel parser; reject unsupported records/profile. No evaluation.
"""
from struct import unpack_from
import unicodedata
from uuid import UUID

MAX_BYTES = 2*1024*1024
MAX_ROWS = 1020
MAX_COLS = 48
MAX_CELLS = 24000
MAX_TEXT = 512
FREE, END, FAT = 0xffffffff,0xfffffffe,0xfffffffd
OLE = bytes.fromhex('d0cf11e0a1b11ae1')
ONE_C_HEADERS=('Наименование','Уникальный идентификатор номенклатуры','Артикул','Единица измерения')
META = {'\x05SummaryInformation','\x05DocumentSummaryInformation'}

class StrictXlsError(ValueError):
    pass

def require(ok, why):
    if not ok: raise StrictXlsError(why)

def u16(b,i): return unpack_from('<H',b,i)[0]
def u32(b,i): return unpack_from('<I',b,i)[0]
def u64(b,i): return unpack_from('<Q',b,i)[0]

def workbook(raw):
    """Strictly extract the only Workbook stream. Nothing from OLE is executed."""
    require(type(raw) is bytes and 1536<=len(raw)<=MAX_BYTES and len(raw)%512==0, 'cfb_size')
    require(raw[:8]==OLE and raw[8:24]==bytes(16), 'cfb_magic')
    require(u16(raw,26)==3 and u16(raw,28)==0xfffe and u16(raw,30)==9 and u16(raw,32)==6 and raw[34:40]==bytes(6) and u32(raw,40)==0 and u32(raw,56)==4096, 'cfb_profile')
    require(u32(raw,68)==END and u32(raw,72)==0,'cfb_difat_unsupported')
    n=len(raw)//512-1; used=set()
    def sector(i):
        require(0<=i<n,'cfb_sector');return raw[512*(i+1):512*(i+2)]
    def occupy(i):
        require(0<=i<n and i not in used,'cfb_chain_overlap_or_cycle'); used.add(i)
    nf=u32(raw,44); require(1<=nf<=33,'cfb_fat_count')
    ids=[u32(raw,76+i*4) for i in range(109)]
    require(all(i==FREE for i in ids[nf:]),'cfb_difat_padding')
    fat=[]
    for i in ids[:nf]:
        occupy(i);fat.extend(unpack_from('<128I',sector(i)))
    require(len(fat)>=n and all(v==FREE for v in fat[n:]),'cfb_fat_size')
    require(all(fat[i]==FAT for i in ids[:nf]),'cfb_fat_type')
    def chain(start, count=None):
        out=[]; i=start
        while i!=END:
            require(len(out)<n and (count is None or len(out)<count),'cfb_chain_length')
            occupy(i);out.append(sector(i)); i=fat[i]
        require(count is None or len(out)==count,'cfb_chain_length')
        return b''.join(out)
    d=chain(u32(raw,48));require(128<=len(d)<=8192,'cfb_directory_size')
    entries={}
    for i in range(0,len(d),128):
        e=d[i:i+128]; did=i//128; typ=e[66]
        if typ==0: continue
        require(typ in (2,5) and (did==0)==(typ==5),'cfb_storage_unsupported')
        sz=u16(e,64);require(2<=sz<=64 and sz%2==0 and e[sz-2:sz]==b'\0\0','cfb_name')
        try: name=e[:sz-2].decode('utf-16le')
        except UnicodeError: raise StrictXlsError('cfb_name') from None
        require('\0' not in name and e[67] in (0,1) and u64(e,120)<=MAX_BYTES,'cfb_entry')
        require(name in (META|{'Workbook','Root Entry'}),'cfb_stream_unsupported')
        require(name not in [v[0] for v in entries.values()],'cfb_duplicate_entry')
        entries[did]=(name,typ,u32(e,68),u32(e,72),u32(e,76),u32(e,116),u64(e,120))
    require(0 in entries and entries[0][:2]==('Root Entry',5),'cfb_root')
    root=entries[0]; require(root[2]==root[3]==FREE,'cfb_root_sibling')
    reached=set(); stack=[root[4]]
    while stack:
        i=stack.pop()
        if i==FREE:continue
        require(i in entries and i!=0 and i not in reached,'cfb_tree')
        reached.add(i); item=entries[i];require(item[1]==2 and item[4]==FREE and item[0]!='Root Entry','cfb_tree')
        stack.extend(item[2:4])
    require(reached==set(entries)-{0},'cfb_orphan_directory')
    mini_count=u32(raw,64);mini_start=u32(raw,60); mini_size=root[6]
    require(mini_size%64==0,'cfb_mini_size')
    if mini_size:
        require(0<mini_count<=n,'cfb_mini_count'); mini=chain(root[5],(mini_size+511)//512)[:mini_size]
        mf=chain(mini_start,mini_count); mf=list(unpack_from('<%dI'%(len(mf)//4),mf)); mn=mini_size//64
        require(len(mf)>=mn and all(v==FREE for v in mf[mn:]),'cfb_minifat_size')
    else:
        require(mini_count==0 and mini_start==END and root[5] in (END,FREE),'cfb_no_mini');mini=b'';mf=[];mn=0
    m_used=set(); stream=None
    for i in reached:
        name,_,_,_,_,start,size=entries[i]
        require(size>0,'cfb_empty_stream')
        if size<4096:
            chunks=[]; p=start; count=(size+63)//64
            while p!=END:
                require(0<=p<mn and p not in m_used and len(chunks)<count,'cfb_mini_chain')
                m_used.add(p);chunks.append(mini[p*64:(p+1)*64]);p=mf[p]
            require(len(chunks)==count,'cfb_mini_chain_length'); data=b''.join(chunks)[:size]
        else:
            data=chain(start,(size+511)//512)[:size]
        if name=='Workbook': stream=data
    require(stream is not None,'cfb_workbook_missing')
    require(all(i in used or fat[i]==FREE for i in range(n)),'cfb_orphan_sector')
    require(all(i in m_used or mf[i]==FREE for i in range(mn)),'cfb_orphan_mini_sector')
    return stream

# Strict inert metadata record allowlists. No name/link/objects, formulas, drawings,
# macro, DDE/OLE, filepass, chart, rich text, autofilter, custom view, or future records.
GLOBAL_META={0x0042,0x003d,0x0022,0x00e0,0x0031,0x041e,0x0293,0x0092,0x0019,0x0012,0x0013,0x01b7,0x01bc,0x000d,0x000c,0x000e,0x0011,0x005f,0x0085,0x00c1,0x00e2,0x0160,0x0161,0x013d,0x008c,0x005c,0x0040,0x008d,0x00da,0x009c}
SHEET_META={0x0200,0x0208,0x007d,0x0081,0x023e,0x000d,0x000c,0x000f,0x0011,0x0010,0x005f,0x002a,0x002b,0x0082,0x0084,0x0083,0x0026,0x0027,0x0028,0x0029,0x00a1,0x00d7,0x020b,0x0014,0x0015,0x0012,0x0013,0x001d,0x0041,0x00a0,0x0236,0x0080,0x001b,0x001a,0x0087}
# Disallow all external-link consumers and supporting records except the
# exact inert local SupBook/ExternSheet pair checked in global parse.
# ExtSST is checked against the literal scan, never dereferenced.
FORBIDDEN={0x0006,0x0206,0x0406,0x0221,0x04bc,0x0021,0x0236,0x00bc,0x0207,0x0007,0x0018,0x0218,0x0023,0x0059,0x005a,0x005b,0x002f,0x005d,0x00ec,0x00eb,0x01b6,0x01b8,0x00e5,0x009d,0x009e,0x009f,0x008b,0x01ba,0x01b0,0x01b1,0x00dc}

def records(buf):
    p=0; out=[]
    while p<len(buf):
        # Excel may zero-pad Workbook stream after final EOF only.
        if out and out[-1][1]==0x000a and not any(buf[p:]): break
        require(p+4<=len(buf),'biff_truncated_header'); t,l=unpack_from('<HH',buf,p)
        require(l<=8224 and p+4+l<=len(buf),'biff_record_size'); require(len(out)<MAX_CELLS*3,'biff_record_count')
        require(t not in FORBIDDEN,'biff_forbidden_record')
        out.append((p,t,buf[p+4:p+4+l])); p+=4+l
    return out

def string_value(b, n, wide):
    require(n<=MAX_TEXT and len(b)==n*(2 if wide else 1),'biff_string_size')
    try: s=b.decode('utf-16le' if wide else 'latin1')
    except UnicodeError: raise StrictXlsError('biff_unicode') from None
    require(not any(unicodedata.category(c) in ('Cc','Cf','Cs') for c in s),'biff_text_control')
    return s

class Chunks:
    def __init__(self, chunks): self.chunks=chunks;self.i=0;self.p=0
    def rem(self):return len(self.chunks[self.i])-self.p
    def step(self):
        require(self.rem()==0 and self.i+1<len(self.chunks),'biff_sst_truncated');self.i+=1;self.p=0
    def take(self,n):
        if self.rem()==0 and n: self.step()
        require(self.rem()>=n,'biff_sst_header_split_unsupported')
        v=self.chunks[self.i][self.p:self.p+n];self.p+=n;return v
    def string(self):
        h=self.take(3);n=u16(h,0);wide=h[2];require(n<=MAX_TEXT and wide in (0,1),'biff_sst_string_profile')
        # Decode UTF-16 code units together, allowing a surrogate pair across records.
        units=bytearray(); left=n
        while left:
            if not self.rem():
                self.step(); wide=self.take(1)[0];require(wide in (0,1),'biff_sst_continue_flag')
            width=1+wide;require(self.rem()%width==0 or self.rem()>=left*width,'biff_sst_partial_char')
            k=min(left,self.rem()//width);require(k>0,'biff_sst_partial_char'); b=self.take(k*width)
            units.extend(b if wide else b''.join(bytes([x,0]) for x in b));left-=k
        return string_value(bytes(units),n,True)
    def done(self):return self.i==len(self.chunks)-1 and self.rem()==0

def parse(raw, *, allow_hidden_1c_id=False):
    """Return literal rows. Hidden-ID exemption is explicit and exporter-specific.

    Callers must reserve the hidden column for source identity, not display it
    as a business field. The default continues to reject all hidden columns.
    """
    require(type(allow_hidden_1c_id) is bool,'biff_hidden_policy')
    b=workbook(raw); rr=records(b); require(bool(rr),'biff_empty')
    def bof(r, typ): return r[1]==0x0809 and len(r[2])==16 and u16(r[2],0)==0x0600 and u16(r[2],2)==typ
    require(bof(rr[0],5),'biff_globals_bof'); g_end=next((i for i,r in enumerate(rr) if r[1]==0x000a),-1)
    require(g_end>0 and rr[g_end][2]==b'' and g_end+1<len(rr),'biff_global_eof')
    require(bof(rr[g_end+1],0x0010),'biff_sheet_bof')
    require(rr[-1][1]==0x000a and rr[-1][2]==b'','biff_sheet_eof')
    bounds=[];sst=[];sst_starts=[];total=0;seen_sst=False;seen_extsst=False; seen_self_link=False; i=1
    while i<g_end:
        _,t,p=rr[i]
        if t==0x0085:
            require(len(p)>=8 and p[4]==0 and p[5]==0 and 1<=p[6]<=31 and p[7] in (0,1),'biff_boundsheet_profile')
            string_value(p[8:],p[6],bool(p[7]));bounds.append(u32(p,0))
        elif t==0x01ae:
            # MS-XLS SupBook 2.4.271: cch=0x0401 is self-referencing and
            # neither virtPath nor rgst exists. ctab is undefined in the spec;
            # deliberately constrain this narrow exporter profile to value 1.
            # Globals ABNF puts the pair after BoundSheet8. XTI (2.5.344)
            # indices 0/0/0 refer to this sole visible ordinary worksheet.
            # No link consumer is allowed and no reference is ever resolved.
            require(not seen_self_link and not seen_sst and len(bounds)==1 and p==b'\x01\x00\x01\x04'
                    and i+1<g_end and rr[i+1][1]==0x0017
                    and rr[i+1][2]==b'\x01\x00'+bytes(6),'biff_self_link_profile')
            seen_self_link=True;i+=1
        elif t==0x0017:
            # Only consumed through the exact preceding SupBook branch above.
            require(False,'biff_self_link_profile')
        elif t==0x00fc:
            require(not seen_sst and len(p)>=8,'biff_sst_duplicate');seen_sst=True;total=u32(p,0);unique=u32(p,4)
            require(0<=unique<=total<=MAX_CELLS,'biff_sst_count'); chunks=[p[8:]]; starts=[(rr[i][0],12)]
            while i+1<g_end and rr[i+1][1]==0x003c:
                i+=1;require(len(rr[i][2])>0,'biff_empty_continue');chunks.append(rr[i][2]); starts.append((rr[i][0],4))
            ch=Chunks(chunks)
            for _ in range(unique):
                if ch.rem()==0:ch.step()
                base,prefix=starts[ch.i]; rel=prefix+ch.p;sst_starts.append((base+rel,rel));sst.append(ch.string())
            require(ch.done() and len(set(sst))==unique,'biff_sst_end')
        elif t==0x00ff:
            require(seen_sst and not seen_extsst and len(p)>=2, 'biff_extsst_profile');seen_extsst=True
            dsst=u16(p,0);require(dsst==max(len(sst)//128+1,8),'biff_extsst_profile')
            expected=sst_starts[::dsst];require(len(p)==2+8*len(expected),'biff_extsst_profile')
            for j,(absolute,relative) in enumerate(expected):
                require(unpack_from('<IHH',p,2+8*j)==(absolute,relative,0),'biff_extsst_pointer')
        else: require(t in GLOBAL_META,'biff_global_record_unsupported')
        i+=1
    require(bounds==[rr[g_end+1][0]],'biff_single_visible_sheet')
    cells={}; rowmeta=set(); colmeta=set(); col_records=[]; hidden_id=False; bounds_dim=None; wsbool=False; refs=[]; default_row=False; default_col=False; standard_col=False
    def put(r,c,value):
        require(0<=r<MAX_ROWS and 0<=c<MAX_COLS and (r,c) not in cells and len(cells)<MAX_CELLS,'biff_cell_bound_duplicate')
        require(not value.lstrip().startswith(('=','@','+','-')),'biff_formula_like_text');cells[(r,c)]=value
    for _,t,p in rr[g_end+2:-1]:
        if t==0x00fd:
            require(len(p)==10 and seen_sst,'biff_labelsst');ix=u32(p,6);require(ix<len(sst),'biff_sst_index');refs.append(ix);put(u16(p,0),u16(p,2),sst[ix])
        elif t==0x0204:
            require(len(p)>=9 and p[8] in (0,1),'biff_label');put(u16(p,0),u16(p,2),string_value(p[9:],u16(p,6),bool(p[8])))
        elif t==0x0201:
            require(len(p)==6,'biff_blank');put(u16(p,0),u16(p,2),'')
        elif t==0x00be:
            require(len(p)>=8 and len(p)%2==0,'biff_mulblank');r=u16(p,0);a=u16(p,2);z=u16(p,len(p)-2);require(a<=z<MAX_COLS and len(p)==6+2*(z-a+1),'biff_mulblank_range')
            for c in range(a,z+1):put(r,c,'')
        elif t==0x0200:
            require(bounds_dim is None and len(p)==14,'biff_dimension');a,z,c,d=unpack_from('<IIHH',p);require(0<=a<z<=MAX_ROWS and 0<=c<d<=MAX_COLS,'biff_dimension_bound');bounds_dim=(a,z,c,d)
        elif t==0x0208:
            require(len(p)==16,'biff_row');r,a,z,h=unpack_from('<HHHH',p);flags=u32(p,12)
            require(r<MAX_ROWS and r not in rowmeta and a<=z<=MAX_COLS and not flags&0x37 and h&0x7fff != 0,'biff_hidden_or_grouped_row');rowmeta.add(r)
        elif t==0x007d:
            require(len(p)==12,'biff_colinfo');a,z,w=unpack_from('<HHH',p);flags=u16(p,8)
            reserved=u16(p,10)
            require(a<=z<MAX_COLS and w>0 and not any(c in colmeta for c in range(a,z+1)),'biff_hidden_or_grouped_col')
            if flags&1:
                # MS-XLS ColInfo fHidden bit; only the author-approved source ID
                # column is exempt from rejection, and only after full schema and
                # row verification before *any* data leave this parser.
                require(allow_hidden_1c_id and not hidden_id and a==z==1 and flags==1 and reserved==0,'biff_hidden_or_grouped_col')
                hidden_id=True
            else:
                require(not flags&0x1701,'biff_hidden_or_grouped_col')
            col_records.append((a,z,flags,reserved));colmeta.update(range(a,z+1))
        elif t==0x0225:
            require(not default_row and len(p)==4 and not u16(p,0)&0xfff2 and 1<=u16(p,2)<=8179,'biff_default_hidden_row'); default_row=True
        elif t==0x0055:
            require(not default_col and len(p)==2 and 1<=u16(p,0)<=255,'biff_default_hidden_col');default_col=True
        elif t==0x0099:
            require(not standard_col and len(p)==2 and u16(p,0)>0,'biff_default_hidden_col');standard_col=True
        elif t==0x0081:
            require(not wsbool and len(p)==2 and not u16(p,0)&0x10,'biff_dialog_sheet');wsbool=True
        else: require(t in SHEET_META,'biff_sheet_record_unsupported')
    require(wsbool and bounds_dim is not None and cells,'biff_required_sheet_records')
    a,z,c,d=bounds_dim;require(all(a<=r<z and c<=x<d for r,x in cells),'biff_dimension_mismatch')
    require(z*d<=MAX_CELLS,'biff_rectangular_bound')
    if seen_sst:require(len(refs)==total and len(set(refs))==len(sst),'biff_sst_reference_count')
    rows=[[cells.get((r,x),'') for x in range(d)] for r in range(z)]
    if hidden_id:
        require(a==c==0 and d==4 and sorted(col_records)==[(0,0,0,0),(1,1,1,0),(2,2,0,0),(3,3,0,0)]
                and tuple(rows[0])==ONE_C_HEADERS,'biff_hidden_id_schema')
        for row in rows[1:]:
            if not any(row):continue
            # A hidden identifier cannot be an arbitrary hidden value or a
            # freestanding record. Permit only canonical lower-case UUID,
            # non-nil, on a business row with visible name and unit.
            try: source_id=UUID(row[1])
            except ValueError:raise StrictXlsError('biff_hidden_id_uuid') from None
            require(source_id.int!=0 and str(source_id)==row[1] and row[0].strip() and row[3].strip(),'biff_hidden_id_uuid')
    return rows
