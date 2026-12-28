#!/usr/bin/python3
"""One-shot owner recovery with separately verified official, fresh TUF root."""
import fcntl, hashlib, importlib.util, json, os, stat, sys, tempfile, time
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, HTTPSHandler
import ssl
sys.dont_write_bytecode=True
os.umask(0o077)
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
OLD='fb8004881f3be90007af8d2ebe2f79f58a9d3e37de5cb3c4429af1634edae2f8'
NEW='311769d4def85cfe0a2fac7878aa0969512a13ea0041032ffddcd5e58c81f6c4'
ROOT_SHA='b751601b8a079b8cbacff365715fa4f4dd769f90aed105cf517debc3903fcd91'
ROOT_BYTES=39439
FETCHED=1798453500
ROOT_URL='https://raw.githubusercontent.com/sergeyviktorovich87/mini1cpauplic/db5f64d957caebc60f37dad0482987c23a6fc899/audit/trusted-root-20261228T102500Z.jsonl'
APP=Path('/opt/mini1c')
STATE=Path('/var/lib/mini1c-update')
CONFIG=Path('/etc/mini1c')
LIB=Path('/usr/local/lib/mini1c-update')
FILE=LIB/'updater.py'
V25='0.1.1-alpha25'; V26='0.1.1-alpha26'; V27='0.1.1-alpha27'
PINS={
 V25:dict(commit='e7f67a0f0d3ef5876755613ef10ac18cbd29ee46',manifest='010a5bab6e51c68af4c2fde7d12f18629caa99463e7b26cb5523aad3fe846e07'),
 V26:dict(commit='056a9129b3334fac6286e902db153b295de4f1f1',manifest='f1ae3cf46ffa4ba0c35fb142bed461acec041c56ea3552f0a043d7bcee6d84d5',zip='dafda0f13cf37610ddc8267c7748b4fef1dcf6f0ab487acf2823d7fb5dfe2318',zip_bytes=1943603,bundle='ffa64ef77a4cf0e5653268d91533d5c9e87680428e621f3a833172568ede4ec5',bundle_bytes=11399,checksum='0bbabede7a934c610a9fa0633059a938fb708e9e14636cd53713831e9b4acdbc'),
 V27:dict(commit='f54e52c835f252641eec0eae9edb95a33d959b60',manifest='7f15f85507e425c162b808880cf6e54860e90ee5b7c485cbdd4f6b3c51772a7d',zip='48275f856a2a6c02fd6f66cc46176d0872f354dd2b53eb6266071311932fff8f',zip_bytes=1947607,bundle='ab4b3b6da0b781d961cab9ea9fd4332079e0a4bb0e73c77f9a585b1a52a70051',bundle_bytes=11587,checksum='7344def95881f534114ef9c1a14551c646872aeb3c208673f44bc6f1e2270768')
}
def root_fresh(data):
    need(-60<=time.time()-FETCHED<=7200,'INDEPENDENT_ROOT_EXPIRED_OR_CLOCK_WRONG')
    need(len(data)==ROOT_BYTES and sha(data)==ROOT_SHA,'INDEPENDENT_ROOT_HASH_MISMATCH')
    return data
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def fetch_root():
    opener=build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(ROOT_URL,timeout=20) as r:
        need(r.status==200,'ROOT_DOWNLOAD_STATUS')
        data=r.read(ROOT_BYTES+1)
    return root_fresh(data)
def file_checked():
    s=FILE.lstat()
    need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o700,'UPDATER_FILE_INVALID')
    data=FILE.read_bytes()
    need(sha(data) in (OLD,NEW),'UNEXPECTED_HOST_UPDATER')
    return data
def loader(expected):
    data=file_checked()
    need(sha(data)==expected,'UPDATER_HASH_CHANGED')
    # Execute exactly the checked bytes in a fresh module, not a second file read.
    import types
    u=types.ModuleType('mini_recovery_verified_'+expected[:8])
    u.__file__=str(FILE)
    exec(compile(data,str(FILE),'exec'),vars(u))
    need(u.main.__globals__ is u.verify_attestation.__globals__ is vars(u),'UPDATER_MODULE_INVALID')
    need(u.APP==APP and u.STATE==STATE and u.CONFIG==CONFIG and u.LOCK==STATE/'lock','UPDATER_PATH_MISMATCH')
    return u
def anchor(u,v):
    need(v in PINS and u.installed(APP)==v and u.local_health(APP,v),'CURRENT_APP_NOT_HEALTHY')
    need(sha(u.installed_manifest(APP,v))==PINS[v]['manifest'],'INSTALLED_MANIFEST_MISMATCH')
    s=u.load_state(STATE)
    need(s.get('channel_mode')==u.PUBLIC_MODE and s.get('public_version')==v and s.get('public_commit')==PINS[v]['commit'] and s.get('highest_success')==v and not s.get('failed') and 'highest_attempt' not in s,'CURRENT_ANCHOR_MISMATCH')
    need(json.loads(u.only_root_file(CONFIG/u.PUBLIC_CONFIG,4096))==u.public_channel_marker(),'PUBLIC_CHANNEL_MISMATCH')
    return s
def verify_only(u,blob,bundle,commit,work,v,root):
    k=PINS[v]
    need(commit==k['commit'] and len(blob)==k['zip_bytes'] and sha(blob)==k['zip'] and len(bundle)==k['bundle_bytes'] and sha(bundle)==k['bundle'],'UNEXPECTED_RELEASE_PIN')
    original=u.current_trusted_roots
    try:
        # Official verifier remains unchanged, with the separately TUF-verified
        # exact trust material; this callback never exists on disk in updater.py.
        u.current_trusted_roots=lambda p,env:root_fresh(root)
        u.verify_attestation(blob,bundle,commit,work)
    finally:
        u.current_trusted_roots=original
