#!/usr/bin/env bash
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted && ( "$GITHUB_EVENT_NAME" == workflow_dispatch || "$GITHUB_EVENT_NAME" == push ) && "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_REPOSITORY" == sergeyviktorovich87/mini1cpauplic && "$GH_REPO" == "$GITHUB_REPOSITORY" ]]
[[ "$REVIEWED_SHA" =~ ^[a-f0-9]{40}$ && "$REVIEWED_SHA" == "$GITHUB_SHA" ]]
[[ "$VERSION" =~ ^0\.1\.1-alpha([1-9][0-9]{0,5})$ ]]
if [[ "$VERSION" == 0.1.1-alpha20 ]]; then
  [[ "$GITHUB_EVENT_NAME" == workflow_dispatch && "${BASELINE_ALLOWED:-}" == 1 && -z "$PREVIOUS_SHA" && -z "$PREVIOUS_VERSION" ]]
else
  [[ "$PREVIOUS_SHA" =~ ^[a-f0-9]{40}$ && "$PREVIOUS_VERSION" =~ ^0\.1\.1-alpha([1-9][0-9]{0,5})$ ]]
  (( ${VERSION##*alpha} > 20 && ${VERSION##*alpha} == ${PREVIOUS_VERSION##*alpha} + 1 ))
fi
gh api "repos/$GH_REPO" | jq -e '.id==1511372361 and .owner.id==53120168 and .full_name=="sergeyviktorovich87/mini1cpauplic" and .visibility=="public" and .private==false and .archived==false and .disabled==false and .default_branch=="main"' >/dev/null
for ref in heads/main "heads/release-approved/$VERSION"; do
  gh api "repos/$GH_REPO/git/ref/$ref" | jq -e --arg sha "$REVIEWED_SHA" '.object.type=="commit" and .object.sha==$sha' >/dev/null
done
