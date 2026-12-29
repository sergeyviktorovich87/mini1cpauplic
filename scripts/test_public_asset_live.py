"""Read-only hosted-runner proof of the actual anonymous public downloader.
No synthetic asset()/transport/attestation mocks; stable predecessor only.
"""
import hashlib, os, pathlib, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
assert len(sys.argv)==2
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'deploy/auto-update'))
import updater as u
# Every allowed case is pinned to a published predecessor chain and its exact bytes.
# Never infer a version, digest or trust from the filename supplied by the caller.
CASES={
    'Mini-1C-v0.1.1-alpha33-pilot.zip':(
        '0.1.1-alpha32','0.1.1-alpha33',
        '2d7957d4fc10411851f55db9fe8fd9958777fcee','9587b529335426af16de453a047e0e4b16a8442a',
        '6273c60d81e621fdb552c07bfcb16dadf31f01a18b89b101f2c667e5b999532f','26de7f64d28cc5fc5418acb65f8d29ded73472a3890873426610303cd618deef'),
    'Mini-1C-v0.1.1-alpha34-pilot.zip':(
        '0.1.1-alpha33','0.1.1-alpha34',
        '9587b529335426af16de453a047e0e4b16a8442a','d537063027c4689ab0ac02184ab32284655ec036',
        'a9f0e26358bc582ac214d96853094386c3ceb3aa1742ef12dca4cd545f70fda7','224c51bfb348af8e0bc47d2c1fc9215e0897f977f3ca70347b71ee29d5fb3edf'),
}
archive=pathlib.Path(sys.argv[1])
assert archive.name in CASES,'unsupported published predecessor case'
OLD,TARGET,OLD_COMMIT,TARGET_COMMIT,TARGET_DIGEST,TARGET_RUNTIME=CASES[archive.name]
assert archive.name==u.release_names(TARGET,True)[0]
assert hashlib.sha256(archive.read_bytes()).hexdigest()==TARGET_DIGEST
api=u.PublicGitHub();api.verify_repo()
selected=u.select_release(api.releases(),OLD,True)
assert selected is not None and selected[0]==TARGET
v,assets=selected
commit=api.release_source(v,OLD_COMMIT);assert commit==TARGET_COMMIT
z,s,sig=u.release_names(v,True)
checksum=api.asset(assets[s],4096)
bundle=api.asset(assets[sig],u.MAX_BUNDLE)
blob=api.asset(assets[z],u.MAX_ZIP)
assert u.verify_checksum(checksum,z)==TARGET_DIGEST
assert hashlib.sha256(blob).hexdigest()==TARGET_DIGEST and blob==archive.read_bytes()
assert checksum==pathlib.Path(str(archive)+'.sha256').read_bytes()
with tempfile.TemporaryDirectory(prefix='mini1c-public-asset-live-') as tmp:
 work=pathlib.Path(tmp)
 u.verify_attestation(blob,bundle,commit,work)
 root=u.safe_unpack(blob,work);u.verify_package_target(root,v)
 assert hashlib.sha256((root/'MANIFEST.sha256').read_bytes()).hexdigest()==TARGET_RUNTIME
print('MINI_PUBLIC_ACTUAL_ASSET_DOWNLOAD_ATTESTATION_OK',flush=True)
