#!/usr/bin/env bash
# Explicit owner bridge from a verified installed package, NOT a web action.
set -Eeuo pipefail
umask 077
die(){ echo "MINI_PUBLIC_ACTIVATION_STOP: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 && $# == 1 && "$1" =~ ^[0-9a-f]{40}$ ]] || die 'root + independently reviewed installed source commit required'
commit=$1
src=$(cd -- "$(dirname -- "$0")" && pwd)
release=$(cd "$src/../.." && pwd)
[[ "$release" =~ ^/opt/mini1c/releases/0\.1\.1-alpha[0-9]+$ && ! -L "$release" ]] || die 'run from reviewed installed release directory'
# Only verified runtime files, no download-and-execute of arbitrary script.
(cd "$release"; sha256sum --strict -c MANIFEST.sha256 >/dev/null)
cfg=/etc/mini1c
lib=/usr/local/lib/mini1c-update
state=/var/lib/mini1c-update
unit=/etc/systemd/system
for d in "$cfg" "$lib" "$state"; do
 mkdir -p -m 0700 "$d"
 [[ -d "$d" && ! -L "$d" && "$(stat -c '%u:%a' "$d")" == 0:700 ]] || die 'private root directories required'
done
# Same updater lock. No interruption of an existing package installation.
[[ ! -L "$state/lock" ]] || die 'unexpected lock symlink'
exec 9>>"$state/lock"
[[ "$(stat -c '%u:%a:%h' "$state/lock")" == 0:600:1 ]] || die 'unexpected lock'
flock -n 9 || die 'update already running; do not interrupt'
for service in mini1c-update.service mini1c-update-request.service;do
 if systemctl is-active --quiet "$service";then die 'updater service active; retry after completion';fi
done
# Stop timers, never stop an active installer. Failure leaves timers disabled
# and existing signer/token/state preserved for inspection, not silent fallback.
for timer in mini1c-update.timer mini1c-update-request.timer;do
 if systemctl cat "$timer" >/dev/null 2>&1;then systemctl disable --now "$timer";fi
done
if [[ -f "$lib/updater.py" && ! -L "$lib/updater.py" ]];then
 backup=$(mktemp "$lib/updater-private-backup.XXXXXXXX")
 install -m 0600 "$lib/updater.py" "$backup"
fi
new=$(mktemp "$lib/updater-next.XXXXXXXX")
install -m 0700 "$src/updater.py" "$new"
mv -T "$new" "$lib/updater.py"
for f in mini1c-update.service mini1c-update.timer mini1c-update-request.service mini1c-update-request.timer;do install -m 0644 "$src/$f" "$unit/$f";done
systemctl daemon-reload
flock -u 9
exec 9>&-
# This verifies public repo ID, owner ID, main ancestry and exact installed
# manifest against commit before selecting new trust mode. No key/token prompts.
version=${release##*/}
activate_result=$(python3 "$lib/updater.py" --activate-public "$commit") || die 'channel not activated; timers remain disabled'
printf '%s\n' "$activate_result"
grep -Fxq "MINI1C_PUBLIC_CHANNEL_READY $version" <<< "$activate_result" || die 'activation success marker missing; timers remain disabled'
ready_result=$(python3 "$lib/updater.py" --verify-public-ready "$commit") || die 'activation state/marker/status not confirmed; timers remain disabled'
grep -Fxq "MINI1C_PUBLIC_READY_CONFIRMED $version" <<< "$ready_result" || die 'activation readiness marker missing; timers remain disabled'
if ! (
 systemctl enable mini1c-update.timer mini1c-update-request.timer &&
 init_result=$(python3 "$lib/updater.py" --initialize-status) &&
 grep -Fxq "MINI1C_STATUS_READY $version" <<< "$init_result" &&
 ready_result=$(python3 "$lib/updater.py" --verify-public-ready "$commit") &&
 grep -Fxq "MINI1C_PUBLIC_READY_CONFIRMED $version" <<< "$ready_result" &&
 systemctl start mini1c-update.timer mini1c-update-request.timer &&
 systemctl is-active --quiet mini1c-update.timer &&
 systemctl is-active --quiet mini1c-update-request.timer
);then
 systemctl disable --now mini1c-update.timer mini1c-update-request.timer || true
 die 'timers disabled; preserve trust state for review'
fi
echo MINI1C_PUBLIC_AUTO_UPDATE_READY
