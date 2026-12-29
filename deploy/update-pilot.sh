#!/usr/bin/env bash
# Source candidate alpha34 -> alpha35, exact 0024/0025 forward migrations.
# Never touch Caddy, other services, or restore over live Mini1C data.
set -Eeuo pipefail
umask 077
source_dir=$(cd "$(dirname "$0")/.." && pwd)
[[ "$(id -u)" == 0 ]] || { echo 'Run as root'; exit 1; }
cd /opt/mini1c
exec 9>/run/lock/mini1c-deploy.lock
flock -n 9 || { echo 'Mini1C task already running'; exit 1; }
target=0.1.1-alpha35
new=mini1c:$target
[[ -f .env && ! -L .env && -f mini.env && ! -L mini.env ]] || exit 1
old=$(sed -n 's/^MINI_IMAGE=//p' .env)
case "$old" in mini1c:0.1.1-alpha34|"$new") ;; *) echo 'Unexpected previous image'; exit 1;; esac
old_version=${old#mini1c:}
# Requires exact published alpha34 predecessor runtime hash.
expected_predecessor=224c51bfb348af8e0bc47d2c1fc9215e0897f977f3ca70347b71ee29d5fb3edf
# Only a separately verified root bridge may invoke with the exact attested target manifest hash.
[[ $# == 2 && "$1" == --approve-0024-0025 && "$2" =~ ^[a-f0-9]{64}$ ]] || { echo MINI_EXACT_0024_0025_APPROVAL_REQUIRED; exit 1; }
approved_target=$2
added=ledger/migrations/0024_invoice_line_classification.py
added_sha=0a5b95fef5082ebe98489a915dd55919566aca44d8110b4eae59480f3655f187
added2=ledger/migrations/0025_realization_signer_defaults.py
added2_sha=6d2e66eb71cf85facfe66d2c74621d153f23e64c8a92cf91ff4f9f8297092d2b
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
 [[ "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.release-manifest"}}' "$old")" == "$expected_predecessor" && "$(docker image inspect -f '{{index .Config.Labels "org.mini1c.base-image"}}' "$old")" == "$base" ]] || { echo MINI_PREDECESSOR_IMAGE_IDENTITY_NOT_CONFIRMED;exit 1; }
fi
(cd "$source_dir"; sha256sum --strict -c MANIFEST.sha256 >/dev/null)
manifest=$(sha256sum "$source_dir/MANIFEST.sha256"|awk '{print $1}')
[[ "$manifest" == "$approved_target" ]] || { echo MINI_0024_0025_TARGET_MANIFEST_MISMATCH; exit 1; }
[[ "$(sha256sum "$source_dir/$added"|awk '{print $1}')" == "$added_sha" && "$(sha256sum "$source_dir/$added2"|awk '{print $1}')" == "$added2_sha" ]] || exit 1
[[ "$(sha256sum "$source_dir/scripts/combined_0024_0025_graph_guard.py"|awk '{print $1}')" == fb15f9e7b1ceebd2bc0b10149941e4e84b5cf1c51f3973fefcf85f7851c937bb ]] || exit 1
if [[ "$old" != "$new" ]];then
 old_release="$PWD/releases/$old_version"
 [[ -d "$old_release" && ! -L "$old_release" ]] || exit 1
 [[ "$(sha256sum "$old_release/MANIFEST.sha256"|awk '{print $1}')" == "$expected_predecessor" ]] || exit 1
 (cd "$old_release";sha256sum --strict -c MANIFEST.sha256 >/dev/null)
 python3 - "$old_release/MANIFEST.sha256" "$source_dir/MANIFEST.sha256" "$added" "$added_sha" "$added2" "$added2_sha" <<'PY2'
from pathlib import Path
import sys
def migration_map(path):
 pairs=[line.split("  ",1) for line in Path(path).read_text().splitlines()]
 m={rel:sha for sha,rel in pairs if rel.startswith("ledger/migrations/")}
 if len(m)!=sum(rel.startswith("ledger/migrations/") for sha,rel in pairs):raise SystemExit("duplicate migration")
 return m
before,after=map(migration_map,sys.argv[1:3])
name,digest,name2,digest2=sys.argv[3:]
if name in before or name2 in before or after!=dict(before,**{name:digest,name2:digest2}):raise SystemExit("unapproved migration graph")
print("MINI_EXACT_0024_0025_MIGRATION_BYTES_OK")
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
# Exact predecessor is workspace-aware. Preserve the configured mode and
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
combined_guard() {
 local dir=$1 file=$2 mode=$3
 docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -v "$release/scripts:/review:ro" -v "$dir:/data" "$old_id" python /review/combined_0024_0025_graph_guard.py "/data/$file" "$mode"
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
stop_for_guard() {
 # A successful stop can race Compose's immediate status readback. Wait only
 # for disappearance from the running service list; never infer that timeout,
 # missing/invalid data or a failed Docker command means safe to migrate.
 docker compose stop app || { echo MINI_STOP_COMMAND_FAILED >&2; return 1; }
 local remaining attempt
 for attempt in 1 2 3 4 5; do
  remaining=$(docker compose ps -q app) || { echo MINI_STOP_QUERY_FAILED >&2; return 1; }
  if [[ -z "$remaining" ]];then
   # Preserve the exhaustive overlapping-mount writer inspection, even after
   # an apparently clean Compose readback. A failure is an immediate veto.
   state_writers_stopped || return 1
   return 0
  fi
  [[ "$remaining" =~ ^[a-f0-9]{12,64}$ ]] || { echo MINI_STOP_READBACK_INVALID >&2; return 1; }
  if [[ "$attempt" != 5 ]];then sleep 1 || return 1;fi
 done
 echo MINI_STOP_READBACK_STILL_RUNNING >&2
 return 1
}
if [[ "$old" != "$new" ]];then
 # Old state may include the exact forward graph only if still old-compatible.
 if ! combined_guard "$PWD/state" mini.sqlite3 old-compatible;then
  echo 'MINI_COMBINED_STATE_UNCONFIRMED: состояние БД не подтверждено; сохраните state и backups.'
  exit 1
 fi
 if ! workspace_guard "$PWD/state" mini.sqlite3;then
  echo MINI_WORKSPACE_STATE_UNCONFIRMED
  # The existing alpha34 is workspace-aware. Do not stop a safe running application.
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
"0001_initial","0002_invoice_invoiceline_movement_and_more","0003_scope_guards","0004_loginwindow","0005_catalogitem_invoicedraft_invoicesnapshot_and_more","0006_record_guards","0007_posted_guards","0008_invoicememo_legacyimport_legacyidentity","0009_alter_legacyimport_digest","0010_legacyimport_demo_and_more","0011_invoiceprintmeta_statementdocument","0012_documentsequence","0013_statement_scope","0014_alter_invoiceprintmeta_template","0015_passkeyaccount_passkey_passkeychallenge","0016_workspace_scope","0017_workspaceinvite","0018_realization_document","0019_realization_guards","0020_stamp_assets","0021_realization_paper","0022_realization_illustrated_copy","0023_upd_footer_template","0024_invoice_line_classification","0025_realization_signer_defaults",
}
lines=sys.argv[1].splitlines()
matches=[re.fullmatch(r"\s*\[ \] ([a-z0-9_]+)\s*",line) for line in lines[1:]]
if not lines or lines[0].strip()!="ledger" or len(matches)!=len(expected) or not all(matches) or {m.group(1) for m in matches}!=expected:
 raise SystemExit("MINI_CANDIDATE_MIGRATIONS_NOT_VISIBLE: existing image preserved; no real-data rehearsal or downtime")
print("MINI_EXACT_IMAGE_MIGRATIONS_VISIBLE")
PY2
# Verify actual executable migration bytes, even on idempotent retry.
[[ "$(docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 "$new_id" sha256sum "/app/$added" | awk '{print $1}')" == "$added_sha" ]] || exit 1
[[ "$(docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 "$new_id" sha256sum "/app/$added2" | awk '{print $1}')" == "$added2_sha" ]] || exit 1
# Verify actual fresh forward migrations under the application UID, not labels alone.
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges -u 10001:10001 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m -e MINI_DB=/tmp/mini-fresh-check.sqlite3 -e MINI_HOST=localhost -e MINI_SECRET_KEY=synthetic-migration-check-only-secret-0123456789-abcdefghijk-lmnop -v "$release/scripts:/review:ro" "$new_id" sh -ec 'python manage.py migrate --noinput; python /review/combined_0024_0025_graph_guard.py /tmp/mini-fresh-check.sqlite3 new-schema'
echo MINI_FRESH_SCHEMA_OK
if [[ "$old" == "$new" ]]; then
 workspace_guard "$PWD/state" mini.sqlite3
 combined_guard "$PWD/state" mini.sqlite3 new-schema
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
stopped_fingerprint=''
trial_old_verified=0
env_backup="backups/env-$stamp"
backup_dir="$PWD/backups/db-$stamp"
backup_hash=""
backup_ready() {
 local db="$backup_dir/before.sqlite3"
 [[ -f "$db" && ! -L "$db" && -n "$backup_hash" && "$(sha256sum "$db"|awk '{print $1}')" == "$backup_hash" ]] &&
 workspace_guard "$backup_dir" before.sqlite3 &&
 combined_guard "$backup_dir" before.sqlite3 old-compatible &&
 [[ "$(combined_guard "$backup_dir" before.sqlite3 fingerprint)" == "$stopped_fingerprint" ]]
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
   # Check explicit forward-incompatible data before comparing workspace
   # fingerprints. Ordinary committed writes also advance organization
   # revision (part of that fingerprint); both conditions still veto rollback.
   elif ! combined_guard "$PWD/state" mini.sqlite3 old-compatible;then
     echo 'MINI_ROLLBACK_DENIED_COMBINED_STATE: unknown schema or new classified/default data; preserve state/backups, alpha35-only recovery.'
   elif [[ -z "$stopped_workspace" ]] || [[ "$(workspace_snapshot "$PWD/state" mini.sqlite3)" != "$stopped_workspace" ]];then
     echo 'MINI_ROLLBACK_DENIED_WORKSPACE_GRAPH_CHANGED: verified stopped snapshot missing or graph changed; preserve state/backups and remain stopped.'
   elif [[ "$trial_old_verified" != 1 || -z "$stopped_fingerprint" ]] || [[ "$(combined_guard "$PWD/state" mini.sqlite3 fingerprint)" != "$stopped_fingerprint" ]];then
     echo 'MINI_ROLLBACK_DENIED_ROW_DRIFT: old executable not proven or data changed; preserve state/backups, remain stopped.'
   elif ! backup_ready;then
     echo 'MINI_ROLLBACK_DENIED_BACKUP: durable backup unverified; preserve state/backups and remain stopped.'
   else
     echo 'Upgrade failed; restarting exact old Mini1C image with verified compatible graph. No reverse migration or automatic data restore.'
     if [[ "$(image_id "$old")" == "$old_id" ]] && cp -a "$env_backup" .env && docker compose up -d --no-build app; then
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
# Require exact pre/intermediate/post 0024/0025 graph and all rows fingerprint before migration.
trial_env=(-e MINI_WORKSPACES_ENABLED=$workspace_mode -e MINI_DB=/trial/mini.sqlite3 -e MINI_HOST=localhost -e MINI_SECRET_KEY=synthetic-restore-check-only-secret-0123456789-abcdefghijk-lmnop)
trial_workspace=$(workspace_snapshot "$trial" mini.sqlite3)
combined_guard "$trial" mini.sqlite3 old-compatible
trial_state=$(combined_guard "$trial" mini.sqlite3 state)
trial_fingerprint=$(combined_guard "$trial" mini.sqlite3 fingerprint)
# Guard and exact migration plan must agree. MigrationExecutor executes precisely the validated plan.
migrate_code="from django.db import connection; from django.db.migrations.executor import MigrationExecutor; import os,hashlib,sys; from pathlib import Path; q=Path('/app/$added'); q2=Path('/app/$added2'); (hashlib.sha256(q.read_bytes()).hexdigest()=='$added_sha' and hashlib.sha256(q2.read_bytes()).hexdigest()=='$added2_sha') or sys.exit('MINI_MIGRATION_IMAGE_MISMATCH'); x=MigrationExecutor(connection); leaves=x.loader.graph.leaf_nodes(); p=x.migration_plan(leaves); got=[(m.app_label,m.name,back) for m,back in p]; state=os.environ['MINI_EXPECTED_COMBINED_STATE']; full=[('ledger','0024_invoice_line_classification',False),('ledger','0025_realization_signer_defaults',False)]; expected={'old':full,'mid':full[1:],'new-compatible':[]}.get(state); (expected is not None and got==expected) or sys.exit('MINI_MIGRATION_PLAN_DENIED'); print('MINI_ALLOWED_MIGRATION_PLAN',got); x.migrate(leaves,plan=p)"
run_isolated "${trial_env[@]}" -e MINI_EXPECTED_COMBINED_STATE="$trial_state" -v "$trial:/trial" "$new_id" python manage.py shell -c "$migrate_code"
combined_guard "$trial" mini.sqlite3 new-schema
[[ "$(combined_guard "$trial" mini.sqlite3 state)" == new-compatible ]] || exit 1
[[ "$(combined_guard "$trial" mini.sqlite3 fingerprint)" == "$trial_fingerprint" ]] || exit 1
[[ "$(workspace_snapshot "$trial" mini.sqlite3)" == "$trial_workspace" ]] || exit 1
echo MINI_TRIAL_EXACT_0024_0025_OK
# Confirm old AND new app boot on migrated copy before production downtime.
for spec in "$old_id:$old_version" "$new_id:$target"; do
 ident=${spec%:*}; version=${spec##*:}
 run_isolated "${trial_env[@]}" -v "$trial:/trial" "$ident" python manage.py shell -c "from django.test import Client; c=Client(); assert c.get('/healthz',secure=True,HTTP_HOST='localhost').json()['version']=='$version'; assert c.get('/api/v1/session',secure=True,HTTP_HOST='localhost').json()['authenticated'] is False; assert c.post('/api/v1/login',{'username':'synthetic-missing-user','password':'not-a-real-password'},content_type='application/json',secure=True,HTTP_HOST='localhost').status_code==403; print('MINI_TRIAL_APP_OK: $version')"
done
trial_old_verified=1
cp -a .env "$env_backup"
[[ "$(image_id "$old")" == "$old_id" && "$(image_id "$new")" == "$new_id" ]] || exit 1
live_ok "$old" "$old_id" "$old_version" || exit 1
stopped=1
stop_for_guard || { echo MINI_MAINTENANCE_STOP_UNCONFIRMED;exit 1; }
# Source must be WAL-sidecar writable, although backup.py opens it mode=ro.
stopped_workspace=$(workspace_snapshot "$PWD/state" mini.sqlite3)
combined_guard "$PWD/state" mini.sqlite3 old-compatible
stopped_state=$(combined_guard "$PWD/state" mini.sqlite3 state)
[[ "$stopped_state" == "$trial_state" ]] || { echo MINI_SCHEMA_CHANGED_SINCE_REHEARSAL; exit 1; }
stopped_fingerprint=$(combined_guard "$PWD/state" mini.sqlite3 fingerprint)
durable_backup
[[ "$(workspace_snapshot "$backup_dir" before.sqlite3)" == "$stopped_workspace" ]] || exit 1
[[ "$(combined_guard "$backup_dir" before.sqlite3 state)" == "$stopped_state" ]] || exit 1
[[ "$(combined_guard "$PWD/state" mini.sqlite3 fingerprint)" == "$stopped_fingerprint" ]] || exit 1
state_writers_stopped || exit 1
same_config || exit 1
run_isolated --env-file "$PWD/mini.env" -e MINI_DB=/data/mini.sqlite3 -e MINI_PRODUCTION=1 -e MINI_EXPECTED_COMBINED_STATE="$stopped_state" -v "$PWD/state:/data" "$new_id" python manage.py shell -c "$migrate_code"
state_writers_stopped || exit 1
combined_guard "$PWD/state" mini.sqlite3 new-schema
[[ "$(combined_guard "$PWD/state" mini.sqlite3 state)" == new-compatible ]] || exit 1
[[ "$(combined_guard "$PWD/state" mini.sqlite3 fingerprint)" == "$stopped_fingerprint" ]] || exit 1
[[ "$(workspace_snapshot "$PWD/state" mini.sqlite3)" == "$stopped_workspace" ]] || exit 1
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
docker compose up -d --no-build app
for i in $(seq 1 30);do
 if live_ok "$new" "$new_id" "$target" && live_mode_ok && workspace_guard "$PWD/state" mini.sqlite3 && combined_guard "$PWD/state" mini.sqlite3 new-schema;then
  stopped=0;echo "MINI_UPDATE_${target}_OK";exit 0
 fi
 sleep 2
done
echo 'Mini1C version/health failed';exit 1
