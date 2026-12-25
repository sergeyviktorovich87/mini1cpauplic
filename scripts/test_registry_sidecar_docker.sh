#!/usr/bin/env bash
# Real Docker recreation test called ONLY inside the disposable alpha21 rollout.
# Official upstream is replaced in private test images; NO network provider calls.
set -Eeuo pipefail
umask 077
die(){ echo "MINI_REGISTRY_SIDECAR_TEST_BLOCKED: $*" >&2;exit 1; }
[[ $(id -u) == 0 && ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $# == 4 ]] || die 'hosted fixture only'
old_src=$(realpath "$1");src=$(realpath "$2");base=$3;marker=$(realpath "$4")
[[ "$marker" == /home/runner/work/_temp/* && $(cat "$marker") == "MINI1C_DISPOSABLE:${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" && ! -L "$4" ]] || die 'fixture marker'
[[ -z ${DOCKER_HOST:-} && $(docker context inspect --format '{{.Endpoints.docker.Host}}') == unix:///var/run/docker.sock ]] || die 'local daemon only'
cd /opt/mini1c
[[ $(cat .rollout-fixture) == "${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" ]] || die 'missing rollout fixture'
[[ "$base" =~ ^python@sha256:[a-f0-9]{64}$ ]]
[[ ! -e /etc/mini1c-lookup && ! -L /etc/mini1c-lookup ]] || die 'unexpected secret dir'
[[ -z $(docker ps -aq --filter label=com.docker.compose.project=mini1c-lookup) ]]
! docker network inspect mini1c-lookup_egress >/dev/null 2>&1 || die 'unexpected egress'
[[ $(docker ps --format '{{.Names}}'|sort) == $'mini1c-app-1\nmini1c-rollout-edge' ]] || die 'unexpected containers'
old=mini1c-lookup:0.1.1-alpha20;new=mini1c-lookup:0.1.1-alpha21
for img in "$old" "$new";do ! docker image inspect "$img" >/dev/null 2>&1 || die 'unexpected image';done
manifest=$(sha256sum "$src/MANIFEST.sha256"|awk '{print $1}')
app=$(docker compose ps -q app)
app_id=$(docker inspect -f '{{.Image}}' "$app")
[[ $(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$app_id") == "$manifest" ]] || die 'app label mismatch'
app_ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$app")
subnet=$(docker network inspect mini1c-edge --format '{{(index .IPAM.Config 0).Subnet}}')
proxy_ip=$(python3 - "$subnet" <<'PY'
import ipaddress,sys
print(ipaddress.ip_network(sys.argv[1]).network_address+4)
PY
)
export LOOKUP_BIND_IP="$proxy_ip" LOOKUP_APP_IP="$app_ip"
work=$(mktemp -d)
changed=0
lookup(){ MINI_LOOKUP_IMAGE="$1" docker compose -p mini1c-lookup -f "$src/deploy/lookup/compose.lookup.yaml" "${@:2}"; }
cleanup(){
 rc=$?;trap - EXIT;set +e
 [[ "$changed" != 1 ]] || lookup "$old" down >/dev/null 2>&1
 rm -rf -- /etc/mini1c-lookup "$work"
 docker image rm "$old" "$new" >/dev/null 2>&1
 exit "$rc"
}
trap cleanup EXIT
install -d -m 0700 /etc/mini1c-lookup
printf '%s\n' synthetic-fixture-token-not-a-provider-key >/etc/mini1c-lookup/dadata-token
chown 10002:10002 /etc/mini1c-lookup/dadata-token;chmod 0400 /etc/mini1c-lookup/dadata-token
keyhash=$(sha256sum /etc/mini1c-lookup/dadata-token|awk '{print $1}')
edge_container=$(docker inspect -f '{{.Id}}' mini1c-rollout-edge)
route=$(docker exec "$edge_container" ip route)
config=$(sha256sum mini.env|awk '{print $1}')
build_mock(){
 local dir=$1 tag=$2 mode=$3 old_manifest
 old_manifest=$(sha256sum "$dir/MANIFEST.sha256"|awk '{print $1}')
 mkdir -p "$work/$mode"
 cp "$dir/deploy/lookup/Dockerfile" "$dir/deploy/lookup_proxy.py" "$dir/ledger/lookup_common.py" "$work/$mode/"
 # Replace only the HTTP provider function, preserving actual Handler,
 # network/client access, JSON decoder, key permissions and protocol logic.
 python3 - "$work/$mode/lookup_proxy.py" "$mode" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1]);mode=sys.argv[2];s=p.read_text()
start=s.index("def provider(");end=s.index("class Handler(",start)
sig=s[start:s.index("\n",start)]
assert sig in ("def provider(inn,kpp):","def provider(inn,kpp,expanded=False):")
body="""    assert token_file()=="synthetic-fixture-token-not-a-provider-key"
    row={"data":{"type":"LEGAL","inn":inn,"kpp":"123456789","name":{"short_with_opf":"ООО ТЕСТ","full_with_opf":"Общество ТЕСТ"},"state":{"status":"ACTIVE"},"branch_type":"MAIN","address":{"value":"Учебная улица"},"management":{"name":"Синтетический руководитель","post":"Директор"},"ogrn":"123456789012"+str(int("123456789012")%11%10)}}
"""
if "expanded" in sig:
    if mode=="bad":body+='    if expanded:raise LookupError("lookup_unavailable",503)\n'
    body+='    return decode_provider({"suggestions":[row]},inn,kpp,expanded=expanded)\n'
else:body+='    return decode_provider({"suggestions":[row]},inn,kpp)\n'
p.write_text(s[:start]+sig+"\n"+body+s[end:])
PY
 docker build --build-arg "MINI_LOOKUP_BASE=$base" --label "org.mini1c.lookup-manifest=$old_manifest" --label "org.mini1c.base-image=$base" --label "org.mini1c.test-fixture=synthetic-provider-only" -t "$tag" "$work/$mode" >/dev/null
}
build_mock "$old_src" "$old" old
build_mock "$src" "$new" bad
changed=1
lookup "$old" up -d --no-build
old_id=$(docker image inspect -f '{{.Id}}' "$old")
old_container=$(lookup "$old" ps -q proxy)
edge_id=$(docker network inspect mini1c-edge --format '{{.Id}}')
egress_id=$(docker network inspect mini1c-lookup_egress --format '{{.Id}}')
guard(){ bash "$src/deploy/lookup/upgrade-v2.sh" --approve-registry-v2 "$manifest"; }
unchanged(){
 [[ $(docker compose ps -q app) == "$app" && $(docker inspect -f '{{.Image}}' "$app") == "$app_id" ]]
 [[ $(sha256sum mini.env|awk '{print $1}') == "$config" && $(docker inspect -f '{{.Id}}' mini1c-rollout-edge) == "$edge_container" && $(docker exec "$edge_container" ip route) == "$route" ]]
 [[ $(docker network inspect mini1c-edge --format '{{.Id}}') == "$edge_id" && $(docker network inspect mini1c-lookup_egress --format '{{.Id}}') == "$egress_id" ]]
 [[ $(sha256sum /etc/mini1c-lookup/dadata-token|awk '{print $1}') == "$keyhash" ]]
 [[ $(stat -c '%a:%u:%g' /etc/mini1c-lookup/dadata-token) == 400:10002:10002 ]]
}
# Simulate a runtime extra resource override despite unchanged Compose label.
# Preflight must refuse without recreating current v1 proxy, then test-only
# restoration uses exact known Compose template.
docker update --memory 100m --memory-swap 200m "$old_container" >/dev/null
if guard >"$work/extra.log" 2>&1;then die 'unknown effective config allowed';fi
grep -Fxq MINI_LOOKUP_OLD_CONFIG_UNCONFIRMED "$work/extra.log" || die 'explicit extra config rejection absent'
[[ $(lookup "$old" ps -q proxy) == "$old_container" ]]
unchanged
lookup "$old" up -d --force-recreate --no-build
old_container=$(lookup "$old" ps -q proxy)
echo MINI_REAL_REGISTRY_SIDECAR_EXTRA_CONFIG_DENIED_OK
# Fault only v2 output; actual script must attempt new image and restore old
# effective configuration, old protocol, app identity and network/key invariants.
if guard >"$work/bad.log" 2>&1;then die 'forced v2 protocol failure unexpectedly passed';fi
cat "$work/bad.log"
grep -Fxq MINI_LOOKUP_V1_ROLLBACK_OK "$work/bad.log" || die 'actual old rollback not proven'
restored=$(lookup "$old" ps -q proxy)
[[ "$restored" != "$old_container" && $(docker inspect -f '{{.Image}}' "$restored") == "$old_id" ]]
unchanged
docker image rm "$new" >/dev/null
build_mock "$src" "$new" good
guard >"$work/good.log" 2>&1 || { cat "$work/good.log";die 'v2 upgrade failure'; }
cat "$work/good.log"
grep -Fxq MINI_LOOKUP_V2_READY "$work/good.log"
grep -Fxq 'DIRECTOR_FIELD_PRESENT True' "$work/good.log"
new_container=$(lookup "$new" ps -q proxy)
[[ "$new_container" != "$restored" && $(docker inspect -f '{{.Image}}' "$new_container") == $(docker image inspect -f '{{.Id}}' "$new") ]]
[[ $(docker inspect -f '{{len .HostConfig.PortBindings}}' "$new_container") == 0 ]]
unchanged
echo MINI_REAL_REGISTRY_SIDECAR_MOCK_PROVIDER_ROLLBACK_OK
