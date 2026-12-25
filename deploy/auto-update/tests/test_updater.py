import hashlib,io,json,os,pathlib,subprocess,sys,tempfile,unittest,urllib.error,zipfile
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import updater as u

V="0.1.1-alpha3"; OLD="0.1.1-alpha2"
def package(script=b'#!/bin/bash\nexit 1\n',extra=None,wronghash=False,v=V,target_override=None,notes=None):
    script=b'target='+(target_override or v).encode()+b'\n'+script
    files={"deploy/update-pilot.sh":script,"ledger/migrations/0015.py":b"test\n","ledger/views.py":repr({"status":"ok","service":"Mini1C","version":v}).encode(),"Dockerfile":b'# fixture',"compose.yaml":b'# fixture',"manage.py":b'# fixture',"requirements.txt":b'# fixture',"web/sw.js":b'// fixture'}
    if notes is not None:files["deploy/release/notes.json"]=notes
    manifest="".join(hashlib.sha256(v).hexdigest()+"  "+k+"\n" for k,v in files.items()).encode()
    if wronghash:manifest=manifest.replace(hashlib.sha256(script).hexdigest().encode(),b"0"*64)
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for k,v in files.items():z.writestr("mini1c/"+k,v)
        z.writestr("mini1c/MANIFEST.sha256",manifest)
        if extra:z.writestr(*extra)
    return buf.getvalue()
class FixtureAPI:
    def __init__(self,v,blob,checksum,signature):
        self.v=v;self.names=u.release_names(v);self.payloads=dict(zip(self.names,(blob,checksum,signature)));self.downloaded=[]
        self.entries=[{"tag_name":"v"+v,"draft":False,"prerelease":True,"id":1,"published_at":"2026-12-22T00:00:00Z","assets":[{"id":i+1,"name":n,"size":len(self.payloads[n]),"state":"uploaded","url":u.API+"/repos/"+u.REPO+"/releases/assets/"+str(i+1)} for i,n in enumerate(self.names)]}]
    def releases(self):return self.entries
    def asset(self,info,limit):
        self.downloaded.append(info["name"])
        b=self.payloads[info["name"]];assert len(b)<=limit;return b
class Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.keys=tempfile.TemporaryDirectory()
        cls.k=pathlib.Path(cls.keys.name)
        for key in ("owner","spoof"):
            subprocess.run(["ssh-keygen","-q","-t","ed25519","-N","","-f",str(cls.k/key)],check=True)
        cls.signers=cls.k/"allowed"
        pub=(cls.k/"owner.pub").read_text().split()[:2]
        cls.signers.write_text('mini1c-release namespaces="mini1c-vps-release" '+' '.join(pub)+'\n')
    @classmethod
    def tearDownClass(cls):cls.keys.cleanup()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        self.app=self.root/"app";self.app.mkdir();self.state=self.root/"state";self.state.mkdir()
        (self.app/".env").write_text("MINI_IMAGE=mini1c:"+OLD+"\n")
        # Host root ownership is integration-tested on VPS, not assumed in sandbox.
        self.origin=patch.multiple(u,REPO="fixture-owner/private-fixture",PRIVATE_CHANNEL_ENABLED=True);self.origin.start()
        self.patcher=patch.object(u,"only_root_file",side_effect=lambda p,n:p.read_bytes());self.patcher.start()
    def tearDown(self):self.patcher.stop();self.origin.stop();self.temp.cleanup()
    def api(self,v=V,blob=None,key="owner",namespace=u.NAMESPACE):
        if blob is None:blob=package(f'#!/bin/bash\nprintf "MINI_IMAGE=mini1c:{v}\\n" > .env\necho PASSED_FIXTURE_INSTALLER\n'.encode(),v=v)
        checksum=(hashlib.sha256(blob).hexdigest()+"  "+u.release_names(v)[0]+"\n").encode()
        sig=subprocess.check_output(["ssh-keygen","-Y","sign","-q","-f",str(self.k/key),"-n",namespace],input=checksum)
        return FixtureAPI(v,blob,checksum,sig)
    def run_api(self,api,retry=False):
        return u.run_update(api,self.signers,self.app,self.state,retry=retry,health=lambda app,v:u.installed(app)==v,schema_guard=lambda *_:True)
    def expect(self,code,api):
        with self.assertRaisesRegex(u.UpdateError,code):self.run_api(api)
        self.assertEqual(u.installed(self.app),OLD)
    def run_mode(self,api,check_only=False,manual=False,schema_guard=lambda *_:True,check_request_id="12345678-1234-1234-1234-123456789abc",checked_request_id="12345678-1234-1234-1234-123456789abc"):
        return u.run_update(api,self.signers,self.app,self.state,health=lambda app,v:u.installed(app)==v,check_only=check_only,manual=manual,schema_guard=schema_guard,check_request_id=check_request_id,checked_request_id=checked_request_id)
    def test_check_does_not_apply_or_latch_manual_reverifies(self):
        api=self.api()
        self.assertEqual(self.run_mode(api,check_only=True),("available",OLD,V))
        self.assertEqual(u.installed(self.app),OLD)
        st=u.load_state(self.state)
        self.assertNotIn("failed",st)
        self.assertEqual(st["available"]["version"],V)
        api.downloaded.clear()
        self.assertEqual(self.run_mode(api,manual=True),("updated",V,None))
        self.assertEqual(set(api.downloaded),set(api.names))
        self.assertNotIn("available",u.load_state(self.state))
        with self.assertRaisesRegex(u.UpdateError,"FRESH_VERIFIED_CHECK_REQUIRED"):
            self.run_mode(self.api(v="0.1.1-alpha4"),manual=True)
    def test_manual_requires_fresh_check_and_exact_digest(self):
        api=self.api()
        with self.assertRaisesRegex(u.UpdateError,"FRESH_VERIFIED_CHECK_REQUIRED"):self.run_mode(api,manual=True)
        self.run_mode(api,check_only=True)
        replaced=self.api(blob=package(b"echo replaced\n"))
        with self.assertRaisesRegex(u.UpdateError,"VERIFIED_RELEASE_CHANGED"):self.run_mode(replaced,manual=True)
        st=u.load_state(self.state);st["available"]["checked"]-=1801;u.save_state(self.state,st)
        with self.assertRaisesRegex(u.UpdateError,"FRESH_VERIFIED_CHECK_REQUIRED"):self.run_mode(api,manual=True)
        self.assertEqual(u.installed(self.app),OLD)
        self.assertNotIn("failed",u.load_state(self.state))
    def test_schema_guard_holds_check_and_nightly_without_latching(self):
        for check in (True,False):
            self.assertEqual(self.run_mode(self.api(),check_only=check,schema_guard=lambda *_:False),("held",OLD,None))
            self.assertEqual(u.installed(self.app),OLD)
            self.assertNotIn("available",u.load_state(self.state))
            self.assertNotIn("failed",u.load_state(self.state))
    def test_schema_guard_compares_all_migration_paths_and_holds_manual(self):
        api=self.api()
        with tempfile.TemporaryDirectory() as d:
            root=u.safe_unpack(api.payloads[api.names[0]],pathlib.Path(d))
            candidate=(root/"MANIFEST.sha256").read_bytes()
            with patch.object(u,"installed_manifest",return_value=candidate):
                self.assertTrue(u.same_schema(self.app,OLD,root))
            mismatch=candidate.replace(hashlib.sha256(b"test\n").hexdigest().encode(),b"0"*64)
            with patch.object(u,"installed_manifest",return_value=mismatch):
                self.assertFalse(u.same_schema(self.app,OLD,root))
            with patch.object(u,"installed_manifest",side_effect=FileNotFoundError):
                self.assertFalse(u.same_schema(self.app,OLD,root))
        self.run_mode(api,check_only=True)
        self.assertEqual(self.run_mode(api,manual=True,schema_guard=lambda *_:False),("held",OLD,None))
        self.assertEqual(u.installed(self.app),OLD)
    def test_bridge_valid_request_and_hardlink_publication(self):
        d=self.root/"mail";d.mkdir();fd=os.open(d,u.OPEN_DIR)
        rid="12345678-1234-1234-1234-123456789abc"
        request={"action":"apply","request_id":rid,"checked_request_id":"87654321-4321-4321-4321-cba987654321"}
        tmp=d/"tmp";tmp.write_text(json.dumps(request));tmp.chmod(0o600)
        os.link(tmp,d/u.REQUEST_NAME)
        try:
            self.assertIsNone(u.consume_request(fd))
            self.assertTrue((d/u.REQUEST_NAME).exists())
            tmp.unlink()
            with patch.object(u,"APP_UID",os.getuid()):
                self.assertEqual(u.consume_request(fd),request)
                self.assertIsNone(u.consume_request(fd))
        finally:os.close(fd)
    def test_bridge_rejects_symlink_fifo_extra_fields_and_wrong_mode(self):
        d=self.root/"mail";d.mkdir();fd=os.open(d,u.OPEN_DIR)
        target=self.root/"target";target.write_text("unchanged")
        req=d/u.REQUEST_NAME
        try:
            req.symlink_to(target)
            with self.assertRaises(OSError):u.consume_request(fd)
            self.assertEqual(target.read_text(),"unchanged")
            os.mkfifo(req,0o600)
            with self.assertRaisesRegex(u.UpdateError,"BRIDGE_FILE_INVALID"):
                with patch.object(u,"APP_UID",os.getuid()):u.consume_request(fd)
            req.write_text(json.dumps({"action":"check","request_id":"12345678-1234-1234-1234-123456789abc","command":"do-not-run"}));req.chmod(0o600)
            with self.assertRaisesRegex(u.UpdateError,"BRIDGE_REQUEST_INVALID"):
                with patch.object(u,"APP_UID",os.getuid()):u.consume_request(fd)
            req.write_text("{}");req.chmod(0o644)
            with self.assertRaisesRegex(u.UpdateError,"BRIDGE_FILE_INVALID"):
                with patch.object(u,"APP_UID",os.getuid()):u.consume_request(fd)
            self.assertFalse(req.exists())
        finally:os.close(fd)
    def test_bridge_status_atomic_replaces_without_following_symlink(self):
        d=self.root/"mail";d.mkdir();fd=os.open(d,u.OPEN_DIR)
        target=self.root/"target";target.write_text("unchanged")
        p=d/u.STATUS_NAME;p.symlink_to(target)
        try:
            u.publish_status(fd,"available",OLD,V,"12345678-1234-1234-1234-123456789abc",True)
            self.assertEqual(target.read_text(),"unchanged")
            self.assertFalse(p.is_symlink())
            result=u.bounded_json(fd,u.STATUS_NAME,os.getuid(),u.STATUS_LIMIT,0o644)
            self.assertEqual(result["available"],V)
            self.assertEqual(result["state"],"available")
            self.assertEqual(set(result),{"state","installed","available","request_id","checked_at","auto_enabled","schedule","changes"})
        finally:os.close(fd)
    def test_process_bridge_check_apply_status_correlated_no_secrets(self):
        d=self.root/"mail";d.mkdir();fd=os.open(d,u.OPEN_DIR)
        rid1="12345678-1234-1234-1234-123456789abc"
        rid2="87654321-4321-4321-4321-cba987654321"
        api=self.api()
        original=u.run_update
        def run(*a,**kw):
            return original(*a,**kw,schema_guard=lambda *_:True,health=lambda app,v:u.installed(app)==v)
        try:
            with patch.object(u,"run_update",side_effect=run),patch.object(u,"observed_version",side_effect=u.installed),patch.object(u,"timer_enabled",return_value=True):
                u.process_bridge(fd,api,self.signers,self.app,self.state,{"action":"check","request_id":rid1})
                data=u.bounded_json(fd,u.STATUS_NAME,os.getuid(),u.STATUS_LIMIT,0o644)
                self.assertEqual((data["state"],data["available"],data["request_id"]),("available",V,rid1))
                u.process_bridge(fd,api,self.signers,self.app,self.state,{"action":"apply","request_id":rid2,"checked_request_id":rid1})
                data=u.bounded_json(fd,u.STATUS_NAME,os.getuid(),u.STATUS_LIMIT,0o644)
                self.assertEqual((data["state"],data["installed"],data["available"],data["request_id"]),("updated",V,None,rid2))
            self.assertEqual(u.installed(self.app),V)
        finally:os.close(fd)
    def test_apply_cannot_substitute_a_newer_check_id(self):
        api=self.api()
        check1="12345678-1234-1234-1234-123456789abc"
        check2="87654321-4321-4321-4321-cba987654321"
        self.run_mode(api,check_only=True,check_request_id=check1)
        self.run_mode(api,check_only=True,check_request_id=check2)
        with self.assertRaisesRegex(u.UpdateError,"FRESH_VERIFIED_CHECK_REQUIRED"):
            self.run_mode(api,manual=True,checked_request_id=check1)
        self.assertEqual(self.run_mode(api,manual=True,checked_request_id=check2),("updated",V,None))
    def test_status_before_mailbox_claim(self):
        d=self.root/"mail";d.mkdir();fd=os.open(d,u.OPEN_DIR)
        rid="12345678-1234-1234-1234-123456789abc"
        req=d/u.REQUEST_NAME;req.write_text(json.dumps({"action":"check","request_id":rid}));req.chmod(0o600)
        called=[]
        def busy(data):
            self.assertTrue(req.exists())
            u.publish_status(fd,"checking",OLD,request=data["request_id"],auto_enabled=True)
            called.append(data)
        try:
            with patch.object(u,"APP_UID",os.getuid()):
                data=u.consume_request(fd,busy)
            self.assertEqual(called,[data])
            self.assertFalse(req.exists())
            self.assertEqual(u.bounded_json(fd,u.STATUS_NAME,os.getuid(),u.STATUS_LIMIT,0o644)["state"],"checking")
        finally:os.close(fd)
    def test_signed_notes_bound_to_exact_verified_package(self):
        notes={"version":V,"changes":["Новый экран","Исправление поиска"]}
        blob=package(notes=json.dumps(notes,ensure_ascii=False).encode())
        api=self.api(blob=blob)
        self.run_mode(api,check_only=True)
        self.assertEqual(u.load_state(self.state)["available"]["changes"],notes["changes"])
        for bad in ({"version":OLD,"changes":["Wrong target"]},{"version":V,"changes":["bad\nline"]},{"version":V,"changes":["x"*161]},{"version":V,"changes":["x"]*11}):
            with self.assertRaisesRegex(u.UpdateError,"RELEASE_NOTES_INVALID"):
                self.run_mode(self.api(blob=package(notes=json.dumps(bad).encode())),check_only=True)
            self.assertNotIn("available",u.load_state(self.state))
        self.assertEqual(u.installed(self.app),OLD)
    @unittest.skipUnless(os.geteuid()==0,"root-only ownership boundary fixture")
    def test_actual_uid10001_mailbox_and_root_status_boundary(self):
        # Disposable fixture only, no production path, repo or Docker service.
        with tempfile.TemporaryDirectory(prefix="mini-updater-fixture-",dir="/var/lib") as base:
            app=pathlib.Path(base)/"app";app.mkdir(mode=0o700)
            data=app/"state";data.mkdir(mode=0o700);os.chown(data,10001,10001)
            fd=u.app_data_fd(app)
            try:
                request=data/u.REQUEST_NAME
                rid="12345678-1234-1234-1234-123456789abc"
                request.write_text(json.dumps({"action":"check","request_id":rid}));request.chmod(0o600);os.chown(request,10001,10001)
                self.assertEqual(u.consume_request(fd),{"action":"check","request_id":rid})
                u.publish_status(fd,"available",OLD,V,rid,True)
                status=data/u.STATUS_NAME
                self.assertEqual((status.stat().st_uid,status.stat().st_mode&0o777),(0,0o644))
                self.assertEqual(u.status_or_none(fd)["available"],V)
                os.chown(status,10001,10001)
                self.assertIsNone(u.status_or_none(fd))
            finally:os.close(fd)
            data.chmod(0o777)
            with self.assertRaisesRegex(u.UpdateError,"APP_DATA_DIRECTORY_PERMISSIONS"):u.app_data_fd(app)
    def test_signed_entrypoint_and_no_repeat(self):
        api=self.api();self.run_api(api)
        self.assertEqual(u.installed(self.app),V)
        self.assertEqual(u.load_state(self.state),{"highest_success":V})
        api.downloaded.clear();self.run_api(api);self.assertEqual(api.downloaded,[])
    def test_spoof_rejected_before_zip_download(self):
        api=self.api(key="spoof");self.expect("SIGNATURE_REJECTED",api);self.assertNotIn(api.names[0],api.downloaded)
    def test_namespace_rejected(self):self.expect("SIGNATURE_REJECTED",self.api(namespace="wrong"))
    def test_rollbacks_not_selected(self):
        api=self.api(v="0.1.1-alpha1");self.run_api(api);self.assertEqual(api.downloaded,[])
        u.save_state(self.state,{"highest_success":"0.1.2-alpha"});api=self.api();self.run_api(api);self.assertEqual(api.downloaded,[])
    def test_missing_asset(self):
        api=self.api();api.entries[0]["assets"].pop();self.expect("RELEASE_ASSETS_MISSING",api)
    def test_asset_repo_pinned(self):
        api=self.api();api.entries[0]["assets"][0]["url"]="https://api.github.com/repos/other/repo/releases/assets/1";self.expect("ASSET_REPOSITORY_MISMATCH",api)
    def test_asset_duplicate(self):
        api=self.api();api.entries[0]["assets"].append(api.entries[0]["assets"][0]);self.expect("DUPLICATE_RELEASE_ASSET",api)
    def test_hash_rejected(self):
        api=self.api();api.payloads[api.names[0]]=b"bad zip";self.expect("OUTER_CHECKSUM_MISMATCH",api)
    def test_zip_traversal(self):self.expect("ZIP_UNSAFE_PATH",self.api(blob=package(extra=("mini1c/../evil",b"x"))))
    def test_zip_symlink(self):
        i=zipfile.ZipInfo("mini1c/evil");i.create_system=3;i.external_attr=0o120777<<16
        self.expect("ZIP_SPECIAL_MEMBER",self.api(blob=package(extra=(i,b"/etc/passwd"))))
    def test_unlisted_member(self):self.expect("INNER_MANIFEST_SET_MISMATCH",self.api(blob=package(extra=("mini1c/extra",b"x"))))
    def test_inner_hash(self):self.expect("INNER_MANIFEST_HASH_MISMATCH",self.api(blob=package(wronghash=True)))
    def test_signed_wrong_internal_target(self):self.expect("PACKAGE_TARGET_MISMATCH",self.api(blob=package(target_override=OLD)))
    def test_migration_failure_latched_and_retry(self):
        api=self.api(blob=package());self.expect("MINI1C_INSTALLER_FAILED",api)
        api.downloaded.clear();self.run_api(api);self.assertNotIn(api.names[0],api.downloaded)
        with self.assertRaisesRegex(u.UpdateError,"MINI1C_INSTALLER_FAILED"):self.run_api(api,retry=True)
        self.assertEqual(u.installed(self.app),OLD)
        with self.assertRaisesRegex(u.UpdateError,"RELEASE_CHAIN_GAP"):self.run_api(self.api(v="0.1.1-alpha4"))
        self.assertEqual(u.installed(self.app),OLD)
        self.assertEqual(u.load_state(self.state)["highest_attempt"],V)
    def test_manual_healthy_no_update_persists_high_water(self):
        manual="0.1.1-alpha4"
        (self.app/".env").write_text("MINI_IMAGE=mini1c:"+manual+"\n")
        no_update=self.api(v=manual)
        self.run_api(no_update)
        self.assertEqual(no_update.downloaded,[])
        self.assertEqual(u.load_state(self.state)["highest_success"],manual)
        (self.app/".env").write_text("MINI_IMAGE=mini1c:"+OLD+"\n")
        older=self.api(v=V)
        self.run_api(older);self.run_api(older,retry=True)
        self.assertEqual(older.downloaded,[])
        self.assertEqual(u.installed(self.app),OLD)
    def combine(self,*apis):
        first=apis[0]
        for api in apis[1:]:
            first.entries+=api.entries;first.payloads.update(api.payloads)
        for i,asset in enumerate((a for e in first.entries for a in e["assets"]),1):
            asset["id"]=i;asset["url"]=u.API+"/repos/"+u.REPO+"/releases/assets/"+str(i)
        return first
    def test_alpha10_11_12_sequential(self):
        old="0.1.1-alpha10";first="0.1.1-alpha11";second="0.1.1-alpha12"
        (self.app/".env").write_text("MINI_IMAGE=mini1c:"+old+"\n")
        chain=self.combine(self.api(v=second),self.api(v=first))
        self.run_api(chain)
        self.assertEqual(u.installed(self.app),first)
        self.assertEqual(u.load_state(self.state),{"highest_success":first})
        self.assertTrue(all(first in n for n in chain.downloaded))
        chain.downloaded.clear();self.run_api(chain)
        self.assertEqual(u.installed(self.app),second)
        self.assertEqual(u.load_state(self.state),{"highest_success":second})
        self.assertTrue(all(second in n for n in chain.downloaded))
        chain.downloaded.clear();self.run_api(chain)
        self.assertEqual(chain.downloaded,[])
    def test_gap_no_download_or_attempt_latch(self):
        (self.app/".env").write_text("MINI_IMAGE=mini1c:0.1.1-alpha10\n")
        api=self.api(v="0.1.1-alpha12")
        with self.assertRaisesRegex(u.UpdateError,"RELEASE_CHAIN_GAP"):self.run_api(api)
        self.assertEqual(api.downloaded,[])
        self.assertEqual(u.load_state(self.state),{"highest_success":"0.1.1-alpha10"})
        self.run_api(self.combine(self.api(v="0.1.1-alpha12"),self.api(v="0.1.1-alpha11")))
        self.assertEqual(u.installed(self.app),"0.1.1-alpha11")
    def test_chain_bad_signature_or_checksum_no_fallback(self):
        for bad in ("signature","checksum"):
            with self.subTest(bad=bad):
                nxt=self.api(key="spoof" if bad=="signature" else "owner")
                if bad=="checksum":nxt.payloads[nxt.names[0]]=b"bad zip"
                chain=self.combine(self.api(v="0.1.1-alpha4"),nxt)
                self.expect("SIGNATURE_REJECTED" if bad=="signature" else "OUTER_CHECKSUM_MISMATCH",chain)
                self.assertEqual(u.load_state(self.state),{"highest_success":OLD})
                self.assertTrue(all(V in n for n in chain.downloaded))
    def test_failed_next_cannot_skip_and_retry_exact_only(self):
        first=self.api(blob=package());later=self.api(v="0.1.1-alpha4")
        chain=self.combine(later,first)
        self.expect("MINI1C_INSTALLER_FAILED",chain)
        self.assertEqual(u.load_state(self.state)["highest_attempt"],V)
        chain.downloaded.clear();self.run_api(chain)
        self.assertEqual(chain.downloaded,[])
        with self.assertRaisesRegex(u.UpdateError,"MINI1C_INSTALLER_FAILED"):self.run_api(chain,retry=True)
        self.assertEqual(u.installed(self.app),OLD)
        self.assertTrue(all(V in n for n in chain.downloaded))
    def test_legacy_higher_attempt_not_downgraded(self):
        higher="0.1.1-alpha4"
        u.save_state(self.state,{"highest_success":OLD,"highest_attempt":higher,"failed":{"version":higher,"sha256":"0"*64}})
        lower=self.api();chain=self.combine(self.api(v=higher),lower)
        self.run_api(chain);self.run_api(chain,retry=True)
        self.assertEqual(chain.downloaded,[])
        self.assertEqual(u.load_state(self.state)["highest_attempt"],higher)
        self.assertEqual(u.installed(self.app),OLD)
    def test_series_transition_requires_manual_bridge(self):
        api=self.api(v="0.1.2-alpha")
        self.expect("RELEASE_CHAIN_GAP",api);self.assertEqual(api.downloaded,[])
    def test_rollback_to_older_live_version_cannot_skip(self):
        manual="0.1.1-alpha10"
        u.save_state(self.state,{"highest_success":manual})
        api=self.api(v="0.1.1-alpha11")
        self.run_api(api);self.run_api(api,retry=True)
        self.assertEqual(api.downloaded,[])
        self.assertEqual(u.installed(self.app),OLD)
    def test_retry_cannot_replace_latched_version_bytes(self):
        self.expect("MINI1C_INSTALLER_FAILED",self.api(blob=package()))
        signed_other=self.api(blob=package(b"#!/bin/bash\nexit 2\n"))
        with self.assertRaisesRegex(u.UpdateError,"FAILED_RELEASE_RETRY_MISMATCH"):self.run_api(signed_other,retry=True)
        self.assertNotIn(signed_other.names[0],signed_other.downloaded)
        self.assertEqual(u.installed(self.app),OLD)
    def test_legacy_failed_latch_promotes_attempt_floor(self):
        higher_version="0.1.1-alpha4"
        u.save_state(self.state,{"highest_success":OLD,"failed":{"version":higher_version,"sha256":"0"*64}})
        lower=self.api(v=V)
        self.run_api(lower)
        self.assertEqual(lower.downloaded,[])
        self.assertEqual(u.load_state(self.state)["highest_attempt"],higher_version)
    def test_versions(self):
        self.assertGreater(u.version_key("0.1.1-alpha10"),u.version_key("0.1.1-alpha2"))
        self.assertGreater(u.version_key("0.1.2-alpha"),u.version_key("0.1.1-alpha999"))
        for v in ("0.1.1-alpha0","01.1.1-alpha3","0.1.1-alpha03","0.1.1","v0.1.1-alpha2"):
            with self.assertRaises(u.UpdateError):u.version_key(v)
    def test_redirect_no_token_forwarding(self):
        requests=[]
        class Response:
            status=200;headers={"Content-Length":"3"}
            def __enter__(self):self.body=io.BytesIO(b"abc");return self
            def __exit__(self,*_a):pass
            def read(self,n):return self.body.read(n)
        class Opener:
            def __init__(self,location):self.location=location
            def open(self,req,timeout):
                requests.append(req)
                if len(requests)==1:raise urllib.error.HTTPError(req.full_url,302,"redirect",{"Location":self.location},None)
                return Response()
        gh=u.GitHub("fake_token_not_secret_123")
        gh.opener=Opener("https://release-assets.githubusercontent.com/private?sig=example")
        self.assertEqual(gh._fetch(u.API+"/repos/"+u.REPO+"/releases/assets/1",3,asset=True),b"abc")
        self.assertIsNotNone(requests[0].get_header("Authorization"))
        self.assertIsNone(requests[1].get_header("Authorization"))
        requests.clear();gh.opener=Opener("https://evil.example/steal")
        with self.assertRaisesRegex(u.UpdateError,"GITHUB_REDIRECT_DENIED"):gh._fetch(u.API+"/repos/"+u.REPO+"/releases/assets/1",3,asset=True)
        self.assertEqual(len(requests),1)
if __name__=="__main__":unittest.main()
