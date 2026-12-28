#!/usr/bin/env bash
# Execute ONLY in a disposable GitHub-hosted CI runner; no production commands.
set -Eeuo pipefail
umask 077
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $(uname -m) == x86_64 ]]
[[ $# == 2 ]]
patch=$(realpath "$1"); driver=$(realpath "$2")
printf '%s  %s\n' afa5c9a88871023020d3cb730fc269b65c40a0337cd9b83b5962b98963d939c3 "$patch" | sha256sum --strict -c -
command -v strace >/dev/null
command -v unshare >/dev/null
sudo -n unshare --net true
staging=$(mktemp -d)
root=$(sudo -n mktemp -d /tmp/mini1c-tuf-ci.XXXXXX)
trap 'rm -rf -- "$staging"; sudo -n rm -rf -- "$root"' EXIT
base=f54e52c835f252641eec0eae9edb95a33d959b60
git -C "$staging" init -q
git -C "$staging" -c credential.helper= fetch -q --depth=1 https://github.com/sergeyviktorovich87/mini1cpauplic.git "$base"
[[ $(git -C "$staging" rev-parse FETCH_HEAD) == "$base" ]]
git -C "$staging" checkout -q --detach FETCH_HEAD
git -C "$staging" apply --check "$patch"; git -C "$staging" apply "$patch"
download(){ curl --proto '=https' --proto-redir '=https' --tlsv1.2 --location --fail --silent --show-error --retry 2 --max-time 120 "$1" -o "$2"; }
cli_base=https://github.com/cli/cli/releases/download/v2.108.0
download "$cli_base/gh_2.108.0_linux_amd64.tar.gz" "$staging/gh.tar.gz"
download "$cli_base/gh_2.108.0_checksums.txt" "$staging/gh.checksums"
printf '%s  %s\n' 09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e "$staging/gh.tar.gz" | sha256sum --strict -c -
printf '%s  %s\n' 4fd0bf8b248d6a2c9f8a2701af24241e577d0995c5bba6cdcc2e4cf81ed13cac "$staging/gh.checksums" | sha256sum --strict -c -
grep -Fx '09e70fd99387e52be0194131aafbac111d3404970ccc0a936f77654bba5f691e  gh_2.108.0_linux_amd64.tar.gz' "$staging/gh.checksums"
tar -xOf "$staging/gh.tar.gz" gh_2.108.0_linux_amd64/bin/gh > "$staging/gh"
sudo -n install -m 0755 -o root -g root "$staging/gh" "$root/gh"
sudo -n install -d -m 0700 "$root/assets" "$root/deploy" "$root/deploy/auto-update"
sudo -n install -m 0600 "$staging/deploy/auto-update/updater.py" "$root/deploy/auto-update/updater.py"
sudo -n install -m 0600 "$driver" "$root/driver.py"
for suffix in alpha26 alpha27; do
  name=Mini-1C-v0.1.1-$suffix-pilot.zip
  for f in "$name" "$name.intoto.jsonl"; do
    download "https://github.com/sergeyviktorovich87/mini1cpauplic/releases/download/v0.1.1-$suffix/$f" "$staging/$f"
    sudo -n install -m 0600 "$staging/$f" "$root/assets/$f"
  done
done
# Mount the pinned upstream binary over the runner's /usr/bin/gh ONLY in this
# transient mount namespace. No host package installation, root config or VPS.
[[ -f /usr/bin/gh && ! -L /usr/bin/gh ]]
sudo -n env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin LC_ALL=C.UTF-8 unshare --mount --propagation private /bin/bash -s -- "$root" <<'ROOT'
set -Eeuo pipefail
umask 077
r=$1
mount --bind "$r/gh" /usr/bin/gh
mount -o remount,bind,ro /usr/bin/gh
run(){ /usr/bin/python3 -I "$r/driver.py" "$r" "$r/deploy/auto-update/updater.py" "$1"; }
run online
/usr/bin/unshare --net /usr/bin/python3 -I "$r/driver.py" "$r" "$r/deploy/auto-update/updater.py" offline
run recover
ROOT
