#!/usr/bin/env python3
"""Build a deterministic source-only ZIP from an exact reviewed git commit."""
import argparse, ast, hashlib, io, json, re, stat, subprocess, zipfile
from pathlib import Path, PurePosixPath

VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha(?:[1-9][0-9]*)?")
TOP = {".dockerignore", ".gitignore", "Caddyfile.fragment", "Dockerfile", "PAYMENT-QR.md",
       "README.md", "WEB-CANDIDATE.md", "COMBINED-DOCUMENTS-REHEARSAL.md", "PRINT-ASSETS-REVIEW.md", "MINIVAT-HISTORICAL-REVIEW.md", "PAPER-APPROVED-REVIEW.md", "compose.yaml", "manage.py", "requirements.txt"}
DIRS = {"config", "deploy", "fixtures", "fonts", "ledger", "scripts", "web"}
BAD = re.compile(r"(^|/)(?:\.env[^/]*|mini\.env|\.git|state|data|__pycache__|node_modules|\.venv|\.test-browsers|id_ed25519)(/|$)|\.(?:sqlite3(?:-.*)?|db|pem|key|pyc|p12|pfx)$", re.I)
def git(*args):
    return subprocess.check_output(["git", *args])

def read_tree(commit):
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or git("rev-parse","--verify",commit+"^{commit}").decode().strip()!=commit:
        raise ValueError("reviewed full commit required")
    files={}
    for entry in git("ls-tree", "-r", "-z", commit).split(b"\0"):
        if not entry: continue
        meta, name = entry.split(b"\t",1)
        mode, kind, oid = meta.decode().split()
        rel = name.decode("utf-8")
        p = PurePosixPath(rel)
        if p.as_posix()!=rel or p.is_absolute() or ".." in p.parts or not re.fullmatch(r"[A-Za-z0-9_./-]+",rel):
            raise ValueError(f"unsafe source path: {rel!r}")
        if mode not in ("100644", "100755") or kind != "blob" or BAD.search(rel):
            raise ValueError(f"unsafe or private source member: {rel}")
        if p.parts[0] == ".github" or rel == "MANIFEST.sha256": continue
        if not (rel in TOP or len(p.parts)>1 and p.parts[0] in DIRS):
            raise ValueError(f"unexpected path; review allowlist: {rel}")
        raw=git("cat-file","blob",oid)
        # Defense in depth: reject recognizable private-key material, PATs even
        # when accidentally committed inside an otherwise allowed text file.
        # Release scripts may refer to generic markers but never key material.
        if re.search(rb"-----BEGIN (?:OPENSSH |RSA |EC |DSA |ENCRYPTED )?PRIVATE KEY-----\r?\n[A-Za-z0-9+/]",raw) or re.search(rb"(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{80,})",raw):
            raise ValueError(f"secret-like material: {rel}")
        files[rel]=(raw,mode)
    return files

