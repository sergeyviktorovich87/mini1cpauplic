#!/usr/bin/env bash
# Real stand test. Never run on a VPS, developer machine, self-hosted runner,
# remote Docker context, or nonempty Docker daemon.
set -Eeuo pipefail
umask 077
die(){ echo "MINI_ROLLOUT_BLOCKED: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 && "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || die 'disposable GitHub-hosted runner only'
[[ "${GITHUB_RUN_ID:-}" =~ ^[0-9]+$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[0-9]+$ ]] || die 'missing run identity'
[[ $# == 6 || $# == 7 ]] || die 'previous ZIP, previous version, candidate ZIP, candidate version, pinned Python base, runner marker, optional reviewed bridge pin required'
old_zip=$(realpath "$1"); old_version=$2; new_zip=$(realpath "$3"); target=$4; base=$5; marker=$(realpath "$6")
bridge_pin=${7:-}
if [[ "$target" == 0.1.1-alpha20 ]];then
 [[ "$old_version" == 0.1.1-alpha19 && "$bridge_pin" =~ ^[a-f0-9]{64}$ ]] || die 'exact reviewed bridge predecessor required'
else
 [[ -z "$bridge_pin" ]] || die 'bridge pin only for alpha20'
fi
install_candidate(){
 if [[ "$target" == 0.1.1-alpha20 ]];then
   bash "$work/new/mini1c/deploy/update-pilot.sh" --expected-predecessor-runtime-manifest "$bridge_pin"
 elif [[ "$target" == 0.1.1-alpha32 ]];then
   [[ "$old_version" == 0.1.1-alpha31 ]] || die 'exact 0022 predecessor required'
   bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0022 "$(sha256sum "$work/new/mini1c/MANIFEST.sha256"|awk '{print $1}')"
 elif [[ "$target" == 0.1.1-alpha34 ]];then
   [[ "$old_version" == 0.1.1-alpha33 ]] || die "exact 0023 predecessor required"
   bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0023 "$(sha256sum "$work/new/mini1c/MANIFEST.sha256"|awk '{print $1}')"
 elif [[ "$target" == 0.1.1-alpha35 ]];then
   [[ "$old_version" == 0.1.1-alpha34 ]] || die "exact 0024/0025 predecessor required"
   bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0024-0025 "$(sha256sum "$work/new/mini1c/MANIFEST.sha256"|awk '{print $1}')"
 else
   bash "$work/new/mini1c/deploy/update-pilot.sh"
 fi
}

version_re='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha([1-9][0-9]*)?$'
[[ "$old_version" =~ $version_re && "$target" =~ $version_re && "$old_version" != "$target" ]] || die 'invalid versions'
[[ "$base" =~ ^python@sha256:[a-f0-9]{64}$ ]] || die 'set exact reviewed Python image digest'
[[ "$(cat "$marker")" == "MINI1C_DISPOSABLE:${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" && ! -L "$6" ]] || die 'disposable sentinel mismatch'
[[ "$marker" == /home/runner/work/_temp/* ]] || die 'unexpected runner scratch path'
[[ ! -e /opt/mini1c && ! -L /opt/mini1c && ! -e /run/lock/mini1c-deploy.lock ]] || die 'existing Mini1C install or lock'
[[ -z "${DOCKER_HOST:-}" && "$(docker context inspect --format '{{.Endpoints.docker.Host}}')" == unix:///var/run/docker.sock ]] || die 'local Docker daemon only'
[[ -z "$(docker ps -aq)" ]] || die 'Docker daemon has existing containers'
if docker network inspect mini1c-edge >/dev/null 2>&1; then die 'Mini1C network already exists';fi
for img in "mini1c:$old_version" "mini1c:$target"; do
 if docker image inspect "$img" >/dev/null 2>&1; then die "existing Mini1C image $img";fi
done
# No other listener may receive the test HTTPS traffic.
# Test the exact bind address. An unrelated runner listener on 127.0.0.2
# does not occupy 127.0.0.1. Never stop or reconfigure that listener.
loopback_free() { python3 -c 'import socket; s=socket.socket(socket.AF_INET,socket.SOCK_STREAM); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",443)); s.listen(1); s.close()' 2>/dev/null; }
for i in $(seq 1 30);do
 loopback_free && break
 sleep 1
done
if ! loopback_free;then
 ss -H -ltnp 'sport = :443' >&2
 die 'test IPv4 HTTPS endpoint occupied'
fi
# Strict monotonic numeric alpha comparison.
python3 - "$old_version" "$target" <<'PY2'
import re,sys
def key(v):
 m=re.fullmatch(r"(\d+)\.(\d+)\.(\d+)-alpha(\d*)",v)
 return tuple(map(int,m.groups()[:3]))+(int(m.group(4) or "0"),)
assert key(sys.argv[1])<key(sys.argv[2])
PY2
work=$(mktemp -d)
chmod 755 "$work"
created=0; network=0; edge=0; extra=0; fixture_ca=""
opt_changed=0; opt_owner=""; opt_mode=""
cleanup(){
 rc=$?
 trap - EXIT
 set +e
 if [[ "$created" == 1 && -f /opt/mini1c/.rollout-fixture && "$(cat /opt/mini1c/.rollout-fixture)" == "${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" ]]; then
   (cd /opt/mini1c; docker compose down --remove-orphans >/dev/null 2>&1)
   rm -rf -- /opt/mini1c
 fi
 [[ "$extra" != 1 ]] || docker rm -f mini1c-rollout-extra-writer >/dev/null 2>&1
 [[ "$edge" != 1 ]] || docker rm -f mini1c-rollout-edge >/dev/null 2>&1
 [[ "$network" != 1 ]] || docker network rm mini1c-edge >/dev/null 2>&1
 if [[ -n "$fixture_ca" ]];then rm -f -- "$fixture_ca";update-ca-certificates >/dev/null 2>&1;fi
 rm -f /run/lock/mini1c-deploy.lock
 rm -rf -- "$work"
 if [[ "$opt_changed" == 1 ]];then
   # Only this disposable hosted fixture may normalize /opt temporarily.
   # Restore the ancestor's original ownership/mode even on failed tests.
   chown "$opt_owner" /opt && chmod "$opt_mode" /opt || rc=1
 fi
 exit "$rc"
}
trap cleanup EXIT
# Exact verified archives (same candidate as release artifact); no source from live DB.
for pair in "$old_zip:$old_version:old" "$new_zip:$target:new"; do
 IFS=: read -r zip v which <<<"$pair"
 [[ "$(basename "$zip")" == "Mini-1C-v$v-pilot.zip" && -f "$zip.sha256" ]] || die 'asset names mismatch'
 (cd "$(dirname "$zip")"; sha256sum --strict -c "$(basename "$zip").sha256")
 unzip -q "$zip" -d "$work/$which"
 (cd "$work/$which/mini1c"; sha256sum --strict -c MANIFEST.sha256 >/dev/null)
 # Confirm exact literal version + installer target before old build/new execution.
 grep -Fq "\"version\":\"$v\"" "$work/$which/mini1c/ledger/views.py"
 grep -Fxq "target=$v" "$work/$which/mini1c/deploy/update-pilot.sh"
 # Normalize only private fixture source mode, not data. Candidate exact bytes preserved.
 find "$work/$which/mini1c" -type d -exec chmod 755 {} +
 find "$work/$which/mini1c" -type f -exec chmod 644 {} +
done
# Hosted runner images may intentionally make /opt writable by their runner.
# Production updater refuses an app path below any non-root-owned or
# group/world-writable ancestor. Model a real secured installation here without
# weakening that guard. No recursive chmod/chown; cleanup restores /opt.
if [[ "$target" == 0.1.1-alpha18 || "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 [[ -d /opt && ! -L /opt ]] || die 'unexpected fixture ancestor'
 opt_owner=$(stat -c '%u:%g' /opt);opt_mode=$(stat -c '%a' /opt)
 stat -c 'MINI_HOSTED_OPT_ORIGINAL owner=%u:%g mode=%a' /opt
 opt_changed=1
 chown 0:0 /opt; chmod 755 /opt
fi
mkdir -m 755 /opt/mini1c
created=1
printf '%s:%s\n' "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" >/opt/mini1c/.rollout-fixture
cp -a "$work/old/mini1c"/. /opt/mini1c/
if [[ "$target" == 0.1.1-alpha18 || "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 # cp -a can preserve the copied directory's metadata. Make the fixture's
 # root explicit; state/ below it remains UID/GID 10001, mode 0700.
 chown 0:0 /opt/mini1c; chmod 755 /opt/mini1c
 stat -c 'MINI_SIGNED_FIXTURE_ANCESTOR path=%n owner=%u:%g mode=%a' /opt /opt/mini1c
fi
cd /opt/mini1c
docker pull "$base" >/dev/null
# Resolve test reverse-proxy digest once; both old/new use exactly that edge.
docker pull caddy:2-alpine >/dev/null
caddy=$(docker image inspect caddy:2-alpine --format '{{range .RepoDigests}}{{println .}}{{end}}' | grep -m1 -E '^caddy@sha256:[a-f0-9]{64}$')
[[ "$caddy" =~ ^caddy@sha256:[a-f0-9]{64}$ ]] || die 'could not pin test Caddy'
# Compute free tiny subnet from runner's actual routes/networks.
docker network inspect $(docker network ls -q) >"$work/networks.json"
ip -j -4 route show table all >"$work/routes.json"
subnet=$(python3 - "$work/networks.json" "$work/routes.json" <<'PY2'
import ipaddress,json,sys
used=[]
for net in json.load(open(sys.argv[1])):
 for c in net.get("IPAM",{}).get("Config") or []:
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
raise SystemExit("No isolated subnet")
PY2
)
read -r proxy app < <(python3 - "$subnet" <<'PY2'
import ipaddress,sys
n=ipaddress.ip_network(sys.argv[1]);print(n.network_address+2,n.network_address+3)
PY2
)
docker network create --internal --subnet "$subnet" mini1c-edge >/dev/null
network=1
host=mini1c-ci.invalid
mkdir -m 700 state
chown 10001:10001 state
secret=$(python3 -c 'import secrets;print(secrets.token_urlsafe(64))')
printf 'MINI_HOST=%s\nMINI_PROXY_IP=%s\nMINI_SECRET_KEY=%s\n' "$host" "$proxy" "$secret" >mini.env
unset secret
printf 'MINI_IMAGE=mini1c:%s\nMINI_BASE_IMAGE=%s\nMINI_APP_IP=%s\n' "$old_version" "$base" "$app" >.env
docker compose config -q
old_manifest=$(sha256sum MANIFEST.sha256 | awk '{print $1}')
if [[ "$target" == 0.1.1-alpha20 ]];then [[ "$old_manifest" == "$bridge_pin" ]] || die 'reviewed bridge pin differs from predecessor bytes';fi
if [[ "$target" == 0.1.1-alpha18 ]];then
 # Exact root-owned installed runtime manifest; on production this is written by the preceding installer.
 install -d -m 0700 /opt/mini1c/releases "/opt/mini1c/releases/$old_version"
 install -m 0644 MANIFEST.sha256 "/opt/mini1c/releases/$old_version/MANIFEST.sha256"
fi
if [[ "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 install -d -m 0700 /opt/mini1c/releases "/opt/mini1c/releases/$old_version"
 cp -a "$work/old/mini1c/." "/opt/mini1c/releases/$old_version/"
fi
docker build --build-arg "MINI_BASE_IMAGE=$base" --label "org.mini1c.release-manifest=$old_manifest" --label "org.mini1c.base-image=$base" -t "mini1c:$old_version" .
old_id=$(docker image inspect -f '{{.Id}}' "mini1c:$old_version")
docker compose run --rm --no-deps app python manage.py migrate --noinput
docker compose run --rm --no-deps app python manage.py shell -c "from ledger.tests import setup_org; setup_org()"
docker compose up -d --no-build app
# Local-only HTTPS with locally trusted self-signed certificate. No real DNS,
# production TLS changes, Caddy config, or external traffic.
mkdir -m 755 "$work/tls"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -keyout "$work/tls/key.pem" -out "$work/tls/cert.pem" -subj "/CN=$host" -addext "subjectAltName=DNS:$host" >/dev/null 2>&1
cat > "$work/Caddyfile" <<EOF
$host {
 tls /test-tls/cert.pem /test-tls/key.pem
 reverse_proxy mini1c-app:8000 {
  header_up X-Mini-Client-IP {remote_host}
  header_up X-Forwarded-Proto {scheme}
 }
}
EOF
chmod 644 "$work/Caddyfile" "$work/tls/cert.pem"
export CURL_CA_BUNDLE="$work/tls/cert.pem" NO_PROXY="$host,127.0.0.1,localhost" no_proxy="$host,127.0.0.1,localhost"
docker create --name mini1c-rollout-edge --network bridge -p 127.0.0.1:443:443 -v "$work/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$work/tls:/test-tls:ro" "$caddy" >/dev/null
edge=1
docker network connect --ip "$proxy" mini1c-edge mini1c-rollout-edge
docker start mini1c-rollout-edge >/dev/null
health(){
 local v="$1" id="$2" cid
 cid=$(docker compose ps -q app)
 [[ -n "$cid" && "$(docker inspect -f '{{.State.Health.Status}}' "$cid")" == healthy && "$(docker inspect -f '{{.Image}}' "$cid")" == "$id" ]] &&
 curl -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/healthz" | python3 -c 'import sys,json;p=json.load(sys.stdin);assert (p["status"],p["service"],p["version"])==("ok","Mini1C",sys.argv[1])' "$v"
}
for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
health "$old_version" "$old_id" || die 'old baseline HTTPS not healthy'
if [[ "$target" == 0.1.1-alpha20 ]];then
 if bash "$work/new/mini1c/deploy/update-pilot.sh" >"$work/no-pin.log" 2>&1;then die 'missing bridge pin accepted';fi
 grep -Fxq MINI_BRIDGE_PREDECESSOR_PIN_REQUIRED "$work/no-pin.log" || die 'missing pin denial absent'
 if bash "$work/new/mini1c/deploy/update-pilot.sh" --expected-predecessor-runtime-manifest "$(printf '%064d' 0)" >"$work/wrong-pin.log" 2>&1;then die 'wrong bridge pin accepted';fi
 grep -Fxq MINI_ALPHA19_IMAGE_IDENTITY_NOT_CONFIRMED "$work/wrong-pin.log" || die 'wrong pin denial absent'
 health "$old_version" "$old_id" || die 'wrong pin affected current service'
 echo MINI_REVIEWED_BRIDGE_PIN_DENIAL_OK
elif [[ "$target" == 0.1.1-alpha32 ]];then
 if bash "$work/new/mini1c/deploy/update-pilot.sh" >"$work/no-pin.log" 2>&1;then die 'missing migration approval accepted';fi
 grep -Fxq MINI_EXACT_0022_APPROVAL_REQUIRED "$work/no-pin.log" || die 'missing migration approval denial absent'
 if bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0022 "$(printf '%064d' 0)" >"$work/wrong-pin.log" 2>&1;then die 'wrong migration approval accepted';fi
 grep -Fxq MINI_EXACT_0022_APPROVAL_MISMATCH "$work/wrong-pin.log" || die 'wrong migration approval denial absent'
 health "$old_version" "$old_id" || die 'bad approval affected current service'
 echo MINI_REVIEWED_0022_APPROVAL_DENIAL_OK
fi

# Create a buyer, invoice, and partial payment through the real HTTPS API,
# then compare financial rows across rollback and re-upgrade.
python3 "$work/new/mini1c/scripts/rollout_fixture.py" seed "$host" "$work"
if [[ "$target" == 0.1.1-alpha15 || "$target" == 0.1.1-alpha16 || "$target" == 0.1.1-alpha17 || "$target" == 0.1.1-alpha18 || "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" seed-paper "$host" "$work"
fi
if [[ ( "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ) && "${MINI_TEST_ACTIVE_WORKSPACES:-0}" == 1 ]];then
 # Only this disposable fixture creates synthetic accounts and a mapping.
 docker compose exec -T app python manage.py shell -c 'from django.contrib.auth import get_user_model;from ledger.models import Membership,Organization;u=get_user_model().objects.create_user(username="synthetic-c",password="test-demo-password-C3");Membership.objects.create(organization=Organization.objects.get(name="B"),user=u,role="editor")'
 map="$work/workspace-map.json"
 docker compose exec -T app python manage.py shell -c 'import json,uuid;from ledger.models import Organization,Membership;os=list(Organization.objects.order_by("name"));assert [o.name for o in os]==["A","B"];print(json.dumps({"workspaces":[{"id":str(uuid.uuid4()),"name":"Synthetic "+o.name,"owner":Membership.objects.get(organization=o,role="owner").user.username,"organizations":[str(o.pk)]} for o in os]+[{"id":str(uuid.uuid4()),"name":"Synthetic real","owner":"a","organizations":[]}],"platform_administrators":["a"]}))' | tail -1 > "$map"
 chmod 600 "$map"
 docker compose stop app
 reviewed=$(docker compose run --rm --no-deps -T app python manage.py mini_workspace_map --map - < "$map")
 map_hash=$(awk '/^MAP_SHA256 /{print $2}' <<<"$reviewed")
 state_hash=$(awk '/^STATE_SHA256 /{print $2}' <<<"$reviewed")
 docker compose run --rm --no-deps -T app python manage.py mini_workspace_map --map - --apply --confirm-sha256 "$map_hash" --confirm-state-sha256 "$state_hash" < "$map"
 printf 'MINI_WORKSPACES_ENABLED=1\n' >>mini.env
 docker compose up -d --no-build --force-recreate app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'mapped old baseline unhealthy'
 touch "$work/active-workspaces"
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" create-real "$host" "$work"
fi
if [[ "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" seed-copies "$host" "$work"
fi
python3 "$work/new/mini1c/scripts/rollout_fixture.py" snapshot "$host" "$work"
if [[ "$target" == 0.1.1-alpha14 || "$target" == 0.1.1-alpha15 || "$target" == 0.1.1-alpha16 || "$target" == 0.1.1-alpha17 || "$target" == 0.1.1-alpha18 || "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then
 # A real unrelated stand container with a direct bind mount of state.
 extra_id=$(docker run -d --name mini1c-rollout-extra-writer --network none --read-only -v "$PWD/state:/data" "$old_id" sleep 600)
 extra=1
 if docker ps -q --filter "volume=$PWD/state" | grep -Fxq "${extra_id:0:12}";then
  echo MINI_DOCKER_BIND_SOURCE_FILTER_DETECTED
 else
  echo MINI_DOCKER_BIND_SOURCE_FILTER_MISSED
 fi
 if install_candidate >"$work/extra.log" 2>&1;then cat "$work/extra.log";die 'extra writer allowed migration';fi
 cat "$work/extra.log"
 grep -Fq MINI_OTHER_STATE_WRITER_PRESENT "$work/extra.log" || die 'explicit bind source guard absent'
 [[ "$(docker inspect -f '{{.State.Running}}' "$extra_id")" == true ]] || die 'unrelated writer was stopped'
 [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$old_version" ]] || die 'unsafe auto restart with extra writer'
 # Fresh schema must be unaffected; then remove ONLY disposable extra writer.
 python3 - "$target" <<'PY2'
import sqlite3,sys
c=sqlite3.connect("file:state/mini.sqlite3?mode=ro",uri=True)
assert c.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name='0021_realization_paper'").fetchone()==((1 if sys.argv[1] in ('0.1.1-alpha15','0.1.1-alpha16','0.1.1-alpha17','0.1.1-alpha18','0.1.1-alpha19','0.1.1-alpha20','0.1.1-alpha21','0.1.1-alpha22','0.1.1-alpha23','0.1.1-alpha24','0.1.1-alpha25','0.1.1-alpha26','0.1.1-alpha27','0.1.1-alpha28','0.1.1-alpha29','0.1.1-alpha30','0.1.1-alpha31','0.1.1-alpha32','0.1.1-alpha33','0.1.1-alpha34','0.1.1-alpha35') else 0),)
if sys.argv[1] in ("0.1.1-alpha32","0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35"):
 assert c.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name='0022_realization_illustrated_copy'").fetchone()==(int(sys.argv[1] in ("0.1.1-alpha33","0.1.1-alpha34","0.1.1-alpha35")),)
PY2
 docker rm -f "$extra_id" >/dev/null;extra=0
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'verified old app not restored on disposable stand'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 echo MINI_REAL_EXTRA_WRITER_BLOCKED_WITHOUT_MUTATION_OK
fi
if [[ ( "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 ) && -f "$work/active-workspaces" ]];then
 # Fault-inject only in this disposable CI runner: reject the first durable
 # backup command (not the online trial), then allow the exact cleanup retry.
 mkdir "$work/backup-fault-bin"
 real_docker=$(command -v docker)
 cat >"$work/backup-fault-bin/docker" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ "$1" == run && "$*" == *'/backup/before.sqlite3'* && ! -e "$MINI_TEST_FAULT_MARKER" ]];then
 touch "$MINI_TEST_FAULT_MARKER"
 echo MINI_SYNTHETIC_DURABLE_BACKUP_FAIL >&2
 exit 19
fi
exec "$MINI_TEST_REAL_DOCKER" "$@"
SH
 chmod 755 "$work/backup-fault-bin/docker"
 if PATH="$work/backup-fault-bin:$PATH" MINI_TEST_FAULT_MARKER="$work/backup-fault-hit" MINI_TEST_REAL_DOCKER="$real_docker" install_candidate >"$work/backup-fault.log" 2>&1;then die 'forced backup failure unexpectedly succeeded';fi
 cat "$work/backup-fault.log"
 grep -Fxq MINI_SYNTHETIC_DURABLE_BACKUP_FAIL "$work/backup-fault.log" || die 'backup fault not hit'
 grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/backup-fault.log" || die 'unchanged stopped workspace did not safely recover'
 health "$old_version" "$old_id" || die 'old health after backup retry absent'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 echo MINI_WORKSPACE_BACKUP_RETRY_ROLLBACK_OK
 # Simulate one normal scoped user revocation after candidate starts but before
 # health becomes ready, then fail startup. Never restore the old copy.
 cat >compose.override.yaml <<EOF
services:
  app:
    command: ["sh", "-c", "if [ '\${MINI_IMAGE}' = 'mini1c:$target' ]; then python manage.py shell -c \"from django.contrib.auth import get_user_model; get_user_model().objects.filter(username='synthetic-c').update(is_active=False)\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"]
EOF
 docker compose config -q
 if install_candidate >"$work/graph-fault.log" 2>&1;then die 'workspace graph fault unexpectedly succeeded';fi
 cat "$work/graph-fault.log"
 grep -Fq MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED "$work/graph-fault.log" || die 'changed graph did not block rollback'
 [[ -z "$(docker compose ps -q app)" ]] || die 'changed graph unexpectedly served'
 ! grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/graph-fault.log" || die 'rollback erroneously confirmed'
 # Explicit manual correction is only synthetic, never performed by installer.
 rm -f compose.override.yaml
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose run --rm --no-deps -T app python manage.py shell -c "from django.contrib.auth import get_user_model; u=get_user_model().objects.get(username='synthetic-c'); assert not u.is_active; u.is_active=True; u.save(update_fields=['is_active'])"
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'manual synthetic recovery absent'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 echo MINI_WORKSPACE_CHANGED_GRAPH_ROLLBACK_DENIED_OK
fi
if [[ "$target" == 0.1.1-alpha34 ]];then
 if bash "$work/new/mini1c/deploy/update-pilot.sh" >"$work/no-pin.log" 2>&1;then die 'missing approval accepted';fi
 grep -Fxq MINI_EXACT_0023_APPROVAL_REQUIRED "$work/no-pin.log"
 if bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0023 "$(printf '%064d' 0)" >"$work/wrong-pin.log" 2>&1;then die 'wrong approval accepted';fi
 grep -Fxq MINI_0023_TARGET_MANIFEST_MISMATCH "$work/wrong-pin.log"
 health "$old_version" "$old_id"
 # Exact guard rejects structural drift even where ordinary old app boots.
 docker compose exec -T app python manage.py shell -c 'from django.db import connection;connection.cursor().execute("CREATE TABLE synthetic_drift (id integer)")'
 if install_candidate >"$work/drift.log" 2>&1;then die 'unknown schema accepted';fi
 grep -Fq MINI_PAPER_STATE_UNCONFIRMED "$work/drift.log"
 docker compose exec -T app python manage.py shell -c 'from django.db import connection;connection.cursor().execute("DROP TABLE synthetic_drift")'
 health "$old_version" "$old_id"
 echo MINI_REAL_0023_DRIFT_AND_APPROVAL_DENIED_OK
 if [[ -f "$work/active-workspaces" ]];then
  # The candidate intentionally stays stopped on missing durable backup or
  # changed complete graph. Only this disposable harness recovers explicitly.
  mkdir "$work/backup34-fault-bin"
  real_docker=$(command -v docker)
  cat >"$work/backup34-fault-bin/docker" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ "$1" == run && "$*" == *'/backup/before.sqlite3'* ]];then
 echo MINI_SYNTHETIC_DURABLE_BACKUP_FAIL >&2;exit 19
fi
exec "$MINI_TEST_REAL_DOCKER" "$@"
SH
  chmod 755 "$work/backup34-fault-bin/docker"
  if PATH="$work/backup34-fault-bin:$PATH" MINI_TEST_REAL_DOCKER="$real_docker" install_candidate >"$work/backup34-fault.log" 2>&1;then die 'forced backup failure accepted';fi
  grep -Fxq MINI_SYNTHETIC_DURABLE_BACKUP_FAIL "$work/backup34-fault.log"
  grep -Fxq MINI_ROLLBACK_DENIED_BACKUP "$work/backup34-fault.log" || grep -Fq MINI_ROLLBACK_DENIED_BACKUP "$work/backup34-fault.log"
  [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$old_version" ]]
  python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 old-compatible
  docker compose up -d --no-build app
  for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
  health "$old_version" "$old_id"
  python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
  cat >compose.override.yaml <<EOF
services:
  app:
    command: ["sh", "-c", "if [ '\${MINI_IMAGE}' = 'mini1c:$target' ]; then python manage.py shell -c \"from django.contrib.auth import get_user_model; get_user_model().objects.filter(username='synthetic-c').update(is_active=False)\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"]
EOF
  docker compose config -q
  if install_candidate >"$work/graph34-fault.log" 2>&1;then die 'workspace graph fault accepted';fi
  grep -Fq MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED "$work/graph34-fault.log"
  [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]]
  rm -f compose.override.yaml
  # Disposable fixture only: restore the synthetic user flag before returning
  # to exact compatible predecessor. Installer never changes user data.
  docker compose run --rm --no-deps -T app python manage.py shell -c "from django.contrib.auth import get_user_model;u=get_user_model().objects.get(username='synthetic-c');assert not u.is_active;u.is_active=True;u.save(update_fields=['is_active'])"
  python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 old-compatible
  sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
  docker compose up -d --no-build app
  for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
  health "$old_version" "$old_id"
  python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
  echo MINI_REAL_0023_WORKSPACE_BACKUP_AND_GRAPH_DENIED_OK
 fi
fi
if [[ "$target" == 0.1.1-alpha35 ]];then
 if bash "$work/new/mini1c/deploy/update-pilot.sh" >"$work/no-pin.log" 2>&1;then die 'missing approval accepted';fi
 grep -Fxq MINI_EXACT_0024_0025_APPROVAL_REQUIRED "$work/no-pin.log"
 if bash "$work/new/mini1c/deploy/update-pilot.sh" --approve-0024-0025 "$(printf '%064d' 0)" >"$work/wrong-pin.log" 2>&1;then die 'wrong approval accepted';fi
 grep -Fxq MINI_0024_0025_TARGET_MANIFEST_MISMATCH "$work/wrong-pin.log"
 health "$old_version" "$old_id"
 # Exact guard rejects structural drift even where ordinary old app boots.
 docker compose exec -T app python manage.py shell -c 'from django.db import connection;connection.cursor().execute("CREATE TABLE synthetic_drift (id integer)")'
 if install_candidate >"$work/drift.log" 2>&1;then die 'unknown schema accepted';fi
 grep -Fq MINI_COMBINED_STATE_UNCONFIRMED "$work/drift.log"
 docker compose exec -T app python manage.py shell -c 'from django.db import connection;connection.cursor().execute("DROP TABLE synthetic_drift")'
 health "$old_version" "$old_id"
 echo MINI_REAL_0024_0025_DRIFT_AND_APPROVAL_DENIED_OK
 if [[ -f "$work/active-workspaces" ]];then
  # The candidate intentionally stays stopped on missing durable backup or
  # changed complete graph. Only this disposable harness recovers explicitly.
  mkdir "$work/backup34-fault-bin"
  real_docker=$(command -v docker)
  cat >"$work/backup34-fault-bin/docker" <<'SH'
#!/usr/bin/env bash
set -eu
if [[ "$1" == run && "$*" == *'/backup/before.sqlite3'* ]];then
 echo MINI_SYNTHETIC_DURABLE_BACKUP_FAIL >&2;exit 19
fi
exec "$MINI_TEST_REAL_DOCKER" "$@"
SH
  chmod 755 "$work/backup34-fault-bin/docker"
  if PATH="$work/backup34-fault-bin:$PATH" MINI_TEST_REAL_DOCKER="$real_docker" install_candidate >"$work/backup34-fault.log" 2>&1;then die 'forced backup failure accepted';fi
  grep -Fxq MINI_SYNTHETIC_DURABLE_BACKUP_FAIL "$work/backup34-fault.log"
  grep -Fxq MINI_ROLLBACK_DENIED_BACKUP "$work/backup34-fault.log" || grep -Fq MINI_ROLLBACK_DENIED_BACKUP "$work/backup34-fault.log"
  [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$old_version" ]]
  python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 old-compatible
  docker compose up -d --no-build app
  for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
  health "$old_version" "$old_id"
  python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
  cat >compose.override.yaml <<EOF
services:
  app:
    command: ["sh", "-c", "if [ '\${MINI_IMAGE}' = 'mini1c:$target' ]; then python manage.py shell -c \"from django.contrib.auth import get_user_model; get_user_model().objects.filter(username='synthetic-c').update(is_active=False)\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"]
EOF
  docker compose config -q
  if install_candidate >"$work/graph34-fault.log" 2>&1;then die 'workspace graph fault accepted';fi
  grep -Fq MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED "$work/graph34-fault.log"
  [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]]
  rm -f compose.override.yaml
  # Disposable fixture only: restore the synthetic user flag before returning
  # to exact compatible predecessor. Installer never changes user data.
  docker compose run --rm --no-deps -T app python manage.py shell -c "from django.contrib.auth import get_user_model;u=get_user_model().objects.get(username='synthetic-c');assert not u.is_active;u.is_active=True;u.save(update_fields=['is_active'])"
  python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 old-compatible
  sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
  docker compose up -d --no-build app
  for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
  health "$old_version" "$old_id"
  python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
  echo MINI_REAL_0024_0025_WORKSPACE_BACKUP_AND_GRAPH_DENIED_OK
 fi
fi
# Actual container start failure only when target new image is requested.
# Old image runs normal exact command from its Dockerfile.
cat > compose.override.yaml <<EOF
services:
  app:
    command: ["sh", "-c", "if [ '\${MINI_IMAGE}' = 'mini1c:$target' ]; then exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"]
EOF
grep -Fq '${MINI_IMAGE}' compose.override.yaml || die 'override interpolation string malformed'
# Compose renders using .env now, so verify failure condition is target-specific.
docker compose config -q
if install_candidate >"$work/forced.log" 2>&1; then
 cat "$work/forced.log"; die 'forced start failure unexpectedly succeeded'
fi
cat "$work/forced.log"
grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/forced.log" || die 'rollback not confirmed by exact installer'
health "$old_version" "$old_id" || die 'exact old image/version not restored'
[[ "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$old_version" ]] || die 'rollback .env not restored'
python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
rm -f compose.override.yaml
if [[ "$target" == 0.1.1-alpha34 ]];then
 python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 old-compatible
 python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 new-schema
 echo MINI_REAL_0023_FORWARD_ROLLBACK_OLD_COMPATIBLE_OK
 candidate_ca="/usr/local/share/ca-certificates/mini1c-disposable-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.crt"
 [[ ! -e "$candidate_ca" && ! -L "$candidate_ca" ]]
 install -m 0644 "$work/tls/cert.pem" "$candidate_ca";fixture_ca="$candidate_ca";update-ca-certificates >/dev/null
 python3 "$work/new/mini1c/scripts/test_upd_footer_rollout.py" "$new_zip" "$MINI_TEST_TARGET_SHA" "$work" >"$work/success.log" 2>&1 || { cat "$work/success.log";die 'public 0023 migration bridge fixture failed'; }
 grep -Fxq MINI_REAL_PUBLIC_0023_BRIDGE_MOCK_ATTESTATION_OK "$work/success.log"
elif [[ "$target" == 0.1.1-alpha35 ]];then
 python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 old-compatible
 python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 new-schema
 echo MINI_REAL_0024_0025_FORWARD_ROLLBACK_OLD_COMPATIBLE_OK
 candidate_ca="/usr/local/share/ca-certificates/mini1c-disposable-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.crt"
 [[ ! -e "$candidate_ca" && ! -L "$candidate_ca" ]]
 install -m 0644 "$work/tls/cert.pem" "$candidate_ca";fixture_ca="$candidate_ca";update-ca-certificates >/dev/null
 python3 "$work/new/mini1c/scripts/test_combined_0024_0025_rollout.py" "$new_zip" "$MINI_TEST_TARGET_SHA" "$work" >"$work/success.log" 2>&1 || { cat "$work/success.log";die 'public 0024/0025 migration bridge fixture failed'; }
 grep -Fxq MINI_REAL_PUBLIC_0024_0025_BRIDGE_MOCK_ATTESTATION_OK "$work/success.log"
elif [[ "$target" == 0.1.1-alpha18 || "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 ]];then
 # The real updater sanitizes environment before invoking installer. Trust ONLY
 # the fixture CA on this verified disposable runner, remove in trap.
 candidate_ca="/usr/local/share/ca-certificates/mini1c-disposable-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.crt"
 [[ ! -e "$candidate_ca" && ! -L "$candidate_ca" ]] || die 'fixture CA path exists'
 install -m 0644 "$work/tls/cert.pem" "$candidate_ca"
 fixture_ca="$candidate_ca"
 update-ca-certificates >/dev/null
 if [[ "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 ]];then
  [[ ( "$target" == 0.1.1-alpha21 && "$old_version" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha22 && "$old_version" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha23 && "$old_version" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha24 && "$old_version" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha25 && "$old_version" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha26 && "$old_version" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha27 && "$old_version" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha28 && "$old_version" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha29 && "$old_version" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha30 && "$old_version" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha31 && "$old_version" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha32 && "$old_version" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha33 && "$old_version" == 0.1.1-alpha32 ) && "${MINI_TEST_TARGET_SHA:-}" =~ ^[a-f0-9]{40}$ ]]
  if [[ "$target" == 0.1.1-alpha32 ]];then
   python3 "$work/new/mini1c/scripts/test_schema_bridge_rollout.py" "$new_zip" "$MINI_TEST_TARGET_SHA" "$work" >"$work/success.log" 2>&1 || { cat "$work/success.log"; die 'public migration bridge fixture failed'; }
   grep -Fxq MINI_REAL_PUBLIC_0022_BRIDGE_MOCK_ATTESTATION_OK "$work/success.log" || die 'public migration bridge marker absent'
  else
   python3 "$work/new/mini1c/scripts/test_public_rollout.py" "$new_zip" "$MINI_TEST_TARGET_SHA" "$work" >"$work/success.log" 2>&1 || { cat "$work/success.log"; die 'public updater fixture failed'; }
   grep -Fxq MINI_REAL_PUBLIC_UPDATER_INSTALL_MOCK_ATTESTATION_OK "$work/success.log" || die 'public rollout marker absent'
  fi
 else
 python3 "$work/new/mini1c/scripts/test_signed_rollout.py" "$new_zip" "$old_version" "$target" "$work" >"$work/success.log" 2>&1 || { cat "$work/success.log"; die 'signed updater failed'; }
 grep -Fxq MINI_REAL_SIGNED_UPDATER_OK "$work/success.log" || die 'signed rollout marker absent'
 fi
else
 install_candidate >"$work/success.log" 2>&1 || { cat "$work/success.log"; die 'successful retry failed'; }
fi
cat "$work/success.log"
grep -Fxq "MINI_UPDATE_${target}_OK" "$work/success.log" || die 'new install marker absent'
if [[ "$target" == 0.1.1-alpha20 ]];then echo MINI_REAL_REVIEWED_BRIDGE_OK;fi
new_id=$(docker image inspect -f '{{.Id}}' "mini1c:$target")
health "$target" "$new_id" || die 'new exact image/version unhealthy'
python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
# Verify a second attempt is a no-op on exactly the same image/manifest.
install_candidate >"$work/noop.log" 2>&1 || { cat "$work/noop.log"; die 'same-version retry failed'; }
grep -Fq "MINI_ALREADY_INSTALLED_$target" "$work/noop.log" || die 'same version retry not confirmed'
health "$target" "$new_id" || die 'same-version retry changed running image'
[[ -n "$(find backups -type f -name before.sqlite3 -print -quit)" ]] || die 'no durable database backup'
python3 "$work/new/mini1c/scripts/rollout_fixture.py" backups "$host" "$work"
# Documents migration safety: on a disposable stand only, start the exact
# predecessor against the now empty additive schema (no restore or reversal).
if [[ "$target" == 0.1.1-alpha14 ]];then
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'exact predecessor cannot serve empty additive schema'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 # Deliberately commit a real API draft during startup, then fail before
 # health. Docker restarts may re-run the command, hence explicit single row.
 cat > "$work/write-draft.py" <<'PY2'
from django.test import Client
from django.conf import settings
from django.contrib.auth import get_user_model
from ledger.models import Organization, RealizationDocument, RealizationPaper
from uuid import uuid4
o=Organization.objects.get(name="A")
doc=RealizationDocument.objects.get(organization=o,status="prepared")
if not RealizationPaper.objects.filter(document=doc).exists():
    c=Client(enforce_csrf_checks=True)
    c.force_login(get_user_model().objects.get(username="a"))
    opts=dict(secure=True,HTTP_HOST=settings.HOST,REMOTE_ADDR=settings.PROXY_IP,HTTP_X_MINI_CLIENT_IP="192.0.2.22",HTTP_X_FORWARDED_PROTO="https")
    assert c.get("/api/v1/session",**opts).status_code==200
    result=c.post(f"/api/v1/orgs/{o.id}/realizations/paper",dict(document=str(doc.pk),expected_revision=o.revision),content_type="application/json",HTTP_ORIGIN="https://"+settings.HOST,HTTP_X_CSRFTOKEN=c.cookies["csrftoken"].value,HTTP_IDEMPOTENCY_KEY=str(uuid4()),**opts)
    assert result.status_code==201,result.content
assert RealizationPaper.objects.filter(document=doc).count()==1
print("SYNTHETIC_PAPER_COMMITTED")
PY2
 chmod 644 "$work/write-draft.py"
 python3 - "$work/write-draft.py" "$target" <<'PY2'
import json,sys
script,target=sys.argv[1:]
command=f"if [ '${{MINI_IMAGE}}' = 'mini1c:{target}' ]; then python manage.py shell -c \"exec(open('/synthetic-write-draft.py').read())\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"
# Compose interpolation, not shell interpolation. Only a disposable fixture mount.
open("compose.override.yaml","w").write(json.dumps({"services":{"app":{"volumes":[script+":/synthetic-write-draft.py:ro"],"command":["sh","-c",command]}}}))
PY2
 docker compose config -q
 if install_candidate >"$work/protected.log" 2>&1;then cat "$work/protected.log";die 'protected failed start unexpectedly passed';fi
 cat "$work/protected.log"
 grep -Fq MINI_ROLLBACK_DENIED_PAPER_STATE "$work/protected.log" || die 'protected rollback denial absent'
 ! grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/protected.log" || die 'old rollback marker for new persisted data'
 [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]] || die 'maintenance stop or target env not preserved'
 # Confirm committed row remains, then recover by exact reviewed new image only
 # (no DB restore/migration, no old image fallback).
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" protected-db "$host" "$work"
 rm -f compose.override.yaml
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id" || die 'exact candidate recovery failed'
 install_candidate >"$work/noop-protected.log" 2>&1 || { cat "$work/noop-protected.log";die 'same exact image with protected data failed'; }
 grep -Fq "MINI_ALREADY_INSTALLED_$target" "$work/noop-protected.log" || die 'same-version protected no-op missing'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" protected "$host" "$work"
 # A deliberately unsafe manual old start on this disposable DB must be
 # stopped by the exact updater, before it performs migration or rebuild.
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'synthetic unsafe old-image health absent'
 if install_candidate >"$work/manual-protected.log" 2>&1;then cat "$work/manual-protected.log";die 'manual protected retry unexpectedly allowed';fi
 cat "$work/manual-protected.log"
 grep -Fq MINI_UNSAFE_ALPHA13_PAPER_STATE "$work/manual-protected.log" || die 'unsafe manual old-image stop marker absent'
 [[ -z "$(docker compose ps -q app)" ]] || die 'unsafe old image still serving'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" protected-db "$host" "$work"
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$target/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id" || die 'exact candidate second recovery failed'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" protected "$host" "$work"
 echo MINI_REAL_PERSISTED_PAPER_ROLLBACK_DENIED_AND_RECOVERY_OK
fi
# Workspace activation and old-binary exposure prevention, only on this disposable
# fixture. Never derive real owner assignment automatically.
if [[ "$target" == 0.1.1-alpha6 || "$target" == 0.1.1-alpha7 || "$target" == 0.1.1-alpha8 || "$target" == 0.1.1-alpha9 || "$target" == 0.1.1-alpha10 || "$target" == 0.1.1-alpha11 ]];then
 map="$work/workspace-map.json"
 docker compose exec -T app python manage.py shell -c 'import json,uuid;from ledger.models import Organization,Membership; orgs=list(Organization.objects.order_by("name")); assert [o.name for o in orgs]==["A","B"]; print(json.dumps({"workspaces":[{"id":str(uuid.uuid4()),"name":"Synthetic "+o.name,"owner":Membership.objects.get(organization=o,role="owner").user.username,"organizations":[str(o.pk)]} for o in orgs],"platform_administrators":["b"]}))' | tail -1 > "$map"
 chmod 600 "$map"
 reviewed=$(bash "$work/new/mini1c/deploy/activate-workspaces.sh" --dry-run "$map")
 map_hash=$(awk '/^MAP_SHA256 /{print $2}' <<<"$reviewed")
 state_hash=$(awk '/^STATE_SHA256 /{print $2}' <<<"$reviewed")
 [[ "$map_hash" =~ ^[a-f0-9]{64}$ && "$state_hash" =~ ^[a-f0-9]{64}$ ]] || die 'workspace dry-run hashes absent'
 bash "$work/new/mini1c/deploy/activate-workspaces.sh" --apply "$map" "$map_hash" "$state_hash" >"$work/activated.log" 2>&1 || { cat "$work/activated.log";die 'workspace activation failed'; }
 cat "$work/activated.log"
 grep -Fxq MINI_WORKSPACES_READY "$work/activated.log" || die 'workspace activation not confirmed'
 health "$target" "$new_id" || die 'activated workspace unhealthy'
 docker compose exec -T app python manage.py shell -c 'from django.conf import settings;from django.contrib.auth import get_user_model;from ledger.permissions import effective_memberships,platform_admin;U=get_user_model();a,b=(U.objects.get(username=x) for x in ("a","b"));assert settings.WORKSPACES_ENABLED and platform_admin(b);assert list(effective_memberships(a).values_list("organization__name",flat=True))==["A"];assert list(effective_memberships(b).values_list("organization__name",flat=True))==["B"];print("WORKSPACE_ACTIVATION_SCOPE_OK")'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 if [[ "$target" == 0.1.1-alpha6 ]];then
 # Explicitly simulate an unsafe old binary on synthetic mapped data. The
 # exact installer must stop it, reject deployment, and never restart it.
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'synthetic unsafe old-image health absent'
 if install_candidate >"$work/guard.log" 2>&1;then cat "$work/guard.log";die 'mapped old binary unexpectedly allowed';fi
 cat "$work/guard.log"
 grep -Fxq MINI_UNSAFE_OLD_IMAGE_STOPPING "$work/guard.log" || die 'unsafe old image stop not confirmed'
 [[ -z "$(docker compose ps -q app)" ]] || die 'unsafe old image still running'
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$target/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id" || die 'workspace-aware image recovery failed'
 echo MINI_REAL_WORKSPACE_ACTIVATION_OLD_IMAGE_DENIAL_OK
 else
 # alpha6 is workspace-aware. Test a valid mapped predecessor with the
 # intentionally restricted code-only update: it must refuse without downtime.
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'mapped workspace-aware previous app unhealthy'
 if install_candidate >"$work/guard.log" 2>&1;then cat "$work/guard.log";die 'mapped pilot upgrade unexpectedly allowed';fi
 grep -Fxq MINI_ACTIVE_WORKSPACE_UPGRADE_NOT_REVIEWED "$work/guard.log" || die 'mapped upgrade denial absent'
 health "$old_version" "$old_id" || die 'safe workspace-aware predecessor stopped'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 echo MINI_REAL_MAPPED_UPGRADE_DENIED_WITHOUT_DOWNTIME
 fi
fi
if [[ ( "$target" == 0.1.1-alpha19 || "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ) && ! -f "$work/active-workspaces" ]];then
 # Separate legacy-mode invocation validates exact activation helper only AFTER
 # compatible alpha19 has successfully installed and rolled back on this CI fixture.
 docker compose exec -T app python manage.py shell -c 'from django.contrib.auth import get_user_model;from ledger.models import Membership,Organization;u=get_user_model().objects.create_user(username="synthetic-c",password="test-demo-password-C3");Membership.objects.create(organization=Organization.objects.get(name="B"),user=u,role="editor")'
 map="$work/workspace-map.json"
 docker compose exec -T app python manage.py shell -c 'import json,uuid;from ledger.models import Organization,Membership;os=list(Organization.objects.order_by("name"));assert [o.name for o in os]==["A","B"];print(json.dumps({"workspaces":[{"id":str(uuid.uuid4()),"name":"Synthetic "+o.name,"owner":Membership.objects.get(organization=o,role="owner").user.username,"organizations":[str(o.pk)]} for o in os]+[{"id":str(uuid.uuid4()),"name":"Synthetic real","owner":"a","organizations":[]}],"platform_administrators":["a"]}))' | tail -1 > "$map"
 chmod 600 "$map"
 expected_manifest=$(sha256sum "$work/new/mini1c/MANIFEST.sha256"|awk '{print $1}')
 helper="$work/new/mini1c/deploy/activate-workspaces.sh"
 wrong=$(printf '%064d' 0)
 if bash "$helper" --expected-runtime-manifest "$wrong" --dry-run "$map";then die 'unreviewed runtime accepted';fi
 reviewed=$(bash "$helper" --expected-runtime-manifest "$expected_manifest" --dry-run "$map")
 map_hash=$(awk '/^MAP_SHA256 /{print $2}' <<<"$reviewed")
 state_hash=$(awk '/^STATE_SHA256 /{print $2}' <<<"$reviewed")
 if bash "$helper" --expected-runtime-manifest "$expected_manifest" --apply "$map" "$map_hash" "$wrong";then die 'unreviewed state accepted';fi
 health "$target" "$new_id" || die 'dry-run affected old app'
 bash "$helper" --expected-runtime-manifest "$expected_manifest" --apply "$map" "$map_hash" "$state_hash"
 health "$target" "$new_id" || die 'guarded activation unhealthy'
 touch "$work/active-workspaces"
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" create-real "$host" "$work"
 cp "$work/before.json" "$work/pre-activation.json"
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" snapshot "$host" "$work"
 python3 - "$work/pre-activation.json" "$work/before.json" <<'PY2'
import json,sys
old,new=[json.load(open(p))["financial"] for p in sys.argv[1:]]
assert all(new[key]==value for key,value in old.items() if key not in ("org","owners"))
assert all(row in new["org"] for row in old["org"])
assert all(row in new["owners"] for row in old["owners"])
print("MINI_EXACT_LEGACY_DOCUMENTS_PRESERVED_ON_ACTIVATION")
PY2
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 if [[ "$target" == 0.1.1-alpha20 || "$target" == 0.1.1-alpha21 || "$target" == 0.1.1-alpha22 || "$target" == 0.1.1-alpha23 || "$target" == 0.1.1-alpha24 || "$target" == 0.1.1-alpha25 || "$target" == 0.1.1-alpha26 || "$target" == 0.1.1-alpha27 || "$target" == 0.1.1-alpha28 || "$target" == 0.1.1-alpha29 || "$target" == 0.1.1-alpha30 || "$target" == 0.1.1-alpha31 || "$target" == 0.1.1-alpha32 || "$target" == 0.1.1-alpha33 || "$target" == 0.1.1-alpha34 || "$target" == 0.1.1-alpha35 ]];then echo MINI_REVIEWED_ACTIVATION_OK;else echo MINI_ALPHA19_REVIEWED_ACTIVATION_OK;fi
fi
# Additive 0022: after all legacy/workspace/financial checks, demonstrate that
# the exact old image can read the original on empty new schema, but a newly
# committed protected copy causes maintenance instead of automatic rollback.
if [[ "$target" == 0.1.1-alpha32 ]];then
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'old image cannot serve empty 0022 schema'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 cat > "$work/write-illustrated-copy.py" <<'PY2'
from django.db import transaction
from django.utils import timezone
from ledger.models import Organization,OrganizationProfile,Party,PartyDetails,RealizationIllustratedCopy
from ledger.realization import save_draft,reserve_paper,reserve_copy
from ledger.stamp_assets import save
from ledger.test_stamp_assets import acct,number,png
with transaction.atomic():
    if not RealizationIllustratedCopy.objects.exists():
        org=Organization.objects.get(name="A")
        pr=OrganizationProfile.objects.get(organization=org);bic="123456789"
        pr.demo=False
        pr.data.update(inn=number("123456789",[2,4,10,3,5,9,4,6,8]),kpp="123456789",address="Адрес поставщика",bank="Синтетический банк",bic=bic,acc=acct(bic,"1234567890123456789"),corr=acct(bic,"1234567890123456789",True))
        pr.save()
        p=Party.objects.create(organization=org,name="Синтетический покупатель для копии")
        PartyDetails.objects.create(party=p,data=dict(name=p.name,inn=number("987654321",[2,4,10,3,5,9,4,6,8]),kpp="",address="Адрес покупателя",phone="",email="",contract=""))
        now=timezone.localdate().isoformat()
        d=dict(party=str(p.pk),invoice=None,kind="act",date=now,event_date=now,number=None,contract="Договор 1",vat="none",lines=[dict(name="Монтаж",unit="усл",qty=230,price=395000,kind="service")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="",buyer_name="")
        i=save_draft(org,{"draft":None,"document":d})["id"]
        reserve_paper(org,{"document":i})
        a=save(org,dict(kind="stamp",mime="image/png",image=png("red",size=(100,100))))["asset"]
        reserve_copy(org,{"document":i,"print_assets":{"stamp":a}})
assert RealizationIllustratedCopy.objects.count()==1
print("SYNTHETIC_ILLUSTRATED_COPY_COMMITTED")
PY2
 chmod 644 "$work/write-illustrated-copy.py"
 python3 - "$work/write-illustrated-copy.py" "$target" <<'PY2'
import json,sys
script,target=sys.argv[1:]
command=f"if [ '${{MINI_IMAGE}}' = 'mini1c:{target}' ]; then python manage.py shell -c \"exec(open('/synthetic-write-copy.py').read())\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"
open("compose.override.yaml","w").write(json.dumps({"services":{"app":{"volumes":[script+":/synthetic-write-copy.py:ro"],"command":["sh","-c",command]}}}))
PY2
 docker compose config -q
 if install_candidate >"$work/protected-copy.log" 2>&1;then cat "$work/protected-copy.log";die 'protected copy start unexpectedly succeeded';fi
 cat "$work/protected-copy.log"
 grep -Fq MINI_ROLLBACK_DENIED_PAPER_STATE "$work/protected-copy.log" || die 'protected copy rollback denial absent'
 ! grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/protected-copy.log" || die 'old restart despite copy'
 [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]] || die 'protected state not held for exact candidate recovery'
 python3 - "$work" <<'PY2'
import json,sqlite3,sys,pathlib
work=pathlib.Path(sys.argv[1]);before=json.loads((work/"before.json").read_text())
with sqlite3.connect("file:state/mini.sqlite3?mode=ro",uri=True) as db:
 assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
 assert not db.execute("PRAGMA foreign_key_check").fetchone()
 assert db.execute("SELECT COUNT(*) FROM ledger_realizationillustratedcopy").fetchone()==(1,)
 assert db.execute("SELECT COUNT(*) FROM django_migrations WHERE app='ledger' AND name='0022_realization_illustrated_copy'").fetchone()==(1,)
 assert json.loads(json.dumps(db.execute("SELECT * FROM ledger_realizationpaper WHERE document_id=?",(before["financial"]["paper"][0][-1],)).fetchall()))==before["financial"]["paper"],"original preserved"
 print("MINI_COMMITTED_COPY_PROTECTED_ON_DISK")
PY2
 rm -f compose.override.yaml
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id" || die 'exact candidate recovery failed'
 docker compose exec -T app python manage.py shell -c 'from ledger.models import RealizationIllustratedCopy;from ledger.realization import paper_snapshot;from ledger.realization_paper import print_paper_specimen;from ledger.stamp_assets import pdf_assets;import hashlib;r=RealizationIllustratedCopy.objects.get();d=paper_snapshot(r.paper.document);assert hashlib.sha256(print_paper_specimen(d,activated=True)).hexdigest()==r.paper.digest;assets={k:getattr(r,k) for k in ("stamp","signature") if getattr(r,k) is not None};assert hashlib.sha256(print_paper_specimen(d,activated=True,illustrations=pdf_assets(assets))).hexdigest()==r.digest;print("MINI_PROTECTED_COPY_DIGEST_VERIFIED")'
 install_candidate >"$work/noop-protected-copy.log" 2>&1 || { cat "$work/noop-protected-copy.log";die 'same exact image protected no-op failed'; }
 grep -Fq "MINI_ALREADY_INSTALLED_$target" "$work/noop-protected-copy.log" || die 'same-version protected no-op missing'
 echo MINI_REAL_PERSISTED_ILLUSTRATED_COPY_ROLLBACK_DENIED_AND_RECOVERY_OK
fi
if [[ "$target" == 0.1.1-alpha33 ]];then
 # A routine exact-image downgrade/reupgrade on populated 0022 is safe.
 # Both original and graphical PDF hashes and exact rows are checked in
 # both versions (including all failed-start recovery and durable backups).
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'old image cannot serve populated unchanged 0022 schema'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 install_candidate >"$work/reupgrade-copies.log" 2>&1 || { cat "$work/reupgrade-copies.log";die 'same-schema copy reupgrade failed'; }
 grep -Fxq "MINI_UPDATE_${target}_OK" "$work/reupgrade-copies.log" || die 'copy reupgrade marker absent'
 health "$target" "$new_id" || die 'new image copy reupgrade unhealthy'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 echo MINI_REAL_0022_SAME_SCHEMA_COPIES_PRESERVED
fi
if [[ "$target" == 0.1.1-alpha34 ]];then
 # Final proof of actual v2 paper committing during failed startup, independent
 # of copied artwork. The old exact image has already passed on post-0023 v1.
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'old image cannot serve v1 post-0023'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 cat > "$work/write-v2.py" <<'PY2'
from django.db import transaction
from django.utils import timezone
from ledger.models import Organization,PartyDetails,RealizationPaper
from ledger.realization import save_draft,reserve_paper
with transaction.atomic():
    if not RealizationPaper.objects.filter(template="realization-paper-v2").exists():
        org=Organization.objects.get(name="A")
        party=PartyDetails.objects.get(party__organization=org,party__name="Синтетический покупатель для копии").party
        now=timezone.localdate().isoformat()
        d=dict(party=str(party.pk),invoice=None,kind="upd2",date=now,event_date=now,number=None,contract="Договор 2",vat="none",lines=[dict(name="Товар",unit="шт",qty=1000,price=395000,kind="goods"),dict(name="Второй товар",unit="шт",qty=1000,price=10000,kind="goods")],seller_position="Директор",seller_name="Иванов И.И.",buyer_position="",buyer_name="")
        d["transfer"]=dict(consignor="Поставщик",consignor_address="Адрес поставщика",consignee="Покупатель",consignee_address="Адрес покупателя",transport="",other_transfer="",received_date=None,other_receipt="",seller_responsible_position="Директор",seller_responsible_name="Иванов И.И.",buyer_responsible_position="",buyer_responsible_name="")
        i=save_draft(org,{"draft":None,"document":d})["id"]
        reserve_paper(org,{"document":i})
    assert RealizationPaper.objects.filter(template="realization-paper-v2").count()==1
print("SYNTHETIC_V2_PAPER_COMMITTED")
PY2
 chmod 644 "$work/write-v2.py"
 python3 - "$work/write-v2.py" "$target" <<'PY2'
import json,sys
script,target=sys.argv[1:]
command=f"if [ '${{MINI_IMAGE}}' = 'mini1c:{target}' ]; then python manage.py shell -c \"exec(open('/synthetic-write-v2.py').read())\"; exit 19; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"
open("compose.override.yaml","w").write(json.dumps({"services":{"app":{"volumes":[script+":/synthetic-write-v2.py:ro"],"command":["sh","-c",command]}}}))
PY2
 docker compose config -q
 if install_candidate >"$work/protected-v2.log" 2>&1;then cat "$work/protected-v2.log";die 'protected v2 start unexpectedly succeeded';fi
 cat "$work/protected-v2.log"
 grep -Fq MINI_ROLLBACK_DENIED_PAPER_STATE "$work/protected-v2.log"
 ! grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/protected-v2.log"
 [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]]
 python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 new-schema
 if python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 old-compatible;then die 'v2 paper allowed old binary';fi
 rm -f compose.override.yaml
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id"
 docker compose exec -T app python manage.py shell -c 'from ledger.models import RealizationPaper,RealizationIllustratedCopy,PrintAsset;from ledger.realization import reserve_copy;from django.db import transaction;p=RealizationPaper.objects.get(template="realization-paper-v2");assert not RealizationIllustratedCopy.objects.filter(paper=p).exists();a=PrintAsset.objects.get(organization=p.document.organization,kind="stamp",active=True);exec("with transaction.atomic():\n reserve_copy(p.document.organization, {\"document\":str(p.document_id),\"print_assets\":{\"stamp\":str(a.id)}})");assert RealizationIllustratedCopy.objects.filter(paper=p,template="realization-copy-v2").exists()'
 python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 new-schema
 if python3 "$work/new/mini1c/scripts/upd_footer_guard.py" state/mini.sqlite3 old-compatible;then die 'v2 copy allowed old binary';fi
 install_candidate >"$work/noop-v2.log" 2>&1 || { cat "$work/noop-v2.log";die 'same exact image v2 no-op failed'; }
 grep -Fq "MINI_ALREADY_INSTALLED_$target" "$work/noop-v2.log"
 echo MINI_REAL_0023_V2_ROLLBACK_DENIED_AND_RECOVERY_OK
fi
if [[ "$target" == 0.1.1-alpha35 ]];then
 # Final disposable-only proof: ordinary authenticated API writes during target
 # startup, then a controlled nonzero exit. Never restart old code after those
 # commits. Both images have already been checked on the empty additive graph.
 python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 old-compatible
 docker compose stop app
 sed -i "s/^MINI_IMAGE=.*/MINI_IMAGE=mini1c:$old_version/" .env
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$old_version" "$old_id" && break;sleep 2;done
 health "$old_version" "$old_id" || die 'old image cannot serve empty 0024/0025 graph'
 python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
 cat > "$work/write-classifications.py" <<'PY2'
from uuid import uuid4
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone
from ledger.models import Organization,OrganizationProfile,PartyDetails,InvoiceDraft,InvoiceLineClassification
org=Organization.objects.get(name='A')
profile=OrganizationProfile.objects.get(organization=org)
party=PartyDetails.objects.get(party__organization=org,party__name='Синтетический покупатель для копии').party
actor=get_user_model().objects.get(username='a')
# Docker Compose deliberately runs production-mode middleware. The in-process
# test client must model the exact trusted reverse proxy of this isolated CI
# fixture (not bypass or disable EdgeGuardMiddleware). A direct untrusted
# request must still fail closed before authentication/CSRF checks.
assert settings.PRODUCTION and settings.HOST=='mini1c-ci.invalid' and settings.PROXY_IP
bad=Client(HTTP_HOST=settings.HOST).get('/api/v1/session',secure=True)
assert (bad.status_code,bad.json().get('error'))==(403,'proxy_required')
c=Client(enforce_csrf_checks=True,HTTP_HOST=settings.HOST,REMOTE_ADDR=settings.PROXY_IP,HTTP_X_MINI_CLIENT_IP='198.51.100.27',HTTP_X_FORWARDED_PROTO='https')
c.force_login(actor)
s=c.get('/api/v1/session',secure=True)
assert s.status_code==200 and s.json()['authenticated'] and str(org.pk) in {x['id'] for x in s.json()['organizations']},('synthetic proxy session',s.status_code,s.content[:200])
base=f'/api/v1/orgs/{org.pk}'
headers=dict(HTTP_ORIGIN='https://'+settings.HOST,HTTP_X_CSRFTOKEN=c.cookies['csrftoken'].value,HTTP_X_MINI_ACTOR=str(actor.pk))
def post(path,data):
    rev=Organization.objects.get(pk=org.pk).revision
    r=c.post(base+path,data|dict(expected_revision=rev),content_type='application/json',secure=True,HTTP_IDEMPOTENCY_KEY=str(uuid4()),**headers)
    assert r.status_code==201,(path,r.status_code,r.content[:300])
    return r.json()
now=timezone.localdate().isoformat()
def draft(code):
    return {'draft':None,'invoice':dict(party=str(party.pk),number=None,date=now,due=now,vat='none',contract='Договор тест',lines=[dict(name='Монтаж тест',unit='шт',qty=1000,price=10000,kind='service',code=code)])}
# Restart policy may rerun this script after the deliberate exit. Check exact
# already committed synthetic identity before every action; never duplicate it.
if not InvoiceLineClassification.objects.filter(line__invoice__organization=org,code='TEST-ISSUED').exists():
    prior=InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True,data__lines__0__code='TEST-ISSUED').first()
    draft_id=str(prior.pk) if prior else post('/drafts',draft('TEST-ISSUED'))['id']
    post('/drafts/issue',{'draft':draft_id})
if not InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True,data__lines__0__code='TEST-DRAFT').exists():
    post('/drafts',draft('TEST-DRAFT'))
if profile.realization_seller_name!='Тестовые данные':
    post('/profile',{'profile':profile.data,'demo':profile.demo,'realization_defaults':dict(seller_position='Директор',seller_name='Тестовые данные',seller_authority='Тест')})
assert InvoiceLineClassification.objects.filter(line__invoice__organization=org,code='TEST-ISSUED').count()==1
assert InvoiceDraft.objects.filter(organization=org,issued_invoice__isnull=True,data__lines__0__code='TEST-DRAFT').count()==1
assert OrganizationProfile.objects.get(organization=org).realization_seller_name=='Тестовые данные'
print('SYNTHETIC_0024_0025_DATA_COMMITTED',flush=True)
PY2
 chmod 644 "$work/write-classifications.py"
 python3 - "$work/write-classifications.py" "$target" <<'PY2'
import json,sys
script,target=sys.argv[1:]
command=f"if [ '${{MINI_IMAGE}}' = 'mini1c:{target}' ]; then python manage.py shell -c \"exec(open('/synthetic-write-classifications.py').read())\" && exit 19; exit 23; else exec gunicorn --config python:config.gunicorn config.wsgi:application; fi"
open("compose.override.yaml","w").write(json.dumps({"services":{"app":{"volumes":[script+":/synthetic-write-classifications.py:ro"],"command":["sh","-c",command],"restart":"no"}}}))
PY2
 docker compose config -q
 if install_candidate >"$work/protected-classification.log" 2>&1;then cat "$work/protected-classification.log";die 'protected typed/default start unexpectedly succeeded';fi
 cat "$work/protected-classification.log"
 docker compose logs --no-color app > "$work/protected-classification-app.log"
 if ! grep -Fq SYNTHETIC_0024_0025_DATA_COMMITTED "$work/protected-classification-app.log";then
  tail -n 40 "$work/protected-classification-app.log" >&2
  die 'new API writes not confirmed'
 fi
 grep -Fq MINI_ROLLBACK_DENIED_COMBINED_STATE "$work/protected-classification.log"
 ! grep -Fxq "MINI_ROLLBACK_${old_version}_OK" "$work/protected-classification.log"
 [[ -z "$(docker compose ps -q app)" && "$(sed -n 's/^MINI_IMAGE=//p' .env)" == "mini1c:$target" ]]
 ! health "$old_version" "$old_id" || die 'old image restarted despite committed new data'
 python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 new-schema
 if python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 old-compatible;then die 'typed/default data allowed old binary';fi
 # Capture exact protected fingerprint before recovery. Starting .35 must keep
 # the writes; no reverse migration or restoring over committed data.
 protected_before=$(python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 fingerprint)
 rm -f compose.override.yaml
 docker compose up -d --no-build app
 for _ in $(seq 1 30);do health "$target" "$new_id" && break;sleep 2;done
 health "$target" "$new_id"
 [[ "$(python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 fingerprint)" == "$protected_before" ]] || die 'protected rows changed during exact target recovery'
 docker compose exec -T app python manage.py shell -c 'from ledger.models import OrganizationProfile,InvoiceDraft,InvoiceLineClassification;assert InvoiceLineClassification.objects.filter(code="TEST-ISSUED").count()==1;assert InvoiceDraft.objects.filter(issued_invoice__isnull=True,data__lines__0__code="TEST-DRAFT").count()==1;assert OrganizationProfile.objects.get(organization__name="A").realization_seller_name=="Тестовые данные"'
 install_candidate >"$work/noop-protected-combined.log" 2>&1 || { cat "$work/noop-protected-combined.log";die 'same exact image protected no-op failed'; }
 grep -Fq "MINI_ALREADY_INSTALLED_$target" "$work/noop-protected-combined.log"
 [[ "$(python3 "$work/new/mini1c/scripts/combined_0024_0025_graph_guard.py" state/mini.sqlite3 fingerprint)" == "$protected_before" ]] || die 'protected rows changed during no-op'
 echo MINI_REAL_0024_0025_PROTECTED_ROLLBACK_DENIED_AND_RECOVERY_OK
fi
echo MINI_REAL_DOCKER_ROLLOUT_ROLLBACK_OK
