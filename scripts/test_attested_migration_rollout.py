#!/usr/bin/env python3
"""Disposable CI only: real approved alpha21 installer via host transaction.

Repository API, verified GH bundle and timer operations are simulated. The
installer, Docker/HTTPS/SQLite, root journal, inherited flock, package/hash/
manifest validation, failure/rollback, exact recovery and anchor advancement
are real. This fixture does NOT establish real Sigstore attestation trust.
"""
import fcntl, hashlib, json, os, pathlib, re, shutil, sqlite3, stat, subprocess, sys
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"deploy/auto-update"))
import updater as u
OLD=u.MIGRATION_FROM;TARGET=u.MIGRATION_TO
OLD_COMMIT="ef471aa3a417ac68f804cfac9e45494f34afd815"
OLD_RUNTIME="f15543c5d6c719aa15ef22bc1d93467f73f81080d8ebd16b7af42c4ade9cd714"
MOCK_BUNDLE=b"CI_SYNTHETIC_ATTESTATION_BOUNDARY_NOT_REAL_SIGSTORE"

def ensure(ok,label):
    if not ok:raise AssertionError(label)

def expected_error(call,code):
    try:call()
    except u.UpdateError as e:
        ensure(code in str(e),f"expected {code}, got {e}")
        return
    raise AssertionError(f"expected rejection {code}")

def old_manifest_from_package():
    return (u.APP/"releases"/OLD/"MANIFEST.sha256").read_bytes()

class MockPublicFeed:
    public_attestation=True
    def __init__(self,archive,target_commit,old_manifest):
        self.target_commit=target_commit;self.old_manifest=old_manifest;self.blob=archive.read_bytes()
        z,s,b=u.release_names(TARGET,True);checksum=pathlib.Path(str(archive)+".sha256").read_bytes()
        self.payloads={z:self.blob,s:checksum,b:MOCK_BUNDLE};self.names=(z,s,b);self.release_reads=0
        self.digest=u.verify_checksum(checksum,z)
        ensure(hashlib.sha256(self.blob).hexdigest()==self.digest,"ZIP checksum differs")
    def verify_repo(self):
        ensure(u.PUBLIC_REPO=="sergeyviktorovich87/mini1cpauplic" and u.PUBLIC_REPO_ID==1511372361 and u.OWNER_ID==53120168,"public origin mismatch")
    def releases(self):
        self.release_reads+=1
        return [{"tag_name":"v"+TARGET,"draft":False,"prerelease":False,"id":1,"published_at":"mock-promoted","target_commitish":self.target_commit,
                 "assets":[{"id":i+1,"name":n,"size":len(self.payloads[n]),"state":"uploaded","url":u.API+"/repos/"+u.PUBLIC_REPO+"/releases/assets/"+str(i+1)} for i,n in enumerate(self.names)]}]
    def bootstrap_manifest(self,sha):
        ensure(sha==OLD_COMMIT,"mock predecessor source mismatch")
        return self.old_manifest
    def release_source(self,v,current_sha):
        ensure((v,current_sha)==(TARGET,OLD_COMMIT),"mock release graph mismatch")
        return self.target_commit
    def asset(self,info,limit):
        data=self.payloads[info["name"]];ensure(len(data)<=limit,"mock asset limit");return data

