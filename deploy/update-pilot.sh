#!/usr/bin/env bash
# Reviewed alpha20 -> alpha21 bridge: exactly additive 0022, explicit approval, workspace-compatible.
# Never touch Caddy, other services, or restore over live Mini1C data.
set -Eeuo pipefail
umask 077
source_dir=$(cd "$(dirname "$0")/.." && pwd)
[[ "$(id -u)" == 0 ]] || { echo 'Run as root'; exit 1; }
[[ $# == 2 && "$1" == --approve-migration-0022 && "$2" =~ ^[a-f0-9]{64}$ ]] || { echo MINI_MIGRATION_0022_EXPLICIT_APPROVAL_REQUIRED;exit 1; }
manifest=$(sha256sum "$source_dir/MANIFEST.sha256"|awk '{print $1}')
[[ "$manifest" == "$2" ]] || { echo MINI_APPROVED_MANIFEST_MISMATCH;exit 1; }
# Exact reviewed public alpha20 runtime manifest pin.
predecessor_manifest=f15543c5d6c719aa15ef22bc1d93467f73f81080d8ebd16b7af42c4ade9cd714
[[ "$predecessor_manifest" =~ ^[a-f0-9]{64}$ ]] || { echo MINI_ALPHA20_RUNTIME_PIN_REQUIRED;exit 1; }
# Reviewed public transaction owns the updater lock before the installer
# acquires deploy lock. The inherited open file description is revalidated;
# flock on this same description succeeds without releasing either lock.
updater_lock=/var/lib/mini1c-update/lock
public_marker=/etc/mini1c/public-channel.json
updater_state=/var/lib/mini1c-update/state.json
inherited=${MINI1C_MIGRATION_LOCK_FD:-}
if [[ -e "$updater_lock" || -L "$updater_lock" ]];then
 [[ -f "$updater_lock" && ! -L "$updater_lock" && $(stat -c '%u:%a:%h' "$updater_lock") == 0:600:1 ]] || exit 1
 if [[ -n "$inherited" ]];then
  [[ "$inherited" =~ ^[3-9][0-9]{0,3}$|^[1-9][0-9]{1,3}$ && "$inherited" != 9 ]] || { echo MINI_REVIEWED_MIGRATION_LOCK_INVALID;exit 1; }
  [[ -e "/proc/$$/fd/$inherited" && $(stat -Lc '%d:%i' "/proc/$$/fd/$inherited") == "$(stat -Lc '%d:%i' "$updater_lock")" ]] || { echo MINI_REVIEWED_MIGRATION_LOCK_INVALID;exit 1; }
  flock -n "$inherited" || { echo MINI_AUTO_UPDATE_IN_PROGRESS;exit 1; }
  # The journal binds installer invocation to the root-reviewed transaction.
  [[ -f "$updater_state" && ! -L "$updater_state" && $(stat -c '%u:%a:%h' "$updater_state") == 0:600:1 ]] || exit 1
  python3 - "$updater_state" "$manifest" <<'PY2'
from pathlib import Path
import json,re,sys
p=Path(sys.argv[1]);s=json.loads(p.read_bytes());j=s.get("migration_pending",{})
assert s.get("channel_mode")=="github-attestation-v1" and s.get("public_version")=="0.1.1-alpha20"
assert j.get("from")=="0.1.1-alpha20" and j.get("target")=="0.1.1-alpha21" and j.get("runtime_sha")==sys.argv[2]
assert j.get("old_commit")==s.get("public_commit") and re.fullmatch(r"[a-f0-9]{40}",j.get("source",""))
print("MINI_REVIEWED_MIGRATION_TRANSACTION_OK")
PY2
 else
  # The public channel must use the exact attested root transaction rather
  # than a standalone installer followed by a blind public re-anchor.
  if [[ -e "$public_marker" || -L "$public_marker" || -e "$updater_state" || -L "$updater_state" ]];then
   echo MINI_ATTESTED_MIGRATION_TRANSACTION_REQUIRED;exit 1
  fi
  exec 8>>"$updater_lock";flock -n 8 || { echo MINI_AUTO_UPDATE_IN_PROGRESS;exit 1; }
 fi
elif [[ -n "$inherited" || -e "$public_marker" || -L "$public_marker" || -e "$updater_state" || -L "$updater_state" ]];then
 echo MINI_REVIEWED_MIGRATION_LOCK_MISSING;exit 1
fi
# An unconfigured (isolated test / manually reviewed prior mode) installation
# still accepts the explicit exact manifest argument with the deploy lock.

cd /opt/mini1c
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || { echo 'Mini1C task already running'; exit 1; }
target=0.1.1-alpha21
new=mini1c:$target
[[ -f .env && ! -L .env && -f mini.env && ! -L mini.env ]] || exit 1
old=$(sed -n 's/^MINI_IMAGE=//p' .env)
case "$old" in mini1c:0.1.1-alpha20|"$new") ;; *) echo 'Unexpected previous image'; exit 1;; esac
old_version=${old#mini1c:}
base=$(sed -n 's/^MINI_BASE_IMAGE=//p' .env)
[[ "$base" =~ ^python@sha256:[a-f0-9]{64}$ ]] || exit 1
[[ -d state && ! -L state && -f state/mini.sqlite3 && ! -L state/mini.sqlite3 ]] || exit 1
[[ "$(stat -c '%u' state)" == 10001 ]] || exit 1
host=$(sed -n 's/^MINI_HOST=//p' mini.env)
[[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*[a-zA-Z0-9]$ && "$host" == *.* ]] || exit 1
image_id() { docker image inspect -f '{{.Id}}' "$1"; }
live_ok() {
 local tag=$1 ident=$2 version=$3 cid
 cid=$(docker compose ps -q app) || return 1
 [[ -n "$cid" && "$(docker inspect -f '{{.State.Health.Status}}' "$cid")" == healthy && "$(docker inspect -f '{{.Config.Image}}' "$cid")" == "$tag" && "$(docker inspect -f '{{.Image}}' "$cid")" == "$ident" ]] || return 1
 curl -fsS --max-time 8 --resolve "$host:443:127.0.0.1" "https://$host/healthz" | python3 -c 'import json,sys; p=json.load(sys.stdin); assert (p["status"],p["service"],p["version"])==("ok","Mini1C",sys.argv[1])' "$version"
}
old_id=$(image_id "$old")
[[ "$old_id" =~ ^sha256:[a-f0-9]{64}$ ]] || exit 1
if [[ "$old" != "$new" ]];then
 [[ "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$old")" == $predecessor_manifest && "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.base-image"}}' "$old")" == "$base" ]] || { echo MINI_ALPHA20_IMAGE_IDENTITY_NOT_CONFIRMED;exit 1; }
