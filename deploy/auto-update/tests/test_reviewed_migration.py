"""Synthetic reviewed alpha21 transaction tests; no production/network/Docker."""
import hashlib,io,json,os,pathlib,subprocess,sys,tempfile,types,unittest,zipfile
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import updater as u
OLD=u.MIGRATION_FROM;TARGET=u.MIGRATION_TO
C0="a"*40;C1="b"*40;IMAGE0="sha256:"+"c"*64;IMAGE1="sha256:"+"d"*64
OLD_MIGRATIONS={f"ledger/migrations/{i:04d}_fixture.py":f"migration{i}".encode() for i in range(1,21)}
OLD_MIGRATIONS["ledger/migrations/0021_realization_paper.py"]=b"paper migration"
NEW_MIGRATIONS=OLD_MIGRATIONS|{u.MIGRATION_FILE:b"reviewed 0022"}
def manifest(rows):return "".join(hashlib.sha256(v).hexdigest()+"  "+k+"\n" for k,v in sorted(rows.items())).encode()
def package(migrations=NEW_MIGRATIONS):
    rows=dict(migrations)
    rows.update({"Dockerfile":b"# synthetic fixture","compose.yaml":b"# fixture","manage.py":b"# fixture","requirements.txt":b"# fixture","ledger/views.py":repr({"status":"ok","service":"Mini1C","version":TARGET}).encode(),"deploy/update-pilot.sh":("target="+TARGET+"\n").encode(),"web/sw.js":b"// fixture"})
    digest=manifest(rows)
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name,data in rows.items():z.writestr("mini1c/"+name,data)
        z.writestr("mini1c/MANIFEST.sha256",digest)
    return out.getvalue(),digest

