#!/usr/bin/env python3
"""One-time root bootstrap for already activated alpha20, reviewed SHA only.

This helper itself must be obtained from the independently reviewed source
commit and hash-verified before execution. It uses the already installed
alpha20 trust implementation, not code downloaded from an arbitrary release.
"""
import argparse,fcntl,hashlib,hmac,os,pathlib,re,stat,subprocess,sys,tempfile,types
sys.dont_write_bytecode=True
LIB=pathlib.Path("/usr/local/lib/mini1c-update")
RUNTIME=LIB/"updater.py"
APP=pathlib.Path("/opt/mini1c")
STATE=pathlib.Path("/var/lib/mini1c-update")
LOCK=STATE/"lock"
PREDECESSOR_SOURCE="ef471aa3a417ac68f804cfac9e45494f34afd815"
PREDECESSOR_MANIFEST_SHA="f15543c5d6c719aa15ef22bc1d93467f73f81080d8ebd16b7af42c4ade9cd714"
PREDECESSOR_HELPER_SHA="4eda4d7bb684f46aa5057783d6b2e1100b86dc50d56306c2c7ef4ee5ae881bd8"
OLD="0.1.1-alpha20";TARGET="0.1.1-alpha21"

def fail(message):raise RuntimeError(message)

def require(condition,message):
    if not condition:fail(message)

def private_runtime():
    d=LIB.lstat();p=RUNTIME.lstat()
    require(stat.S_ISDIR(d.st_mode) and d.st_uid==0 and stat.S_IMODE(d.st_mode)==0o700,"PRIVATE_UPDATER_DIRECTORY_REQUIRED")
    require(stat.S_ISREG(p.st_mode) and p.st_uid==0 and p.st_nlink==1 and stat.S_IMODE(p.st_mode)==0o700,"PRIVATE_UPDATER_RUNTIME_REQUIRED")

def root_directory(path,private=False):
    st=path.lstat()
    require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and (not private or stat.S_IMODE(st.st_mode)==0o700),"ROOT_DIRECTORY_UNTRUSTED")

def trusted_bytes(path,limit,mode=None):
    f=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(f)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o022 and (mode is None or stat.S_IMODE(st.st_mode)==mode) and 0<st.st_size<=limit,"ROOT_FILE_UNTRUSTED")
        with os.fdopen(f,"rb",closefd=False) as read:
            data=read.read(limit+1)
        require(len(data)==st.st_size and len(data)<=limit,"ROOT_FILE_SIZE_CHANGED")
        return data
    finally:os.close(f)

def verify_predecessor_bytes(manifest,helper,image_label):
    require(hashlib.sha256(manifest).hexdigest()==PREDECESSOR_MANIFEST_SHA,"ALPHA20_INSTALLED_MANIFEST_NOT_PINNED")
    require(hmac.compare_digest(image_label,PREDECESSOR_MANIFEST_SHA),"ALPHA20_RUNNING_IMAGE_MANIFEST_NOT_PINNED")
    matches=[line for line in manifest.splitlines() if line.endswith(b"  deploy/auto-update/updater.py")]
    require(matches==[(PREDECESSOR_HELPER_SHA+"  deploy/auto-update/updater.py").encode("ascii")],"ALPHA20_REVIEWED_UPDATER_MANIFEST_ROW_MISMATCH")
    require(hashlib.sha256(helper).hexdigest()==PREDECESSOR_HELPER_SHA,"ALPHA20_INSTALLED_UPDATER_BYTES_MISMATCH")

def verified_predecessor_bytes():
    # Static verification uses only this independently reviewed bootstrap
    # script and fixed root paths; never execute the installed verifier itself
    # before checking its exact reviewed runtime manifest row and bytes.
    for d in (APP.parent,APP,APP/"releases",APP/"releases"/OLD):root_directory(d)
    private_runtime()
    manifest=trusted_bytes(APP/"releases"/OLD/"MANIFEST.sha256",4*1024*1024)
    helper=trusted_bytes(RUNTIME,2*1024*1024,0o700)
    env=trusted_bytes(APP/".env",65536)
    require([line for line in env.splitlines() if line.startswith(b"MINI_IMAGE=")]==[("MINI_IMAGE=mini1c:"+OLD).encode()],"ALPHA20_INSTALLED_VERSION_NOT_PINNED")
    actual=subprocess.check_output(["/usr/bin/docker","inspect","-f","{{.Config.Image}} {{.Image}} {{.State.Running}} {{.State.Health.Status}}","mini1c-app-1"],stderr=subprocess.DEVNULL,timeout=15).decode().split()
    require(len(actual)==4 and actual[0]=="mini1c:"+OLD and re.fullmatch(r"sha256:[0-9a-f]{64}",actual[1]) and actual[2:]==["true","healthy"],"ALPHA20_RUNNING_IMAGE_UNCONFIRMED")
    label=subprocess.check_output(["/usr/bin/docker","image","inspect","-f",'{{index .Config.Labels "org.mini1c.release-manifest"}}',actual[1]],stderr=subprocess.DEVNULL,timeout=15).decode().strip()
    verify_predecessor_bytes(manifest,helper,label)
    return helper

def load_verified_predecessor():
    # No import machinery / stale .pyc. Compile the exact checked bytes once.
    data=verified_predecessor_bytes()
    old=types.ModuleType("old_verified_updater");old.__file__=str(RUNTIME)
    exec(compile(data,str(RUNTIME),"exec",dont_inherit=True),old.__dict__)
    return old,data