fi
(cd "$source_dir"; sha256sum --strict -c MANIFEST.sha256 >/dev/null)
[[ "$(sha256sum "$source_dir/MANIFEST.sha256"|awk '{print $1}')" == "$manifest" ]] || exit 1
if [[ "$old" != "$new" ]];then
 old_release="$PWD/releases/$old_version"
 [[ -d "$old_release" && ! -L "$old_release" ]] || exit 1
 [[ "$(sha256sum "$old_release/MANIFEST.sha256"|awk '{print $1}')" == $predecessor_manifest ]] || exit 1
 (cd "$old_release";sha256sum --strict -c MANIFEST.sha256 >/dev/null)
 python3 - "$old_release/MANIFEST.sha256" "$source_dir/MANIFEST.sha256" <<'PY2'
from pathlib import Path
import sys
def graph(p):
 rows=[x.split("  ",1) for x in Path(p).read_text().splitlines() if "  ledger/migrations/" in x]
 d={path:sha for sha,path in rows}
 assert len(d)==len(rows)
 return d
old,new=map(graph,sys.argv[1:])
assert set(new)-set(old)=={"ledger/migrations/0022_party_registry_details.py"} and all(new.get(p)==sha for p,sha in old.items())
print("MINI_EXACT_ADDITIVE_MIGRATION_BYTES_OK")
PY2
fi
mkdir -p -m 0700 backups releases
[[ ! -L backups && ! -L releases ]] || exit 1
chmod 0700 releases
release="$PWD/releases/$target"
# Copy only verified manifest members into a clean build context. Failed copies
# are left under a unique temporary name; never delete existing release data.
python3 - "$source_dir" "$release" <<'PY2'
from pathlib import Path
import hashlib,os,re,shutil,stat,sys,tempfile
src=Path(sys.argv[1]).resolve();dst=Path(sys.argv[2])
manifest=(src/"MANIFEST.sha256").read_bytes()
members={}
for line in manifest.decode().splitlines():
 sha,rel=line.split("  ",1);p=Path(rel)
 if not re.fullmatch(r"[a-f0-9]{64}",sha) or p.is_absolute() or not p.parts or ".." in p.parts or p.parts[0] in ("state","data",".git") or str(p)!=rel or rel=="MANIFEST.sha256" or rel in members:raise SystemExit("Unsafe manifest")
 members[rel]=sha
