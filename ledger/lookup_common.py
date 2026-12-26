"""Public registry lookup validation shared by app and optional sidecar."""
import re
REGISTRY_LIMITS={'full_name':300,'ogrn':15,'management_name':180,'management_post':120,'entrepreneur_name':180}
BASE_FIELDS={'name','address','inn','kpp','status','branch'}
STATUSES={'ACTIVE','LIQUIDATING','LIQUIDATED','BANKRUPT','REORGANIZING'}
class LookupError(ValueError):
    def __init__(self,code,status=400):self.code=code;self.status=status;super().__init__(code)
def inn_valid(v):
    if type(v) is not str or not re.fullmatch(r'[0-9]{10}|[0-9]{12}',v) or not any(c!='0' for c in v):return False
    def match(weights):return sum(k*int(v[j]) for j,k in enumerate(weights))%11%10==int(v[len(weights)])
    return match([2,4,10,3,5,9,4,6,8]) if len(v)==10 else match([7,2,4,10,3,5,9,4,6,8]) and match([3,7,2,4,10,3,5,9,4,6,8])
def kpp_valid(v):return type(v) is str and bool(re.fullmatch(r'[0-9]{9}',v)) and any(c!='0' for c in v)
def validate_query(inn,kpp=''):
    if not inn_valid(inn):raise LookupError('invalid_inn')
    if type(kpp) is not str or (kpp and (len(inn)!=10 or not kpp_valid(kpp))):raise LookupError('invalid_kpp')
    return inn,kpp
def clean_text(value,maxlen,required):
    if type(value) is not str:raise LookupError('lookup_invalid_response',502)
    value=value.strip()
    if (required and not value) or len(value)>maxlen or any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in value):raise LookupError('lookup_invalid_response',502)
    return value
def ogrn_valid(v,inn):
    size=13 if len(inn)==10 else 15
    divisor=11 if size==13 else 13
    return type(v) is str and bool(re.fullmatch(r'[0-9]{'+str(size)+r'}',v)) and any(c!='0' for c in v) and int(v[:-1])%divisor%10==int(v[-1])
def registry_safe(value,inn):
    if type(value) is not dict or set(value)!=set(REGISTRY_LIMITS):raise LookupError('lookup_invalid_response',502)
    result={k:clean_text(value[k],limit,False) for k,limit in REGISTRY_LIMITS.items()}
    if result['ogrn'] and not ogrn_valid(result['ogrn'],inn):raise LookupError('lookup_invalid_response',502)
    if len(inn)==10 and result['entrepreneur_name'] or len(inn)==12 and (result['management_name'] or result['management_post']):raise LookupError('lookup_invalid_response',502)
    return result
def optional_text(v,limit):
    if v is None:return ''
    try:return clean_text(v,limit,False)
    except LookupError:return ''
def provider_registry(d,typ,name):
    inn=d['inn'];out={k:'' for k in REGISTRY_LIMITS}
    out['full_name']=optional_text(name.get('full_with_opf'),REGISTRY_LIMITS['full_name'])
    raw=d.get('ogrn')
    if ogrn_valid(raw,inn):out['ogrn']=raw
    if typ=='LEGAL':
        management=d.get('management')
        if type(management) is dict:
            out['management_name']=optional_text(management.get('name'),REGISTRY_LIMITS['management_name'])
            out['management_post']=optional_text(management.get('post'),REGISTRY_LIMITS['management_post']) if out['management_name'] else ''
    else:
        fio=d.get('fio')
        if type(fio) is dict:
            parts=[optional_text(fio.get(k),80) for k in ('surname','name','patronymic')]
            if parts[0] and parts[1]:out['entrepreneur_name']=optional_text(' '.join(x for x in parts if x),REGISTRY_LIMITS['entrepreneur_name'])
    return registry_safe(out,inn)
def safe_row(row,inn,kpp):
    if type(row) is not dict or not BASE_FIELDS<=set(row)<=BASE_FIELDS|{'registry'}:raise LookupError('lookup_invalid_response',502)
    ri,rk=row['inn'],row['kpp']
    if not inn_valid(ri) or ri!=inn or type(rk) is not str or (kpp and rk!=kpp):raise LookupError('lookup_invalid_response',502)
    if len(ri)==10:
        if not kpp_valid(rk) or row['branch'] not in ('MAIN','BRANCH'):raise LookupError('lookup_invalid_response',502)
    elif rk or row['branch']!='INDIVIDUAL':raise LookupError('lookup_invalid_response',502)
    if type(row['status']) is not str or row['status'] not in STATUSES:raise LookupError('lookup_invalid_response',502)
    result={'name':clean_text(row['name'],150,True),'address':clean_text(row['address'],190,False) if len(ri)==10 else '','inn':ri,'kpp':rk,'status':row['status'],'branch':row['branch']}
    if 'registry' in row:result['registry']=registry_safe(row['registry'],ri)
    return result
def validate_safe(result,inn,kpp):
    if type(result) is not dict or set(result)!={'found','limited'} or type(result['found']) is not list or type(result['limited']) is not bool or len(result['found'])>10:raise LookupError('lookup_invalid_response',502)
    rows=[];seen={}
    for r in result['found']:
        row=safe_row(r,inn,kpp);key=(row['inn'],row['kpp'])
        if key in seen:
            if seen[key]!=row:raise LookupError('lookup_invalid_response',502)
            continue
        seen[key]=row;rows.append(row)
    return {'found':rows,'limited':result['limited'] or len(result['found'])>=10}
def decode_provider(raw,inn,kpp,expanded=False):
    try:
        suggestions=raw['suggestions']
        if type(suggestions) is not list or len(suggestions)>10:raise LookupError('lookup_invalid_response',502)
        rows=[]
        for item in suggestions:
            d=item['data'];typ=d['type'];name=d['name'];address=d.get('address') or {};state=d['state']
            if typ not in ('LEGAL','INDIVIDUAL'):raise LookupError('lookup_invalid_response',502)
            if typ=='LEGAL' and len(d['inn'])!=10 or typ=='INDIVIDUAL' and len(d['inn'])!=12:raise LookupError('lookup_invalid_response',502)
            # Do not import potentially residential data of individual entrepreneurs.
            row={'name':name.get('short_with_opf') or name.get('full_with_opf') or item.get('value'),'address':(address.get('unrestricted_value') or address.get('value') or '') if typ=='LEGAL' else '', 'inn':d['inn'],'kpp':d.get('kpp') or '', 'status':state['status'],'branch':d['branch_type'] if typ=='LEGAL' else 'INDIVIDUAL'}
            if expanded:row['registry']=provider_registry(d,typ,name)
            rows.append(row)
        return validate_safe({'found':rows,'limited':len(suggestions)>=10},inn,kpp)
    except LookupError:raise
    except (TypeError,KeyError,AttributeError):raise LookupError('lookup_invalid_response',502)
