#!/usr/bin/env bash
# Explicit owner-run activation for an EXISTING, separately provisioned lookup proxy.
# Does not create networks, change Caddy, touch business data, or display credentials.
set -Eeuo pipefail
umask 077
[[ $(id -u) == 0 ]]
cd /opt/mini1c
# Same outer-to-inner lock order as the signed updater.
if [[ -e /var/lib/mini1c-update/lock ]];then
 [[ -f /var/lib/mini1c-update/lock && ! -L /var/lib/mini1c-update/lock && $(stat -c '%u:%a:%h' /var/lib/mini1c-update/lock) == 0:600:1 ]]
 exec 8>>/var/lib/mini1c-update/lock; flock -n 8 || { echo MINI_UPDATE_IN_PROGRESS; exit 1; }
fi
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || { echo MINI_DEPLOY_IN_PROGRESS;exit 1; }
[[ -f .env && ! -L .env && -f mini.env && ! -L mini.env && -d backups && ! -L backups ]]
[[ $(stat -c '%u' mini.env) == 0 ]]
[[ -f /etc/mini1c-lookup/dadata-token && ! -L /etc/mini1c-lookup/dadata-token && -s /etc/mini1c-lookup/dadata-token && $(stat -c '%a:%u:%g' /etc/mini1c-lookup/dadata-token) == 400:10002:10002 ]]
image=$(sed -n 's/^MINI_IMAGE=//p' .env)
host=$(sed -n 's/^MINI_HOST=//p' mini.env)
[[ "$image" =~ ^mini1c:[0-9]+\.[0-9]+\.[0-9]+-alpha[0-9]+$ && "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]$ && "$host" == *.* ]]
version=${image#mini1c:}
ident=$(docker image inspect -f '{{.Id}}' "$image")
[[ "$ident" =~ ^sha256:[a-f0-9]{64}$ ]]
proxy=$(docker ps -q --filter label=com.docker.compose.project=mini1c-lookup --filter label=com.docker.compose.service=proxy)
[[ "$proxy" =~ ^[a-f0-9]{12,64}$ ]]
app=$(docker compose ps -q app)
[[ "$app" =~ ^[a-f0-9]{12,64}$ ]]
[[ $(docker inspect -f '{{.State.Running}} {{len .HostConfig.PortBindings}}' "$proxy") == 'true 0' ]]
[[ $(docker network inspect mini1c-edge --format '{{.Internal}}') == true ]]
[[ $(docker inspect -f '{{len .NetworkSettings.Networks}}' "$app") == 1 ]]
app_ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$app")
proxy_ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$proxy")
[[ "$app_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$proxy_ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$app_ip" != "$proxy_ip" ]]
healthy() {
  local cid
  cid=$(docker compose ps -q app) || return 1
  [[ "$cid" =~ ^[a-f0-9]{12,64}$ && $(docker inspect -f '{{.State.Health.Status}} {{.Config.Image}} {{.Image}}' "$cid") == "healthy $image $ident" ]] || return 1
  [[ $(docker inspect -f '{{len .NetworkSettings.Networks}} {{(index .NetworkSettings.Networks "mini1c-edge").IPAddress}}' "$cid") == "1 $app_ip" ]] || return 1
  curl -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/healthz" | python3 -c 'import json,sys;p=json.load(sys.stdin);assert (p["status"],p["service"],p["version"])==("ok","Mini1C",sys.argv[1])' "$version"
}
ready() { for i in $(seq 1 40);do healthy && return 0;sleep 2;done;return 1; }
healthy
# One approved, known public legal entity query; no stored customer details appear.
# Assert the proxy resolves to its exact verified address before sending.
docker compose exec -T -e MINI_INN_EXPECTED_PROXY_IP="$proxy_ip" app python manage.py shell -c 'import os,socket; from ledger.counterparty_lookup import provider_lookup; addresses={x[4][0] for x in socket.getaddrinfo("mini1c-lookup",8091,socket.AF_INET,socket.SOCK_STREAM)}; assert addresses=={os.environ["MINI_INN_EXPECTED_PROXY_IP"]}; r=provider_lookup("7707083893",""); assert r["found"] and all(x["inn"]=="7707083893" for x in r["found"]); print("DADATA_PROVIDER_OK")'
if grep -qx 'MINI_INN_LOOKUP_ENABLED=1' mini.env && docker compose exec -T app python manage.py shell -c 'from ledger.counterparty_lookup import configured; assert configured()' >/dev/null 2>&1;then
 echo MINI_INN_ALREADY_READY;exit 0
fi
backup=$(mktemp /opt/mini1c/backups/lookup-mini-env.XXXXXXXX)
cp -a mini.env "$backup"
changed=0
rollback(){
 rc=$?
 trap - EXIT INT TERM HUP
 if [[ "$rc" != 0 && "$changed" == 1 ]];then
  echo MINI_INN_ACTIVATION_FAILED
  temp=$(mktemp /opt/mini1c/.lookup-env-rollback.XXXXXXXX) || exit 1
  if cp -a "$backup" "$temp" && mv -fT "$temp" mini.env && docker compose up -d --no-deps --no-build --force-recreate app && ready;then
   echo MINI_INN_ROLLBACK_OK
  else
   echo MINI_INN_ROLLBACK_UNCONFIRMED
  fi
 fi
 exit "$rc"
}
trap rollback EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
changed=1
python3 - <<'PY2'
from pathlib import Path
import os,re,tempfile
p=Path("mini.env")
raw=p.read_bytes()
rows=raw.splitlines(keepends=True)
matches=[i for i,line in enumerate(rows) if re.match(rb"^\s*(?:export\s+)?MINI_INN_LOOKUP_ENABLED\s*=",line)]
assert len(matches)<=1
if matches:
    i=matches[0]
    assert rows[i].rstrip(b"\r\n") in (b"MINI_INN_LOOKUP_ENABLED=0",b"MINI_INN_LOOKUP_ENABLED=1")
    rows[i]=b"MINI_INN_LOOKUP_ENABLED=1\n"
else:
    if rows and not rows[-1].endswith(b"\n"):rows[-1]+=b"\n"
    rows.append(b"MINI_INN_LOOKUP_ENABLED=1\n")
fd,name=tempfile.mkstemp(prefix=".lookup-mini-env-",dir=".")
try:
    st=p.stat()
    os.fchown(fd,st.st_uid,st.st_gid)
    os.fchmod(fd,st.st_mode&0o777)
    with os.fdopen(fd,"wb") as f:f.write(b"".join(rows));f.flush();os.fsync(f.fileno())
    os.replace(name,p)
    d=os.open(".",os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(d)
    finally:os.close(d)
finally:
    if os.path.exists(name):os.unlink(name)
PY2
docker compose up -d --no-deps --no-build --force-recreate app
ready
docker compose exec -T app python manage.py shell -c 'from ledger.counterparty_lookup import configured;assert configured();print("MINI_INN_LOOKUP_ENABLED")'
echo MINI_INN_READY
