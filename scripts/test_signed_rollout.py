"""Disposable CI only: real OpenSSH proof + exact package through actual updater."""
import json, os, pathlib, subprocess, sys, tempfile, uuid
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
# Exercise the updater installed by the already-reviewed alpha18, not a candidate-supplied updater.
if len(sys.argv)>2 and sys.argv[2]=='0.1.1-alpha18':
    sys.path.insert(0,str(pathlib.Path('/opt/mini1c/releases')/sys.argv[2]/'deploy/auto-update'))
else:
    sys.path.insert(0,str(ROOT/'deploy/auto-update'))
import updater as u
sys.path.insert(0,str(ROOT/'deploy/auto-update/tests'))
from test_updater import FixtureAPI
archive, old, target, scratch = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3], pathlib.Path(sys.argv[4])
app=pathlib.Path('/opt/mini1c')
assert os.geteuid()==0 and os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
assert (app/'.rollout-fixture').read_text().strip()==os.environ['GITHUB_RUN_ID']+':'+os.environ['GITHUB_RUN_ATTEMPT']
assert archive.name==u.release_names(target)[0] and u.installed(app)==old and u.local_health(app,old)
with tempfile.TemporaryDirectory(dir=scratch,prefix='signed-rollout-') as tmp:
    path=pathlib.Path(tmp)
    for k in ('owner-test','wrong-test'):
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(path/k)],check=True)
    pub=(path/'owner-test.pub').read_text().split()[:2]
    signers=path/'signers';signers.write_text('mini1c-release namespaces="mini1c-vps-release" '+' '.join(pub)+'\n');signers.chmod(0o600)
    state=path/'state';state.mkdir(mode=0o700)
    blob=archive.read_bytes();checksum=pathlib.Path(str(archive)+'.sha256').read_bytes()
    def feed(k):
        sig=subprocess.check_output(['ssh-keygen','-Y','sign','-q','-f',str(path/k),'-n',u.NAMESPACE],input=checksum)
        return FixtureAPI(target,blob,checksum,sig)
    fd=u.app_data_fd(app)
    try:
        # Simulate the app's fixed marker with exactly its unprivileged UID/GID.
        def request(action,checked=None):
            rid=str(uuid.uuid4())
            name=app/'state'/u.REQUEST_NAME
            expected={'action':action,'request_id':rid}
            if checked is not None:expected['checked_request_id']=checked
            with name.open('x') as file:json.dump(expected,file)
            os.chown(name,u.APP_UID,u.APP_UID);name.chmod(0o600)
            value=u.consume_request(fd)
            assert value==expected and not name.exists()
            return value
        try:u.process_bridge(fd,feed('wrong-test'),signers,app,state,request('check'))
        except u.UpdateError:pass
        else:raise AssertionError('untrusted signer accepted')
        assert u.installed(app)==old and u.local_health(app,old)
        assert u.process_bridge(fd,feed('owner-test'),signers,app,state,request('check'))==('available',old,target)
        status=u.status_or_none(fd);assert status['state']=='available' and status['installed']==old and status['available']==target
        assert u.installed(app)==old and 'failed' not in u.load_state(state)
        assert u.process_bridge(fd,feed('owner-test'),signers,app,state,request('apply',status['request_id']))==('updated',target,None)
        assert u.local_health(app,target) and u.status_or_none(fd)['installed']==target
        assert u.process_bridge(fd,feed('owner-test'),signers,app,state,request('check'))==('up_to_date',target,None)
        print('MINI_REAL_SIGNED_UPDATER_OK')
    finally:os.close(fd)
