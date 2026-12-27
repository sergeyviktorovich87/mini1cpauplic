#!/usr/bin/env bash
set -euo pipefail
# Initial public baseline has no public predecessor. Never fetch or expose an
# operational package from another repository. An independent deployment
# bridge is verified separately before the owner marks this source reviewed.
if [[ "$VERSION" == 0.1.1-alpha20 ]]; then
  [[ "$GITHUB_EVENT_NAME" == workflow_dispatch && "$BASELINE_ALLOWED" == 1 && -z "$PREVIOUS_SHA" && -z "$PREVIOUS_VERSION" ]]
  echo MINI_PUBLIC_ALPHA20_REVIEWED_BASELINE
  exit 0
fi
old="Mini-1C-v$PREVIOUS_VERSION-pilot.zip"
# From the following alpha onwards, exact prior stable public provenance.
tag="v$PREVIOUS_VERSION"
gh api "repos/$GH_REPO/git/ref/tags/$tag" | jq -e --arg sha "$PREVIOUS_SHA" '.object.type=="commit" and .object.sha==$sha' >/dev/null
gh api "repos/$GH_REPO/git/ref/heads/release-approved/$PREVIOUS_VERSION" | jq -e --arg sha "$PREVIOUS_SHA" '.object.type=="commit" and .object.sha==$sha' >/dev/null
release=$(gh api "repos/$GH_REPO/releases/tags/$tag")
digest=$(sha256sum "$RUNNER_TEMP/previous-assets/$old" | cut -d' ' -f1)
jq -e --arg tag "$tag" --arg name "$old" --arg sha "$PREVIOUS_SHA" --arg digest "sha256:$digest" '
 .tag_name==$tag and .target_commitish==$sha and .draft==false and .prerelease==false and
 ([.assets[] | select(.state=="uploaded") | .name] | sort)==([$name,($name+".sha256"),($name+".intoto.jsonl")] | sort) and
 ([.assets[] | select(.name==$name and .digest==$digest)] | length)==1
' <<< "$release" >/dev/null
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
gh release download "$tag" --repo "$GH_REPO" --pattern "$old.sha256" --pattern "$old.intoto.jsonl" --dir "$work"
cmp -s "$work/$old.sha256" "$RUNNER_TEMP/previous-assets/$old.sha256"
mkdir "$work/gh"
env -u GH_TOKEN -u GITHUB_TOKEN GH_CONFIG_DIR="$work/gh" GH_PROMPT_DISABLED=1 gh attestation verify "$RUNNER_TEMP/previous-assets/$old" --bundle "$work/$old.intoto.jsonl" --repo "$GH_REPO" --signer-workflow "$GH_REPO/$WORKFLOW_PATH" --source-ref refs/heads/main --source-digest "$PREVIOUS_SHA" --predicate-type https://slsa.dev/provenance/v1 --deny-self-hosted-runners
echo MINI_PUBLIC_PREDECESSOR_OK
