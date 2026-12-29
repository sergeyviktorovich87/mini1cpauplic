#!/usr/bin/env python3
"""One-shot owner-approved migration .31 -> .32; exact reviewed constants only.

Invoke once as root with Python -I. Never install this script as a timer,
modify updater.py, accept release data from an app request, or re-anchor state.
Unfinalized template refuses to run.
"""
import fcntl, hashlib, hmac, json, os, re, signal, stat, subprocess, sys, types
from pathlib import Path
OLD="0.1.1-alpha31"
TARGET="0.1.1-alpha32"
OLD_COMMIT="e027f5a820991f36556ce1dd7e8ad66e9bc01ef9"
TARGET_COMMIT="2d7957d4fc10411851f55db9fe8fd9958777fcee"
OLD_MANIFEST="5471031d7f6e5e0eef87ae1dde4df1089f69591fc28bbc91315a1d7cac391f79"
TARGET_MANIFEST="00e69bd71c137f2610087a86e19439eb8da0526ba3307f196337057bb81b4385"
NEW_MIGRATION="ledger/migrations/0022_realization_illustrated_copy.py"
NEW_MIGRATION_SHA="f43286f4e6f0823bdedb6e84742b1ae378bd2dfcddf13368178c2b9c3b9e3d9f"
NEW_DDL_SHA="68e6371a14a8ad2d48c38edcca6b142407c660267705fae20209d4a84a0b5960"
UPDATER_SHA="8914e79769ff18fd2ffb408e57d9fd6f327fb691f5ba00deb0137b8620211ab4"
ZIP_SHA="a97ee8ca4192b51dd9b24a334e60dfd3421cf2b1c92d74cb6e170c1272c95ee3"
CHECKSUM_SHA="78d9996907e17b04c1d731b073c2a82c227a7ff95a40774a17c6eae3163a4f64"
# Exact stable publication pins, independently verified from release metadata.
RELEASE_ID=501700110
ASSETS={'Mini-1C-v0.1.1-alpha32-pilot.zip': (961938366, 2007287, 'a97ee8ca4192b51dd9b24a334e60dfd3421cf2b1c92d74cb6e170c1272c95ee3'), 'Mini-1C-v0.1.1-alpha32-pilot.zip.sha256': (961938360, 99, '78d9996907e17b04c1d731b073c2a82c227a7ff95a40774a17c6eae3163a4f64'), 'Mini-1C-v0.1.1-alpha32-pilot.zip.intoto.jsonl': (961938364, 11352, 'adb88264394c083d5e7291ba10b22f2e486157e723986acf5b18f5b07724eadc')}
UPDATER=Path("/usr/local/lib/mini1c-update/updater.py")
APP=Path("/opt/mini1c")
STATE=Path("/var/lib/mini1c-update")
CONFIG=Path("/etc/mini1c")
class BridgeError(Exception):pass
def require(ok,code):
    if not ok:raise BridgeError(code)
def digest(raw):return hashlib.sha256(raw).hexdigest()
def same(raw,pin):return hmac.compare_digest(digest(raw),pin)
def validate_pins():
    require(type(RELEASE_ID) is int and RELEASE_ID>0 and type(ASSETS) is dict,"FINAL_STABLE_RELEASE_PINS_REQUIRED")
    z="Mini-1C-v"+TARGET+"-pilot.zip"
    require(set(ASSETS)=={z,z+".sha256",z+".intoto.jsonl"},"EXACT_ASSET_SET_REQUIRED")
    require(all(type(v) is tuple and len(v)==3 and type(v[0]) is int and v[0]>0 and type(v[1]) is int and v[1]>0 and isinstance(v[2],str) and re.fullmatch(r"[a-f0-9]{64}",v[2]) for v in ASSETS.values()),"EXACT_ASSET_PINS_REQUIRED")
    require(ASSETS[z][1:]==(2007287,ZIP_SHA) and ASSETS[z+".sha256"][1:]==(99,CHECKSUM_SHA),"LOCAL_ARCHIVE_PINS_DIFFER")
    require(len({v[0] for v in ASSETS.values()})==3,"DUPLICATE_ASSET_ID")