class Feed:
    public_attestation=True
    def __init__(self,migrations=NEW_MIGRATIONS):
        self.blob,self.manifest=package(migrations);self.names=u.release_names(TARGET,True);self.commit=C1;self.calls=0
        z,s,b=self.names;self.payloads={z:self.blob,s:(hashlib.sha256(self.blob).hexdigest()+"  "+z+"\n").encode(),b:b"synthetic bundle"}
    def verify_repo(self):pass
    def bootstrap_manifest(self,sha):
        assert sha==C0
        return manifest(OLD_MIGRATIONS)
    def release_source(self,v,old):
        assert v==TARGET and old==C0
        return self.commit
    def releases(self):
        self.calls+=1
        return [{"tag_name":"v"+TARGET,"draft":False,"prerelease":False,"id":1,"published_at":"synthetic","assets":[{"id":i+1,"name":n,"size":len(self.payloads[n]),"state":"uploaded","url":u.API+"/repos/"+u.PUBLIC_REPO+"/releases/assets/"+str(i+1)} for i,n in enumerate(self.names)]}]
    def asset(self,info,limit):return self.payloads[info["name"]]

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        self.app=self.root/"app";self.app.mkdir();self.state=self.root/"state";self.state.mkdir()
        self.cfg=self.root/"cfg";self.cfg.mkdir();self.cfg.joinpath(u.PUBLIC_CONFIG).write_text(json.dumps(u.public_channel_marker()))
        self.write_version(OLD)
        self.old_manifest=manifest(OLD_MIGRATIONS);self.old_runtime=hashlib.sha256(self.old_manifest).hexdigest()
        self.api=Feed();self.runtime=hashlib.sha256(self.api.manifest).hexdigest()
        self.before=u.ledger_migration_names(self.old_manifest);self.after=self.before|{"0022_party_registry_details"};self.history=set(self.before)
        self.calls=[];self.timers=list(u.MIGRATION_TIMERS);self.apply_fail=False;self.fail_after_switch=False;self.resume_fail=False
        self.patcher=patch.object(u,"only_root_file",side_effect=lambda p,n:p.read_bytes());self.patcher.start()
        self.verify=patch.object(u,"verify_attestation");self.attest=self.verify.start()
        u.save_state(self.state,{"channel_mode":u.PUBLIC_MODE,"highest_success":OLD,"public_version":OLD,"public_commit":C0})
    def tearDown(self):
        self.verify.stop();self.patcher.stop();self.temp.cleanup()
    def write_version(self,v):(self.app/".env").write_text("MINI_IMAGE=mini1c:"+v+"\n")
    def read_manifest(self,app,v):return self.old_manifest if v==OLD else self.api.manifest
    def image(self,app,v):return IMAGE0 if v==OLD else IMAGE1
    def stop(self):
        self.assertIn("migration_pending",u.load_state(self.state)) if not u.load_state(self.state).get("migration_receipt",{}).get("resume_pending") else None
        self.calls.append("stop");self.timers=[]
    def resume(self,timers):
        st=u.load_state(self.state);self.assertEqual(st["public_commit"],C1);self.assertTrue(st["migration_receipt"]["resume_pending"])
        self.calls.append("resume")
        if self.resume_fail:raise u.UpdateError("fixture timer resume failed")
        self.timers=list(timers)
    def apply(self,root,app,installer_args,lock_fd):
        self.assertEqual(installer_args,("--approve-migration-0022",self.runtime));self.assertEqual(lock_fd,42)
        self.assertEqual(u.load_state(self.state)["public_commit"],C0);self.assertFalse(self.timers)
        self.calls.append("apply")
        self.history=set(self.after)
        if self.apply_fail:return 1
        self.write_version(TARGET)
        if self.fail_after_switch:return 1
        return 0
    def txn(self,recover=False,commit=C1,runtime=None):
        return u.reviewed_migration(self.api,self.app,self.state,TARGET,commit,runtime or self.runtime,42,recover=recover,health=lambda app,v:u.installed(app)==v,manifest_reader=self.read_manifest,archive_reader=lambda *_:self.old_manifest,image_reader=self.image,old_label_reader=lambda _:self.old_runtime,history_reader=lambda _:self.history,apply=self.apply,active_timers=lambda:list(self.timers),stop_timers=self.stop,resume_timers=self.resume)
    def test_exact_transaction_advances_only_after_installer_witness(self):
        self.assertEqual(self.txn(),TARGET)
        st=u.load_state(self.state);self.assertEqual(st["public_version"],TARGET);self.assertEqual(st["public_commit"],C1);self.assertNotIn("migration_pending",st)
        self.assertFalse(st["migration_receipt"]["resume_pending"])
        self.assertEqual(self.calls,["stop","apply","resume"]);self.assertEqual(self.timers,list(u.MIGRATION_TIMERS))
    def test_stale_source_manifest_or_attestation_no_install(self):
        with self.assertRaisesRegex(u.UpdateError,"SOURCE_CHANGED"):self.txn(commit="e"*40)
        with self.assertRaisesRegex(u.UpdateError,"MANIFEST_MISMATCH"):self.txn(runtime="0"*64)
        self.attest.side_effect=u.UpdateError("ATTESTATION_REJECTED")
        with self.assertRaisesRegex(u.UpdateError,"ATTESTATION_REJECTED"):self.txn()
        self.assertEqual(self.calls,[]);self.assertNotIn("migration_pending",u.load_state(self.state))
    def test_exact_scope_rejects_modified_prior_migration(self):
        self.api=Feed(NEW_MIGRATIONS|{"ledger/migrations/0001_fixture.py":b"modified"})
        self.runtime=hashlib.sha256(self.api.manifest).hexdigest()
        with self.assertRaisesRegex(u.UpdateError,"SCOPE_MISMATCH"):self.txn()
        self.assertEqual(self.calls,[])
    def test_failed_additive_install_requires_exact_recovery_and_blocks_auto(self):
        self.apply_fail=True
        with self.assertRaisesRegex(u.UpdateError,"INSTALLER_FAILED"):self.txn()
        st=u.load_state(self.state);self.assertEqual(st["public_commit"],C0);self.assertEqual(st["migration_pending"]["source"],C1)
        api_calls=self.api.calls
        self.assertEqual(u.run_update(self.api,None,self.app,self.state,health=lambda *_:True),("held",OLD,None))
        self.assertEqual(self.api.calls,api_calls)
        with self.assertRaisesRegex(u.UpdateError,"EXPLICIT_RECOVERY_REQUIRED"):self.txn()
        with self.assertRaisesRegex(u.UpdateError,"RECOVERY_APPROVAL_MISMATCH"):self.txn(recover=True,runtime="0"*64)
        self.apply_fail=False
        self.assertEqual(self.txn(recover=True),TARGET)
        self.assertEqual(self.calls,["stop","apply","stop","apply","resume"])
    def test_interrupted_after_new_app_boot_requires_explicit_same_release_recovery(self):
        self.fail_after_switch=True
        with self.assertRaisesRegex(u.UpdateError,"INSTALLER_FAILED"):self.txn()
        self.assertEqual(u.installed(self.app),TARGET);self.assertEqual(u.load_state(self.state)["public_commit"],C0)
        self.assertEqual(u.run_update(self.api,None,self.app,self.state,health=lambda *_:True),("held",TARGET,None))
        self.assertEqual(u.load_state(self.state)["highest_success"],OLD)
        self.fail_after_switch=False
        self.assertEqual(self.txn(recover=True),TARGET)
    def test_timer_resume_failure_recover_without_second_installer(self):
        self.resume_fail=True
        with self.assertRaisesRegex(u.UpdateError,"timer resume"):self.txn()
        st=u.load_state(self.state);self.assertEqual(st["public_commit"],C1);self.assertTrue(st["migration_receipt"]["resume_pending"])
        self.assertEqual(u.run_update(self.api,None,self.app,self.state,health=lambda *_:True),("held",TARGET,None))
        self.resume_fail=False
        self.assertEqual(self.txn(recover=True),TARGET);self.assertEqual(self.calls,["stop","apply","resume","stop","resume"])
    def test_changed_archive_on_recovery_even_same_commit_refused(self):
        self.apply_fail=True
        with self.assertRaisesRegex(u.UpdateError,"INSTALLER_FAILED"):self.txn()
        self.api=Feed(NEW_MIGRATIONS|{u.MIGRATION_FILE:b"changed signed file"})
        with self.assertRaisesRegex(u.UpdateError,"ARCHIVE_CHANGED"):self.txn(recover=True)
        self.assertEqual(u.load_state(self.state)["public_commit"],C0)
    def test_lock_contention_explicit_migration_nonzero(self):
        import stat
        lock=self.state/"lock";lock.touch(mode=0o600)
        fake=types.SimpleNamespace(st_mode=stat.S_IFREG|0o600,st_uid=0,st_nlink=1)
        with patch.object(u,"STATE",self.state),patch.object(u,"LOCK",lock),patch.object(u,"root_dir"),patch.object(u.os,"geteuid",return_value=0),patch.object(u.os,"fstat",return_value=fake),patch.object(u.fcntl,"flock",side_effect=BlockingIOError),patch.object(u,"app_data_fd") as opened:
            for flag in ("--apply-reviewed-migration","--recover-reviewed-migration"):
                self.assertEqual(u.main([flag,TARGET,C1,self.runtime]),1)
            opened.assert_not_called()
    def test_generic_active_anchor_reanchor_is_refused(self):
        self.write_version(TARGET)
        class Fake:
            def verify_repo(self):pass
            def bootstrap_manifest(inner,commit):return self.api.manifest
        with self.assertRaisesRegex(u.UpdateError,"REANCHOR_REQUIRES_REVIEWED_MIGRATION"):
            u.activate_public_channel(self.cfg,self.app,self.state,C1,api=Fake(),health=lambda *_:True,manifest_reader=lambda *_:self.api.manifest,cli_check=lambda *_:None)
if __name__=="__main__":unittest.main()
