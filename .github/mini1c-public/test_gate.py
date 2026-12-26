#!/usr/bin/env python3
"""Public publishing gate tests: no network or publication."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
GATE=ROOT/'.github/mini1c-public/gate.sh'
WORKFLOW=ROOT/'.github/workflows/mini1c-public-release.yml'
PREDECESSOR=ROOT/'.github/mini1c-public/verify-predecessor.sh'
RESOLVER=ROOT/'.github/mini1c-public/resolve-release.sh'
SHA='a'*40
OLD='b'*40
REPO={'id':1511372361,'owner':{'id':53120168},'full_name':'sergeyviktorovich87/mini1cpauplic','visibility':'public','private':False,'archived':False,'disabled':False,'default_branch':'main'}
MOCK='''#!/usr/bin/env python3
import json,os,sys
if sys.argv[1] != 'api': raise SystemExit(90)
endpoint=sys.argv[2]
if endpoint == 'repos/sergeyviktorovich87/mini1cpauplic':
 print(os.environ['MOCK_REPO'])
elif endpoint.endswith('/heads/main'):
 print(json.dumps({'object':{'type':'commit','sha':os.environ['MOCK_MAIN']}}))
elif '/heads/release-approved/' in endpoint:
 if os.environ.get('MOCK_APPROVAL_MISSING')=='1': raise SystemExit(22)
 print(json.dumps({'object':{'type':os.environ['MOCK_REF_TYPE'],'sha':os.environ['MOCK_APPROVAL']}}))
else:
 raise SystemExit(22)
'''
class Gate(unittest.TestCase):
 def run_gate(self, **overrides):
  with tempfile.TemporaryDirectory() as d:
   gh=Path(d)/'gh'; gh.write_text(MOCK); gh.chmod(0o755)
   env=dict(os.environ,PATH=d+':'+os.environ['PATH'],RUNNER_ENVIRONMENT='github-hosted',GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_REF='refs/heads/main',GITHUB_REPOSITORY=REPO['full_name'],GH_REPO=REPO['full_name'],REVIEWED_SHA=SHA,PREVIOUS_SHA=OLD,GITHUB_SHA=SHA,VERSION='0.1.1-alpha21',PREVIOUS_VERSION='0.1.1-alpha20',BASELINE_ALLOWED='0',MOCK_REPO=json.dumps(REPO),MOCK_MAIN=SHA,MOCK_APPROVAL=SHA,MOCK_REF_TYPE='commit')
   env.update(overrides)
   return subprocess.run(['bash',str(GATE)],env=env,capture_output=True).returncode
 def test_valid(self):
  self.assertEqual(self.run_gate(),0)
  self.assertEqual(self.run_gate(GITHUB_EVENT_NAME="push"),0)
  self.assertNotEqual(self.run_gate(GITHUB_EVENT_NAME="push",MOCK_APPROVAL_MISSING="1"),0)
 def test_baseline_requires_explicit_opt_in_and_no_prior(self):
  args=dict(VERSION="0.1.1-alpha20",PREVIOUS_VERSION="",PREVIOUS_SHA="")
  self.assertEqual(self.run_gate(BASELINE_ALLOWED="1",**args),0)
  self.assertNotEqual(self.run_gate(BASELINE_ALLOWED="0",**args),0)
  self.assertNotEqual(self.run_gate(BASELINE_ALLOWED="1",GITHUB_EVENT_NAME="push",**args),0)
  self.assertNotEqual(self.run_gate(VERSION="0.1.1-alpha20",BASELINE_ALLOWED="1"),0)
 def test_identity_fail_closed(self):
  for change in ({'id':1},{'owner':{'id':1}},{'visibility':'private'},{'private':True},{'full_name':'other/mini'},{'archived':True},{'disabled':True},{'default_branch':'dev'}):
   with self.subTest(change=change):
    self.assertNotEqual(self.run_gate(MOCK_REPO=json.dumps(REPO|change)),0)
 def test_wrong_version_or_source(self):
  for change in ({'VERSION':'0.1.1-alpha22'},{'VERSION':'0.1.1-alpha019'},{'VERSION':'0.2.0-alpha1'},{'GITHUB_REF':'refs/heads/draft/x'},{'GITHUB_EVENT_NAME':'pull_request'},{'RUNNER_ENVIRONMENT':'self-hosted'},{'GITHUB_SHA':OLD},{'MOCK_MAIN':OLD},{'MOCK_APPROVAL':OLD},{'MOCK_REF_TYPE':'tag'}):
   with self.subTest(change=change):
    self.assertNotEqual(self.run_gate(**change),0)
 def test_workflow_structure(self):
  w=WORKFLOW.read_text()
  self.assertNotIn('secrets.',w)
  self.assertIn('needs: [package, backend_pwa, rollout]',w)
  self.assertIn('active_workspace: 0, attested_transaction: 0, registry_sidecar: 1',w)
  self.assertIn('active_workspace: 1, attested_transaction: 0, registry_sidecar: 0',w)
  self.assertIn('active_workspace: 0, attested_transaction: 1, registry_sidecar: 0',w)
  self.assertIn('MINI_REAL_DOCKER_MIGRATION_TRANSACTION_MOCK_ATTESTATION_OK',w)
  self.assertIn("vars.MINI1C_PUBLIC_RELEASE == '1'",w)
  self.assertIn('github.ref_protected',w)
  self.assertIn('github.repository_id',w)
  self.assertIn('github.repository_owner_id',w)
  self.assertIn('actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6',w)
  self.assertIn('--source-ref refs/heads/main',w)
  self.assertIn('--source-digest "$REVIEWED_SHA"',w)
  self.assertIn('--deny-self-hosted-runners',w)
  self.assertIn('--predicate-type https://slsa.dev/provenance/v1',w)
  self.assertIn('env -u GH_TOKEN -u GITHUB_TOKEN',w)
  self.assertIn('HEAD^1',RESOLVER.read_text())
  self.assertIn('MINI_PUBLIC_NO_VERSION_CHANGE',RESOLVER.read_text())
  self.assertIn('push:\n    branches: [main]',w)
  self.assertIn("!github.event.forced && !github.event.deleted",w)
  self.assertIn("needs.package.outputs.release == 'true'",w)
  self.assertIn("steps.metadata.outputs.release == 'true'",w)
  self.assertIn('--target "$REVIEWED_SHA"',w)
  self.assertIn('heads/release-approved/$VERSION',w)
  self.assertIn('-X PATCH "repos/$GH_REPO/releases/$release_id" -F draft=false -F prerelease=false -f make_latest=true',w)
  self.assertIn('HTTP/[0-9.]+[[:space:]]404',w)
  self.assertNotIn('--clobber',w)
  self.assertNotIn('git push',w)
  p=PREDECESSOR.read_text()
  self.assertIn('MINI_PUBLIC_ALPHA20_REVIEWED_BASELINE',p)
  self.assertIn('test-bootstrap-docker.sh',w)
  self.assertIn('MINI_PUBLIC_BOOTSTRAP_FRESH_DOCKER_OK',w)
  self.assertIn('heads/release-approved/$PREVIOUS_VERSION',p)
  self.assertIn('--source-digest "$PREVIOUS_SHA"',p)
  self.assertIn('.target_commitish==$sha',p)

class ResolvePush(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)
  (self.root/'ledger').mkdir();(self.root/'deploy/release').mkdir(parents=True)
  shutil.copyfile(ROOT/'deploy/release/metadata.py', self.root/'deploy/release/metadata.py')
  self.git("init","-q")
  self.initial=self.commit("0.1.1-alpha20")
 def git(self,*args):
  return subprocess.check_output(["git","-c","user.name=CI Synthetic","-c","user.email=ci@example.invalid",*args],cwd=self.root,text=True,stderr=subprocess.DEVNULL).strip()
 def commit(self,v):
  (self.root/'ledger/views.py').write_text('def health():return {"status":"ok","service":"Mini1C","version":"'+v+'"}\n')
  (self.root/'deploy/update-pilot.sh').write_text('target='+v+'\n')
  self.git("add","ledger/views.py","deploy/update-pilot.sh","deploy/release/metadata.py")
  self.git("commit","--allow-empty","-qm",v)
  return self.git("rev-parse","HEAD")
 def resolve(self,before,**opts):
  out=self.root/'output';envfile=self.root/'env';out.write_text("");envfile.write_text("")
  env=dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REF="refs/heads/main",GITHUB_REPOSITORY=REPO["full_name"],GH_REPO=REPO["full_name"],GITHUB_SHA=self.git("rev-parse","HEAD"),GITHUB_EVENT_NAME="push",BEFORE=before,BASELINE_ALLOWED="0",INPUT_VERSION="",INPUT_PREVIOUS_VERSION="",INPUT_REVIEWED_SHA="",INPUT_PREVIOUS_SHA="",GITHUB_OUTPUT=str(out),GITHUB_ENV=str(envfile))
  env.update(opts)
  ret=subprocess.run(["bash",str(RESOLVER)],cwd=self.root,env=env,capture_output=True,text=True)
  return ret,out.read_text(),envfile.read_text()
 def test_immediate_push_resolves_exact_versions(self):
  head=self.commit("0.1.1-alpha21")
  proc,out,env=self.resolve(self.initial)
  self.assertEqual(proc.returncode,0,proc.stderr)
  self.assertEqual(dict(x.split("=",1) for x in out.splitlines()),dict(release="true",version="0.1.1-alpha21",previous_version="0.1.1-alpha20",reviewed_sha=head,previous_sha=self.initial))
  self.assertIn("VERSION=0.1.1-alpha21",env)
  self.assertIn("PREVIOUS_SHA="+self.initial,env)
 def test_same_version_push_never_releases(self):
  self.commit("0.1.1-alpha20")
  proc,out,env=self.resolve(self.initial)
  self.assertEqual(proc.returncode,0,proc.stderr)
  self.assertEqual(out,"release=false\n")
  self.assertEqual(env,"")
 def test_skipped_and_stale_predecessor_fail(self):
  self.commit("0.1.1-alpha22")
  proc,out,env=self.resolve(self.initial)
  self.assertNotEqual(proc.returncode,0)
  self.assertEqual(out,"")
  self.git("reset","--hard",self.initial)
  self.commit("0.1.1-alpha20")
  self.commit("0.1.1-alpha21")
  proc,out,env=self.resolve(self.initial)
  self.assertNotEqual(proc.returncode,0)
  self.assertEqual(out,"")
 def test_baseline_cannot_publish_from_push(self):
  previous=self.commit("0.1.1-alpha19")
  self.commit("0.1.1-alpha20")
  proc,out,env=self.resolve(previous,BASELINE_ALLOWED="1")
  self.assertNotEqual(proc.returncode,0)
  self.assertEqual(out,"")
 def test_manual_baseline_only_with_explicit_opt_in(self):
  args=dict(GITHUB_EVENT_NAME="workflow_dispatch",INPUT_VERSION="0.1.1-alpha20",INPUT_REVIEWED_SHA=self.initial)
  proc,out,env=self.resolve("",BASELINE_ALLOWED="1",**args)
  self.assertEqual(proc.returncode,0,proc.stderr)
  self.assertIn("version=0.1.1-alpha20",out)
  self.assertNotEqual(self.resolve("",BASELINE_ALLOWED="0",**args)[0].returncode,0)

if __name__=='__main__': unittest.main()

