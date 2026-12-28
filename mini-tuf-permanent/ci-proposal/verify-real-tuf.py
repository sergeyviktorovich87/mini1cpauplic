"""CI-only real official GH CLI test. Does not install, update, use production config, or write GitHub."""
import hashlib, importlib.util, json, os, pathlib, re, stat, subprocess, sys, tempfile
p=pathlib.Path
assert os.geteuid()==0
root=p(sys.argv[1]).resolve(); source=p(sys.argv[2]).resolve(); phase=sys.argv[3]
assert phase in ("online","offline","recover")
assert root.name.startswith("mini1c-tuf-ci.") and root.parent==p("/tmp")
assert root.stat().st_uid==0 and stat.S_IMODE(root.stat().st_mode)==0o700
assert source.parent.parent.name=="deploy"
os.umask(0o077);sys.dont_write_bytecode=True
spec=importlib.util.spec_from_file_location("verified_candidate_updater",source)
u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
u.CONFIG=root/"config";u.CONFIG.mkdir(mode=0o700,exist_ok=True)
state=root/"state";state.mkdir(mode=0o700,exist_ok=True)
assets=root/"assets"
cache=state/u.TUF_CACHE_NAME
fixture={
 "alpha26":("056a9129b3334fac6286e902db153b295de4f1f1","dafda0f13cf37610ddc8267c7748b4fef1dcf6f0ab487acf2823d7fb5dfe2318","ffa64ef77a4cf0e5653268d91533d5c9e87680428e621f3a833172568ede4ec5"),
 "alpha27":("f54e52c835f252641eec0eae9edb95a33d959b60","48275f856a2a6c02fd6f66cc46176d0872f354dd2b53eb6266071311932fff8f","ab4b3b6da0b781d961cab9ea9fd4332079e0a4bb0e73c77f9a585b1a52a70051")}
pin=u.CONFIG/u.TUF_CACHE_PIN
binary=u.gh_binary()
digest=u.gh_binary_digest(binary)
assert digest==hashlib.sha256((root/"gh").read_bytes()).hexdigest()
assert subprocess.check_output([binary,"version"],env={"PATH":"/usr/bin:/bin","HOME":str(root)}).splitlines()[0].startswith(b"gh version 2.108.0 ")
print("CI_ONLY_GH_BINARY_SHA256",digest,flush=True)
real_check_output=subprocess.check_output
traces=[]
calls=[]
def checked(command,*args,**kw):
    if list(command[:3])==[binary,"attestation","trusted-root"]:
        trace=root/f"trace-{phase}-{len(traces)}"
        traces.append(trace)
        calls.append("root")
        # No mock crypto/network; exec the exact official binary via strace.
        return real_check_output(["/usr/bin/strace","-f","-e","trace=connect","-o",str(trace),*command],*args,**kw)
    if list(command[:3])==[binary,"attestation","verify"] and "--bundle" in command:
        calls.append("verify")
    return real_check_output(command,*args,**kw)
u.subprocess.check_output=checked

def network_attempted(traces):
    return any(re.search(r"sa_family=AF_INET6?[,}]",t.read_text(errors="replace")) for t in traces)
def no_export():
    assert not list(state.rglob("trusted-root.jsonl"))
    assert not list(state.rglob("trusted_root.jsonl"))
    assert not list(state.glob("work-*"))
def verify(which,expected):
    commit,zip_sha,bundle_sha=fixture[which]
    zip_path=assets/f"Mini-1C-v0.1.1-{which}-pilot.zip";bundle_path=p(str(zip_path)+".intoto.jsonl")
    blob=zip_path.read_bytes();bundle=bundle_path.read_bytes()
    assert hashlib.sha256(blob).hexdigest()==zip_sha and hashlib.sha256(bundle).hexdigest()==bundle_sha
    start=len(calls);trstart=len(traces)
    with tempfile.TemporaryDirectory(prefix="work-",dir=state) as d:
        work=p(d)
        try:
            u.verify_attestation(blob,bundle,commit,work)
        except u.UpdateError as e:
            assert not expected and str(e)=="ATTESTATION_TRUST_ROOT_UNAVAILABLE",str(e)
            assert calls[start:] in (["root"],["root","root"])
            assert not (work/"trusted-root.jsonl").exists()
            # Offline DNS/connect failure may manifest as no inet connect if resolver fails before socket creation.
            print("OFFLINE_WARM_FAIL_CLOSED",which,flush=True)
        else:
            assert expected,"SECURITY FAILURE: warmed TUF cache permitted offline verification"
            assert calls[start:] in (["root","verify"],["root","root","verify"])
            assert network_attempted(traces[trstart:]),"No real inet connect seen in trusted-root subprocess"
            assert (work/"trusted-root.jsonl").stat().st_size>0
            print("VERIFIED",which,flush=True)
    no_export()

if phase=="online":
    assert not pin.exists() and not cache.exists()
    # Unknown executable baseline must not persist TUF metadata.
    verify("alpha26",True);assert not cache.exists()
    pin.write_text(digest+"\n");pin.chmod(0o600)
    assert u.approved_tuf_binary(binary)==digest
    verify("alpha26",True)
    assert cache.is_dir()
    assert list(cache.rglob("timestamp.json")) and list(cache.rglob("targets.json"))
    verify("alpha27",True)
    assert u.approved_tuf_binary(binary)==digest
elif phase=="offline":
    # Separate network namespace, no default route even from DNS.
    assert pin.exists() and cache.is_dir() and list(cache.rglob("timestamp.json"))
    assert not subprocess.check_output(["/usr/sbin/ip","-4","route","show","default"]).strip()
    assert not subprocess.check_output(["/usr/sbin/ip","-6","route","show","default"]).strip()
    verify("alpha27",False)
else:
    assert pin.exists() and cache.is_dir()
    verify("alpha27",True)
    print("MINI1C_REAL_TUF_CI_PASS",flush=True)
