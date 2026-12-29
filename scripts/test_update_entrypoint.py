"""Shell orchestration harness only; Docker/curl are fakes, production paths redirected."""
import json,os,pathlib,re,shutil,subprocess,tempfile
base=pathlib.Path(__file__).resolve().parents[1]
id0='sha256:'+'1'*64; id1='sha256:'+'2'*64; id2='sha256:'+'3'*64
names=['0001_initial', '0002_invoice_invoiceline_movement_and_more', '0003_scope_guards', '0004_loginwindow', '0005_catalogitem_invoicedraft_invoicesnapshot_and_more', '0006_record_guards', '0007_posted_guards', '0008_invoicememo_legacyimport_legacyidentity', '0009_alter_legacyimport_digest', '0010_legacyimport_demo_and_more', '0011_invoiceprintmeta_statementdocument', '0012_documentsequence', '0013_statement_scope', '0014_alter_invoiceprintmeta_template', '0015_passkeyaccount_passkey_passkeychallenge','0016_workspace_scope','0017_workspaceinvite','0018_realization_document','0019_realization_guards','0020_stamp_assets','0021_realization_paper','0022_realization_illustrated_copy']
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
  elif 'release-manifest' in f:out((s.get('old_manifest',s['expected_manifest']) if t.endswith('alpha31') else s.get('manifest','')))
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
 out('abcdef012345' if s.get('extra_writer') else '')
elif a[0]=='compose':
 cmd=a[1]
 if cmd=='ps':out('cid' if s['running'] else '')
 elif cmd=='stop':s['running']='';save()
 elif cmd=='exec':
  assert 'WORKSPACES_ENABLED' in a[-1];out('OK')
 elif cmd=='up':
  tag=pathlib.Path('.env').read_text().split('MINI_IMAGE=')[1].splitlines()[0]
  if (s.get('failup') or s.get('mapped_on_fail') or s.get('document_on_fail') or s.get('graph_on_fail') or s.get('copy_on_fail')) and tag.endswith('alpha32'):
   if s.get('mapped_on_fail'):s['mapped']=True
   if s.get('graph_on_fail'):s['graph']='changed'
   if s.get('document_on_fail'):s['documents']=True;s['document_on_fail']=False
   if s.get('copy_on_fail'):s['copy']=True;s['copy_on_fail']=False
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
 elif '/review/illustrated_copy_guard.py' in a:
  mode=a[-1];db=a[-2];mount=next(x.rsplit(':',1)[0] for x in vols if x.endswith(':/data'))
  scope='backup' if db.endswith('/before.sqlite3') else 'trial' if pathlib.Path(mount).name.startswith('trial.') else 'live'
  ms=json.loads(pathlib.Path(mount,'before.sqlite3').read_text()) if scope=='backup' else s['trial'] if scope=='trial' else s['migrations']
  if s.get('malformed') or ['ledger','0021_realization_paper'] not in ms:die('MINI_ILLUSTRATED_STATE_UNCONFIRMED')
  new=['ledger','0022_realization_illustrated_copy'] in ms
  protected=new and scope=='live' and s.get('copy')
  state='new-protected' if protected else 'new-empty' if new else 'old'
  if mode=='old-compatible':
   if protected:die('MINI_ILLUSTRATED_STATE_UNCONFIRMED')
   out('MINI_ILLUSTRATED_OLD_COMPATIBLE '+state)
  elif mode=='new-schema':
   if not new:die('MINI_ILLUSTRATED_STATE_UNCONFIRMED')
   out('MINI_ILLUSTRATED_SCHEMA_OK')
  elif mode=='fingerprint':out('changed' if scope=='live' and s.get('data_changed') else 'stable')
  elif mode=='state':out(state)
  else:die('unexpected guard mode')
 elif 'MINI_ALLOWED_MIGRATION_PLAN' in a[-1]:
  loc='trial' if trial else 'migrations'
  if ['ledger','0022_realization_illustrated_copy'] not in s[loc]:
   s[loc].append(['ledger','0022_realization_illustrated_copy']);s[loc].sort()
  if not trial and s.get('change_on_migrate'):s['data_changed']=True
  save();out('MINI_ALLOWED_MIGRATION_PLAN')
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
 elif 'migrate' in a:die('unexpected schema mutation during same-version-schema update')
 else: out('MOCK smoke/check passed')