def verify(root,exact=False):
 if root.is_symlink():raise SystemExit("Symlink release")
 for rel,sha in members.items():
  f=root/rel
  if not f.is_file() or f.is_symlink() or f.resolve()!=root.resolve()/rel or hashlib.sha256(f.read_bytes()).hexdigest()!=sha:raise SystemExit("Manifest mismatch")
 if exact:
  entries=list(root.rglob("*"))
  if any(p.is_symlink() or (not p.is_dir() and (not p.is_file() or p.stat().st_nlink!=1)) for p in entries):raise SystemExit("Unexpected release link or special file")
  actual={p.relative_to(root).as_posix() for p in entries if p.is_file()}
  dirs={p.relative_to(root).as_posix() for p in entries if p.is_dir()}
  expected_dirs={parent.as_posix() for rel in members for parent in Path(rel).parents if parent!=Path(".")}
  if actual!=set(members)|{"MANIFEST.sha256"} or dirs!=expected_dirs or (root/"MANIFEST.sha256").read_bytes()!=manifest:raise SystemExit("Existing release differs; preserve it and inspect")
# The installer umask is intentionally 077 to protect data/backups. Docker COPY,
# however, retains nested directory modes; build source is not secret and must
# remain traversable by UID 10001 in the image. Only the exact verified source
# tree is normalized; the enclosing releases directory stays private.
def normalize(root):
 root.chmod(0o755)
 for p in root.rglob("*"):
  if p.is_dir():p.chmod(0o755)
  elif p.is_file():
   rel=p.relative_to(root).as_posix()
   executable=rel=="manage.py" or (rel.startswith("deploy/") and rel.endswith(".sh"))
   p.chmod(0o755 if executable else 0o644)
 for p in (root,*root.rglob("*")):
  if p.is_dir():expected=0o755
  elif p.is_file():
   rel=p.relative_to(root).as_posix()
   expected=0o755 if rel=="manage.py" or (rel.startswith("deploy/") and rel.endswith(".sh")) else 0o644
  else:raise SystemExit("Unexpected source entry")
  if stat.S_IMODE(p.stat().st_mode)!=expected:raise SystemExit("Source permissions not normalized")
verify(src)
if dst.exists() or dst.is_symlink():
 verify(dst,True);normalize(dst);verify(dst,True);print("MINI_RELEASE_SOURCE_REUSED")
else:
 tmp=Path(tempfile.mkdtemp(prefix=dst.name+".staging.",dir=dst.parent))
 for rel in members:
  target=tmp/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src/rel,target)
 (tmp/"MANIFEST.sha256").write_bytes(manifest)
 verify(tmp,True);normalize(tmp);verify(tmp,True);os.rename(tmp,dst)
