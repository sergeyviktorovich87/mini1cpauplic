#!/usr/bin/env bash
# Resolve metadata from local exact reviewed Git objects. No untrusted input is
# sourced, executed, or used as a path. Outputs are strict canonical values.
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_REPOSITORY" == sergeyviktorovich87/mini1cpauplic && "$GH_REPO" == "$GITHUB_REPOSITORY" ]]
[[ "$GITHUB_SHA" =~ ^[a-f0-9]{40}$ && "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]
meta=$(mktemp)
trap 'rm -f -- "$meta"' EXIT
case "$GITHUB_EVENT_NAME" in
 push)
   python3 deploy/release/metadata.py --event push --head "$GITHUB_SHA" --before "$BEFORE" --output "$meta"
   ;;
 workflow_dispatch)
   if [[ "$INPUT_VERSION" == 0.1.1-alpha20 ]];then
    [[ "$BASELINE_ALLOWED" == 1 && "$INPUT_REVIEWED_SHA" == "$GITHUB_SHA" && -z "$INPUT_PREVIOUS_SHA" && -z "$INPUT_PREVIOUS_VERSION" ]]
    python3 - "$GITHUB_SHA" <<'PY'
import sys
sys.path.insert(0,"deploy/release")
import metadata
assert metadata.version_from_commit(sys.argv[1])=="0.1.1-alpha20"
PY
    printf 'release=true\nversion=0.1.1-alpha20\nprevious_version=\nreviewed_sha=%s\nprevious_sha=\n' "$GITHUB_SHA" > "$meta"
   else
    python3 deploy/release/metadata.py --event workflow_dispatch --head "$GITHUB_SHA" \
      --previous-commit "$INPUT_PREVIOUS_SHA" --explicit-head "$INPUT_REVIEWED_SHA" \
      --explicit-version "$INPUT_VERSION" --explicit-previous "$INPUT_PREVIOUS_VERSION" --output "$meta"
   fi
   ;;
 *) exit 1;;
esac
# Never publish on same-version pushes. No approval ref or release assets needed.
if [[ "$(cat "$meta")" == release=false ]];then
 printf 'release=false\n' >> "$GITHUB_OUTPUT"
 echo MINI_PUBLIC_NO_VERSION_CHANGE
 exit 0
fi
# The normal first-parent predecessor must be the same exact source commit
# that the prior stable release attested. A same-version intermediary commit
# therefore requires a reviewed new release plan rather than skipping history.
python3 - "$meta" "$GITHUB_OUTPUT" "$GITHUB_ENV" <<'PY'
import os,re,sys,subprocess
from pathlib import Path
rows=Path(sys.argv[1]).read_text().splitlines()
pairs=[line.split("=",1) for line in rows]
assert all(len(p)==2 for p in pairs)
result=dict(pairs)
assert len(result)==len(pairs) and set(result)=={"release","version","previous_version","reviewed_sha","previous_sha"}
v=result["version"]; prev=result["previous_version"]; sha=result["reviewed_sha"]; old=result["previous_sha"]
version=r"0\.1\.1-alpha([1-9][0-9]{0,5})"
assert result["release"]=="true" and re.fullmatch(version,v) and re.fullmatch(r"[a-f0-9]{40}",sha)
assert sha==os.environ["GITHUB_SHA"]
n=int(re.fullmatch(version,v).group(1))
if n==20:
    assert os.environ["GITHUB_EVENT_NAME"]=="workflow_dispatch" and os.environ["BASELINE_ALLOWED"]=="1"
    assert old==prev==""
else:
    assert n>20 and re.fullmatch(version,prev) and int(re.fullmatch(version,prev).group(1))+1==n
    assert re.fullmatch(r"[a-f0-9]{40}",old)
    assert subprocess.check_output(["git","rev-parse","HEAD^1"],text=True).strip()==old
with open(sys.argv[2],"a") as out:
    for key in ("release","version","previous_version","reviewed_sha","previous_sha"):
        out.write(f"{key}={result[key]}\n")
with open(sys.argv[3],"a") as env:
    for key in ("version","previous_version","reviewed_sha","previous_sha"):
        env.write(f"{key.upper()}={result[key]}\n")
print("MINI_PUBLIC_EXACT_RELEASE_METADATA_OK")
PY
