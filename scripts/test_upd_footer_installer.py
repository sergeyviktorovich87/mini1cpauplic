"""Non-deployable test: exercise extracted rollback policy and Docker writer detection.
No /opt, Docker, real data, updater, package or release modifications.
"""
import os, subprocess, tempfile
from pathlib import Path
src=Path(__file__).resolve().parents[1]/"deploy/update-pilot.sh"
s=src.read_text()
def fn(start,end):
 return s[s.index(start):s.index(end)]
def run(script,env=None):
 return subprocess.run(['bash','-c',script],env=dict(os.environ,**(env or {})),capture_output=True,text=True)
assert run('bash -n '+str(src)).returncode==0
print('INSTALLER_SYNTAX_OK')
cleanup=fn('cleanup() {','trap cleanup EXIT')
with tempfile.TemporaryDirectory() as d:
 d=Path(d)
 for case,flag,forbid in [('safe','MINI_ROLLBACK_0.1.1-alpha34_OK',False),('unknown_graph','MINI_ROLLBACK_DENIED_COMBINED_STATE',True),('typed_draft','MINI_ROLLBACK_DENIED_COMBINED_STATE',True),('typed_issued','MINI_ROLLBACK_DENIED_COMBINED_STATE',True),('seller_defaults','MINI_ROLLBACK_DENIED_COMBINED_STATE',True),('row_drift','MINI_ROLLBACK_DENIED_ROW_DRIFT',True),('writer','MINI_MAINTENANCE_STOP_UNCONFIRMED',True),('workspace_drift','MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED',True),('committed_new_data_and_scope_revision','MINI_ROLLBACK_DENIED_COMBINED_STATE',True),('invalid_workspace_and_protected','MINI_ROLLBACK_DENIED_WORKSPACE_STATE',True),('backup_unverified','MINI_ROLLBACK_DENIED_BACKUP',True),('no_trial','MINI_ROLLBACK_DENIED_ROW_DRIFT',True)]:
  r=run('''
cd "$TEMP_TEST"
stopped=1
stopped_workspace=scope
stopped_fingerprint=fp
trial_old_verified=1
old=mini1c:0.1.1-alpha34
old_version=0.1.1-alpha34
old_id=verified
env_backup=env-backup
trial=/path/not/our/trial
[[ "$SCENARIO" != no_trial ]] || trial_old_verified=0
stop_for_guard(){ [[ "$SCENARIO" != writer ]]; }
workspace_guard(){ [[ "$SCENARIO" != invalid_workspace_and_protected ]]; }
workspace_snapshot(){ if [[ "$SCENARIO" == workspace_drift || "$SCENARIO" == committed_new_data_and_scope_revision ]];then echo drift;else echo scope;fi; }
combined_guard(){
 if [[ "$3" == old-compatible ]];then [[ "$SCENARIO" != unknown_graph && "$SCENARIO" != typed_draft && "$SCENARIO" != typed_issued && "$SCENARIO" != seller_defaults && "$SCENARIO" != committed_new_data_and_scope_revision && "$SCENARIO" != invalid_workspace_and_protected ]]
 elif [[ "$3" == fingerprint ]];then if [[ "$SCENARIO" == row_drift ]];then echo drift;else echo fp;fi
 else return 1;fi
}
backup_ready(){ [[ "$SCENARIO" != backup_unverified ]]; }
image_id(){ echo verified; }
cp(){ echo MOCK_ENV_RESTORED; }
docker(){ echo MOCK_OLD_APP_START; }
live_ok(){ true; }
live_mode_ok(){ true; }
'''+cleanup+'\nfalse; cleanup\n',{'SCENARIO':case,'TEMP_TEST':str(d)})
  assert r.returncode==1 and flag in r.stdout,(case,r.stdout,r.stderr)
  assert ('MOCK_OLD_APP_START' not in r.stdout)==forbid,(case,r.stdout)
  print('ROLLBACK_POLICY_OK',case)
 writer=fn('state_writers_stopped() {','stop_for_guard() {')
 (d/'state').mkdir()
 for name,src_mount,expect in [('disjoint','/not/related',True),('state',str(d/'state'),False),('ancestor',str(d),False),('descendant',str(d/'state/file'),False),('root','/',False),('none','',True)]:
  r=run('''
cd "$TEMP_TEST"
docker(){
 if [[ "$1" == ps ]];then printf '%s\n' abcd1234efab
 elif [[ "$1" == inspect ]];then printf '%s\n' "$MOUNT"
 else return 1;fi
}
'''+writer+'\nstate_writers_stopped\n',{'TEMP_TEST':str(d),'MOUNT':src_mount})
  assert (r.returncode==0)==expect,(name,r.stdout,r.stderr)
  print('WRITER_POLICY_OK',name)
# Readback-only retry after a confirmed stop. All Docker commands mocked;
# old single-read implementation fails the transient/stale-readback test.
start=s.index('stop_for_guard() {')
stop=s[start:s.index('if [[ "$old" != "$new" ]];then',start)]
with tempfile.TemporaryDirectory() as d:
 d=Path(d)
 for case,ok,checks,queries in [('stale',True,1,2),('stable',True,1,1),('persistent',False,0,5),('invalid',False,0,1),('query_error',False,0,1),('writer',False,1,1),('stop_error',False,0,0)]:
  for file in ('stops','queries','writer_checks'):(d/file).write_text('0')
  r=run('''
cd "$TEMP_TEST"
bump(){ n=$(cat "$1");printf '%s' "$((n+1))" > "$1"; }
sleep(){ true; }
docker(){
 if [[ "$*" == 'compose stop app' ]];then bump stops;[[ "$SCENARIO" != stop_error ]];return;fi
 if [[ "$*" == 'compose ps -q app' ]];then
  bump queries
  case "$SCENARIO" in
   query_error) return 9;;
   invalid) echo 'not-a-container';;
   persistent) echo abcd1234efab;;
   stale) if [[ $(cat queries) == 1 ]];then echo abcd1234efab;fi;;
  esac
  return 0
 fi
 return 19
}
state_writers_stopped(){ bump writer_checks;[[ "$SCENARIO" != writer ]]; }
'''+stop+'\nstop_for_guard\n',{'SCENARIO':case,'TEMP_TEST':str(d)})
  assert (r.returncode==0)==ok,(case,r.stdout,r.stderr)
  assert int((d/'stops').read_text())==1
  assert int((d/'queries').read_text())==queries
  assert int((d/'writer_checks').read_text())==checks
  print('STOP_READBACK_POLICY_OK',case)
