"""One-time, explicitly reviewed legacy-to-workspace mapping; never enables the feature."""
import hashlib,json,sys
from pathlib import Path
from uuid import UUID
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand,CommandError
from django.db import transaction
from ledger.models import Organization,Membership,Workspace,WorkspaceMembership,PlatformAdministrator

def require(ok,message):
    if not ok:raise CommandError(message)
def unique(pairs):
    d={}
    for key,value in pairs:
        require(key not in d,'Duplicate JSON key')
        d[key]=value
    return d
def uid(value):
    require(type(value) is str,'UUID must be a string')
    try:u=UUID(value)
    except (ValueError,TypeError):raise CommandError('Invalid UUID')
    require(str(u)==value,'Use canonical lower-case UUID')
    return u
def name(value):
    require(type(value) is str and 1<=len(value)<=150 and bool(value.strip()) and not any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in value),'Invalid workspace name')
    return value.strip()
def valid_user(value):
    require(type(value) is str and 1<=len(value)<=150,'Invalid username')
    u=get_user_model().objects.filter(username=value,is_active=True).first()
    require(u is not None,'Mapped owner/platform administrator must exist and be active')
    return u
def plan(data):
    require(not settings.WORKSPACES_ENABLED,'Disable workspace feature before initial mapping')
    require(not Workspace.objects.exists() and not WorkspaceMembership.objects.exists() and not PlatformAdministrator.objects.exists() and not Organization.objects.filter(workspace__isnull=False).exists(),'Workspace mapping already exists; refuse initial activation')
    require(type(data) is dict and set(data)=={'workspaces','platform_administrators'} and type(data['workspaces']) is list and type(data['platform_administrators']) is list and bool(data['platform_administrators']),'Invalid mapping document')
    orgs=list(Organization.objects.order_by('id').values_list('id','name'))
    org_ids={o[0] for o in orgs}
    memberships=list(Membership.objects.order_by('organization_id','user_id').values_list('organization_id','user_id','role','user__is_active'))
    previous={(oid,user):role for oid,user,role,_ in memberships}
    assigned=set();work_ids=set();rows=[]
    for w in data['workspaces']:
        require(type(w) is dict and set(w)=={'id','name','owner','organizations'} and type(w['organizations']) is list,'Invalid workspace row')
        wid=uid(w['id']);require(wid.version==4 and wid not in work_ids,'Duplicate/invalid workspace ID');work_ids.add(wid)
        owner=valid_user(w['owner']);oids=[]
        for raw in w['organizations']:
            oid=uid(raw);require(oid in org_ids and oid not in assigned,'Unknown or repeated organization');assigned.add(oid);oids.append(oid)
            require(previous.get((oid,owner.pk))=='owner','Mapped owner must already own each mapped organization')
        member_ids={u for (o,u),role in previous.items() if o in oids}|{owner.pk}
        rows.append((wid,name(w['name']),owner.pk,oids,member_ids))
    require(assigned==org_ids,'Explicitly map every existing organization exactly once')
    admins=[]
    for raw in data['platform_administrators']:
        p=valid_user(raw).pk;require(p not in admins,'Repeated platform administrator');admins.append(p)
    for _,_,owner,_,member_ids in rows:
        require(not(set(admins)&(member_ids-{owner})), 'Platform operator cannot have access to another workspace; review separate identities')
    state_data={
        'organizations':[[str(i),n] for i,n in orgs],
        'grants':[[str(o),str(u),r,active] for o,u,r,active in memberships],
        'workspaces':sorted([[str(wid),n,str(owner),sorted(map(str,oids)),sorted(map(str,members))] for wid,n,owner,oids,members in rows]),
        'platform':sorted(map(str,admins))
    }
    state=hashlib.sha256(json.dumps(state_data,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
    return rows,admins,state,memberships

class Command(BaseCommand):
    help='Dry-run mapping or explicitly apply exact legacy workspace assignments (app maintenance only).'
    def add_arguments(self,p):
        p.add_argument('--map',required=True,dest='mapping',help='Path or - for stdin')
        p.add_argument('--apply',action='store_true')
        p.add_argument('--confirm-sha256')
        p.add_argument('--confirm-state-sha256')
    def handle(self,*args,**opts):
        try:
            if opts['mapping']=='-':raw=sys.stdin.buffer.read(1048577)
            else:
                with Path(opts['mapping']).open('rb') as f:raw=f.read(1048577)
        except OSError:raise CommandError('Cannot read mapping file')
        require(len(raw)<=1048576,'Mapping is too large')
        digest=hashlib.sha256(raw).hexdigest()
        try:data=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
        except (ValueError,UnicodeError):raise CommandError('Mapping must be valid UTF-8 JSON')
        with transaction.atomic():
            rows,admins,state,before=plan(data)
            self.stdout.write(f'MAP_SHA256 {digest}\nSTATE_SHA256 {state}\nWORKSPACES {len(rows)} ORGANIZATIONS {sum(len(x[3]) for x in rows)} GRANTS {len(before)} PLATFORM_ADMINS {len(admins)}')
            if not opts['apply']:return
            require(opts['confirm_sha256']==digest and opts['confirm_state_sha256']==state,'Provide both reviewed dry-run checksums; mapping/state differs')
            for wid,workspace_name,owner,oids,member_ids in rows:
                Workspace.objects.create(id=wid,name=workspace_name,owner_id=owner)
                require(Organization.objects.filter(id__in=oids,workspace__isnull=True).update(workspace_id=wid)==len(oids),'Organization assignment changed')
                WorkspaceMembership.objects.bulk_create([WorkspaceMembership(workspace_id=wid,user_id=u,role='owner' if u==owner else 'member') for u in member_ids])
            PlatformAdministrator.objects.bulk_create([PlatformAdministrator(user_id=u) for u in admins])
            require(not Organization.objects.filter(workspace__isnull=True).exists(),'Unmapped organizations remain')
            after=list(Membership.objects.order_by('organization_id','user_id').values_list('organization_id','user_id','role','user__is_active'))
            require(after==before,'Legacy org grants changed')
        self.stdout.write('MINI_WORKSPACE_MAP_APPLIED; feature still disabled; verify before activation')
