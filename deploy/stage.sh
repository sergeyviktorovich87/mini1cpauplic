#!/usr/bin/env bash
# Stage only: no modifications to existing proxy/services, no public exposure.
# Root on the VPS, unpack exact verified source into /opt/mini1c.
set -euo pipefail
umask 077
# This archive is an upgrade, not a fresh-install release. Prevent a mislabeled alpha1 build.
echo "This is the historical 0.1.0-alpha1 stage script; use deploy/update-pilot.sh for this update package."
exit 1
cd /opt/mini1c
[[ "$(id -u)" == 0 ]] || { echo 'Run as root'; exit 1; }
[[ "$(realpath .)" == /opt/mini1c ]] || exit 1
[[ -f Dockerfile && -f compose.yaml && -f deploy/preflight.sh ]] || exit 1
[[ ! -e mini.env && ! -e state ]] || { echo 'Existing Mini1C installation: stop; use update workflow'; exit 1; }
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || { echo 'Mini1C installation running'; exit 1; }
HOST="${1:-}"
[[ "$HOST" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]$ && "${#HOST}" -le 253 && "$HOST" == *.* ]] || { echo 'Expected exact Mini1C hostname'; exit 1; }
[[ $# == 2 && "$2" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$ ]] || { echo 'Explicit existing Caddy container required'; exit 1; }
CADDY_CONTAINER=$2
avail=$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)
disk=$(df -Pm /var/lib/docker | awk 'NR==2{print $4}')
[[ "$avail" -ge 700 && "$disk" -ge 5120 ]] || { echo "Insufficient resources: memory=$avail MiB disk=$disk MiB"; exit 1; }
if [[ -n "$(docker ps -aq --filter label=com.docker.compose.project=mini1c)" ]]; then echo "Mini1C project already exists"; exit 1; fi
if docker network inspect mini1c-edge >/dev/null 2>&1; then echo 'Network mini1c-edge already exists; investigate'; exit 1; fi
if docker image inspect mini1c:0.1.0-alpha1 >/dev/null 2>&1; then echo 'Image already exists; investigate'; exit 1; fi
[[ "$(docker inspect -f '{{.State.Running}}' "$CADDY_CONTAINER")" == true ]] || { echo 'Existing edge unavailable'; exit 1; }
docker pull python:3.12-slim-bookworm
BASE=$(docker image inspect python:3.12-slim-bookworm --format '{{range .RepoDigests}}{{println .}}{{end}}' | grep -m1 -E '^python@sha256:[a-f0-9]{64}$')
[[ "$BASE" =~ ^python@sha256:[a-f0-9]{64}$ ]] || { echo 'No pinned base digest'; exit 1; }
# Dedicated internal network is created but not joined to existing Caddy during stage.
# Choose an explicitly configured small unused subnet; never change other networks.
NETS=$(mktemp); ROUTES=$(mktemp)
trap 'rm -f "$NETS" "$ROUTES"' EXIT
docker network inspect $(docker network ls -q) >"$NETS"
ip -j -4 route show table all >"$ROUTES"
SUBNET=$(python3 - "$NETS" "$ROUTES" <<'PY2'
import ipaddress,json,sys
used=[]
for net in json.load(open(sys.argv[1])):
 for c in (net.get("IPAM",{}).get("Config") or []):
  if c.get("Subnet"):
   n=ipaddress.ip_network(c["Subnet"],strict=False)
   if n.version==4:used.append(n)
for r in json.load(open(sys.argv[2])):
 if r.get("dst") and r["dst"]!="default":
  n=ipaddress.ip_network(r["dst"],strict=False)
  if n.version==4 and n.prefixlen:used.append(n)
for pool in ("172.31.240.0/24","172.30.240.0/24","192.168.248.0/24","10.254.240.0/24"):
 for n in ipaddress.ip_network(pool).subnets(new_prefix=29):
  if all(not n.overlaps(x) for x in used):print(n);raise SystemExit(0)
raise SystemExit("No safe subnet; stop")
PY2
)
docker network create --internal --subnet "$SUBNET" mini1c-edge >/dev/null
PROXY_IP=$(python3 - "$SUBNET" <<'PY2'
import ipaddress,sys
n=ipaddress.ip_network(sys.argv[1])
if n.version!=4 or n.num_addresses<8:raise SystemExit("Expected IPv4 subnet")
print(n.network_address+2)
PY2
)
# App gets fixed different address to prevent Docker allocating the proxy slot.
APP_IP=$(python3 - "$SUBNET" <<'PY2'
import ipaddress,sys
print(ipaddress.ip_network(sys.argv[1]).network_address+3)
PY2
)
mkdir -m 0700 state
chown 10001:10001 state
KEY=$(python3 -c 'import secrets;print(secrets.token_urlsafe(64))')
printf 'MINI_HOST=%s\nMINI_PROXY_IP=%s\nMINI_SECRET_KEY=%s\n' "$HOST" "$PROXY_IP" "$KEY" >mini.env
unset KEY
printf 'MINI_IMAGE=mini1c:0.1.0-alpha1\nMINI_BASE_IMAGE=%s\nMINI_APP_IP=%s\n' "$BASE" "$APP_IP" >.env
docker compose config -q
docker compose build app
[[ "$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)" -ge 500 ]] || { echo "Insufficient memory after build; stop"; exit 1; }
# New empty isolated DB only. Do not initialize if a previous DB appeared.
[[ ! -e state/mini.sqlite3 ]] || { echo 'Unexpected existing database'; exit 1; }
docker compose run --rm --no-deps app python manage.py migrate --noinput
docker compose up -d --no-build app
for i in $(seq 1 30); do
  cid=$(docker compose ps -q app)
  [[ -n "$cid" ]] || break
  status=$(docker inspect -f '{{.State.Health.Status}}' "$cid")
  [[ "$status" == healthy ]] && { echo 'MINI_STAGE_HEALTHY (private network only, no Caddy changes)'; exit 0; }
  sleep 2
done
echo 'Mini1C health failed, stopping only mini1c app'
docker compose stop app
exit 1