def trusted_updater():
    # Check every ancestor, then open a regular root-only file descriptor and
    # execute exactly the verified bytes, not a second path lookup.
    for p in (UPDATER.parent,*UPDATER.parent.parents):
        st=p.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,"UPDATER_ANCESTOR_UNTRUSTED")
    st=UPDATER.parent.lstat()
    require(stat.S_IMODE(st.st_mode)==0o700,"UPDATER_PRIVATE_DIRECTORY_REQUIRED")
    fd=os.open(UPDATER,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o700 and st.st_nlink==1 and 0<st.st_size<=1024*1024,"UPDATER_FILE_UNTRUSTED")
        raw=f.read(1024*1024+1)
    require(len(raw)==st.st_size and same(raw,UPDATER_SHA),"REPAIRED_UPDATER_HASH_MISMATCH")
    u=types.ModuleType("mini1c_exact_reviewed_updater")
    u.__file__=str(UPDATER)
    sys.dont_write_bytecode=True
    exec(compile(raw,str(UPDATER),"exec"),u.__dict__)
    require((u.APP,u.STATE,u.CONFIG,u.LOCK)==(APP,STATE,CONFIG,STATE/"lock") and u.PUBLIC_REPO=="sergeyviktorovich87/mini1cpauplic" and u.PUBLIC_REPO_ID==1511372361 and u.OWNER_ID==53120168,"UPDATER_IDENTITY_MISMATCH")
    return u

def pinned_feed(u):
    class Exact(u.PublicGitHub):
        def _exact_release(self,release):
            require(type(release) is dict and release.get("id")==RELEASE_ID and release.get("tag_name")=="v"+TARGET and release.get("target_commitish")==TARGET_COMMIT and release.get("draft") is False and release.get("prerelease") is False,"STABLE_RELEASE_PIN_MISMATCH")
            assets=release.get("assets")
            require(type(assets) is list and len(assets)==3 and all(type(a) is dict for a in assets),"STABLE_ASSET_SET_MISMATCH")
            require({a.get("name") for a in assets}==set(ASSETS),"STABLE_ASSET_NAME_MISMATCH")
            for a in assets:
                require((a.get("id"),a.get("size"))==ASSETS[a["name"]][:2] and a.get("state")=="uploaded","STABLE_ASSET_ID_SIZE_MISMATCH")
        def get_json(self,path):
            result=super().get_json(path)
            prefix="/repos/"+u.PUBLIC_REPO
            if path==prefix+"/git/commits/"+TARGET_COMMIT:
                require(type(result) is dict and result.get("sha")==TARGET_COMMIT and type(result.get("parents")) is list and len(result["parents"])==1 and result["parents"][0].get("sha")==OLD_COMMIT,"REVIEWED_SOLE_PARENT_MISMATCH")
            if path==prefix+"/releases/tags/v"+TARGET:self._exact_release(result)
            return result
        def releases(self):
            data=super().releases()
            target=[r for r in data if type(r) is dict and r.get("tag_name")=="v"+TARGET]
            require(len(target)==1,"EXACT_STABLE_RELEASE_ABSENT")
            self._exact_release(target[0])
            return data
        def main_descends(self,sha):
            # Stronger than stock ancestry: this one-shot approval is limited
            # to the reviewed exact protected main commit, not a later release.
            require(sha==TARGET_COMMIT and self.ref_commit("heads/main")==TARGET_COMMIT,"REVIEWED_MAIN_CHANGED")
        def release_source(self,v,current_sha):
            require((v,current_sha)==(TARGET,OLD_COMMIT),"UNAPPROVED_RELEASE_TRANSITION")
            commit=super().release_source(v,current_sha)
            require(commit==TARGET_COMMIT,"REVIEWED_SOURCE_CHANGED")
            return commit
        def asset(self,info,limit):
            pin=ASSETS.get(info.get("name"))
            require(pin is not None and (info.get("id"),info.get("size"))==pin[:2],"REVIEWED_ASSET_METADATA_CHANGED")
            raw=super().asset(info,limit)
            require(len(raw)==pin[1] and same(raw,pin[2]),"REVIEWED_ASSET_BYTES_CHANGED")
            return raw
    return Exact(STATE)

