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
OLD='0.1.1-alpha21'
TARGET='0.1.1-alpha22'
OLD_COMMIT='5e4219f95256b8b4745736efd2bf0593afe7a63d'
TARGET_COMMIT='cea67e332222e869f44f035e22525b68958b7b8a'
TARGET_DIGEST='4138d60945a33dd93349973e5dd63096f9c8909ee3e1433504063cde5b6aa17c'
TARGET_RUNTIME='cde61dd5c6c49b7cd7a0e3aa44d9f2a5d77a9d93d196f53ed2a502f47c48291e'
archive=pathlib.Path(sys.argv[1])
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