def save_runtime(candidate,verified_original):
    private_runtime()
    original=trusted_bytes(RUNTIME,2*1024*1024,0o700);data=candidate.read_bytes()
    require(hmac.compare_digest(original,verified_original),"ALPHA20_UPDATER_CHANGED_AFTER_VERIFICATION")
    require(0<len(original)<=2*1024*1024 and 0<len(data)<=2*1024*1024,"UPDATER_RUNTIME_SIZE")
    # Keep private old bytes for support; never remove a working trust root.
    fd,backup=tempfile.mkstemp(prefix="updater-pre-alpha21-",dir=LIB)
    with os.fdopen(fd,"wb") as file:file.write(original);file.flush();os.fsync(file.fileno())
    fd,new=tempfile.mkstemp(prefix=".updater-next-",dir=LIB)
    try:
        with os.fdopen(fd,"wb") as file:file.write(data);file.flush();os.fchmod(file.fileno(),0o700);os.fsync(file.fileno())
        os.replace(new,RUNTIME)
        d=os.open(LIB,os.O_DIRECTORY|os.O_RDONLY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(new):os.unlink(new)

def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("version");parser.add_argument("commit");parser.add_argument("runtime_sha")
    args=parser.parse_args(argv);os.umask(0o077)
    require(os.geteuid()==0,"ROOT_REQUIRED")
    require(args.version==TARGET and re.fullmatch(r"[a-f0-9]{40}",args.commit) and re.fullmatch(r"[a-f0-9]{64}",args.runtime_sha),"EXACT_APPROVAL_REQUIRED")
    private_runtime();root_directory(STATE,private=True)
    lfd=os.open(LOCK,os.O_WRONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(lfd,"a") as lock:
        st=os.fstat(lock.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600,"UPDATER_LOCK_NOT_TRUSTED")
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:fail("UPDATE_IN_PROGRESS")
        old,verified_original=load_verified_predecessor()
        require(old.PUBLIC_REPO=="sergeyviktorovich87/mini1cpauplic" and old.PUBLIC_REPO_ID==1511372361 and old.OWNER_ID==53120168,"EXACT_PUBLIC_ORIGIN_REQUIRED")
        require(old.APP==APP and old.STATE==STATE and old.LOCK==LOCK,"EXACT_UPDATER_PATHS_REQUIRED")
        state=old.load_state(old.STATE)
        require(state.get("channel_mode")==old.PUBLIC_MODE and state.get("public_version")==OLD and state.get("public_commit")==PREDECESSOR_SOURCE and state.get("highest_success")==OLD and "failed" not in state and "highest_attempt" not in state and state.get("migration_pending") is None,"ALPHA20_ANCHOR_REQUIRED")
        require(old.installed(old.APP)==OLD and old.local_health(old.APP,OLD),"ALPHA20_HEALTH_REQUIRED")
        prior=old.installed_manifest(old.APP,OLD)
        api,signers=old.configured_channel(old.CONFIG,old.STATE)
        require(getattr(api,"public_attestation",False) is True,"PUBLIC_CHANNEL_REQUIRED")
        require(hmac.compare_digest(api.bootstrap_manifest(state["public_commit"]),prior),"ALPHA20_SOURCE_MANIFEST_MISMATCH")
        selected=old.select_release(api.releases(),OLD,True)
        require(selected is not None and selected[0]==TARGET,"ALPHA21_PROMOTED_RELEASE_REQUIRED")
        require(api.release_source(TARGET,state["public_commit"])==args.commit,"APPROVED_SOURCE_CHANGED")
        z,s,b=old.release_names(TARGET,True);assets=selected[1]
        checksum=api.asset(assets[s],4096);bundle=api.asset(assets[b],old.MAX_BUNDLE)
        digest=old.verify_checksum(checksum,z)
        with tempfile.TemporaryDirectory(prefix="migration-helper-",dir=old.STATE) as d:
            work=pathlib.Path(d);blob=api.asset(assets[z],old.MAX_ZIP)
            require(hmac.compare_digest(hashlib.sha256(blob).hexdigest(),digest),"OUTER_CHECKSUM_MISMATCH")
            old.verify_attestation(blob,bundle,args.commit,work)
            root=old.safe_unpack(blob,work);old.verify_package_target(root,TARGET)
            manifest=(root/"MANIFEST.sha256").read_bytes()
            require(hashlib.sha256(manifest).hexdigest()==args.runtime_sha,"APPROVED_MANIFEST_MISMATCH")
            before=old.migration_hashes(prior);after=old.migration_hashes(manifest)
            require(set(after)-set(before)=={"ledger/migrations/0022_party_registry_details.py"} and all(after.get(p)==h for p,h in before.items()),"MIGRATION_SCOPE_MISMATCH")
            api.verify_repo();require(api.release_source(TARGET,state["public_commit"])==args.commit,"APPROVED_RELEASE_CHANGED")
            require(old.installed(old.APP)==OLD and old.local_health(old.APP,OLD) and old.installed_manifest(old.APP,OLD)==prior,"ALPHA20_WITNESS_CHANGED")
            save_runtime(root/"deploy/auto-update/updater.py",verified_original)
    # A timer that runs between releasing the lock and the new explicit
    # transaction can only verify+hold the schema-changing package; if any
    # root task acquires the lock, explicit command exits nonzero, not READY.
    return subprocess.call(["/usr/bin/python3",str(RUNTIME),"--apply-reviewed-migration",args.version,args.commit,args.runtime_sha])

if __name__=="__main__":
    try:sys.exit(main())
    except Exception as e:
        # Keep diagnostics generic; no remote data, address, token or DB value.
        print("MINI1C_MIGRATION_BOOTSTRAP_STOP",str(e) if isinstance(e,RuntimeError) else type(e).__name__,file=sys.stderr)
        sys.exit(1)