def exact_schema(u,app,current,root):
    require(app==APP and current==OLD,"UNAPPROVED_SCHEMA_TRANSITION")
    before=u.installed_manifest(app,current)
    after=(root/"MANIFEST.sha256").read_bytes()
    require(same(before,OLD_MANIFEST) and same(after,TARGET_MANIFEST),"REVIEWED_RUNTIME_MANIFEST_MISMATCH")
    old=u.migration_hashes(before);new=u.migration_hashes(after)
    require(NEW_MIGRATION not in old and new=={**old,NEW_MIGRATION:NEW_MIGRATION_SHA},"REVIEWED_MIGRATION_GRAPH_MISMATCH")
    require(same((root/NEW_MIGRATION).read_bytes(),NEW_MIGRATION_SHA),"REVIEWED_MIGRATION_BYTES_MISMATCH")
    return True

def readback(u):
    # No host-side access to application-controlled database paths. Read-only
    # query under the running non-root container and compare the exact DDL.
    require(u.installed(APP)==TARGET and u.local_health(APP,TARGET),"TARGET_HEALTH_UNCONFIRMED")
    require(same(u.installed_manifest(APP,TARGET),TARGET_MANIFEST),"TARGET_IMAGE_MANIFEST_UNCONFIRMED")
    code="""import hashlib,json,sqlite3
c=sqlite3.connect('file:/data/mini.sqlite3?mode=ro',uri=True,timeout=4)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
m=c.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name='0022_realization_illustrated_copy'").fetchone()
d=c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE tbl_name='ledger_realizationillustratedcopy' OR substr(name,1,22)='mini_realization_copy_' ORDER BY type,name").fetchall()
h=hashlib.sha256(json.dumps(d,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
if m!=(1,) or h!='"""+NEW_DDL_SHA+"""' or c.execute('PRAGMA foreign_key_check').fetchone() is not None:raise SystemExit(1)
print('MINI1C_EXACT_0022_READBACK_OK')"""
    reply=subprocess.check_output(["/usr/bin/docker","exec","--user","10001:10001","mini1c-app-1","python","-c",code],stderr=subprocess.DEVNULL,timeout=30)
    require(reply.strip()==b"MINI1C_EXACT_0022_READBACK_OK","TARGET_SCHEMA_READBACK_UNCONFIRMED")
    require(u.installed(APP)==TARGET and u.local_health(APP,TARGET) and same(u.installed_manifest(APP,TARGET),TARGET_MANIFEST),"TARGET_CHANGED_DURING_READBACK")
    print("MINI1C_EXACT_0022_READBACK_OK",flush=True)

def apply_exact(u,root,app):
    exact_schema(u,app,OLD,root)
    require(u.installed(app)==OLD and u.local_health(app,OLD),"PRE_INSTALL_HEALTH_CHANGED")
    env={k:os.environ[k] for k in ("LANG","LC_ALL","TZ") if k in os.environ}
    env["PATH"]="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
    # Preserve stock process-group signal-forwarding and use the exact signed
    # package installer. The installer acquires the second deployment lock.
    proc=subprocess.Popen(["/bin/bash",str(root/"deploy/update-pilot.sh"),"--approve-0022",TARGET_MANIFEST],cwd=app,env=env,start_new_session=True)
    handlers={}
    def forward(sig,_frame):
        try:os.killpg(proc.pid,sig)
        except ProcessLookupError:pass
    try:
        for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):handlers[sig]=signal.signal(sig,forward)
        rc=proc.wait()
    finally:
        for sig,handler in handlers.items():signal.signal(sig,handler)
    if rc!=0:return rc
    # Failed readback is not permission for an automatic rollback, re-anchor,
    # retry of a different version or deletion of any committed copy.
    readback(u)
    return 0

