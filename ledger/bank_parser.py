"""Bounded text statement parser; no persistent I/O."""
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from dataclasses import dataclass
from itertools import groupby

LIMIT=16*1024*1024
MAX_ROWS=25000
MAX_AMOUNT=999999999999
MAX_TOTAL=2**53-2
DOC_TYPES={'Банковский ордер','Платежное поручение','Платежное требование','Инкассовое поручение','Платежный ордер'}

class BankError(Exception):
    def __init__(self,code='bank_invalid_format',status=400):
        self.code,self.status=code,status

def check(ok,code='bank_invalid_format',status=400):
    if not ok: raise BankError(code,status)

def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def account_ok(value):
    return isinstance(value,str) and bool(re.fullmatch(r'[0-9]{20}',value)) and value[5:8] in {'810','643'}

def date(value):
    check(bool(re.fullmatch(r'[0-9]{2}\.[0-9]{2}\.[0-9]{4}',value)))
    try:
        d=datetime.strptime(value,'%d.%m.%Y').date();check(1900<=d.year<=2199);return d
    except ValueError:raise BankError() from None

def money(value,max_=MAX_TOTAL):
    check(bool(re.fullmatch(r'[0-9]{1,14}(?:[.,][0-9]{1,2})?',value)))
    a,*b=value.replace(',','.').split('.')
    n=int(a)*100+(int(b[0].ljust(2,'0')) if b else 0)
    check(n<=max_,'bank_limit',413)
    return n

def required(d,k,code='bank_invalid_format'):
    x=d.get(k,'');check(bool(x),code);return x

def fields(lines,i,terminator):
    d={}
    while i<len(lines) and lines[i]!=terminator:
        check('=' in lines[i] and not lines[i].startswith('Секция'))
        k,v=lines[i].split('=',1)
        check(bool(re.fullmatch(r'[A-Za-zА-Яа-яЁё0-9_]{1,100}',k)) and k not in d and len(v)<=8192 and len(d)<128)
        d[k]=v;i+=1
    check(i<len(lines) and lines[i]==terminator)
    return d,i+1

def identity(d,prefix):
    a=d.get(prefix+'РасчСчет','');b=d.get(prefix+'Счет','')
    check(not (a and b and a!=b))
    a=a or b
    check(not a or bool(re.fullmatch(r'\d{20}',a)))
    inn=d.get(prefix+'ИНН','');kpp=d.get(prefix+'КПП','');bic=d.get(prefix+'БИК','')
    # 1C ClientBankExchange explicitly permits the single zero missing-KPP
    # marker for both participants. It is not a real KPP: normalize it only
    # here, retaining original d for the evidence fingerprint. All other
    # identifier checks, posting dates, account scope and balances stay strict.
    if kpp=='0':kpp=''
    for v,pattern in ((inn,r'[0-9]{10}|[0-9]{12}'),(kpp,r'[0-9]{9}'),(bic,r'[0-9]{9}')):
        check(not v or bool(re.fullmatch(pattern,v)))
    return dict(account=a,inn=inn,kpp=kpp,bic=bic,name=d.get(prefix+'1','') or d.get(prefix,''))

@dataclass
class Parsed:
    account:str
    start:object
    end:object
    opening:int
    closing:int
    incoming:int
    outgoing:int
    rows:list
    file_hash:str
    content_hash:str
    owner_inn:str
    owner_bic:str

def parse(raw,own,own_inn='',own_bic=''):
    check(type(raw)==bytes and 0<len(raw)<=LIMIT,'bank_limit',413)
    check(account_ok(own),'bank_unsupported_account',409)
    utf=raw.startswith(b'\xef\xbb\xbf')
    try:t=raw.decode('utf-8-sig' if utf else 'cp1251')
    except UnicodeError:raise BankError('bank_unsupported_encoding') from None
    check(not any((ord(c)<32 and c not in '\r\n\t') or 127<=ord(c)<160 or c in '\u2028\u2029\ufeff' for c in t))
    lines=t.splitlines();check(len(lines)<=800000,'bank_limit',413)
    check(bool(lines) and lines[0]=='1CClientBankExchange' and lines[-1]=='КонецФайла')
    h,i=fields(lines,1,'СекцияРасчСчет')
    check(h.get('ВерсияФормата')=='1.03')
    check(h.get('Кодировка') in ({'UTF-8','UTF8'} if utf else {'Windows'}),'bank_unsupported_encoding')
    a,i=fields(lines,i,'КонецРасчСчет')
    check(a.get('РасчСчет')==own and (not h.get('РасчСчет') or h['РасчСчет']==own),'bank_unsupported_account',409)
    start,end=map(date,[required(a,'ДатаНачала'),required(a,'ДатаКонца')])
    check(start<=end and (end-start).days<=3660,'bank_limit',413)
    opening,closing,incoming,outgoing=map(money,[required(a,k) for k in ('НачальныйОстаток','КонечныйОстаток','ВсегоПоступило','ВсегоСписано')])
    rows=[]
    while i<len(lines)-1:
        check(len(rows)<MAX_ROWS,'bank_limit',413)
        line=lines[i];check(line.startswith('СекцияДокумент=') and line.split('=',1)[1] in DOC_TYPES)
        typ=line.split('=',1)[1];d,i=fields(lines,i+1,'КонецДокумента')
        p,r=identity(d,'Плательщик'),identity(d,'Получатель')
        paid,received=p['account']==own,r['account']==own
        check(paid!=received,'bank_unsupported_account',409)
        actual=p if paid else r
        check(not (actual['inn'] and own_inn and actual['inn']!=own_inn) and not (actual['bic'] and own_bic and actual['bic']!=own_bic),'bank_unsupported_account',409)
        booked=date(required(d,'ДатаСписано' if paid else 'ДатаПоступило','bank_missing_posting_date'))
        check(start<=booked<=end)
        doc_date=date(required(d,'Дата'));n=required(d,'Номер');check(len(n)<=100)
        amt=money(required(d,'Сумма'),MAX_AMOUNT);check(amt>0)
        row=dict(date=booked.isoformat(),document_date=doc_date.isoformat(),direction='out' if paid else 'in',amount=amt,number=n,doc_type=typ,payer=p,receiver=r,purpose=d.get('НазначениеПлатежа',''))
        row['fingerprint']=digest([row,d])
        rows.append(row)
    check(i==len(lines)-1)
    check(sum(r['amount'] for r in rows if r['direction']=='in')==incoming and sum(r['amount'] for r in rows if r['direction']=='out')==outgoing and opening+incoming-outgoing==closing,'bank_balance_mismatch',409)
    running=opening
    for _,dayrows in groupby(sorted(rows,key=lambda x:x['date']),key=lambda x:x['date']):
        running+=sum(r['amount']*(1 if r['direction']=='in' else -1) for r in dayrows)
        check(0<=running<=MAX_TOTAL,'bank_balance_mismatch',409)
    h=digest([own,start.isoformat(),end.isoformat(),opening,closing,incoming,outgoing,sorted(Counter(x['fingerprint'] for x in rows).items())])
    return Parsed(own,start,end,opening,closing,incoming,outgoing,rows,hashlib.sha256(raw).hexdigest(),h,own_inn,own_bic)