def lock(p,exact=False):
    fd=os.open(p,os.O_WRONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        s=os.fstat(fd)
        need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1 and not s.st_mode&0o022 and (not exact or stat.S_IMODE(s.st_mode)==0o600),'LOCK_INVALID')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        return fd
    except BaseException:
        os.close(fd);raise
def syncdir():
    fd=os.open(LIB,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
def durable(data,mode,prefix):
    fd,name=tempfile.mkstemp(prefix=prefix,dir=LIB)
    with os.fdopen(fd,'wb') as f:
        os.fchmod(f.fileno(),mode);f.write(data);f.flush();os.fsync(f.fileno())
    return Path(name)
def bootstrap(root):
    locks=[]
    try:
        locks.append(lock(STATE/'lock',True))
        locks.append(lock(Path('/run/lock/mini1c-deploy.lock')))
        before=file_checked()
        if sha(before)==NEW:
            u=loader(NEW);v=u.installed(APP);anchor(u,v)
            print('MINI_HOST_UPDATER_ALREADY_ALPHA26',v,flush=True)
            return
        need(sha(before)==OLD,'UNEXPECTED_HOST_UPDATER')
        u=loader(OLD);saved=anchor(u,V25)
        z,c,a=u.release_names(V26,True);base='https://github.com/'+u.PUBLIC_REPO+'/releases/download/v'+V26+'/'
        checksum=u.public_download(base+c,4096)
        need(len(checksum)==99 and sha(checksum)==PINS[V26]['checksum'],'CHECKSUM_PIN_MISMATCH')
        digest=u.verify_checksum(checksum,z)
        need(digest==PINS[V26]['zip'],'ZIP_CHECKSUM_MISMATCH')
        bundle=u.public_download(base+a,u.MAX_BUNDLE)
        blob=u.public_download(base+z,u.MAX_ZIP)
        with tempfile.TemporaryDirectory(prefix='bootstrap-',dir=STATE) as d:
            work=Path(d)
            verify_only(u,blob,bundle,PINS[V26]['commit'],work,V26,root)
            package=u.safe_unpack(blob,work);u.verify_package_target(package,V26)
            need(sha((package/'MANIFEST.sha256').read_bytes())==PINS[V26]['manifest'],'CANDIDATE_MANIFEST_MISMATCH')
            candidate=(package/'deploy/auto-update/updater.py').read_bytes()
            need(sha(candidate)==NEW,'CANDIDATE_UPDATER_MISMATCH')
            compile(candidate,str(FILE),'exec')
            need(file_checked()==before and anchor(u,V25)==saved,'STATE_CHANGED_STOP')
            backup=durable(before,0o600,'updater-alpha25-backup.');syncdir()
            nxt=durable(candidate,0o700,'updater-alpha26-next.')
            os.replace(nxt,FILE);syncdir()
            print('MINI_HOST_UPDATER_ALPHA26_READY',backup,flush=True)
    finally:
        for fd in reversed(locks):os.close(fd)
def run_next(root,before,after):
    u=loader(NEW)
    anchor(u,before)
    original=u.verify_attestation
    original_roots=u.current_trusted_roots
    calls=0
    def checked(blob,bundle,commit,work):
        nonlocal calls
        calls+=1
        need(calls==1,'UNEXPECTED_SECOND_SIGNATURE_CHECK')
        # Called by official main only, after source/checksum checks and under its OS lock.
        anchor(u,before)
        k=PINS[after]
        need(commit==k['commit'] and len(blob)==k['zip_bytes'] and sha(blob)==k['zip'] and len(bundle)==k['bundle_bytes'] and sha(bundle)==k['bundle'],'UNEXPECTED_RELEASE_PIN')
        try:
            u.current_trusted_roots=lambda p,env:root_fresh(root)
            original(blob,bundle,commit,work)
        finally:
            u.current_trusted_roots=original_roots
    try:
        u.verify_attestation=checked
        rc=u.main([])
    finally:
        u.verify_attestation=original
        u.current_trusted_roots=original_roots
    actual=u.installed(APP)
    print('MINI_OFFLINE_ATTEMPT_RESULT',before,after,rc,'installed',actual,flush=True)
    if rc!=0 or actual!=after:return False
    anchor(u,after)
    return True
def main():
    need(os.geteuid()==0,'ROOT_REQUIRED')
    for d in (LIB,STATE,CONFIG):
        s=d.lstat();need(stat.S_ISDIR(s.st_mode) and s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o700,'PRIVATE_ROOT_DIRECTORY_REQUIRED')
    root=fetch_root()
    bootstrap(root)
    u=loader(NEW);v=u.installed(APP);anchor(u,v)
    if v==V25:
        if not run_next(root,V25,V26):return 1
        v=V26
    if v==V26:
        if not run_next(root,V26,V27):return 1
        v=V27
    anchor(loader(NEW),V27)
    print('MINI1C_ALPHA27_VERIFIED_READY',flush=True)
    return 0
if __name__=='__main__':
    try:sys.exit(main())
    except Exception as e:
        print('MINI_RECOVERY_STOP',str(e),file=sys.stderr,flush=True)
        sys.exit(1)