def check_anchor(u,current):
    s=u.load_state(STATE)
    expected=OLD_COMMIT if current==OLD else TARGET_COMMIT
    require(s.get("channel_mode")==u.PUBLIC_MODE and s.get("public_commit")==expected and s.get("public_version")==current and s.get("highest_success")==current,"EXACT_PUBLIC_ANCHOR_REQUIRED")
    if "highest_attempt" in s or "failed" in s:
        require(current==OLD and s.get("highest_attempt")==TARGET and s.get("failed")=={"version":TARGET,"sha256":ZIP_SHA,"public_commit":TARGET_COMMIT},"UNRELATED_FAILED_LATCH_HELD")
    return s

def run_locked(u,fd):
    u.root_dir(CONFIG)
    require(json.loads(u.only_root_file(CONFIG/u.PUBLIC_CONFIG,4096))==u.public_channel_marker(),"PUBLIC_CHANNEL_CONFIG_INVALID")
    current=u.installed(APP)
    require(current in (OLD,TARGET),"EXACT_ALPHA31_PREDECESSOR_REQUIRED")
    require(u.local_health(APP,current),"INSTALLED_HEALTH_UNCONFIRMED")
    s=check_anchor(u,current)
    if current==TARGET:
        # No network or state editing for already-complete exact installed
        # release; verify current image and schema and report its existing anchor.
        readback(u)
        print("MINI1C_ALPHA32_ALREADY_VERIFIED",flush=True)
        return
    require(same(u.installed_manifest(APP,current),OLD_MANIFEST),"EXACT_ALPHA31_RUNTIME_REQUIRED")
    api=pinned_feed(u)
    api.verify_repo()
    # Existing app requests are not a migration approval. Leave them to the
    # ordinary request poller, which rejects stale checked IDs.
    u.publish_status(fd,"checking",OLD)
    result=u.run_update(api,None,APP,STATE,retry=("failed" in s),health=u.local_health,apply=lambda root,app:apply_exact(u,root,app),schema_guard=lambda app,current,root:exact_schema(u,app,current,root),progress=lambda phase,version,available:u.publish_status(fd,phase,version,available))
    require(result==("updated",TARGET,None),"EXACT_MIGRATION_NOT_COMPLETED")
    check_anchor(u,TARGET)
    u.publish_status(fd,*result)
    print("MINI1C_ALPHA32_0022_BRIDGE_READY",flush=True)

def main():
    os.umask(0o077)
    validate_pins()
    require(os.geteuid()==0 and len(sys.argv)==1 and sys.flags.isolated==1,"ROOT_ISOLATED_PYTHON_REQUIRED")
    u=trusted_updater()
    u.root_dir(STATE)
    lock=os.open(u.LOCK,os.O_WRONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(lock,"a") as f:
        st=os.fstat(f.fileno());require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,"UPDATER_LOCK_UNTRUSTED")
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise BridgeError("UPDATER_BUSY_RETRY_LATER") from None
        fd=u.app_data_fd(APP)
        try:
            run_locked(u,fd)
        except Exception as error:
            deferred=u.report_public_defer(fd,APP,STATE,None,error)
            if deferred is None:u.publish_status(fd,"error",u.observed_version(APP))
            else:print("MINI1C_BRIDGE_RETRY_AT_UTC_EPOCH",deferred.retry_at,flush=True)
            if isinstance(error,(u.UpdateError,BridgeError)) and re.fullmatch(r"[A-Z0-9_]{3,100}",str(error)):
                print("MINI1C_BRIDGE_DIAGNOSTIC",str(error),flush=True)
            # If installation or readback failed, preserve the current image,
            # SQLite files, backups and stock attempt latch. Never restore data.
            print("MINI1C_ALPHA32_BRIDGE_STOPPED_NO_STATE_REPAIR",flush=True)
            raise
        finally:os.close(fd)

if __name__=="__main__":
    try:main()
    except BridgeError as e:print("MINI1C_BRIDGE_ERROR",str(e),file=sys.stderr);sys.exit(1)
    except Exception:print("MINI1C_BRIDGE_FAILED_VERIFIED_INSTALL_REQUIRED",file=sys.stderr);sys.exit(1)
