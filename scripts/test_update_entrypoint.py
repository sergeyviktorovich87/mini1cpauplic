"""Shell orchestration harness only; Docker/curl are fakes, production paths redirected."""
import json,os,pathlib,re,shutil,subprocess,tempfile
base=pathlib.Path(__file__).resolve().parents[1]
id0='sha256:'+'1'*64; id1='sha256:'+'2'*64; id2='sha256:'+'3'*64
names=['0001_initial', '0002_invoice_invoiceline_movement_and_more', '0003_scope_guards', '0004_loginwindow', '0005_catalogitem_invoicedraft_invoicesnapshot_and_more', '0006_record_guards', '0007_posted_guards', '0008_invoicememo_legacyimport_legacyidentity', '0009_alter_legacyimport_digest', '0010_legacyimport_demo_and_more', '0011_invoiceprintmeta_statementdocument', '0012_documentsequence', '0013_statement_scope', '0014_alter_invoiceprintmeta_template', '0015_passkeyaccount_passkey_passkeychallenge','0016_workspace_scope','0017_workspaceinvite','0018_realization_document','0019_realization_guards','0020_stamp_assets','0021_realization_paper','0022_party_registry_details']
fake=r'''#!/usr/bin/env python3
import sys,os,json,pathlib
p=pathlib.Path(os.environ['FAKE_STATE']); s=json.loads(p.read_text()); a=sys.argv[1:]
def save():p.write_text(json.dumps(s))
def out(x): print(x)
def die(msg):print(msg,file=sys.stderr);sys.exit(1)
if a[0]=='image':
 t=a[-1]
 if t not in s['images']:die('no image')
 if '-f' in a:
  f=a[a.index('-f')+1]
  if '.Id' in f:out(s['images'][t])
  elif 'release-manifest' in f:out((s.get('old_manifest',s['expected_manifest']) if t.endswith('alpha20') else s.get('manifest','')))
  elif 'base-image' in f:out(s.get('base','python@sha256:'+'a'*64))
elif a[0]=='inspect':
 f=a[a.index('-f')+1]
 if '.Mounts' in f:out(str(pathlib.Path.cwd()/'state'))
 elif 'Health.Status' in f:out('healthy' if s['running'] and not s.get('unhealthy') else 'unhealthy')
 elif '.Config.Image' in f:out(s['running'])
 elif '.Image' in f:out(s['images'][s['running']])
elif a[0]=='build':
 import stat
 root=pathlib.Path(a[-1]); assert stat.S_IMODE(root.stat().st_mode)==0o755
 for entry in root.rglob('*'):
  rel=entry.relative_to(root).as_posix()
  assert stat.S_IMODE(entry.stat().st_mode)==(0o755 if entry.is_dir() or rel=="manage.py" or (rel.startswith("deploy/") and rel.endswith(".sh")) else 0o644),(rel,oct(entry.stat().st_mode))
 if s.get('failbuild'):s['failbuild']=False;save();die('build failed')
 for i,x in enumerate(a):
  if x=='--label':
   k,v=a[i+1].split('=',1);s['manifest' if 'manifest' in k else 'base']=v
 s['images'][a[a.index('-t')+1]]='sha256:'+'3'*64;save()
elif a[0]=='ps':
 out(('a'*64+'\n' if s['running'] else '')+('b'*64 if s.get('extra_writer') else ''))
elif a[0]=='compose':
 cmd=a[1]
 if cmd=='ps':out('a'*64 if s['running'] else '')
 elif cmd=='stop':s['running']='';save()
 elif cmd=='exec':
  assert 'WORKSPACES_ENABLED' in a[-1];out('OK')
 elif cmd=='up':
  tag=pathlib.Path('.env').read_text().split('MINI_IMAGE=')[1].splitlines()[0]
  if (s.get('failup') or s.get('mapped_on_fail') or s.get('document_on_fail') or s.get('graph_on_fail')) and tag.endswith('alpha21'):
   if s.get('mapped_on_fail'):s['mapped']=True
   if s.get('graph_on_fail'):s['graph']='changed'
   if s.get('document_on_fail'):s['documents']=True;s['document_on_fail']=False
   s['failup']=False;save();die('up failed')
  s['running']=tag;save()
elif a[0]=='run':
 vols=[a[i+1] for i,x in enumerate(a) if x=='-v']; trial=any(':/trial' in x for x in vols)
 if '/review/workspace_compatible_guard.py' in a:
  mode=int(a[-1]);assert mode==s['mode']
  if bool(s.get('mapped'))!=bool(mode):die('MINI_WORKSPACE_INCOMPATIBLE')
  out('graph-'+s.get('graph','stable'))
 elif 'MINI_DB=/tmp/mini-fresh-check.sqlite3' in a:
  assert a[a.index('-u')+1]=='10001:10001' and a[a.index('--network')+1]=='none'
  assert s.get('visibility_checked');s['fresh_checked']=True;save();out('MINI_COMBINED_DOCUMENTS_ROLLBACK_SAFE')
 elif '/review/registry_bridge_guard.py' in a:
  cmd=a[-3]
  if cmd in ('compare','rollback'):
   before,after=map(json.loads,a[-2:])
   if before['legacy']!=after['legacy']:die('MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED')
   if cmd=='compare' and not after['registry_applied']:die('MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED')
   if before['registry_applied'] and not after['registry_applied']:die('MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED')
   out('MINI_REGISTRY_LEGACY_UNCHANGED')
  else:
   mode=a[-1];assert cmd=='snapshot'
   folder=pathlib.Path(next(x.rsplit(':',1)[0] for x in vols if x.endswith(':/data')))
   if folder.name.startswith('trial.'):ms=s['trial'];legacy=s.get('trial_legacy','stable')
   elif a[-2].endswith('/before.sqlite3'):ms=json.loads((folder/'before.sqlite3').read_text());legacy='stable'
   else:ms=s['migrations'];legacy=s.get('legacy','stable')
   if s.get('malformed') or ['ledger','0021_realization_paper'] not in ms:die('MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED')
   applied=['ledger','0022_party_registry_details'] in ms
   if mode=='post' and not applied:die('MINI_REGISTRY_SCHEMA_OR_DATA_UNCONFIRMED')
   out(json.dumps(dict(registry_applied=applied,rows=0,legacy='1'*64 if legacy=='stable' else '2'*64,registry='3'*64 if applied else '4'*64),sort_keys=True))
 elif 'showmigrations' in a:
  assert '-v' not in a and a[a.index('-u')+1]=='10001:10001'
  assert a[a.index('--network')+1]=='none'
  assert 'MINI_DB=/tmp/mini-migration-check.sqlite3' in a
  names=json.loads(os.environ['FAKE_MIGRATIONS'])
  if s.get('hidden'): names=[]
  if s.get('wrongname'): names[-1]='0015_wrong_name'
  out('ledger')
  for n in names:out(' [ ] '+n)
  s['visibility_checked']=True;save()
 elif '/app/scripts/backup.py' in a:
  assert s.get('visibility_checked') and s.get('fresh_checked')

  src=a[-2];dest=a[-1]
  if not trial and s.get('failbackup'):s['failbackup']=False;save();die('backup failure')
  d=pathlib.Path(next(x.rsplit(':',1)[0] for x in vols if x.endswith(':/trial') or x.endswith(':/backup')))
  (d/pathlib.Path(dest).name).write_text(json.dumps(s['migrations']))
  if trial:s['trial']=list(s['migrations']);save()
 elif 'SELECT app,name' in a[-1]:
  vol=next(x.rsplit(':',1)[0] for x in vols if x.endswith(':/trial'))
  if '/trial/before.sqlite3' in a[-1]:out(pathlib.Path(vol,'before.sqlite3').read_text())
  elif pathlib.Path(vol).name.startswith('trial.'):out(json.dumps(s['trial']))
  else:out(json.dumps(s['migrations']))
 elif 'MigrationExecutor' in a[-1]:
  key='trial' if trial else 'migrations'
  row=['ledger','0022_party_registry_details']
  if not trial and s.get('fail_migration_before'):s['fail_migration_before']=False;save();die('migration before commit')
  if row not in s[key]:s[key].append(row)
  if trial and s.get('trial_change'):s['trial_legacy']='changed'
  if not trial and s.get('live_change'):s['legacy']='changed'
  if not trial and s.get('fail_migration_after'):s['fail_migration_after']=False;save();die('migration after commit')
  save();out('MINI_ALLOWED_MIGRATION_PLAN')
 elif 'migrate' in a:die('unexpected raw migration invocation')
 else: out('MOCK smoke/check passed')
else:die('unexpected '+repr(a))
'''
for scenario,old_tag,migrated,fail in [('normal', 'mini1c:0.1.1-alpha20', True, None), ('migration-before-failure','mini1c:0.1.1-alpha20',True,'fail_migration_before'), ('migration-after-failure','mini1c:0.1.1-alpha20',True,'fail_migration_after'), ('trial-change','mini1c:0.1.1-alpha20',True,'trial_change'), ('live-change','mini1c:0.1.1-alpha20',True,'live_change'), ('active-normal', 'mini1c:0.1.1-alpha20', True, None), ('active-backup-retry', 'mini1c:0.1.1-alpha20', True, 'failbackup'), ('active-rollback-retry', 'mini1c:0.1.1-alpha20', True, 'failup'), ('active-graph-change', 'mini1c:0.1.1-alpha20', True, 'graph_on_fail'), ('build-retry', 'mini1c:0.1.1-alpha20', True, 'failbuild'), ('backup-retry', 'mini1c:0.1.1-alpha20', True, 'failbackup'), ('rollback-retry', 'mini1c:0.1.1-alpha20', True, 'failup'), ('mapped-before', 'mini1c:0.1.1-alpha20', True, 'mapped'), ('mapped-before-unhealthy', 'mini1c:0.1.1-alpha20', True, 'mapped_unhealthy'), ('mapped-during-failed-start', 'mini1c:0.1.1-alpha20', True, 'mapped_on_fail'), ('hidden-migrations', 'mini1c:0.1.1-alpha20', True, 'hidden'), ('wrong-migration-name', 'mini1c:0.1.1-alpha20', True, 'wrongname'), ('wrong-predecessor', 'mini1c:0.1.1-alpha19', True, 'wrong_predecessor'), ('document-during-failed-start', 'mini1c:0.1.1-alpha20', True, 'document_on_fail'), ('document-before', 'mini1c:0.1.1-alpha20', True, 'documents'), ('malformed-before', 'mini1c:0.1.1-alpha20', True, 'malformed'), ('missing-schema', 'mini1c:0.1.1-alpha20', False, 'missing_schema'), ('wrong-old-manifest', 'mini1c:0.1.1-alpha20', True, 'wrong_manifest'), ('extra-writer', 'mini1c:0.1.1-alpha20', True, 'extra_writer')]:
 with tempfile.TemporaryDirectory() as d:
  p=pathlib.Path(d);live=p/'live';live.mkdir();(live/'state').mkdir();(live/'state/mini.sqlite3').touch()
  (live/'.env').write_text('MINI_IMAGE='+old_tag+'\nMINI_BASE_IMAGE=python@sha256:'+'a'*64+'\n')
  mode=int(scenario.startswith('active-'));(live/'mini.env').write_text('MINI_HOST=mini.example.test\nMINI_WORKSPACES_ENABLED='+str(mode)+'\n')
  payload=p/'payload';(payload/'deploy').mkdir(parents=True)
  import hashlib
  previous=live/'releases'/old_tag.split(':')[1];(previous/'ledger/migrations').mkdir(parents=True)
  (previous/'ledger/migrations/0015.py').write_text('# synthetic migration source')
  manifest=hashlib.sha256((previous/'ledger/migrations/0015.py').read_bytes()).hexdigest()+'  ledger/migrations/0015.py\n'
  (previous/'MANIFEST.sha256').write_text(manifest);old_pin=hashlib.sha256(manifest.encode()).hexdigest()
  script=(base/'deploy/update-pilot.sh').read_text().replace('cd /opt/mini1c','cd '+str(live)).replace('/run/lock/mini1c-deploy.lock',str(p/'lock')).replace('f15543c5d6c719aa15ef22bc1d93467f73f81080d8ebd16b7af42c4ade9cd714',old_pin).replace('/var/lib/mini1c-update/lock',str(p/'updater-lock')).replace('/var/lib/mini1c-update/state.json',str(p/'updater-state.json')).replace('/etc/mini1c/public-channel.json',str(p/'public-channel.json'))
  (payload/'deploy/update-pilot.sh').write_text(script)
  import hashlib
  (payload/'ledger/migrations').mkdir(parents=True)
  (payload/'ledger/migrations/0015.py').write_text('# synthetic migration source');(payload/'ledger/migrations/0022_party_registry_details.py').write_text('# new additive migration')
  (payload/'scripts').mkdir();(payload/'scripts/workspace_compatible_guard.py').write_text('# synthetic guard source');(payload/'scripts/registry_bridge_guard.py').write_text('# synthetic registry guard');(payload/'scripts/combined_documents_rollback_guard.py').write_text('# synthetic docs guard source')
  (payload/'web/assets').mkdir(parents=True)
  (payload/'web/assets/main.js').write_text('// synthetic asset')
  (payload/'manage.py').write_text('# synthetic entrypoint')
  # Explicitly simulate a root-private extracted source package.
  for entry in payload.rglob('*'):entry.chmod(0o700 if entry.is_dir() else 0o600)
  (payload/'MANIFEST.sha256').write_text(''.join(hashlib.sha256(entry.read_bytes()).hexdigest()+'  '+entry.relative_to(payload).as_posix()+'\n' for entry in sorted(payload.rglob('*')) if entry.is_file()))

  b=p/'bin';b.mkdir()
  def executable(name,content):
   f=b/name;f.write_text(content);f.chmod(0o755)
  executable('docker',fake)
  executable('id','#!/bin/sh\necho 0\n')
  executable('stat','#!/bin/sh\necho 10001\n')
  executable('chown','#!/bin/sh\nexit 0\n')
  executable('df','#!/bin/sh\nprintf "Header\\na b c 9999\\n"\n')
  executable('sleep','#!/bin/sh\nexit 0\n')
  executable('curl','#!/usr/bin/env python3\nimport os,json\ns=json.load(open(os.environ["FAKE_STATE"])); print(json.dumps({"status":"ok","service":"Mini1C","version":s["running"].split(":")[1]}))\n')
  migrations=[['ledger',n] for n in names if n!='0022_party_registry_details' and (migrated or n!='0021_realization_paper')]
  st={'images':{old_tag:id0 if '0.1.0' in old_tag else id1},'running':old_tag,'migrations':migrations,'mode':mode,'mapped':bool(mode),'expected_manifest':old_pin}
  if fail:st[fail]=True
  if fail=='wrong_manifest':st['old_manifest']='0'*64
  if fail=='mapped_unhealthy':st['mapped']=True;st['unhealthy']=True
  state=p/'mock-state.json';state.write_text(json.dumps(st))
  env=dict(os.environ,PATH=str(b)+':'+os.environ['PATH'],FAKE_STATE=str(state),FAKE_MIGRATIONS=json.dumps(names))
  approval=hashlib.sha256((payload/'MANIFEST.sha256').read_bytes()).hexdigest()
  def invoke(*args):return subprocess.run(['bash',str(payload/'deploy/update-pilot.sh'),*args],env=env,capture_output=True,text=True)
  def run():return invoke('--approve-migration-0022',approval)
  if scenario=='normal':
   a=invoke();assert a.returncode!=0 and 'EXPLICIT_APPROVAL_REQUIRED' in a.stdout
   a=invoke('--approve-migration-0022','0'*64);assert a.returncode!=0 and 'APPROVED_MANIFEST_MISMATCH' in a.stdout
   assert json.loads(state.read_text())==st
   print('MOCK_NEGATIVE_ENTRYPOINT_OK explicit-approval')
  r=run()
  if fail in ('trial_change','live_change'):
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   if fail=='trial_change':assert saved['running']==old_tag and saved['migrations']==migrations
   else:assert not saved['running'] and 'MINI_ROLLBACK_DENIED_REGISTRY_OR_LEGACY_CHANGED' in r.stdout
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail=='extra_writer':
   assert r.returncode!=0 and 'MINI_OTHER_STATE_WRITER_PRESENT' in r.stderr
   saved=json.loads(state.read_text())
   assert saved['running']==old_tag and saved['extra_writer'] and saved['migrations']==migrations
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail in ('malformed','missing_schema','wrong_manifest'):
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   expected={'malformed':'MINI_PAPER_STATE_UNCONFIRMED','missing_schema':'MINI_PAPER_STATE_UNCONFIRMED','wrong_manifest':'MINI_ALPHA20_IMAGE_IDENTITY_NOT_CONFIRMED'}[fail]
   assert expected in r.stdout,(scenario,r.stdout,r.stderr)
   assert saved['running']==old_tag and 'trial' not in saved
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail=='wrong_predecessor':
   assert r.returncode!=0 and 'Unexpected previous image' in r.stdout,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   assert saved['running']==old_tag and 'trial' not in saved and len(saved['images'])==1
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail in ('mapped','mapped_unhealthy','mapped_on_fail','graph_on_fail'):
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   if fail in ('mapped','mapped_unhealthy'):
    assert saved['running']==old_tag and 'trial' not in saved and 'MINI_WORKSPACE_STATE_UNCONFIRMED' in r.stdout
   else:
    expected='MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED' if fail=='graph_on_fail' else 'MINI_ROLLBACK_DENIED_WORKSPACE_STATE'
    assert expected in r.stdout and not saved['running']
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail in ('hidden','wrongname'):
   assert r.returncode!=0 and 'MINI_CANDIDATE_MIGRATIONS_NOT_VISIBLE' in r.stderr,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   assert saved['running']==old_tag and 'trial' not in saved and saved['images']['mini1c:0.1.1-alpha21']==id2
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail and fail!='documents':
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   assert json.loads(state.read_text())['running']==old_tag,(scenario,r.stdout,r.stderr)
   r=run()
  assert r.returncode==0,(scenario,r.stdout,r.stderr)
  assert json.loads(state.read_text())['migrations']==migrations+[['ledger','0022_party_registry_details']]
  if fail in ('documents','document_on_fail'):assert json.loads(state.read_text())['documents']
  assert 'MINI_UPDATE_0.1.1-alpha21_OK' in r.stdout,(scenario,r.stdout)
  assert (live/'.env').read_text().splitlines()[0]=='MINI_IMAGE=mini1c:0.1.1-alpha21'
  # Exact source reuse must safely repair nested permissions without touching data.
  release=live/'releases/0.1.1-alpha21'
  (release/'ledger/migrations').chmod(0o700)
  (release/'web/assets/main.js').chmod(0o600)
  r=run();assert r.returncode==0 and 'MINI_ALREADY_INSTALLED' in r.stdout,(scenario,r.stdout,r.stderr)
  assert (release/'ledger/migrations').stat().st_mode&0o777==0o755
  assert (release/'web/assets/main.js').stat().st_mode&0o777==0o644
  assert (live/'releases').stat().st_mode&0o777==0o700

  # A changed release file is not silently repaired or used for a rebuild.
  if scenario=="normal":
   changed=release/'web/assets/main.js'
   changed.write_text('// changed after installation')
   r=run();assert r.returncode!=0 and 'Manifest mismatch' in r.stderr
   assert changed.read_text()=='// changed after installation'
   assert json.loads(state.read_text())['running']=='mini1c:0.1.1-alpha21'
   print('MOCK_NEGATIVE_ENTRYPOINT_OK altered-release')
  print('MOCK_ENTRYPOINT_OK',scenario)
