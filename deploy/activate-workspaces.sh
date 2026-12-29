#!/usr/bin/env bash
# One-time reviewed mapping; never automatically runs during app update.
set -Eeuo pipefail
umask 077
die(){ echo "MINI_WORKSPACE_ACTIVATION_BLOCKED: $*" >&2;exit 1; }
[[ $(id -u) == 0 ]] || die 'root required'
[[ $# == 4 || $# == 6 ]] || die 'usage: activate-workspaces.sh --expected-runtime-manifest REVIEWED_SHA256 --dry-run PRIVATE_MAP | --expected-runtime-manifest REVIEWED_SHA256 --apply PRIVATE_MAP MAP_SHA256 STATE_SHA256'
[[ "$1" == --expected-runtime-manifest && "$2" =~ ^[0-9a-f]{64}$ ]] || die 'exact reviewed runtime package manifest hash required'
expected_manifest=$2
shift 2
mode=$1
[[ "$mode" == --dry-run && $# == 2 || "$mode" == --apply && $# == 4 ]] || die 'invalid arguments'
mapping=$(realpath "$2")
[[ -f "$mapping" && ! -L "$2" && $(stat -c '%u' "$mapping") == 0 ]] || die 'root-owned regular mapping required'
(( (8#$(stat -c '%a' "$mapping") & 077) == 0 )) || die 'mapping must be private'
# Match updater lock order. If the updater is installed, hold its lock before
# deployment lock; never coexist with a pending package installation.
updater_state=/var/lib/mini1c-update
if [[ -e "$updater_state" || -L "$updater_state" ]];then
 [[ -d "$updater_state" && ! -L "$updater_state" && $(stat -c '%u' "$updater_state") == 0 ]] || die 'unexpected updater state'
 (( (8#$(stat -c '%a' "$updater_state") & 022) == 0 )) || die 'updater state must be root controlled'
 [[ ! -L "$updater_state/lock" ]] || die 'unexpected updater lock'
 if [[ -e "$updater_state/lock" ]];then
  [[ -f "$updater_state/lock" && $(stat -c '%u:%a:%h' "$updater_state/lock") == 0:600:1 ]] || die 'unexpected updater lock metadata'
 fi
 exec 8>>"$updater_state/lock"
 flock -n 8 || die 'automatic update active'
fi
cd /opt/mini1c
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || die 'deployment lock in use'
[[ ! -L mini.env && -f mini.env && ! -L state && -d state && ! -L backups && -d backups ]] || die 'unexpected installation paths'
tag=$(sed -n 's/^MINI_IMAGE=//p' .env)
case "$tag" in
 mini1c:0.1.1-alpha20|mini1c:0.1.1-alpha21|mini1c:0.1.1-alpha22|mini1c:0.1.1-alpha23|mini1c:0.1.1-alpha24|mini1c:0.1.1-alpha25|mini1c:0.1.1-alpha26|mini1c:0.1.1-alpha27|mini1c:0.1.1-alpha28|mini1c:0.1.1-alpha29|mini1c:0.1.1-alpha30|mini1c:0.1.1-alpha31|mini1c:0.1.1-alpha32|mini1c:0.1.1-alpha33|mini1c:0.1.1-alpha34|mini1c:0.1.1-alpha35) version=${tag#mini1c:} ;;
 *) die 'install reviewed workspace-aware release with verified active-workspace upgrade and rollback first' ;;
esac
if grep -Fq MINI_WORKSPACES_ENABLED mini.env;then
 [[ $(grep -Fc MINI_WORKSPACES_ENABLED mini.env) == 1 && $(grep -xc 'MINI_WORKSPACES_ENABLED=0' mini.env) == 1 ]] || die 'workspace flag must be absent or exactly zero'
fi
image=$(docker image inspect -f '{{.Id}}' "$tag")
[[ "$image" =~ ^sha256:[a-f0-9]{64}$ ]] || die 'invalid image'
release="/opt/mini1c/releases/$version"
[[ -d "$release" && ! -L "$release" ]] || die 'release directory missing'
(cd "$release";sha256sum --strict -c MANIFEST.sha256 >/dev/null)
manifest=$(sha256sum "$release/MANIFEST.sha256"|awk '{print $1}')
[[ "$manifest" == "$expected_manifest" ]] || die 'installed runtime manifest is not the reviewed package'
[[ $(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$tag") == "$manifest" ]] || die 'installed manifest mismatch'

host=$(sed -n 's/^MINI_HOST=//p' mini.env)
[[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]$ && "$host" == *.* ]] || die 'invalid app hostname'
health(){
 local cid
 cid=$(docker compose ps -q app)
 [[ -n "$cid" && "$(docker inspect -f '{{.State.Health.Status}} {{.Image}}' "$cid")" == "healthy $image" ]] &&
 curl -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/healthz" | python3 -c 'import json,sys;r=json.load(sys.stdin);assert (r["status"],r["service"],r["version"])==("ok","Mini1C",sys.argv[1])' "$version"
}
run_db(){
 docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m --env-file "$PWD/mini.env" -e MINI_DB=/data/mini.sqlite3 -v "$PWD/state:/data" "$image" "$@"
}
state_writers_stopped() {
 local state_path ids cid sources source resolved
 state_path=$(realpath -e "$PWD/state") || return 1
 ids=$(docker ps -q) || return 1
 for cid in $ids;do
  [[ "$cid" =~ ^[a-f0-9]{12,64}$ ]] || return 1
  # Read only exact mount sources; never stop or reconfigure another container.
  sources=$(docker inspect -f '{{range .Mounts}}{{println .Source}}{{end}}' "$cid") || return 1
  while IFS= read -r source;do
   [[ -n "$source" ]] || continue
   [[ "$source" == /* ]] || return 1
   resolved=$(realpath -m -- "$source") || return 1
   if [[ "$resolved" == / || "$resolved" == "$state_path" || "$resolved" == "$state_path/"* || "$state_path" == "$resolved/"* ]];then
    echo MINI_OTHER_STATE_WRITER_PRESENT >&2
    return 1
   fi
  done <<<"$sources"
 done
}
guard_empty(){
 run_db python /app/scripts/workspace_rollback_guard.py /data/mini.sqlite3
}
health || die 'workspace-aware service not healthy'
guard_empty || die 'existing mapping; do not repeat or downgrade'
if [[ "$mode" == --dry-run ]];then
 run_db python manage.py mini_workspace_map --map - <"$mapping"
 exit
fi
[[ "$3" =~ ^[0-9a-f]{64}$ && "$4" =~ ^[0-9a-f]{64}$ ]] || die 'both reviewed hashes required'
[[ $(sha256sum "$mapping"|cut -d' ' -f1) == "$3" ]] || die 'mapping digest changed'
# Confirm same approved map/state while old app still online. The apply checks
# the same values again with the app stopped and inside its transaction.
reviewed=$(run_db python manage.py mini_workspace_map --map - <"$mapping")
grep -Fxq "MAP_SHA256 $3" <<<"$reviewed" && grep -Fxq "STATE_SHA256 $4" <<<"$reviewed" || die 'mapping or state changed since review'
[[ $(df -Pm "$PWD" | awk 'NR==2{print $4}') -ge 4096 ]] || die 'insufficient backup space'
stamp=$(date -u +%Y%m%dT%H%M%SZ)-$(python3 -c 'import secrets;print(secrets.token_hex(4))')
backup="$PWD/backups/workspace-pre-$stamp"
mkdir -m 0700 "$backup"
chown 10001:10001 "$backup"
env_backup="$PWD/backups/workspace-env-$stamp"
cp -a mini.env "$env_backup"
stopped=0
cleanup(){
 rc=$?
 trap - EXIT INT TERM HUP
 set +e
 if [[ "$rc" != 0 && "$stopped" == 1 ]];then
  # Never serve old code or overwrite mapped data; if mapping didn't commit,
  # same workspace-aware image may return to its original config.
  if state_writers_stopped && guard_empty;then
   if cp -a "$env_backup" mini.env && docker compose up -d --no-build --force-recreate app;then echo MINI_WORKSPACE_ACTIVATION_ABORTED_ORIGINAL_CODE_RESTARTED;else echo MINI_WORKSPACE_RESTART_UNCONFIRMED;fi
  else
   docker compose stop app || true
   echo "MINI_WORKSPACE_MAINTENANCE_REQUIRED backup=$backup"
   echo 'Mapping may be committed. Do not downgrade or restore data automatically.'
  fi
 fi
 exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
stopped=1
docker compose stop app
remaining=$(docker compose ps -q app) || die 'cannot verify app stopped'
[[ -z "$remaining" ]] && state_writers_stopped || die 'app or another state writer did not stop'
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$PWD/state:/data" -v "$backup:/backup" "$image" python /app/scripts/backup.py /data/mini.sqlite3 /backup/before.sqlite3
state_writers_stopped && guard_empty || die 'state writer found before apply'
run_db python manage.py mini_workspace_map --map - --apply --confirm-sha256 "$3" --confirm-state-sha256 "$4" <"$mapping"
python3 - <<'PY2'
from pathlib import Path
import os,tempfile
p=Path("mini.env")
raw=p.read_bytes()
lines=raw.splitlines(keepends=True)
matches=[i for i,line in enumerate(lines) if line.startswith(b"MINI_WORKSPACES_ENABLED=")]
assert len(matches)<=1
if matches:
 assert lines[matches[0]].strip()==b"MINI_WORKSPACES_ENABLED=0"
 lines[matches[0]]=b"MINI_WORKSPACES_ENABLED=1\n"
else:
 if lines and not lines[-1].endswith(b"\n"):lines[-1]+=b"\n"
 lines.append(b"MINI_WORKSPACES_ENABLED=1\n")
fd,n=tempfile.mkstemp(prefix=".mini-env-workspace-",dir=".")
with os.fdopen(fd,"wb") as f:f.write(b"".join(lines));f.flush();os.fsync(f.fileno())
st=p.stat();os.chown(n,st.st_uid,st.st_gid);os.chmod(n,st.st_mode&0o777);os.replace(n,p)
fd=os.open(".",os.O_RDONLY)
try:os.fsync(fd)
finally:os.close(fd)
PY2
run_db python manage.py shell -c 'from django.conf import settings; from ledger.models import Organization,PlatformAdministrator; assert settings.WORKSPACES_ENABLED and not Organization.objects.filter(workspace__isnull=True).exists() and PlatformAdministrator.objects.exists();print("MINI_WORKSPACE_MAPPING_ACTIVE")'
docker compose up -d --no-build --force-recreate app
for i in $(seq 1 40);do
 if health;then
  docker compose exec -T app python manage.py shell -c 'from django.conf import settings; from ledger.models import Organization,PlatformAdministrator; assert settings.WORKSPACES_ENABLED and not Organization.objects.filter(workspace__isnull=True).exists() and PlatformAdministrator.objects.exists();print("MINI_WORKSPACE_LIVE_CONFIG_ACTIVE")'
  stopped=0;echo MINI_WORKSPACES_READY;exit 0
 fi
 sleep 2
done
die 'workspace service health unconfirmed'
