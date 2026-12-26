#!/usr/bin/env bash
# Explicitly reviewed upgrade of an ALREADY deployed optional proxy; never adds networks or installs keys.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]]
src=$(cd "$(dirname "$0")/../.." && pwd)
[[ $# == 2 && "$1" == --approve-registry-v2 && "$2" =~ ^[a-f0-9]{64}$ ]] || { echo MINI_LOOKUP_V2_EXPLICIT_APPROVAL_REQUIRED;exit 1; }
manifest=$(sha256sum "$src/MANIFEST.sha256"|awk '{print $1}')
[[ "$manifest" == "$2" ]] || { echo MINI_APPROVED_MANIFEST_MISMATCH;exit 1; }
(cd "$src";sha256sum --strict -c MANIFEST.sha256 >/dev/null)
cd /opt/mini1c
if [[ -e /var/lib/mini1c-update/lock || -L /var/lib/mini1c-update/lock ]];then
 [[ -f /var/lib/mini1c-update/lock && ! -L /var/lib/mini1c-update/lock && $(stat -c '%u:%a:%h' /var/lib/mini1c-update/lock) == 0:600:1 ]] || exit 1
 exec 8>>/var/lib/mini1c-update/lock;flock -n 8 || { echo MINI_AUTO_UPDATE_IN_PROGRESS;exit 1; }
fi
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || exit 1
[[ -f .env && ! -L .env && -f mini.env && ! -L mini.env ]]
[[ $(grep -xc 'MINI_IMAGE=mini1c:0.1.1-alpha21' .env) == 1 ]]
host=$(sed -n 's/^MINI_HOST=//p' mini.env)
edge_ip=$(sed -n 's/^MINI_PROXY_IP=//p' mini.env)
[[ "$edge_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || exit 1
base=$(sed -n 's/^MINI_BASE_IMAGE=//p' .env)
[[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]$ && "$host" == *.* && "$base" =~ ^python@sha256:[a-f0-9]{64}$ ]]
[[ -f /etc/mini1c-lookup/dadata-token && ! -L /etc/mini1c-lookup/dadata-token && -s /etc/mini1c-lookup/dadata-token && $(stat -c '%a:%u:%g' /etc/mini1c-lookup/dadata-token) == 400:10002:10002 ]]
[[ $(docker network inspect mini1c-edge --format '{{.Internal}}') == true ]]
[[ $(docker network inspect mini1c-lookup_egress --format '{{.Internal}} {{index .Labels "com.docker.compose.project"}} {{index .Labels "com.docker.compose.network"}}') == 'false mini1c-lookup egress' ]]
app=$(docker compose ps -q app)
[[ "$app" =~ ^[a-f0-9]{12,64}$ ]]
app_id=$(docker inspect -f '{{.Image}}' "$app")
app_ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$app")
[[ "$app_id" =~ ^sha256:[a-f0-9]{64}$ && "$app_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]
installed=/opt/mini1c/releases/0.1.1-alpha21
[[ -d "$installed" && ! -L "$installed" && -f "$installed/MANIFEST.sha256" && ! -L "$installed/MANIFEST.sha256" ]]
[[ $(sha256sum "$installed/MANIFEST.sha256"|awk '{print $1}') == "$manifest" ]] || { echo MINI_LOOKUP_INSTALLED_MANIFEST_MISMATCH;exit 1; }
(cd "$installed";sha256sum --strict -c MANIFEST.sha256 >/dev/null)
[[ $(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$app_id") == "$manifest" ]] || { echo MINI_LOOKUP_APP_LABEL_MISMATCH;exit 1; }
app_config_hash=$(sha256sum mini.env|awk '{print $1}')
# Do not display application configuration or key material.
health(){
 [[ "$(sha256sum mini.env|awk '{print $1}')" == "$app_config_hash" && $(docker compose ps -q app) == "$app" ]] || return 1
 [[ $(docker inspect -f '{{.State.Health.Status}} {{.Config.Image}} {{.Image}} {{len .NetworkSettings.Networks}} {{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$app") == "healthy mini1c:0.1.1-alpha21 $app_id 1 $app_ip" ]] || return 1
 curl -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/healthz" | python3 -c 'import json,sys;p=json.load(sys.stdin);assert (p["status"],p["service"],p["version"])==("ok","Mini1C","0.1.1-alpha21")'
}
health
proxy=$(docker ps -q --filter label=com.docker.compose.project=mini1c-lookup --filter label=com.docker.compose.service=proxy)
[[ "$proxy" =~ ^[a-f0-9]{12,64}$ ]]
old=$(docker inspect -f '{{.Config.Image}}' "$proxy")
old_id=$(docker inspect -f '{{.Image}}' "$proxy")
proxy_ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$proxy")
[[ "$old" =~ ^mini1c-lookup:[a-zA-Z0-9._-]+$ && "$old_id" =~ ^sha256:[a-f0-9]{64}$ && "$proxy_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$proxy_ip" != "$app_ip" ]]
[[ $(docker image inspect -f '{{.Id}}' "$old") == "$old_id" ]]
# Exact known template plus effective configuration, no raw inspect output.
proxy_ok(){
 local id=$1 expected=$2 image=$3 hash
 hash=$(look "$image" config --hash proxy | awk '$1=="proxy" {print $2}') || return 1
 [[ "$hash" =~ ^[a-f0-9]{64}$ ]] || return 1
 python3 "$src/scripts/lookup_proxy_guard.py" "$id" "$expected" "$proxy_ip" "$app_ip" "$hash"
}
# Identify the existing reverse proxy by exact configured peer IP, not a
# deployment-specific service name. Reject absence, ambiguity, or IP reuse.
edge_id(){ python3 "$src/scripts/lookup_proxy_guard.py" --edge "$edge_ip"; }
caddy=$(edge_id)
[[ "$caddy" =~ ^[a-f0-9]{64}$ && "$edge_ip" != "$app_ip" && "$edge_ip" != "$proxy_ip" ]] || exit 1
caddy_route=$(docker exec "$caddy" ip route)
[[ -n "$caddy_route" ]] || exit 1
edge_unchanged(){
 [[ $(edge_id) == "$caddy" && $(docker exec "$caddy" ip route) == "$caddy_route" ]] 
}
look(){
 MINI_LOOKUP_IMAGE="$1" LOOKUP_BIND_IP="$proxy_ip" LOOKUP_APP_IP="$app_ip" docker compose -p mini1c-lookup -f "$work/compose.lookup.yaml" "${@:2}"
}
# One known public legal entity query in each protocol; only booleans emitted.
probe(){
 docker compose exec -T -e MINI_LOOKUP_PROBE="$1" -e MINI_LOOKUP_EXPECT_IP="$proxy_ip" app python manage.py shell -c 'import json,os,socket;from urllib.request import build_opener,ProxyHandler,Request;from ledger.lookup_common import validate_safe;from ledger.counterparty_lookup import NoRedirect;ip={x[4][0] for x in socket.getaddrinfo("mini1c-lookup",8091,socket.AF_INET,socket.SOCK_STREAM)};assert ip=={os.environ["MINI_LOOKUP_EXPECT_IP"]};mode=os.environ["MINI_LOOKUP_PROBE"];url="http://mini1c-lookup:8091/lookup"+("/v2" if mode=="v2" else "");req=Request(url,data=b"{\"inn\":\"7707083893\",\"kpp\":\"\"}",headers={"Content-Type":"application/json"},method="POST");r=build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=10);raw=r.read(65537);assert r.status==200 and r.headers.get_content_type()=="application/json" and len(raw)<=65536;result=validate_safe(json.loads(raw),"7707083893","");rows=result["found"];assert rows and all(("registry" in x)==(mode=="v2") for x in rows);print("MINI_LOOKUP_PROTOCOL_OK",mode);print("DIRECTOR_FIELD_PRESENT",any(bool(x.get("registry",{}).get("management_name")) for x in rows)) if mode=="v2" else None'
}
new=mini1c-lookup:0.1.1-alpha21
work=$(mktemp -d /tmp/mini1c-registry-proxy.XXXXXXXX)
cleanup(){
 rc=$?
 trap - EXIT INT TERM HUP
 set +e
 if [[ "$rc" != 0 && "$changed" == 1 ]];then
  echo MINI_LOOKUP_V2_FAILED
  if [[ $(docker image inspect -f '{{.Id}}' "$old") == "$old_id" ]] && look "$old" up -d --no-deps --no-build --force-recreate proxy && ready "$old_id" "$old" && probe v1 && edge_unchanged && health;then echo MINI_LOOKUP_V1_ROLLBACK_OK;else echo MINI_LOOKUP_V1_ROLLBACK_UNCONFIRMED;fi
 fi
 [[ -d "$work" && ! -L "$work" && "$work" == /tmp/mini1c-registry-proxy.* ]] && rm -rf -- "$work"
 exit "$rc"
}
changed=0
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
ready(){
 local expected=$1 image=$2 cid current_config
 for _ in $(seq 1 25);do
  cid=$(docker ps -q --filter label=com.docker.compose.project=mini1c-lookup --filter label=com.docker.compose.service=proxy)
  if [[ "$cid" =~ ^[a-f0-9]{12,64}$ ]] && current_config=$(proxy_ok "$cid" "$expected" "$image") && [[ "$current_config" == "$old_config" ]] && health && edge_unchanged;then return 0;fi
  sleep 2
 done
 return 1
}
# Strict context only contains these three verified runtime paths, no state or key.
mkdir "$work/build"
cp "$src/deploy/lookup/Dockerfile" "$work/build/"
cp "$src/deploy/lookup_proxy.py" "$work/build/"
cp "$src/ledger/lookup_common.py" "$work/build/"
# Treat both existing networks as external for this explicit recreation.
# Compose must fail rather than recreate a missing egress network.
python3 - "$src/deploy/lookup/compose.lookup.yaml" "$work/compose.lookup.yaml" <<'PY2'
from pathlib import Path
import sys
s=Path(sys.argv[1]).read_text()
old="  egress:\n    driver: bridge\n"
assert s.count(old)==1
Path(sys.argv[2]).write_text(s.replace(old,"  egress:\n    external: true\n    name: mini1c-lookup_egress\n"))
PY2
# Prove current effective configuration matches the exact reviewed service
# before any build/recreate; hash rejects unknown old Compose overrides.
old_config=$(proxy_ok "$proxy" "$old_id" "$old") || { echo MINI_LOOKUP_OLD_CONFIG_UNCONFIRMED;exit 1; }
[[ "$old_config" =~ ^[a-f0-9]{64}$ ]] || exit 1
probe v1
if docker image inspect "$new" >/dev/null 2>&1;then
 [[ $(docker image inspect -f '{{index .Config.Labels "org.mini1c.lookup-manifest"}} {{index .Config.Labels "org.mini1c.base-image"}}' "$new") == "$manifest $base" ]] || { echo MINI_LOOKUP_EXISTING_IMAGE_MISMATCH;exit 1; }
else
 docker build --build-arg "MINI_LOOKUP_BASE=$base" --label "org.mini1c.lookup-manifest=$manifest" --label "org.mini1c.base-image=$base" -t "$new" "$work/build"
fi
new_id=$(docker image inspect -f '{{.Id}}' "$new")
[[ "$new_id" =~ ^sha256:[a-f0-9]{64}$ ]]
look "$new" config --quiet
if [[ "$old_id" != "$new_id" ]];then
 edge_unchanged || { echo MINI_LOOKUP_EDGE_CHANGED;exit 1; }
 changed=1
 look "$new" up -d --no-deps --no-build --force-recreate proxy
fi
ready "$new_id" "$new"
probe v1
probe v2
edge_unchanged && health || exit 1
changed=0
echo MINI_LOOKUP_V2_READY