else:die('unexpected '+repr(a))
'''
for scenario,old_tag,migrated,fail in [('normal', 'mini1c:0.1.1-alpha31', True, None), ('active-normal', 'mini1c:0.1.1-alpha31', True, None), ('active-backup-retry', 'mini1c:0.1.1-alpha31', True, 'failbackup'), ('active-rollback-retry', 'mini1c:0.1.1-alpha31', True, 'failup'), ('active-graph-change', 'mini1c:0.1.1-alpha31', True, 'graph_on_fail'), ('build-retry', 'mini1c:0.1.1-alpha31', True, 'failbuild'), ('backup-retry', 'mini1c:0.1.1-alpha31', True, 'failbackup'), ('rollback-retry', 'mini1c:0.1.1-alpha31', True, 'failup'), ('mapped-before', 'mini1c:0.1.1-alpha31', True, 'mapped'), ('mapped-before-unhealthy', 'mini1c:0.1.1-alpha31', True, 'mapped_unhealthy'), ('mapped-during-failed-start', 'mini1c:0.1.1-alpha31', True, 'mapped_on_fail'), ('hidden-migrations', 'mini1c:0.1.1-alpha31', True, 'hidden'), ('wrong-migration-name', 'mini1c:0.1.1-alpha31', True, 'wrongname'), ('wrong-predecessor', 'mini1c:0.1.1-alpha30', True, 'wrong_predecessor'), ('document-during-failed-start', 'mini1c:0.1.1-alpha31', True, 'document_on_fail'), ('document-before', 'mini1c:0.1.1-alpha31', True, 'documents'), ('malformed-before', 'mini1c:0.1.1-alpha31', True, 'malformed'), ('missing-schema', 'mini1c:0.1.1-alpha31', False, 'missing_schema'), ('wrong-old-manifest', 'mini1c:0.1.1-alpha31', True, 'wrong_manifest'), ('extra-writer', 'mini1c:0.1.1-alpha31', True, 'extra_writer'), ('copy-during-failed-start','mini1c:0.1.1-alpha31',True,'copy_on_fail'), ('old-data-during-migration','mini1c:0.1.1-alpha31',True,'change_on_migrate')]:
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
  script=(base/'deploy/update-pilot.sh').read_text().replace('expected_predecessor=5471031d7f6e5e0eef87ae1dde4df1089f69591fc28bbc91315a1d7cac391f79','expected_predecessor='+old_pin).replace('cd /opt/mini1c','cd '+str(live)).replace('/run/lock/mini1c-deploy.lock',str(p/'lock'))
  (payload/'deploy/update-pilot.sh').write_text(script)
  import hashlib
  (payload/'ledger/migrations').mkdir(parents=True)
  (payload/'ledger/migrations/0015.py').write_text('# synthetic migration source')
  (payload/'ledger/migrations/0022_realization_illustrated_copy.py').write_bytes((base/'ledger/migrations/0022_realization_illustrated_copy.py').read_bytes())
  (payload/'scripts').mkdir();(payload/'scripts/workspace_compatible_guard.py').write_text('# synthetic guard source');(payload/'scripts/illustrated_copy_guard.py').write_text('# synthetic copy guard source');(payload/'scripts/combined_documents_rollback_guard.py').write_text('# synthetic docs guard source')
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
  migrations=[['ledger',n] for n in names[:-1] if migrated or n!='0021_realization_paper']
  st={'images':{old_tag:id0 if '0.1.0' in old_tag else id1},'running':old_tag,'migrations':migrations,'mode':mode,'mapped':bool(mode),'expected_manifest':old_pin}
  if fail:st[fail]=True
  if fail=='wrong_manifest':st['old_manifest']='0'*64
  if fail=='mapped_unhealthy':st['mapped']=True;st['unhealthy']=True
  state=p/'mock-state.json';state.write_text(json.dumps(st))
  env=dict(os.environ,PATH=str(b)+':'+os.environ['PATH'],FAKE_STATE=str(state),FAKE_MIGRATIONS=json.dumps(names))
  def run(*args):return subprocess.run(['bash',str(payload/'deploy/update-pilot.sh'),*args],env=env,capture_output=True,text=True)
  pin=hashlib.sha256((payload/'MANIFEST.sha256').read_bytes()).hexdigest()
  def reviewed():return run('--approve-0022',pin)
  if scenario=="normal":
   denial=run()
   assert denial.returncode!=0 and 'MINI_EXACT_0022_APPROVAL_REQUIRED' in denial.stdout,(denial.stdout,denial.stderr)
   denial=run('--approve-0022','0'*64)
   assert denial.returncode!=0 and 'MINI_EXACT_0022_APPROVAL_MISMATCH' in denial.stdout
   assert json.loads(state.read_text())['running']==old_tag
  r=reviewed()
  if fail in ('copy_on_fail','change_on_migrate'):
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   assert not saved['running'] and ['ledger','0022_realization_illustrated_copy'] in saved['migrations'],(scenario,saved)
   expected='MINI_ROLLBACK_DENIED_PAPER_STATE' if fail=='copy_on_fail' else 'MINI_ROLLBACK_DENIED_EXISTING_ROWS_CHANGED'
   assert expected in r.stdout,(scenario,r.stdout,r.stderr)
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail=='extra_writer':
   assert r.returncode!=0 and 'MINI_OTHER_STATE_WRITER_PRESENT' in r.stderr
   saved=json.loads(state.read_text())
   assert not saved['running'] and saved['extra_writer'] and saved['migrations']==migrations
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail in ('malformed','missing_schema','wrong_manifest'):
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   saved=json.loads(state.read_text())
   expected={'malformed':'MINI_ILLUSTRATED_STATE_UNCONFIRMED','missing_schema':'MINI_ILLUSTRATED_STATE_UNCONFIRMED','wrong_manifest':'MINI_PREDECESSOR_IMAGE_IDENTITY_NOT_CONFIRMED'}[fail]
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
   assert saved['running']==old_tag and 'trial' not in saved and saved['images']['mini1c:0.1.1-alpha32']==id2
   print('MOCK_NEGATIVE_ENTRYPOINT_OK',scenario)
   continue
  if fail and fail!='documents':
   assert r.returncode!=0,(scenario,r.stdout,r.stderr)
   assert json.loads(state.read_text())['running']==old_tag,(scenario,r.stdout,r.stderr)
   r=reviewed()
  assert r.returncode==0,(scenario,r.stdout,r.stderr)
  assert json.loads(state.read_text())['migrations']==sorted(migrations+[['ledger','0022_realization_illustrated_copy']])
  if fail in ('documents','document_on_fail'):assert json.loads(state.read_text())['documents']
  assert 'MINI_UPDATE_0.1.1-alpha32_OK' in r.stdout,(scenario,r.stdout)
  assert (live/'.env').read_text().splitlines()[0]=='MINI_IMAGE=mini1c:0.1.1-alpha32'
  # Exact source reuse must safely repair nested permissions without touching data.
  release=live/'releases/0.1.1-alpha32'
  (release/'ledger/migrations').chmod(0o700)
  (release/'web/assets/main.js').chmod(0o600)
  r=reviewed();assert r.returncode==0 and 'MINI_ALREADY_INSTALLED' in r.stdout,(scenario,r.stdout,r.stderr)
  assert (release/'ledger/migrations').stat().st_mode&0o777==0o755
  assert (release/'web/assets/main.js').stat().st_mode&0o777==0o644
  assert (live/'releases').stat().st_mode&0o777==0o700

  # A changed release file is not silently repaired or used for a rebuild.
  if scenario=="normal":
   changed=release/'web/assets/main.js'
   changed.write_text('// changed after installation')
   r=reviewed();assert r.returncode!=0 and 'Manifest mismatch' in r.stderr
   assert changed.read_text()=='// changed after installation'
   assert json.loads(state.read_text())['running']=='mini1c:0.1.1-alpha32'
   print('MOCK_NEGATIVE_ENTRYPOINT_OK altered-release')
  print('MOCK_ENTRYPOINT_OK',scenario)