def main():
    ensure(len(sys.argv)==4,"usage: test_attested_migration_rollout.py CANDIDATE_ZIP CANDIDATE_SHA WORK_DIR")
    archive,commit,work=pathlib.Path(sys.argv[1]),sys.argv[2],pathlib.Path(sys.argv[3])
    ensure(os.geteuid()==0 and os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","disposable GitHub-hosted CI only")
    run=os.environ.get("GITHUB_RUN_ID","");attempt=os.environ.get("GITHUB_RUN_ATTEMPT","")
    ensure(re.fullmatch(r"[0-9]+",run) is not None and re.fullmatch(r"[0-9]+",attempt) is not None,"missing run identity")
    marker=u.APP/".rollout-fixture";ensure(marker.is_file() and not marker.is_symlink() and marker.read_text().strip()==run+":"+attempt,"fixture sentinel mismatch")
    ensure(re.fullmatch(r"[a-f0-9]{40}",commit) is not None and commit!=OLD_COMMIT,"exact CI target SHA required")
    ensure(archive.name==u.release_names(TARGET,True)[0] and archive.is_file() and not archive.is_symlink(),"target archive mismatch")
    ensure(u.installed(u.APP)==OLD and u.local_health(u.APP,OLD),"verified old fixture not healthy")
    ensure(not u.STATE.exists() and not u.STATE.is_symlink() and not u.CONFIG.exists() and not u.CONFIG.is_symlink(),"existing host updater configuration; refusing fixture")
    override=u.APP/"compose.override.yaml"
    ensure(override.is_file() and not override.is_symlink() and "exit 19" in override.read_text() and ("mini1c:"+TARGET) in override.read_text(),"forced target startup failure not armed")
    old_manifest=old_manifest_from_package()
    ensure(hashlib.sha256(old_manifest).hexdigest()==OLD_RUNTIME and u.installed_manifest(u.APP,OLD)==old_manifest,"exact alpha20 running runtime mismatch")
    old_image=u.current_image_id(u.APP,OLD)
    ensure(u.retained_image_manifest(old_image)==OLD_RUNTIME,"old image label mismatch")
    expected_before=u.ledger_migration_names(old_manifest)
    ensure(len(expected_before)==21 and u.applied_ledger_migrations(u.APP)==expected_before,"initial history must not already have 0022")
    candidate=(ROOT/"MANIFEST.sha256").read_bytes();runtime=hashlib.sha256(candidate).hexdigest()
    before,after=u.exact_0022_migration(old_manifest,candidate)
    ensure(before==expected_before and after==before|{"0022_party_registry_details"},"candidate schema scope differs")
    feed=MockPublicFeed(archive,commit,old_manifest)
    # Installer sanitizes its environment. Confirm fixture CA was installed in
    # actual system trust, not merely inherited through CURL_CA_BUNDLE.
    with patch.dict(os.environ,{},clear=True):ensure(u.local_health(u.APP,OLD),"fixture HTTPS CA not trusted without inherited env")
    timer_activity=list(u.MIGRATION_TIMERS);events=[];attestation_calls=[]
    def mock_attestation(blob,bundle,sha,root):
        ensure(bundle==MOCK_BUNDLE and sha==commit and hashlib.sha256(blob).hexdigest()==feed.digest,"mock verified-boundary input differs")
        attestation_calls.append(sha)
    def timers_active():return list(timer_activity)
    def stop_timers():
        ensure(u.load_state(u.STATE).get("migration_pending") is not None,"journal must predate timer pause")
        timer_activity.clear();events.append("stop")
    def resume_timers(timers):
        state=u.load_state(u.STATE)
        ensure(state["public_commit"]==commit and state["public_version"]==TARGET and state["migration_receipt"]["resume_pending"],"anchor not witnessed before resume")
        timer_activity[:]=timers;events.append("resume")
    # These are disposable runner-owned directories, never production state.
    # Refuse preexisting paths, write marker and clean only our own fixture.
    created_state=False;created_config=False
    try:
        u.STATE.mkdir(mode=0o700);created_state=True
        (u.STATE/".rollout-fixture").write_text(run+":"+attempt)
        u.CONFIG.mkdir(mode=0o700);created_config=True
        (u.CONFIG/".rollout-fixture").write_text(run+":"+attempt)
        p=u.CONFIG/u.PUBLIC_CONFIG;p.write_text(json.dumps(u.public_channel_marker()));p.chmod(0o600)
        u.save_state(u.STATE,{"channel_mode":u.PUBLIC_MODE,"highest_success":OLD,"public_version":OLD,"public_commit":OLD_COMMIT})
        with patch.object(u,"PublicGitHub",return_value=feed):
            api,signers=u.configured_channel(u.CONFIG,u.STATE)
        ensure(api is feed and signers is None,"public config marker not validated")
        lfd=os.open(u.LOCK,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        with os.fdopen(lfd,"a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            # Real CLI lock contention: no repository call can occur.
            result=subprocess.run(["/usr/bin/python3",str(ROOT/"deploy/auto-update/updater.py"),"--apply-reviewed-migration",TARGET,commit,runtime],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20)
            ensure(result.returncode!=0 and "MINI1C_UPDATE_ALREADY_RUNNING" in result.stdout,"explicit lock conflict falsely successful")
            print("MINI_ATTESTED_TXN_LOCK_CONFLICT_DENIED_OK",flush=True)
            initial=u.load_state(u.STATE)
            def txn(recover=False,approved_commit=commit,approved_manifest=runtime):
                return u.reviewed_migration(feed,u.APP,u.STATE,TARGET,approved_commit,approved_manifest,lock.fileno(),recover=recover,active_timers=timers_active,stop_timers=stop_timers,resume_timers=resume_timers)
            with patch.object(u,"verify_attestation",side_effect=mock_attestation):
                wrong="0"*64 if runtime!="0"*64 else "1"*64
                expected_error(lambda:txn(approved_manifest=wrong),"MIGRATION_APPROVED_MANIFEST_MISMATCH")
                ensure(u.load_state(u.STATE)==initial and u.applied_ledger_migrations(u.APP)==before and not events,"bad approval mutated state or schema")
                print("MINI_ATTESTED_TXN_APPROVAL_MISMATCH_DENIED_OK",flush=True)
                with patch.object(u,"verify_attestation",side_effect=u.UpdateError("SYNTHETIC_ATTESTATION_REJECTED")):
                    expected_error(txn,"SYNTHETIC_ATTESTATION_REJECTED")
                ensure(u.load_state(u.STATE)==initial and not events,"rejected attestation entered transaction")
                print("MINI_ATTESTED_TXN_MOCK_ATTESTATION_REJECTION_OK",flush=True)
                # Actual installer fails target startup and rolls back old app,
                # retaining the approved additive schema. Actual root lock FD
                # inherited and checked by installer; direct fallback forbidden.
                expected_error(txn,"MINI1C_REVIEWED_MIGRATION_INSTALLER_FAILED")
                pending=u.load_state(u.STATE)
                ensure(pending.get("public_commit")==OLD_COMMIT and pending.get("highest_success")==OLD and pending["migration_pending"]["source"]==commit,"failed install advanced anchor or lost journal")
                ensure(u.installed(u.APP)==OLD and u.local_health(u.APP,OLD) and u.current_image_id(u.APP,OLD)==old_image and u.applied_ledger_migrations(u.APP)==after,"real rollback or additive schema witness failed")
                ensure(not timer_activity and events==["stop"],"simulated timers incorrectly resumed on failure")
                with sqlite3.connect("file:/opt/mini1c/state/mini.sqlite3?mode=ro",uri=True) as db:
                    ensure(db.execute("SELECT COUNT(*) FROM ledger_partyregistrydetails").fetchone()==(0,),"approved additive schema contains unexpected rows")
                print("MINI_ATTESTED_TXN_REAL_ROLLBACK_OLD_ANCHOR_OK",flush=True)
                reads=feed.release_reads
                ensure(u.run_update(feed,None,u.APP,u.STATE)==("held",OLD,None) and feed.release_reads==reads,"normal update bypassed pending journal")
                direct=subprocess.run(["/bin/bash",str(ROOT/"deploy/update-pilot.sh"),"--approve-migration-0022",runtime],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20)
                ensure(direct.returncode!=0 and "MINI_ATTESTED_MIGRATION_TRANSACTION_REQUIRED" in direct.stdout,"direct installer bypassed journal")
                expected_error(txn,"MIGRATION_EXPLICIT_RECOVERY_REQUIRED")
                expected_error(lambda:txn(recover=True,approved_manifest=wrong),"MIGRATION_RECOVERY_APPROVAL_MISMATCH")
                print("MINI_ATTESTED_TXN_PENDING_NO_BYPASS_OK",flush=True)
                # Remove only controlled test's startup fault. Existing shell
                # harness owns this file; it deliberately started this test.
                override.unlink()
                ensure(txn(recover=True)==TARGET,"exact reviewed recovery failed")
                st=u.load_state(u.STATE)
                ensure(st.get("public_commit")==commit and st.get("public_version")==TARGET and st.get("highest_success")==TARGET and "migration_pending" not in st and st["migration_receipt"]["runtime_sha"]==runtime and st["migration_receipt"]["resume_pending"] is False,"target anchor receipt mismatch")
                ensure(u.installed(u.APP)==TARGET and u.local_health(u.APP,TARGET) and u.installed_manifest(u.APP,TARGET)==candidate and u.applied_ledger_migrations(u.APP)==after,"exact target witness failed")
                ensure(events==["stop","stop","resume"] and timer_activity==list(u.MIGRATION_TIMERS) and len(attestation_calls)>=3,"recovery or mock timer/attestation boundary not exercised")
                ensure(u.run_update(feed,None,u.APP,u.STATE)==("up_to_date",TARGET,None),"normal channel after reanchor not healthy")
                print("MINI_ATTESTED_TXN_REAL_RECOVERY_ANCHOR_OK",flush=True)
        print("MINI_REAL_DOCKER_MIGRATION_TRANSACTION_MOCK_ATTESTATION_OK",flush=True)
    finally:
        # Only own fixture state/config directories, never delete existing host
        # updater configuration. Keep real application database/backups for
        # outer rollout harness to compare.
        for path,created in ((u.CONFIG,created_config),(u.STATE,created_state)):
            stamp=path/".rollout-fixture"
            if created and stamp.is_file() and not stamp.is_symlink() and stamp.read_text()==run+":"+attempt:
                shutil.rmtree(path)

if __name__=="__main__":main()