PY2
# Exact alpha20 is workspace-aware. Preserve the configured mode and
# reject incompatible/mixed state; never activate or deactivate via update.
workspace_mode=0
if grep -Fq MINI_WORKSPACES_ENABLED mini.env;then
 [[ $(grep -Fc MINI_WORKSPACES_ENABLED mini.env) == 1 ]] || exit 1
 if grep -qx MINI_WORKSPACES_ENABLED=1 mini.env;then workspace_mode=1
 elif ! grep -qx MINI_WORKSPACES_ENABLED=0 mini.env;then exit 1;fi
fi
config_hash=$(sha256sum mini.env|awk '{print $1}')
same_config(){ [[ "$(sha256sum mini.env|awk '{print $1}')" == "$config_hash" ]]; }
workspace_snapshot(){
 same_config || return 1
 docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$release/scripts:/review:ro" -v "$1:/data" "$old_id" python /review/workspace_compatible_guard.py "/data/$2" "$workspace_mode"
}
workspace_guard(){ workspace_snapshot "$@" >/dev/null; }
live_mode_ok(){
 same_config &&
 docker compose exec -T app python manage.py shell -c "from django.conf import settings; assert bool(settings.WORKSPACES_ENABLED)==bool($workspace_mode)" >/dev/null
}
registry_snapshot(){
 local dir=$1 file=$2 mode=${3:-compatible}
 docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$release/scripts:/review:ro" -v "$dir:/data" "$old_id" python /review/registry_bridge_guard.py snapshot "/data/$file" "$mode"
}
paper_guard(){ registry_snapshot "$@" >/dev/null; }
registry_compare(){
 docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$release/scripts:/review:ro" "$old_id" python /review/registry_bridge_guard.py compare "$1" "$2"
}
registry_rollback_compare(){
 docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$release/scripts:/review:ro" "$old_id" python /review/registry_bridge_guard.py rollback "$1" "$2"
}
state_writers_stopped() {
 local state_path ids cid sources source resolved ignored=${1:-}
 state_path=$(realpath -e "$PWD/state") || return 1
 ids=$(docker ps -q --no-trunc) || return 1
 for cid in $ids;do
  [[ "$cid" =~ ^[a-f0-9]{64}$ ]] || return 1
  [[ "$cid" == "$ignored" ]] && continue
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
stop_for_guard() {
 docker compose stop app || return 1
 local remaining
 remaining=$(docker compose ps -q app) || return 1
 [[ -z "$remaining" ]] && state_writers_stopped
}
if [[ "$old" != "$new" ]];then
 # Both alpha18 and alpha19 support reserved paper forms. Require exact existing schema.
 if ! paper_guard "$PWD/state" mini.sqlite3;then
  echo 'MINI_PAPER_STATE_UNCONFIRMED: состояние БД не подтверждено; сохраните state и backups.'
  exit 1
 fi
 if ! workspace_guard "$PWD/state" mini.sqlite3;then
  echo MINI_WORKSPACE_STATE_UNCONFIRMED
  # The existing alpha18 is workspace-aware. Do not stop a safe running application.
  exit 1
 fi

fi
live_ok "$old" "$old_id" "$old_version" && live_mode_ok || { echo 'MINI_MAINTENANCE_REQUIRED: current image/HTTPS unconfirmed; preserve state/backups, do not start older code'; exit 1; }
candidate_matches() {
 [[ "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$new")" == "$manifest" && "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.base-image"}}' "$new")" == "$base" ]]
}
if docker image inspect "$new" >/dev/null 2>&1; then
 candidate_matches || { echo 'Candidate image exists with different/unverified source; preserved. Inspect before retry.'; exit 1; }
 echo 'MINI_VERIFIED_CANDIDATE_REUSED'