def verify_version(files, version):
    if not VERSION.fullmatch(version): raise ValueError("invalid pilot version")
    required={"Dockerfile","compose.yaml","manage.py","requirements.txt","ledger/views.py","deploy/update-pilot.sh","web/sw.js"}
    if version in ("0.1.1-alpha12","0.1.1-alpha13","0.1.1-alpha14","0.1.1-alpha15","0.1.1-alpha16","0.1.1-alpha17","0.1.1-alpha18","0.1.1-alpha19","0.1.1-alpha20","0.1.1-alpha21","0.1.1-alpha22","0.1.1-alpha23","0.1.1-alpha24","0.1.1-alpha25","0.1.1-alpha26","0.1.1-alpha27","0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"):required|={"web/realization-ui.js","web/realization-ui.css","scripts/combined_documents_rollback_guard.py"}
    if version in ("0.1.1-alpha13","0.1.1-alpha14","0.1.1-alpha15","0.1.1-alpha16","0.1.1-alpha17","0.1.1-alpha18","0.1.1-alpha19","0.1.1-alpha20","0.1.1-alpha21","0.1.1-alpha22","0.1.1-alpha23","0.1.1-alpha24","0.1.1-alpha25","0.1.1-alpha26","0.1.1-alpha27","0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"):required|={"scripts/historical_vat_rollback_guard.py"}
    if version in ("0.1.1-alpha14","0.1.1-alpha15","0.1.1-alpha16","0.1.1-alpha17","0.1.1-alpha18","0.1.1-alpha19","0.1.1-alpha20","0.1.1-alpha21","0.1.1-alpha22","0.1.1-alpha23","0.1.1-alpha24","0.1.1-alpha25","0.1.1-alpha26","0.1.1-alpha27","0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"):required|={"scripts/paper_rollback_guard.py","ledger/migrations/0021_realization_paper.py","ledger/realization_paper.py"}
    alpha_match = re.fullmatch(r"0\.1\.1-alpha([0-9]+)", version)
    if alpha_match and int(alpha_match[1]) >= 18:
        required |= {"deploy/release/notes.json", "deploy/auto-update/mini1c-update-request.service", "deploy/auto-update/mini1c-update-request.timer", "ledger/updates.py"}
    if alpha_match and int(alpha_match[1]) >= 19:
        required |= {"scripts/workspace_compatible_guard.py", "scripts/test_workspace_compatible_guard.py", "deploy/activate-workspaces.sh", "deploy/prepare-isolated-workspace-map.py", "scripts/test_release_rollout.sh"}
    if version in ("0.1.1-alpha22","0.1.1-alpha23","0.1.1-alpha24","0.1.1-alpha25","0.1.1-alpha26","0.1.1-alpha27","0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"):required|={"web/login-waterfront.webp","scripts/test_public_asset_live.py"}
    if version in ("0.1.1-alpha27","0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"ledger/test_realization_identity.py"}
    if version in ("0.1.1-alpha28","0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"ledger/test_own_profile_lookup.py"}
    if version in ("0.1.1-alpha29","0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"scripts/test_real_discard_client.cjs","scripts/header-overlap-check.cjs"}
    if version in ("0.1.1-alpha30","0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"scripts/test_stamp_browser.cjs","scripts/test_web_client.cjs","scripts/test_catalog_picker_ui.cjs","scripts/test_catalog_picker_browser.cjs"}
    if version in ("0.1.1-alpha31","0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"ledger/register.py","web/journal.js","web/journal.css","scripts/test_journal_browser.cjs"}
    if version in ("0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"): required |= {"ledger/migrations/0022_realization_illustrated_copy.py","ledger/test_realization_copy.py","scripts/test_realization_copy_browser.cjs","scripts/illustrated_copy_guard.py","scripts/test_illustrated_copy_guard.py","scripts/test_schema_bridge_rollout.py"}
    if version in ("0.1.1-alpha34","0.1.1-alpha35"): required |= {"scripts/upd_footer_guard.py","ledger/migrations/0023_upd_footer_template.py","ledger/test_upd_footer.py","scripts/test_own_profile_feedback_client.cjs","scripts/test_demo_header_client.cjs","scripts/test_upd_footer_rollout.py","scripts/test_upd_footer_installer.py"}
    if version == "0.1.1-alpha35":
        required |= {"ledger/test_invoice_kind.py","ledger/test_realization_signer_defaults.py","scripts/invoice_kind_data_guard.py",
                     "scripts/combined_0024_0025_graph_guard.py","scripts/test_combined_0024_0025_guard.py","scripts/test_combined_0024_0025_rollout.py",
                     "scripts/test_realization_signer_defaults_client.cjs","scripts/test_rebuilt_statement_scope.cjs","scripts/test_rebuilt_transfer_scope.cjs",
                     "scripts/test_signer_defaults_upgrade.py","scripts/historical_fixture_source.py","scripts/test_historical_vat_rollback_guard.py","scripts/test_paper_rollback_guard.py","scripts/test_illustrated_copy_guard.py","scripts/test_low_opacity_palette.cjs","scripts/test_appearance_browser.cjs",
                     "scripts/test_appearance_state.cjs","scripts/test_realization_browser.cjs","scripts/test_web_browser.cjs","deploy/release/test_package_alpha35.py"}
        exact_migrations={
            "ledger/migrations/0024_invoice_line_classification.py":"0a5b95fef5082ebe98489a915dd55919566aca44d8110b4eae59480f3655f187",
            "ledger/migrations/0025_realization_signer_defaults.py":"6d2e66eb71cf85facfe66d2c74621d153f23e64c8a92cf91ff4f9f8297092d2b",
        }
        required |= exact_migrations.keys()
        new={name for name in files if re.match(r"^ledger/migrations/\d{4}_",name) and int(name.split("/")[-1][:4])>=24}
        if new!=exact_migrations.keys(): raise ValueError("unexpected alpha35 migration set")
        for name,digest in exact_migrations.items():
            if hashlib.sha256(files[name][0]).hexdigest()!=digest: raise ValueError("alpha35 migration bytes differ: "+name)
    if not required<=files.keys(): raise ValueError(f"missing release members: {required-files.keys()}")
    if alpha_match and int(alpha_match[1]) >= 18:
        raw = files["deploy/release/notes.json"][0]
        if len(raw) > 4096: raise ValueError("release notes exceed limit")
        def unique(pairs):
            obj={}
            for key,val in pairs:
                if key in obj: raise ValueError("duplicate notes key")
                obj[key]=val
            return obj
        notes = json.loads(raw,object_pairs_hook=unique)
        if not (type(notes) is dict and set(notes)=={"version","changes"} and notes["version"]==version and type(notes["changes"]) is list and 0 < len(notes["changes"]) <= 10 and all(type(x) is str and 0 < len(x) <= 160 and x.strip() and x.isprintable() for x in notes["changes"])):
            raise ValueError("invalid version-bound release notes")

    tree=ast.parse(files["ledger/views.py"][0])
    health=[n for n in ast.walk(tree) if isinstance(n,ast.Dict) and any(isinstance(k,ast.Constant) and k.value=="service" for k in n.keys)]
    values=[ast.literal_eval(n) for n in health if all(isinstance(v,ast.Constant) for v in n.values)]
    if not any(d.get("status")=="ok" and d.get("service")=="Mini1C" and d.get("version")==version for d in values):
        raise ValueError("healthz literal version differs")
    text=files["deploy/update-pilot.sh"][0].decode()
    if re.findall(r"^target=([^\r\n]+)$",text,re.M)!=[version]:
        raise ValueError("installer target differs")

def package(commit,version,out):
    files=read_tree(commit)
    verify_version(files,version)
    manifest="".join(f"{hashlib.sha256(raw).hexdigest()}  {path}\n" for path,(raw,_) in sorted(files.items()))
    files["MANIFEST.sha256"]=(manifest.encode(),"100644")
    out.mkdir(parents=True,exist_ok=True)
    name=f"Mini-1C-v{version}-pilot.zip"
    path=out/name
    # Exclusive create, deterministic ordering/timestamps, no directory or symlink members.
    with zipfile.ZipFile(path,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for rel,(raw,mode) in sorted(files.items()):
            info=zipfile.ZipInfo("mini1c/"+rel,date_time=(1980,1,1,0,0,0))
            info.create_system=3
            info.external_attr=(stat.S_IFREG | (0o755 if mode=="100755" else 0o644))<<16
            z.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    with (out/(name+".sha256")).open("x",encoding="ascii") as f: f.write(f"{digest}  {name}\n")
    print(f"MINI_RELEASE_PACKAGE {commit} {version} {digest} {len(files)} members")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--commit",required=True)
    p.add_argument("--version",required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    package(a.commit,a.version,a.out)
