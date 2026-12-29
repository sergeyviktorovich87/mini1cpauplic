#!/usr/bin/env python3
"""Owner-initiated, one-time, exact alpha28 Mini1C verifier repair; no app update."""
import fcntl, hashlib, importlib.util, json, os, stat, subprocess, sys, tempfile
from pathlib import Path
os.umask(0o077)
sys.dont_write_bytecode=True
if not sys.flags.isolated or sys.flags.optimize or os.geteuid()!=0:
    raise SystemExit('RUN_ROOT_PYTHON3_ISOLATED_REQUIRED')
P=Path('/usr/local/lib/mini1c-update/updater.py')
S=Path('/var/lib/mini1c-update'); C=Path('/etc/mini1c')
OLD='311769d4def85cfe0a2fac7878aa0969512a13ea0041032ffddcd5e58c81f6c4'
NEW='8914e79769ff18fd2ffb408e57d9fd6f327fb691f5ba00deb0137b8620211ab4'
GH='2b97bfda7384af0f6015b4dbe90e5179e85d875e0f074d83b29a38c62ac11bba'
V='0.1.1-alpha28'; COMMIT='0ef803aa81f787f40bd503ff9ab9e641a0b86446'
MAN='da19a1eecbea57577ea5633fe74b37c187ce3714a0a8d1c5f4a5de5a4f4851ef'
sha=lambda b:hashlib.sha256(b).hexdigest()
for d in (S,C,P.parent):
    st=d.lstat();assert stat.S_ISDIR(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o700,'UNSAFE_DIRECTORY'
fds=[]
for lock in (S/'lock',Path('/run/lock/mini1c-deploy.lock')):
    fd=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK);st=os.fstat(fd)
    assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022,'UNSAFE_LOCK'
    if lock==S/'lock':assert stat.S_IMODE(st.st_mode)==0o600,'UNSAFE_UPDATER_LOCK'
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);fds.append(fd)
st=P.lstat();assert stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o700,'UNSAFE_UPDATER'
old=P.read_bytes();assert sha(old) in (OLD,NEW),'UNEXPECTED_UPDATER_HASH'

def syncdir(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)

def write_atomic(path,data,mode,exclusive=False):
    fd,tmp=tempfile.mkstemp(prefix='.mini1c-reviewed-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);os.fchmod(f.fileno(),mode);f.flush();os.fsync(f.fileno())
        if exclusive:os.link(tmp,path)
        else:os.replace(tmp,path)
        syncdir(path.parent)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

with tempfile.TemporaryDirectory(prefix='tuf-review-',dir=S) as d:
    t=Path(d);source=t/'updater.py'
    url='https://raw.githubusercontent.com/sergeyviktorovich87/mini1cpauplic/6f797aa7731cc2865a31dd9128326f3df7a8452d/deploy/auto-update/updater.py'
    env={'PATH':'/usr/bin:/bin','HOME':str(t),'LC_ALL':'C.UTF-8'}
    subprocess.run(['/usr/bin/curl','-fsS','--noproxy','*','--proto','=https','--max-time','45','--max-filesize','100000','-o',str(source),url],env=env,check=True)
    new=source.read_bytes();assert sha(new)==NEW,'REVIEWED_SOURCE_SHA_MISMATCH'
    spec=importlib.util.spec_from_file_location('verified_updater',source);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
    u.root_dir(S);u.root_dir(C);u.root_dir(P.parent)
    selected=u.gh_binary();digest=u.gh_binary_digest(selected)
    print('MINI1C_GH_SHA',digest,flush=True)
    assert digest==GH,'DEDICATED_GH_REQUIRED_NO_CHANGES'
    saved=u.load_state(S)
    assert saved.get('channel_mode')==u.PUBLIC_MODE and saved.get('public_version')==V and saved.get('public_commit')==COMMIT and saved.get('highest_success')==V and 'failed' not in saved and 'highest_attempt' not in saved,'UNEXPECTED_UPDATE_ANCHOR'
    assert json.loads(u.only_root_file(C/u.PUBLIC_CONFIG,4096))==u.public_channel_marker(),'PUBLIC_CHANNEL_MISMATCH'
    assert u.installed(u.APP)==V and u.local_health(u.APP,V) and sha(u.installed_manifest(u.APP,V))==MAN,'UNEXPECTED_INSTALLED_RELEASE'
    pin=C/u.TUF_CACHE_PIN
    pin_exists=pin.exists() or pin.is_symlink()
    if pin_exists:assert u.only_root_file(pin,65).strip()==GH.encode(),'UNEXPECTED_CACHE_PIN'
    cache=S/u.TUF_CACHE_NAME
    assert not (cache.exists() or cache.is_symlink()),'EXISTING_CACHE_REVIEW_REQUIRED_NO_CHANGES'
    conf=t/'config';conf.mkdir(mode=0o700);(conf/u.TUF_CACHE_PIN).write_text(GH+'\n');u.CONFIG=conf
    work=t/'work';work.mkdir(mode=0o700)
    base='https://github.com/'+u.PUBLIC_REPO+'/releases/download/v'+V+'/'
    names=u.release_names(V,True)
    assets=[(1951798,'294985379da54e2d92ddca52c52cbb5189f09fbf370d1d6543bb8f5eff90e41e'),(99,'218e1c7b01927de10ceaf567f9bfff8c75849e62ecce28de5b33da126ca20a08'),(11544,'50360b1a4949f880da9e53e93b7f1b1ae0494c2b9a861edeea2c85b875914116')]
    values=[]
    for name,(size,h) in zip(names,assets):
        raw=u.public_download(base+name,size);assert len(raw)==size and sha(raw)==h,'REVIEWED_ASSET_MISMATCH';values.append(raw)
    blob,checksum,bundle=values;assert u.verify_checksum(checksum,names[0])==assets[0][1],'CHECKSUM_MISMATCH'
    u.verify_attestation(blob,bundle,COMMIT,work)
    root=u.safe_unpack(blob,work);u.verify_package_target(root,V)
    assert sha((root/'MANIFEST.sha256').read_bytes())==MAN,'RUNTIME_MANIFEST_MISMATCH'
    verified_cache=u.tuf_cache(work)
    print('MINI1C_FRESH_TUF_SIGNATURE_OK',flush=True)
    assert u.gh_binary()==selected and u.gh_binary_digest(selected)==GH and P.read_bytes()==old and u.load_state(S)==saved and u.local_health(u.APP,V),'STATE_CHANGED_DURING_REVIEW'
    backup=Path(tempfile.mkdtemp(prefix='backup-tuf-',dir=P.parent));write_atomic(backup/'updater.py',old,0o700,True)
    if not pin_exists:write_atomic(pin,(GH+'\n').encode(),0o600,True)
    # Persist only the validated TUF metadata cache, never an exported root file.
    assert not (cache.exists() or cache.is_symlink()),'CACHE_CHANGED_DURING_REVIEW'
    os.rename(verified_cache,cache);syncdir(S)
    if sha(old)!=NEW:write_atomic(P,new,0o700)
    assert sha(P.read_bytes())==NEW,'INSTALLED_UPDATER_SHA_MISMATCH'
    print('MINI1C_TUF_UPDATER_READY',flush=True)
for fd in reversed(fds):os.close(fd)