else
 [[ "$old" != "$new" ]] || exit 1
 [[ "$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)" -ge 700 ]] || { echo 'Insufficient build memory'; exit 1; }
 [[ "$(df -Pm /var/lib/docker|awk 'NR==2{print $4}')" -ge 4096 ]] || { echo 'Insufficient disk space'; exit 1; }
 docker build --build-arg "MINI_BASE_IMAGE=$base" --label "org.mini1c.release-manifest=$manifest" --label "org.mini1c.base-image=$base" -t "$new" "$release"
 candidate_matches || exit 1
fi
new_id=$(image_id "$new")
[[ "$new_id" =~ ^sha256:[a-f0-9]{64}$ ]] || exit 1
# Never trust labels alone: run the exact image as its non-root application UID
# with no network or data mounts; SQLite exists only in a synthetic tmpfs.
# Missing/hidden migrations can yield an apparently successful empty plan.
listing=$(docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -e MINI_DB=/tmp/mini-migration-check.sqlite3 -e MINI_HOST=localhost -e MINI_SECRET_KEY=synthetic-migration-check-only-secret-0123456789-abcdefghijk-lmnop "$new_id" python manage.py showmigrations ledger --list)
python3 - "$listing" <<'PY2'
import re,sys
expected={
"0001_initial","0002_invoice_invoiceline_movement_and_more","0003_scope_guards","0004_loginwindow","0005_catalogitem_invoicedraft_invoicesnapshot_and_more","0006_record_guards","0007_posted_guards","0008_invoicememo_legacyimport_legacyidentity","0009_alter_legacyimport_digest","0010_legacyimport_demo_and_more","0011_invoiceprintmeta_statementdocument","0012_documentsequence","0013_statement_scope","0014_alter_invoiceprintmeta_template","0015_passkeyaccount_passkey_passkeychallenge","0016_workspace_scope","0017_workspaceinvite","0018_realization_document","0019_realization_guards","0020_stamp_assets","0021_realization_paper","0022_party_registry_details",
}
lines=sys.argv[1].splitlines()
matches=[re.fullmatch(r"\s*\[ \] ([a-z0-9_]+)\s*",line) for line in lines[1:]]
if not lines or lines[0].strip()!="ledger" or len(matches)!=len(expected) or not all(matches) or {m.group(1) for m in matches}!=expected:
 raise SystemExit("MINI_CANDIDATE_MIGRATIONS_NOT_VISIBLE: existing image preserved; no real-data rehearsal or downtime")
print("MINI_EXACT_IMAGE_MIGRATIONS_VISIBLE")
PY2
# Verify actual fresh forward migrations under the application UID, not labels alone.
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -e MINI_DB=/tmp/mini-fresh-check.sqlite3 -e MINI_HOST=localhost -e MINI_SECRET_KEY=synthetic-migration-check-only-secret-0123456789-abcdefghijk-lmnop -v "$release/scripts:/review:ro" "$new_id" sh -ec 'python manage.py migrate --noinput; python /review/registry_bridge_guard.py snapshot /tmp/mini-fresh-check.sqlite3 post'
echo MINI_FRESH_SCHEMA_OK
if [[ "$old" == "$new" ]]; then
 workspace_guard "$PWD/state" mini.sqlite3
 paper_guard "$PWD/state" mini.sqlite3 post
 [[ "$old_id" == "$new_id" ]] || exit 1
 echo "MINI_ALREADY_INSTALLED_$target (verified image and HTTPS)"; exit 0
fi
[[ "$(df -Pm /var/lib/docker|awk 'NR==2{print $4}')" -ge 4096 ]] || { echo 'Insufficient backup/migration space'; exit 1; }
# Reserve two independent snapshots plus headroom. Account for the committed WAL.
db_bytes=$(stat -c '%s' state/mini.sqlite3)
wal_bytes=0
if [[ -e state/mini.sqlite3-wal || -L state/mini.sqlite3-wal ]];then
 [[ -f state/mini.sqlite3-wal && ! -L state/mini.sqlite3-wal ]] || exit 1
 wal_bytes=$(stat -c '%s' state/mini.sqlite3-wal)
