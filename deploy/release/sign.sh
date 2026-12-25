#!/usr/bin/env bash
# Offline/local fixture or owner signer. No key is created or persisted by this script.
set -euo pipefail
umask 077
[[ $# == 3 ]] || { echo "usage: sign.sh VERSION ARTIFACT_DIR PRIVATE_KEY" >&2; exit 2; }
version=$1
[[ "$version" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha([1-9][0-9]*)?$ ]] || exit 2
key=$(realpath "$3")
[[ -f "$key" && ! -L "$3" ]] || exit 2
cd "$2"
name="Mini-1C-v$version-pilot.zip"
[[ -f "$name" && -f "$name.sha256" && ! -e "$name.sha256.sig" ]] || exit 2
[[ "$(cat "$name.sha256")" == "$(sha256sum "$name")" ]] || exit 2
sha256sum --strict -c "$name.sha256"
ssh-keygen -Y sign -f "$key" -n mini1c-vps-release "$name.sha256"
