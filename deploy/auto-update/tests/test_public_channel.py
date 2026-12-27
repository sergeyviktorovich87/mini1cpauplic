"""Public-channel policy tests. Real GitHub/Sigstore verification is a CI gate."""
import hashlib,json,os,pathlib,subprocess,tempfile,unittest,sys
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import updater as u
from test_updater import package, FixtureAPI, OLD,V
C0="a"*40; C1="b"*40
RID="12345678-1234-1234-1234-123456789abc"

class PublicFeed(FixtureAPI):
    public_attestation=True
    def __init__(self,v=V):
        blob=package(f'#!/bin/bash\nprintf "MINI_IMAGE=mini1c:{v}\\n" > .env\n'.encode(),v=v)
        names=u.release_names(v,True)
        super().__init__(v,blob,(hashlib.sha256(blob).hexdigest()+"  "+names[0]+"\n").encode(),b"mock attestation bundle")
        # Rename third asset to attestation and mark promoted stable
        self.payloads[names[2]]=self.payloads.pop(self.names[2]);self.names=names
        self.entries[0]["assets"][2]["name"]=names[2]
        for asset in self.entries[0]["assets"]:asset["url"]=asset["url"].replace(u.REPO,u.PUBLIC_REPO)
        self.entries[0]["prerelease"]=False
        self.commit=C1;self.calls=0
    def release_source(self,v,current_sha):
        assert current_sha==C0
        self.calls+=1
        return self.commit
    def verify_repo(self):pass

class PublicAssetNameTests(unittest.TestCase):
    def test_exact_published_alpha_asset_names_and_pinned_url(self):
        # The production downloader must accept the real alpha suffix, not
        # only a fixture API whose asset() method replaces network fetching.
        api=u.PublicGitHub()
        version="0.1.1-alpha21"
        names=("Mini-1C-v0.1.1-alpha21-pilot.zip",
               "Mini-1C-v0.1.1-alpha21-pilot.zip.sha256",
               "Mini-1C-v0.1.1-alpha21-pilot.zip.intoto.jsonl")
        with patch.object(u,"public_download",return_value=b"x") as download:
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual(api.asset({"name":name,"size":1},1),b"x")
                    download.assert_called_with("https://github.com/"+u.PUBLIC_REPO+"/releases/download/v"+version+"/"+name,1)
            self.assertEqual(download.call_count,3)

    def test_noncanonical_names_and_invalid_sizes_never_download(self):
        api=u.PublicGitHub()
        name="Mini-1C-v0.1.1-alpha21-pilot.zip"
        invalid=(name+".sig",name+"/../../etc/passwd","../"+name,name+"?x=y",name+"\n",
                 "Mini-1C-v0.1.1-alpha21/../-pilot.zip",
                 "Mini-1C-v00.1.1-alpha21-pilot.zip","Mini-1C-v0.1.1-alpha021-pilot.zip",
                 "Mini-1C-v0.1.1-alpha0-pilot.zip","Mini-1C-v0.1.1-alpha1234567-pilot.zip",
                 "Mini-1C-v0.1.1-alpha-21-pilot.zip","Mini-1C-v0.1.1-alpha\u0662\u0661-pilot.zip",
                 name+".intoto.jsonl.gz")
        with patch.object(u,"public_download") as download:
            for bad in invalid:
                with self.subTest(name=bad):
                    with self.assertRaises(u.UpdateError):api.asset({"name":bad,"size":1},1)
            for size in (0,2):
                with self.subTest(size=size):
                    with self.assertRaisesRegex(u.UpdateError,"ASSET_SIZE_LIMIT"):api.asset({"name":name,"size":size},1)
            download.assert_not_called()

    def test_incomplete_asset_download_is_rejected(self):
        api=u.PublicGitHub()
        with patch.object(u,"public_download",return_value=b"x"):
            with self.assertRaisesRegex(u.UpdateError,"ASSET_SIZE_MISMATCH"):
                api.asset({"name":"Mini-1C-v0.1.1-alpha21-pilot.zip","size":2},2)

class PublicTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.temp.name)
        self.app=self.root/"app";self.app.mkdir();self.state=self.root/"state";self.state.mkdir()
        self.cfg=self.root/"cfg";self.cfg.mkdir()
        (self.app/".env").write_text("MINI_IMAGE=mini1c:"+OLD+"\n")
        self.pins=patch.multiple(u,REPO="fixture-owner/private-fixture",PUBLIC_REPO="sergeyviktorovich87/mini1cp-public-fixture",PUBLIC_REPO_ID=12345678,PUBLIC_WORKFLOW="sergeyviktorovich87/mini1cp-public-fixture/.github/workflows/mini1c-public-release.yml");self.pins.start()
        self.patcher=patch.object(u,"only_root_file",side_effect=lambda p,n:p.read_bytes());self.patcher.start()
        self.verify=patch.object(u,"verify_attestation");self.attest=self.verify.start()
        u.save_state(self.state,{"channel_mode":u.PUBLIC_MODE,"highest_success":OLD,"public_version":OLD,"public_commit":C0})
    def tearDown(self):
        self.verify.stop();self.patcher.stop();self.pins.stop();self.temp.cleanup()
    def run_mode(self,api,**kw):
        return u.run_update(api,None,self.app,self.state,health=lambda app,v:u.installed(app)==v,schema_guard=kw.pop("schema_guard",lambda *_:True),**kw)
    def test_public_stable_only_immediate_next(self):
        api=PublicFeed();self.assertEqual(u.select_release(api.releases(),OLD,True)[0],V)
        api.entries[0]["prerelease"]=True
        self.assertIsNone(u.select_release(api.releases(),OLD,True))
        self.assertEqual(self.run_mode(api),("up_to_date",OLD,None));self.attest.assert_not_called()
        with self.assertRaisesRegex(u.UpdateError,"RELEASE_CHAIN_GAP"):
            u.select_release(PublicFeed("0.1.1-alpha4").releases(),OLD,True)
    def test_check_apply_same_commit_and_digest(self):
        api=PublicFeed()
        self.assertEqual(self.run_mode(api,check_only=True,check_request_id=RID),("available",OLD,V))
        self.assertEqual(u.load_state(self.state)["available"]["public_commit"],C1)
        self.assertEqual(u.installed(self.app),OLD)
        api.commit="c"*40
        with self.assertRaisesRegex(u.UpdateError,"VERIFIED_RELEASE_CHANGED"):self.run_mode(api,manual=True,checked_request_id=RID)
        api.commit=C1
        self.assertEqual(self.run_mode(api,manual=True,checked_request_id=RID),("updated",V,None))
        self.assertEqual(u.load_state(self.state)["public_commit"],C1)
        self.assertEqual(u.load_state(self.state)["public_version"],V)
        self.assertGreaterEqual(api.calls,5)
    def test_bad_attestation_no_install_or_latch(self):
        api=PublicFeed();self.attest.side_effect=u.UpdateError("ATTESTATION_REJECTED")
        with self.assertRaisesRegex(u.UpdateError,"ATTESTATION_REJECTED"):self.run_mode(api)
        self.assertEqual(u.installed(self.app),OLD);self.assertNotIn("failed",u.load_state(self.state))
    def test_schema_hold_preserves_anchor(self):
        api=PublicFeed()
        self.assertEqual(self.run_mode(api,schema_guard=lambda *_:False),("held",OLD,None))
        self.assertEqual(u.load_state(self.state)["public_commit"],C0)
    def test_repo_identity(self):
        api=u.PublicGitHub();valid={"full_name":u.PUBLIC_REPO,"id":u.PUBLIC_REPO_ID,"private":False,"default_branch":"main","owner":{"id":u.OWNER_ID}}
        with patch.object(api,"get_json",side_effect=[valid,{"name":"main","protected":True}]):api.verify_repo()
        with patch.object(api,"get_json",side_effect=[valid,{"name":"main","protected":False}]):
            with self.assertRaisesRegex(u.UpdateError,"GITHUB_PUBLIC_MAIN_UNPROTECTED"):api.verify_repo()
        for bad in ({"id":999},{"private":True},{"owner":{"id":999}},{"default_branch":"dev"}):
            with patch.object(api,"get_json",return_value=valid|bad):
                with self.assertRaisesRegex(u.UpdateError,"GITHUB_PUBLIC_REPOSITORY_NOT_PINNED"):api.verify_repo()
    def test_unconfigured_public_pin_fails_before_network(self):
        api=u.PublicGitHub()
        with patch.multiple(u,PUBLIC_REPO="",PUBLIC_REPO_ID=0),patch.object(api,"get_json") as fetch:
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_REPOSITORY_NOT_CONFIGURED"):api.verify_repo()
            fetch.assert_not_called()
    def test_clean_public_build_never_uses_private_signing_even_before_activation(self):
        u.save_state(self.state,{})
        with patch.object(u,"root_dir"),patch.object(u,"PRIVATE_CHANNEL_ENABLED",False),patch.object(u,"trusted_signers") as signer,patch.object(u,"trusted_token") as token:
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_CHANNEL_NOT_ACTIVATED"):u.configured_channel(self.cfg,self.state)
            signer.assert_not_called();token.assert_not_called()
    def test_explicit_activation_lock_conflict_nonzero_timers_remain_noop(self):
        import stat,types
        lock=self.state/"lock";lock.touch(mode=0o600)
        fake=types.SimpleNamespace(st_mode=stat.S_IFREG|0o600,st_uid=0,st_nlink=1)
        with patch.object(u,"STATE",self.state),patch.object(u,"LOCK",lock),patch.object(u,"root_dir"),patch.object(u.os,"geteuid",return_value=0),patch.object(u.os,"fstat",return_value=fake),patch.object(u.fcntl,"flock",side_effect=BlockingIOError),patch.object(u,"app_data_fd") as opened:
            for argv in (["--activate-public",C0],["--initialize-status"],["--verify-public-ready",C0]):
                self.assertEqual(u.main(argv),1)
            for argv in ([],["--poll-requests"]):
                self.assertEqual(u.main(argv),0)
            opened.assert_not_called()
    def test_public_ready_requires_exact_marker_anchor_and_status(self):
        marker=self.cfg/u.PUBLIC_CONFIG
        marker.write_text(json.dumps(u.public_channel_marker()))
        status={"state":"ready","installed":OLD,"available":None,"request_id":None,"auto_enabled":False}
        with patch.object(u,"root_dir"),patch.object(u,"timer_enabled",return_value=False),patch.object(u,"status_or_none",return_value=status):
            self.assertEqual(u.verify_public_ready(self.cfg,self.app,self.state,None,C0,health=lambda *_:True),OLD)
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_CHANNEL_ANCHOR_UNCONFIRMED"):
                u.verify_public_ready(self.cfg,self.app,self.state,None,C1,health=lambda *_:True)
            status["state"]="checking"
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_CHANNEL_STATUS_UNCONFIRMED"):
                u.verify_public_ready(self.cfg,self.app,self.state,None,C0,health=lambda *_:True)
            status["state"]="ready";status["auto_enabled"]=True
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_CHANNEL_STATUS_UNCONFIRMED"):
                u.verify_public_ready(self.cfg,self.app,self.state,None,C0,health=lambda *_:True)
    def test_activation_shell_checks_markers_before_enabling_and_starting(self):
        shell=pathlib.Path(u.__file__).with_name("activate-public.sh")
        subprocess.run(["bash","-n",str(shell)],check=True)
        s=shell.read_text()
        # The previous lock-conflict zero exit/no-op is not accepted on either
        # side of timer enable; final READY can be printed only after markers.
        activation=s.index('activate_result=$(python3')
        marker=s.index('grep -Fxq "MINI1C_PUBLIC_CHANNEL_READY')
        confirmed=s.index('grep -Fxq "MINI1C_PUBLIC_READY_CONFIRMED')
        enable=s.index('systemctl enable mini1c-update.timer')
        init=s.index('grep -Fxq "MINI1C_STATUS_READY')
        start=s.index('systemctl start mini1c-update.timer')
        final=s.index('echo MINI1C_PUBLIC_AUTO_UPDATE_READY')
        self.assertTrue(activation<marker<confirmed<enable<init<start<final)
        self.assertEqual(s.count('python3 "$lib/updater.py" --verify-public-ready "$commit"'),2)
    def test_graph_requires_protected_promotion_parent_main_and_stable(self):
        api=u.PublicGitHub();paths={
          "/repos/"+u.PUBLIC_REPO+"/git/ref/tags/v"+V:{"object":{"type":"commit","sha":C1}},
          "/repos/"+u.PUBLIC_REPO+"/git/ref/heads/release-approved/"+V:{"object":{"type":"commit","sha":C1}},
          "/repos/"+u.PUBLIC_REPO+"/git/ref/heads/main":{"object":{"type":"commit","sha":C1}},
          "/repos/"+u.PUBLIC_REPO+"/git/commits/"+C1:{"sha":C1,"parents":[{"sha":C0}]},
          "/repos/"+u.PUBLIC_REPO+"/releases/tags/v"+V:{"tag_name":"v"+V,"draft":False,"prerelease":False,"target_commitish":C1}}
        with patch.object(api,"get_json",side_effect=lambda p:paths[p]):self.assertEqual(api.release_source(V,C0),C1)
        with patch.object(api,"get_json",side_effect=lambda p:paths[p]):
            with self.assertRaisesRegex(u.UpdateError,"PREDECESSOR"):api.release_source(V,"c"*40)
        paths["/repos/"+u.PUBLIC_REPO+"/releases/tags/v"+V]["prerelease"]=True
        with patch.object(api,"get_json",side_effect=lambda p:paths[p]):
            with self.assertRaisesRegex(u.UpdateError,"NOT_PROMOTED"):api.release_source(V,C0)
    def test_attestation_result_replaced_repo(self):
        valid=[{"verificationResult":{"signature":{"certificate":{"sourceRepositoryIdentifier":str(u.PUBLIC_REPO_ID)}}}}]
        u.validate_verified_attestations(json.dumps(valid).encode())
        valid[0]["verificationResult"]["signature"]["certificate"]["sourceRepositoryIdentifier"]="987"
        with self.assertRaisesRegex(u.UpdateError,"ATTESTATION_REPOSITORY_ID"):u.validate_verified_attestations(json.dumps(valid).encode())
    def test_verifier_uses_pinned_cli_flags_and_ignores_token(self):
        # Restore actual wrapper function (setup patched it for synthetic feed).
        self.verify.stop()
        try:
            verified=json.dumps([{"verificationResult":{"signature":{"certificate":{"sourceRepositoryIdentifier":str(u.PUBLIC_REPO_ID)}}}}]).encode()
            with patch.object(u,"verify_gh_support",return_value=("/usr/bin/gh",{"GH_PROMPT_DISABLED":"1"})),patch.object(u.subprocess,"check_output",side_effect=[b"trusted roots",verified]) as proc:
                u.verify_attestation(b"blob",b"bundle",C1,self.root)
                args=proc.call_args_list[1].args[0]
                for flag,value in (("--repo",u.PUBLIC_REPO),("--signer-workflow",u.PUBLIC_WORKFLOW),("--source-ref","refs/heads/main"),("--source-digest",C1),("--predicate-type","https://slsa.dev/provenance/v1")):
                    self.assertEqual(args[args.index(flag)+1],value)
                self.assertIn("--deny-self-hosted-runners",args)
                self.assertIn("--custom-trusted-root",args)
                self.assertNotIn("GH_TOKEN",proc.call_args_list[1].kwargs["env"])
        finally:self.verify.start()
    def test_activation_exact_manifest_and_no_fallback(self):
        local=b"0"*64+b"  ledger/migrations/0001.py\n"
        class Fake:
            def verify_repo(self):pass
            def bootstrap_manifest(self,sha):return local
        self.assertEqual(u.activate_public_channel(self.cfg,self.app,self.state,C0,api=Fake(),health=lambda *_:True,manifest_reader=lambda *_:local,cli_check=lambda *_:None),OLD)
        self.assertEqual(json.loads((self.cfg/u.PUBLIC_CONFIG).read_text()),u.public_channel_marker())
        with patch.object(u,"root_dir"),patch.object(u.PublicGitHub,"verify_repo"):
            api,signer=u.configured_channel(self.cfg,self.state);self.assertIsInstance(api,u.PublicGitHub);self.assertIsNone(signer)
        (self.cfg/u.PUBLIC_CONFIG).unlink()
        with patch.object(u,"root_dir"):
            with self.assertRaisesRegex(u.UpdateError,"PUBLIC_CHANNEL_CONFIG_INVALID"):u.configured_channel(self.cfg,self.state)
        with self.assertRaisesRegex(u.UpdateError,"PUBLIC_BOOTSTRAP_MANIFEST_MISMATCH"):
            u.activate_public_channel(self.cfg,self.app,self.state,C0,api=Fake(),health=lambda *_:True,manifest_reader=lambda *_:local.replace(b"0"*64,b"1"*64),cli_check=lambda *_:None)

if __name__=="__main__":unittest.main()