fi
[[ "$db_bytes" =~ ^[0-9]+$ && "$wal_bytes" =~ ^[0-9]+$ ]] || exit 1
db_need=$((4096 + (2*(db_bytes+wal_bytes)+1048575)/1048576))
[[ "$(df -Pm "$PWD"|awk 'NR==2{print $4}')" -ge "$db_need" ]] || { echo 'Insufficient space for verified rehearsal and durable backup'; exit 1; }

stamp=$(date -u +%Y%m%dT%H%M%SZ)-$(python3 -c 'import secrets;print(secrets.token_hex(4))')
trial=$(mktemp -d "$PWD/backups/trial.XXXXXXXX")
chown 10001:10001 "$trial"
stopped=0
stopped_workspace=''
stopped_registry=''
env_backup="backups/env-$stamp"
backup_dir="$PWD/backups/db-$stamp"
backup_hash=""
backup_ready() {
 local db="$backup_dir/before.sqlite3"
 [[ -f "$db" && ! -L "$db" && -n "$backup_hash" && "$(sha256sum "$db"|awk '{print $1}')" == "$backup_hash" ]] &&
 workspace_guard "$backup_dir" before.sqlite3 &&
 paper_guard "$backup_dir" before.sqlite3 &&
 [[ -n "$stopped_registry" && "$(registry_snapshot "$backup_dir" before.sqlite3)" == "$stopped_registry" ]]
}
durable_backup() {
 [[ ! -L "$backup_dir" && ! -e "$backup_dir/before.sqlite3" && ! -L "$backup_dir/before.sqlite3" ]] || return 1
 if [[ ! -d "$backup_dir" ]];then mkdir -m 0700 "$backup_dir" && chown 10001:10001 "$backup_dir" || return 1;fi
 run_isolated -v "$PWD/state:/data" -v "$backup_dir:/backup" "$old_id" python /app/scripts/backup.py /data/mini.sqlite3 /backup/before.sqlite3 || return 1
 backup_hash=$(sha256sum "$backup_dir/before.sqlite3"|awk '{print $1}') || return 1
 backup_ready
}
cleanup() {
 status=$?
 trap - EXIT INT TERM HUP
 set +e
 if [[ "$status" != 0 && "$stopped" == 1 ]]; then
   if ! stop_for_guard;then
     echo MINI_MAINTENANCE_STOP_UNCONFIRMED
   elif ! workspace_guard "$PWD/state" mini.sqlite3;then
     echo 'MINI_ROLLBACK_DENIED_WORKSPACE_STATE: workspace-state or mode unconfirmed; preserve state'
     stop_for_guard || echo MINI_MAINTENANCE_STOP_UNCONFIRMED
   elif [[ -z "$stopped_workspace" ]] || [[ "$(workspace_snapshot "$PWD/state" mini.sqlite3)" != "$stopped_workspace" ]];then
     echo 'MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED: verified stopped snapshot missing or graph changed; preserve state/backups and remain stopped.'
   elif ! paper_guard "$PWD/state" mini.sqlite3;then
     echo 'MINI_ROLLBACK_DENIED_PAPER_STATE: неподтверждённая схема alpha20/21; откат запрещён. Сохраните state и backups; требуется проверка.'
   elif [[ -z "$stopped_registry" ]] || ! registry_rollback_compare "$stopped_registry" "$(registry_snapshot "$PWD/state" mini.sqlite3)";then
     echo MINI_ROLLBACK_DENIED_REGISTRY_OR_LEGACY_CHANGED
   elif ! backup_ready && ! durable_backup;then
     echo 'MINI_ROLLBACK_DENIED_BACKUP: durable backup unverified; preserve state/backups and remain stopped.'
   else
     echo 'Upgrade failed; restarting exact old Mini1C image with compatible additive schema retained. No reverse migration or automatic data restore.'
     if [[ "$(image_id "$old")" == "$old_id" ]] && cp -a "$env_backup" .env && docker compose up -d --no-deps --no-build app; then
       for i in $(seq 1 30);do
         if live_ok "$old" "$old_id" "$old_version" && live_mode_ok;then echo "MINI_ROLLBACK_${old_version}_OK";stopped=0;break;fi
         sleep 2
       done
     fi
   fi
   if [[ "$stopped" != 0 ]];then stop_for_guard || echo MINI_MAINTENANCE_STOP_UNCONFIRMED;echo MINI_ROLLBACK_HEALTH_UNCONFIRMED;fi
 fi
 # Only private ephemeral trial created by this invocation, not the durable backup.
 if [[ "$trial" == "$PWD/backups/trial."* && -d "$trial" && ! -L "$trial" ]]; then rm -rf -- "$trial";fi
 exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
run_isolated() { docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m "$@"; }
run_isolated -v "$PWD/state:/data" -v "$trial:/trial" "$old_id" python /app/scripts/backup.py /data/mini.sqlite3 /trial/mini.sqlite3
migration_list() {
 run_isolated -v "$2:/trial" "$1" python -c "import sqlite3,json; c=sqlite3.connect('file:/trial/$3?mode=ro',uri=True);print(json.dumps(c.execute('SELECT app,name FROM django_migrations ORDER BY app,name').fetchall()))"
}
trial_env=(-e MINI_WORKSPACES_ENABLED=$workspace_mode -e MINI_DB=/trial/mini.sqlite3 -e MINI_HOST=localhost -e MINI_SECRET_KEY=synthetic-restore-check-only-secret-0123456789-abcdefghijk-lmnop)
before=$(migration_list "$old_id" "$trial" mini.sqlite3)
trial_workspace=$(workspace_snapshot "$trial" mini.sqlite3)
trial_registry=$(registry_snapshot "$trial" mini.sqlite3)
# Require compatible 0021 or already-applied 0022, including prepared paper documents.
workspace_guard "$trial" mini.sqlite3
paper_guard "$trial" mini.sqlite3
plan_code="from django.db import connection; from django.db.migrations.executor import MigrationExecutor; x=MigrationExecutor(connection); x.loader.check_consistent_history(connection); t=x.loader.graph.leaf_nodes(); p=x.migration_plan(t); labels=[(m.app_label,m.name,backwards) for m,backwards in p]; assert labels in ([], [('ledger','0022_party_registry_details',False)]),labels; print('MINI_ALLOWED_MIGRATION_PLAN',labels); x.migrate(t,plan=p) if p else None"
run_isolated "${trial_env[@]}" -v "$trial:/trial" "$new_id" python manage.py shell -c "$plan_code"
workspace_guard "$trial" mini.sqlite3
paper_guard "$trial" mini.sqlite3 post
registry_compare "$trial_registry" "$(registry_snapshot "$trial" mini.sqlite3 post)"
after=$(migration_list "$new_id" "$trial" mini.sqlite3)
[[ "$(workspace_snapshot "$trial" mini.sqlite3)" == "$trial_workspace" ]] || exit 1
python3 - "$before" "$after" <<'PY2'
import json,sys
b={tuple(x) for x in json.loads(sys.argv[1])};a={tuple(x) for x in json.loads(sys.argv[2])}
assert a==b|{("ledger","0022_party_registry_details")} and ("ledger","0021_realization_paper") in a,(a-b,b-a)
print("MINI_EXACT_ADDITIVE_SCHEMA_OK")
PY2
# Confirm old AND new app boot on migrated copy before production downtime.
for spec in "$old_id:$old_version" "$new_id:$target"; do
 ident=${spec%:*}; version=${spec##*:}
 run_isolated "${trial_env[@]}" -v "$trial:/trial" "$ident" python manage.py shell -c "from django.test import Client; c=Client(); assert c.get('/healthz',secure=True,HTTP_HOST='localhost').json()['version']=='$version'; assert c.get('/api/v1/session',secure=True,HTTP_HOST='localhost').json()['authenticated'] is False; assert c.post('/api/v1/login',{'username':'synthetic-missing-user','password':'not-a-real-password'},content_type='application/json',secure=True,HTTP_HOST='localhost').status_code==403; print('MINI_TRIAL_APP_OK: $version')"
done
cp -a .env "$env_backup"
[[ "$(image_id "$old")" == "$old_id" && "$(image_id "$new")" == "$new_id" ]] || exit 1
live_ok "$old" "$old_id" "$old_version" || exit 1
# Deny a pre-existing foreign state mount BEFORE stopping the healthy app.
live_cid=$(docker compose ps -q app --no-trunc)
[[ "$live_cid" =~ ^[a-f0-9]{64}$ ]] || exit 1
# Normalize full compose ID to the same full Docker listing; never skip a prefix.
state_writers_stopped "$live_cid" || exit 1
stopped=1
stop_for_guard || { echo MINI_MAINTENANCE_STOP_UNCONFIRMED;exit 1; }
# Source must be WAL-sidecar writable, although backup.py opens it mode=ro.
stopped_workspace=$(workspace_snapshot "$PWD/state" mini.sqlite3)
stopped_registry=$(registry_snapshot "$PWD/state" mini.sqlite3)
durable_backup
[[ "$(workspace_snapshot "$backup_dir" before.sqlite3)" == "$stopped_workspace" ]] || exit 1
workspace_guard "$PWD/state" mini.sqlite3
paper_guard "$PWD/state" mini.sqlite3
[[ "$(migration_list "$old_id" "$backup_dir" before.sqlite3)" == "$before" && "$(migration_list "$old_id" "$PWD/state" mini.sqlite3)" == "$before" ]] || { echo 'Migration state changed since rehearsal; stop'; exit 1; }
run_isolated --env-file "$PWD/mini.env" -e MINI_DB=/data/mini.sqlite3 -e MINI_PRODUCTION=1 -v "$PWD/state:/data" "$new_id" python manage.py shell -c "$plan_code"
workspace_guard "$PWD/state" mini.sqlite3
paper_guard "$PWD/state" mini.sqlite3 post
registry_compare "$stopped_registry" "$(registry_snapshot "$PWD/state" mini.sqlite3 post)"
[[ "$(workspace_snapshot "$PWD/state" mini.sqlite3)" == "$stopped_workspace" ]] || exit 1
[[ "$(migration_list "$new_id" "$PWD/state" mini.sqlite3)" == "$after" ]] || { echo 'Unexpected migration state after update'; exit 1; }
[[ "$(image_id "$new")" == "$new_id" ]] || exit 1
python3 - "$old" "$new" <<'PY2'
from pathlib import Path
import os,sys,tempfile
p=Path(".env");s=p.read_text();line="MINI_IMAGE="+sys.argv[1]
assert s.splitlines().count(line)==1
lines=s.splitlines(keepends=True)
lines=[("MINI_IMAGE="+sys.argv[2]+("\n" if l.endswith("\n") else "")) if l.rstrip("\n")==line else l for l in lines]
fd,tmp=tempfile.mkstemp(prefix=".mini-env-",dir=".")
with os.fdopen(fd,"w") as f:f.write("".join(lines));f.flush();os.fsync(f.fileno())
os.chmod(tmp,0o600);os.replace(tmp,p)
fd=os.open(".",os.O_RDONLY)
try:os.fsync(fd)
finally:os.close(fd)
PY2
docker compose up -d --no-deps --no-build app
for i in $(seq 1 30);do
 if live_ok "$new" "$new_id" "$target" && live_mode_ok;then
  stopped=0;echo "MINI_UPDATE_${target}_OK";exit 0
 fi
 sleep 2
done
echo 'Mini1C version/health failed';exit 1
