#!/usr/bin/env bash
# Real stand test. Never run on a VPS, developer machine, self-hosted runner,
# remote Docker context, or nonempty Docker daemon.
set -Eeuo pipefail
umask 077
die(){ echo "MINI_ROLLOUT_BLOCKED: $*" >&2; exit 1; }
[[ "$(id -u)" == 0 && "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || die 'disposable GitHub-hosted runner only'
[[ "${GITHUB_RUN_ID:-}" =~ ^[0-9]+$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[0-9]+$ ]] || die 'missing run identity'
[[ $# == 4 ]] || die 'candidate ZIP, candidate version, pinned Python base, runner marker required'
new_zip=$(realpath "$1"); target=$2; base=$3; marker=$(realpath "$4"); old_version=$target
version_re='^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha([1-9][0-9]*)?$'
[[ "$target" == 0.1.1-alpha20 && "${MINI_TEST_ACTIVE_WORKSPACES:-}" =~ ^[01]$ ]] || die 'invalid bootstrap version or mode'
[[ "$base" =~ ^python@sha256:[a-f0-9]{64}$ ]] || die 'set exact reviewed Python image digest'
[[ "$(cat "$marker")" == "MINI1C_DISPOSABLE:${GITHUB_RUN_ID}:${GITHUB_RUN_ATTEMPT}" && ! -L "$4" ]] || die 'disposable sentinel mismatch'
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
[[ "$(basename "$new_zip")" == "Mini-1C-v$target-pilot.zip" && -f "$new_zip.sha256" ]] || die 'asset names mismatch'
(cd "$(dirname "$new_zip")"; sha256sum --strict -c "$(basename "$new_zip").sha256")
unzip -q "$new_zip" -d "$work/new"
(cd "$work/new/mini1c"; sha256sum --strict -c MANIFEST.sha256 >/dev/null)
grep -Fq "\"version\":\"$target\"" "$work/new/mini1c/ledger/views.py"
grep -Fxq "target=$target" "$work/new/mini1c/deploy/update-pilot.sh"
find "$work/new/mini1c" -type d -exec chmod 755 {} +
find "$work/new/mini1c" -type f -exec chmod 644 {} +
# Hosted runner images may intentionally make /opt writable by their runner.
# Production updater refuses an app path below any non-root-owned or
# group/world-writable ancestor. Model a real secured installation here without
# weakening that guard. No recursive chmod/chown; cleanup restores /opt.
if [[ "$target" == 0.1.1-alpha20 ]];then
 [[ -d /opt && ! -L /opt ]] || die 'unexpected fixture ancestor'
 opt_owner=$(stat -c '%u:%g' /opt);opt_mode=$(stat -c '%a' /opt)
 stat -c 'MINI_HOSTED_OPT_ORIGINAL owner=%u:%g mode=%a' /opt
 opt_changed=1
 chown 0:0 /opt; chmod 755 /opt
fi
mkdir -m 755 /opt/mini1c
created=1
printf '%s:%s\n' "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" >/opt/mini1c/.rollout-fixture
cp -a "$work/new/mini1c"/. /opt/mini1c/
if [[ "$target" == 0.1.1-alpha20 ]];then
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
# Create a buyer, invoice, and partial payment through the real HTTPS API,
# then compare financial rows across rollback and re-upgrade.
python3 "$work/new/mini1c/scripts/rollout_fixture.py" seed "$host" "$work"
python3 "$work/new/mini1c/scripts/rollout_fixture.py" seed-paper "$host" "$work"
if [[ "${MINI_TEST_ACTIVE_WORKSPACES:-0}" == 1 ]];then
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
python3 "$work/new/mini1c/scripts/rollout_fixture.py" snapshot "$host" "$work"
# Verify exact financial rows and migration graph survive real container recreation.
docker compose stop app
docker compose up -d --no-build --force-recreate app
for _ in $(seq 1 30);do health "$target" "$old_id" && break;sleep 2;done
health "$target" "$old_id" || die 'bootstrap restart unhealthy'
python3 "$work/new/mini1c/scripts/rollout_fixture.py" check "$host" "$work"
echo MINI_PUBLIC_BOOTSTRAP_FRESH_DOCKER_OK
