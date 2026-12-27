"""Disposable hosted runner: public updater's real install with synthetic feed/signature boundary.
Real candidate attestation verification is required separately by the release publisher.
"""
import hashlib, json, os, pathlib, re, sys, tempfile, uuid
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
APP=pathlib.Path('/opt/mini1c')
OLD='0.1.1-alpha20'
TARGET='0.1.1-alpha21'
OLD_COMMIT='ef471aa3a417ac68f804cfac9e45494f34afd815'
OLD_RUNTIME='f15543c5d6c719aa15ef22bc1d93467f73f81080d8ebd16b7af42c4ade9cd714'
BUNDLE=b'SYNTHETIC_ATTESTATION_BOUNDARY_NOT_SIGSTORE'
assert os.geteuid()==0 and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
assert (APP/'.rollout-fixture').read_text().strip()==os.environ['GITHUB_RUN_ID']+':'+os.environ['GITHUB_RUN_ATTEMPT']
archive,commit,scratch=pathlib.Path(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3])
assert re.fullmatch(r'[0-9a-f]{40}',commit) and commit!=OLD_COMMIT
sys.dont_write_bytecode=True
sys.path.insert(0,str(APP/'releases'/OLD/'deploy/auto-update'))
import updater as u
assert archive.name==u.release_names(TARGET,True)[0] and u.installed(APP)==OLD and u.local_health(APP,OLD)
old_manifest=u.installed_manifest(APP,OLD)
assert hashlib.sha256(old_manifest).hexdigest()==OLD_RUNTIME
assert u.migration_hashes(old_manifest)==u.migration_hashes((ROOT/'MANIFEST.sha256').read_bytes())
blob=archive.read_bytes()
checksum=pathlib.Path(str(archive)+'.sha256').read_bytes()
names=u.release_names(TARGET,True)
digest=u.verify_checksum(checksum,names[0])
assert hashlib.sha256(blob).hexdigest()==digest
class Feed:
 public_attestation=True
 def __init__(self):
  self.payloads=dict(zip(names,(blob,checksum,BUNDLE)))
 def verify_repo(self):
  assert u.PUBLIC_REPO=='sergeyviktorovich87/mini1cpauplic' and u.PUBLIC_REPO_ID==1511372361 and u.OWNER_ID==53120168
 def releases(self):
  return [{'tag_name':'v'+TARGET,'draft':False,'prerelease':False,'id':1,'published_at':'synthetic','target_commitish':commit,
           'assets':[{'id':i+1,'name':n,'size':len(self.payloads[n]),'state':'uploaded','url':u.API+'/repos/'+u.PUBLIC_REPO+'/releases/assets/'+str(i+1)} for i,n in enumerate(names)]}]
 def release_source(self,v,current_sha):
  assert (v,current_sha)==(TARGET,OLD_COMMIT)
  return commit
 def asset(self,info,limit):
  data=self.payloads[info['name']]
  assert len(data)<=limit
  return data
feed=Feed()
verified=[]
def mock_attestation(data,bundle,sha,work):
 assert data==blob and bundle==BUNDLE and sha==commit
 verified.append(sha)
with tempfile.TemporaryDirectory(dir=scratch,prefix='public-rollout-') as tmp:
 state=pathlib.Path(tmp)/'state';state.mkdir(mode=0o700)
 u.save_state(state,{'channel_mode':u.PUBLIC_MODE,'highest_success':OLD,'public_version':OLD,'public_commit':OLD_COMMIT})
 fd=u.app_data_fd(APP)
 try:
  def request(action,checked=None):
   expected={'action':action,'request_id':str(uuid.uuid4())}
   if checked is not None:expected['checked_request_id']=checked
   name=APP/'state'/u.REQUEST_NAME
   with name.open('x') as file:json.dump(expected,file)
   os.chown(name,u.APP_UID,u.APP_UID);name.chmod(0o600)
   value=u.consume_request(fd)
   assert value==expected and not name.exists()
   return value
  with patch.object(u,'verify_attestation',side_effect=u.UpdateError('SYNTHETIC_ATTESTATION_REJECTED')):
   try:u.process_bridge(fd,feed,None,APP,state,request('check'))
   except u.UpdateError as e:assert 'SYNTHETIC_ATTESTATION_REJECTED' in str(e)
   else:raise AssertionError('rejected attestation passed')
  assert u.installed(APP)==OLD and u.local_health(APP,OLD) and 'failed' not in u.load_state(state)
  print('MINI_REAL_PUBLIC_REJECTED_MOCK_ATTESTATION_OK',flush=True)
  with patch.object(u,'verify_attestation',side_effect=mock_attestation):
   assert u.process_bridge(fd,feed,None,APP,state,request('check'))==('available',OLD,TARGET)
   status=u.status_or_none(fd)
   assert status['state']=='available' and status['installed']==OLD and status['available']==TARGET and status['changes']
   assert u.installed(APP)==OLD
   assert u.process_bridge(fd,feed,None,APP,state,request('apply',status['request_id']))==('updated',TARGET,None)
   assert u.local_health(APP,TARGET) and u.status_or_none(fd)['installed']==TARGET
   current=u.installed_manifest(APP,TARGET)
   assert current==(ROOT/'MANIFEST.sha256').read_bytes()
   assert u.migration_hashes(current)==u.migration_hashes(old_manifest)
   saved=u.load_state(state)
   assert saved['public_commit']==commit and saved['public_version']==TARGET and saved['highest_success']==TARGET and 'failed' not in saved
   assert u.process_bridge(fd,feed,None,APP,state,request('check'))==('up_to_date',TARGET,None)
   assert verified==[commit,commit]
  print('MINI_REAL_PUBLIC_UPDATER_INSTALL_MOCK_ATTESTATION_OK',flush=True)
 finally:os.close(fd)
