#!/usr/bin/env bash
# Historical reviewed topology: operator supplies all host/container details.
# Run only AFTER MINI_STAGE_HEALTHY and acceptance checks.
set -Eeuo pipefail
umask 077
cd /opt/mini1c
[[ "$(id -u)" == 0 ]] || exit 1
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || exit 1
[[ $# == 5 ]] || { echo 'Usage: activate-reviewed.sh CADDY_CONTAINER EXACT_CADDYFILE MINI_HOST EXISTING_HEALTH_HOST EXISTING_MATRIX_HOST'; exit 1; }
C=$1; CFG=$2; HOST=$3; old1=$4; old2=$5
CONTAINER_CFG=/etc/caddy/Caddyfile
[[ "$C" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$ ]] || { echo 'Invalid container name'; exit 1; }
[[ "$CFG" == /* && "$(realpath -e -- "$CFG")" == "$CFG" ]] || { echo 'Require exact canonical Caddyfile path'; exit 1; }
python3 - "$HOST" "$old1" "$old2" <<'PYHOST'
import re,sys
hosts=sys.argv[1:]
assert len({x.lower() for x in hosts})==3
for h in hosts:
 assert len(h)<=253 and '.' in h and all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',p) for p in h.split('.'))
PYHOST
[[ -f "$CFG" && ! -L "$CFG" ]] || { echo 'Unexpected Caddyfile'; exit 1; }
exec 8<>"$CFG"
flock -n 8 || { echo 'Caddyfile locked; stop'; exit 1; }
orig_inode=$(stat -Lc '%d:%i' "$CFG")
[[ "$orig_inode" == "$(stat -Lc '%d:%i' /proc/$$/fd/8)" ]] || exit 1
[[ "$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$C")" == "$CFG" ]] || { echo 'Caddy mount changed'; exit 1; }
[[ "$(docker inspect -f '{{.State.Running}}' "$C")" == true ]] || exit 1
# Do not operate if live configuration may differ from the persistent file.
if grep -Eq '^[[:space:]]*import[[:space:]]' "$CFG"; then echo 'Caddy imports require manual review'; exit 1; fi
if grep -Fq "$HOST" "$CFG"; then echo 'Mini1C hostname already configured; stop'; exit 1; fi
app=$(docker compose ps -q app)
[[ -n "$app" && "$(docker inspect -f '{{.State.Health.Status}}' "$app")" == healthy ]] || { echo 'Mini app not healthy'; exit 1; }
[[ "$(grep -c '^MINI_HOST=' mini.env)" == 1 && "$(sed -n 's/^MINI_HOST=//p' mini.env)" == "$HOST" ]] || exit 1
proxy=$(sed -n 's/^MINI_PROXY_IP=//p' mini.env)
python3 - "$proxy" <<'PY2'
import ipaddress,sys
assert ipaddress.ip_address(sys.argv[1]).version==4
PY2
if docker network inspect mini1c-edge --format '{{range .Containers}}{{println .Name}}{{end}}'|grep -qx "$C"; then echo 'Caddy already connected to Mini1C network; stop'; exit 1; fi
mkdir -p -m 0700 /opt/mini1c/caddy-backups
stamp=$(date -u +%Y%m%dT%H%M%SZ)
work=$(mktemp -d)
backup=/opt/mini1c/caddy-backups/"Caddyfile.$stamp"
cp -a -- "$CFG" "$backup"
orig_sha=$(sha256sum "$CFG" | awk '{print $1}')
docker exec "$C" caddy adapt --config "$CONTAINER_CFG" --adapter caddyfile >"$work/on-disk.json"
docker exec "$C" sh -c 'wget -qO- http://127.0.0.1:2019/config/' >"$work/live.json"
python3 - "$work/on-disk.json" "$work/live.json" <<'PY2'
import json,sys
if json.load(open(sys.argv[1]))!=json.load(open(sys.argv[2])):raise SystemExit("Active Caddy routes differ from persistent file. Stop before changing.")
PY2
# Require exact HTTP 200 and old route JSON contract, not just curl success.
old_check() {
  local mode="${1:-compare}" code
  code=$(curl -sS --max-time 10 --resolve "$old1:443:127.0.0.1" "https://$old1/api/healthz" -o "$work/old1-$mode.json" -w '%{http_code}') && [[ "$code" == 200 ]] || return 1
  code=$(curl -sS --max-time 10 --resolve "$old2:443:127.0.0.1" "https://$old2/_matrix/client/versions" -o "$work/old2-$mode.json" -w '%{http_code}') && [[ "$code" == 200 ]] || return 1
  python3 - "$work" "$mode" <<'PY2'
import json,sys,pathlib
p=pathlib.Path(sys.argv[1]);mode=sys.argv[2]
a=json.load(open(p/f"old1-{mode}.json"));m=json.load(open(p/f"old2-{mode}.json"))
assert isinstance(a,dict) and (a.get("status") in ("ok","healthy","ready") or a.get("ok") is True), "Unknown old health contract"
assert isinstance(m.get("versions"),list) and m["versions"],"Old Matrix contract invalid"
if mode!="baseline":
 b=json.load(open(p/"old1-baseline.json"));v=json.load(open(p/"old2-baseline.json"))
 for key in ("status","ok","service","version"):
  assert a.get(key)==b.get(key),key
 assert m["versions"]==v["versions"]
PY2
}
old_check baseline || { echo 'Existing HTTPS routes failed precheck; no changes'; exit 1; }
docker exec "$C" sh -c 'ip route show default' >"$work/default-before"
candidate_path="/tmp/mini1c-candidate-$stamp-$$.Caddyfile"
changed=0
connected=0
cleanup() {
  status=$?
  trap - EXIT INT TERM HUP
  if [[ "$status" != 0 ]]; then
    echo 'Activation failed; rolling back only Mini1C changes'
    if [[ "$changed" != 0 ]]; then
      if [[ "$(stat -Lc '%d:%i' "$CFG" 2>/dev/null || true)" != "$orig_inode" ]]; then
        echo 'CADDY_CONFIG_INODE_CHANGED: manual recovery required'
        exit "$status"
      fi
      # In phase 1 interruption can leave a partially written candidate.
      if [[ "$changed" == 1 ]] || cmp -s "$CFG" "$work/Caddyfile" || cmp -s "$CFG" "$backup"; then
        cat "$backup" >"$CFG"
        sync -f "$CFG"
        docker exec "$C" caddy reload --config "$CONTAINER_CFG" --adapter caddyfile || echo 'CADDY_ROLLBACK_RELOAD_FAILED: restore backup manually'
      else
        echo 'CADDY_CONFIG_CONCURRENT_CHANGE: manual recovery required'
        exit "$status"
      fi
    fi
    if [[ "$connected" == 1 ]] || docker network inspect mini1c-edge --format '{{range .Containers}}{{println .Name}}{{end}}' | grep -qx "$C"; then docker network disconnect mini1c-edge "$C" || true; fi
    old_check rollback || echo 'EXISTING_SERVICE_HEALTH_NEEDS_ATTENTION'
  fi
  docker exec "$C" rm -f "$candidate_path" >/dev/null 2>&1 || true
  rm -rf "$work"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP
# Exactly one new hostname. Validate candidate before mutation.
cp -- "$CFG" "$work/Caddyfile"
printf '\n\n' >>"$work/Caddyfile"
sed "s/MINI_HOST_REPLACE/$HOST/" Caddyfile.fragment >>"$work/Caddyfile"
docker cp "$work/Caddyfile" "$C:$candidate_path" >/dev/null
docker exec "$C" caddy validate --config "$candidate_path" --adapter caddyfile >/dev/null
[[ "$(sha256sum "$CFG"|awk '{print $1}')" == "$orig_sha" ]] || { echo 'Config changed during validation'; exit 1; }
# Preserve the existing default gateway; this internal network is never default.
docker network connect --ip "$proxy" --gw-priority=-1 mini1c-edge "$C"
connected=1
docker exec "$C" sh -c 'ip route show default' >"$work/default-after"
cmp -s "$work/default-before" "$work/default-after" || { echo "Default route changed"; exit 1; }
actual=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$C")
[[ "$actual" == "$proxy" ]] || exit 1
# Verify actual connectivity and TLS guard/actor session via Caddy peer first; no public exposure.
docker exec "$C" sh -c 'wget -qO- --header="Host: '"$HOST"'" --header="X-Forwarded-Proto: https" --header="X-Mini-Client-IP: 192.0.2.1" http://mini1c-app:8000/healthz' | python3 -c 'import json,sys; assert json.load(sys.stdin)["service"]=="Mini1C"'
[[ "$(sha256sum "$CFG"|awk '{print $1}')" == "$orig_sha" && "$(stat -Lc '%d:%i' "$CFG")" == "$orig_inode" ]] || exit 1
docker exec "$C" sh -c 'wget -qO- http://127.0.0.1:2019/config/' >"$work/live-final.json"
python3 - "$work/live.json" "$work/live-final.json" <<'PY2'
import json,sys
assert json.load(open(sys.argv[1]))==json.load(open(sys.argv[2])), "Caddy admin config changed concurrently"
PY2
# In-place write because a single-file bind mount would retain old inode after atomic rename.
changed=1
cat "$work/Caddyfile" >"$CFG"
sync -f "$CFG"
changed=2
docker exec "$C" caddy validate --config "$CONTAINER_CFG" --adapter caddyfile >/dev/null
docker exec "$C" caddy reload --config "$CONTAINER_CFG" --adapter caddyfile
# Caddy obtains certificate; try local HTTPS for 3 minutes, no insecure bypass.
ready=0
for i in $(seq 1 36); do
  if curl -fsS --max-time 5 --resolve "$HOST:443:127.0.0.1" "https://$HOST/healthz" | python3 -c 'import json,sys; assert json.load(sys.stdin)["service"]=="Mini1C"' >/dev/null 2>&1; then ready=1;break;fi
  sleep 5
done
[[ "$ready" == 1 ]] || { echo 'Mini1C HTTPS failed'; exit 1; }
old_check
curl -fsS --max-time 10 --resolve "$HOST:443:127.0.0.1" "https://$HOST/api/v1/session" | python3 -c 'import json,sys; assert json.load(sys.stdin)["authenticated"] is False'
echo "MINI_HTTPS_READY https://$HOST/ (local TLS checked; test outside network and login)"
