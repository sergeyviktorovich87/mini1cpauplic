#!/usr/bin/env python3
"""Exercise the actual publish step against a stateful fake gh, never the network."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest

ROOT=Path(__file__).resolve().parents[2]
WF=ROOT/'.github/workflows/mini1c-public-release.yml'
SHA='a'*40
OLD='b'*40
VERSION='0.1.1-alpha21'
TAG='v'+VERSION
NAME='Mini-1C-v'+VERSION+'-pilot.zip'
MOCK=r'''#!/usr/bin/env python3
import sys,os,json,hashlib
from pathlib import Path
a=sys.argv[1:]; p=Path(os.environ['MOCK_STATE']); s=json.loads(p.read_text()); mode=os.environ['MODE']; sha=os.environ['REVIEWED_SHA']; tag='v'+os.environ['VERSION']; name='Mini-1C-v'+os.environ['VERSION']+'-pilot.zip'
def out(x): print(json.dumps(x))
def persist(): p.write_text(json.dumps(s))
def report404(): print("HTTP/2.0 404 Not Found",file=sys.stderr);sys.exit(1)
def assets():
 return [dict(id=i+1,name=f,digest='sha256:'+hashlib.sha256(Path(f).read_bytes()).hexdigest(),size=Path(f).stat().st_size,state='uploaded') for i,f in enumerate((name,name+'.sha256',name+'.intoto.jsonl'))]
def release():
 return dict(id=777,tag_name=tag,target_commitish=sha,draft=True,prerelease=True,assets=assets())
if a[0]=='release':
 assert a[1]=='create'; assert not s.get('release'); s['release']=release()
 if mode=='bad-digest': s['release']['assets'][2]['digest']='sha256:'+'0'*64
 if mode=='extra-asset': s['release']['assets'].append(dict(s['release']['assets'][0],id=4,state='new',name='extra'))
 if mode=='wrong-target': s['release']['target_commitish']='c'*40
 if mode=='wrong-size': s['release']['assets'][1]['size']+=1
 if mode=='wrong-asset-id': s['release']['assets'][1]['id']=1
 persist(); print("https://github.com/example/releases/tag/untagged-abc");sys.exit()
assert a[0]=='api'
e=next(x for x in a if x.startswith('repos/'))
if '-X' in a:
 method=a[a.index('-X')+1]
 if method=='POST':
  assert e.endswith('/git/refs'); assert not s.get('tag'); s['tag']=True; persist();out({});sys.exit()
 assert method=='PATCH' and e.endswith('/releases/777') and s.get('release')
 assert a[-6:]==['-F','draft=false','-F','prerelease=false','-f','make_latest=true']
 s['patches']+=1;s['release']['draft']=False;s['release']['prerelease']=False;persist();out(s['release']);sys.exit()
if e.endswith('releases?per_page=100'):
 assert '--paginate' in a and '--slurp' in a
 if mode=='listing-error': sys.exit(22)
 result=[{'tag_name':'v-old','id':666}]
 if mode=='draft-changed' and s.get('release') and s.get('read_draft'):
  s['release']['assets'][0]['digest']='sha256:'+'0'*64;persist()
 if mode=='existing-draft': result.append({'tag_name':tag,'id':999,'draft':True})
 if s.get('release'): result.append(s['release'])
 if mode=='duplicate' and s.get('release'): result.append(dict(s['release'],id=778))
 out([[result[0]],result[1:]]);sys.exit()
if e.endswith('/releases/777'):
 if s['release']['draft']: s['read_draft']=True;persist()
 out(s['release']);sys.exit()
if e.endswith('/releases/tags/'+tag):
 if s.get('release') and not s['release']['draft']: out(s['release']);sys.exit()
 report404()
if e.endswith('/git/ref/tags/'+tag):
 if not s.get('tag'): report404()
 out({'object':{'type':'commit','sha':sha if mode!='moved-tag' and not (mode=='post-patch-moved-tag' and s.get('patches')) else 'c'*40}});sys.exit()
if e.endswith('/releases/tags/v0.1.1-alpha20'):
 out(dict(target_commitish=os.environ['PREVIOUS_SHA'],draft=False,prerelease=False,assets=[dict(name='Mini-1C-v0.1.1-alpha20-pilot.zip'+suffix,state='uploaded',digest='sha256:'+os.environ['PREVIOUS_DIGEST']) for suffix in ('','.sha256','.intoto.jsonl')]));sys.exit()
if '/git/ref/' in e:
 out({'object':{'type':'commit','sha':os.environ['PREVIOUS_SHA'] if e.endswith('alpha20') else sha}});sys.exit()
if e==('repos/'+os.environ['GH_REPO']):
 out(dict(id=1511372361,owner={'id':53120168},full_name=os.environ['GH_REPO'],visibility='public',private=False,archived=False,disabled=False,default_branch='main'));sys.exit()
raise SystemExit(99)
'''
class Publish(unittest.TestCase):
 def run_case(self, mode):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); assets=root/'assets';assets.mkdir()
   (assets/NAME).write_bytes(b'archive');(assets/(NAME+'.sha256')).write_bytes(b'checksum');(assets/(NAME+'.intoto.jsonl')).write_bytes(b'attestation')
   gh=root/'gh';gh.write_text(MOCK);gh.chmod(0o755)
   state=root/'state.json';state.write_text(json.dumps(dict(tag=mode=='existing-tag',patches=0)))
   source=WF.read_text().split('      - name: Publish new stable reviewed version; never overwrite\n',1)[1]
   script=textwrap.dedent(source.split('        run: |\n',1)[1])
   env=dict(os.environ,PATH=str(root)+':'+os.environ['PATH'],RUNNER_TEMP=tmp,GH_REPO='sergeyviktorovich87/mini1cpauplic',RUNNER_ENVIRONMENT='github-hosted',GITHUB_SHA=SHA,REVIEWED_SHA=SHA,VERSION=VERSION,PREVIOUS_VERSION='0.1.1-alpha20',PREVIOUS_SHA=OLD,EXPECTED_DIGEST=hashlib.sha256(b'archive').hexdigest(),PREVIOUS_DIGEST='c'*64,MOCK_STATE=str(state),MODE=mode)
   result=subprocess.run(['bash','-c',script],env=env,capture_output=True,text=True)
   return result,json.loads(state.read_text())
 def test_draft_tag_404_but_numeric_id_publishes(self):
  p,s=self.run_case('success');self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(s['patches'],1);self.assertFalse(s['release']['draft'])
 def test_partial_or_mismatched_release_never_publishes(self):
  for mode in ('existing-tag','existing-draft','listing-error','bad-digest','extra-asset','wrong-target','wrong-size','wrong-asset-id','duplicate','moved-tag','draft-changed'):
   with self.subTest(mode=mode):
    p,s=self.run_case(mode);self.assertNotEqual(p.returncode,0,p.stdout);self.assertEqual(s['patches'],0)

 def test_post_publish_tag_change_is_failure(self):
  p,s=self.run_case('post-patch-moved-tag');self.assertNotEqual(p.returncode,0);self.assertEqual(s['patches'],1)

if __name__=='__main__': unittest.main()

