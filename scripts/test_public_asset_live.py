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
OLD='0.1.1-alpha24'
TARGET='0.1.1-alpha25'
OLD_COMMIT='60887e25063815ec57cf18a8d5b6c54bd5905388'
TARGET_COMMIT='e7f67a0f0d3ef5876755613ef10ac18cbd29ee46'
TARGET_DIGEST='8bead0cbf2d206db8e6e47041c85eb7741a925bdd71418c5ade576bd923059eb'
TARGET_RUNTIME='010a5bab6e51c68af4c2fde7d12f18629caa99463e7b26cb5523aad3fe846e07'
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
