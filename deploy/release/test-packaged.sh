#!/usr/bin/env bash
# Run only against an extracted candidate on a disposable GitHub runner.
set -euo pipefail
export MINI_SECRET_KEY='synthetic-ci-only-secret-not-production-0123456789-abcdefghijk-lmnop'
export MINI_HOST=testserver MINI_PRODUCTION=0 PYTHONDONTWRITEBYTECODE=1
work=$(mktemp -d)
cleanup(){
 [[ -z "${pid:-}" ]] || kill "$pid" 2>/dev/null || true
 [[ -z "${pid:-}" ]] || wait "$pid" 2>/dev/null || true
 if [[ -n "${old_unprivileged_port:-}" ]];then
  sudo sysctl -w "net.ipv4.ip_unprivileged_port_start=$old_unprivileged_port" >/dev/null || true
 fi
 rm -rf "$work"
}
trap cleanup EXIT
export MINI_DB="$work/ci.sqlite3"
export MINI_TEST_DB="$work/test.sqlite3"
python -m pip check
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test ledger --noinput
command -v pdftotext >/dev/null || { echo "PDF acceptance requires poppler-utils" >&2; exit 1; }
mkdir -p data
for test in test_backup test_classic_geometry test_realization_geometry test_deploy_preflight test_import_cli test_pdf_render test_upgrade test_web_http test_lookup_proxy test_lookup_activation test_upd_footer_installer; do
 case "$test" in
  test_classic_geometry|test_realization_geometry|test_pdf_render) python "scripts/$test.py" "$work/$test" ;;
  *) python "scripts/$test.py" ;;
 esac
done
node scripts/test_web_client.cjs
node scripts/test_own_profile_feedback_client.cjs
node scripts/test_demo_header_client.cjs
node scripts/test_real_discard_client.cjs
node scripts/test_inn_lookup_ui.cjs
node scripts/test_appearance_state.cjs
node scripts/test_passkey_ui.cjs
node scripts/test_catalog_picker_ui.cjs
node scripts/test_workspace_ui.cjs
node scripts/test_updates_ui.cjs
node scripts/test_realization_signer_defaults_client.cjs
node scripts/test_rebuilt_statement_scope.cjs
node scripts/test_rebuilt_transfer_scope.cjs
node scripts/test_low_opacity_palette.cjs
python deploy/release/test_package_alpha35.py
# Exact prior package source is provisioned and digest-checked by the hosted job.
python scripts/test_combined_0024_0025_guard.py "$MINI_PREVIOUS_SOURCE"
python scripts/test_signer_defaults_upgrade.py "$MINI_PREVIOUS_SOURCE" .
python scripts/test_workspace_rollback_guard.py
python scripts/test_workspace_compatible_guard.py
python scripts/test_public_demo_fixture.py
python scripts/test_print_assets_rollback_guard.py
# Old-schema ORM fixtures use exact predecessor; current guards remain under test.
: "${MINI_PREVIOUS_SOURCE:?verified alpha34 predecessor source is required}"
python scripts/test_historical_vat_rollback_guard.py
python scripts/test_paper_rollback_guard.py
python scripts/test_illustrated_copy_guard.py
python scripts/test_paper_specimen.py "$work/test-paper-specimen"
python deploy/auto-update/tests/test_updater.py
python deploy/auto-update/tests/test_public_channel.py
# Real HTTPS browser fixture, independent DB per browser.
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -keyout "$work/key.pem" -out "$work/cert.pem" -subj /CN=localhost -addext subjectAltName=DNS:localhost >/dev/null 2>&1
for browser in chromium webkit; do
 for scenario in test_login_browser test_web_browser test_inn_lookup_browser test_inn_lookup_real_browser test_appearance_browser test_catalog_picker_browser test_settings_browser test_workspace_browser test_stamp_browser test_realization_browser test_journal_browser test_realization_copy_browser test_historical_vat_browser; do
 fixture=0; [[ "$scenario" != test_stamp_browser && "$scenario" != test_historical_vat_browser ]] || fixture=1
 realization_fixture=0; [[ "$scenario" != test_realization_browser && "$scenario" != test_journal_browser ]] || realization_fixture=1
 copy_fixture=0; [[ "$scenario" != test_realization_copy_browser ]] || copy_fixture=1
 lookup_fixture=0; [[ "$scenario" != test_inn_lookup_real_browser ]] || lookup_fixture=1
 MINI_COPY_FIXTURE="$copy_fixture" MINI_INN_FIXTURE="$lookup_fixture" MINI_REALIZATION_FIXTURE="$realization_fixture" MINI_STAMP_FIXTURE="$fixture" MINI_HOST=localhost MINI_DB="$work/browser-$browser-$scenario.sqlite3" python -u scripts/test_web_fixture.py "$work/cert.pem" "$work/key.pem" >"$work/fixture.log" 2>&1 &
 pid=$!
 for i in $(seq 1 50); do
  grep -qx TEST_READY "$work/fixture.log" && break
  kill -0 "$pid" || { cat "$work/fixture.log"; exit 1; }
  sleep 0.2
 done
 grep -qx TEST_READY "$work/fixture.log"
 MINI_TEST_BROWSER_DB="$work/browser-$browser-$scenario.sqlite3" MINI_BROWSER="$browser" node "scripts/$scenario.cjs"
 kill "$pid"; wait "$pid" || true; unset pid
 done
done
# Workspace browser acceptance uses a separate, mapped synthetic DB per engine.
for browser in chromium webkit;do
 MINI_HOST=localhost MINI_WORKSPACES_ENABLED=1 MINI_DB="$work/browser-workspace-$browser.sqlite3" python -u scripts/test_workspace_fixture.py "$work/cert.pem" "$work/key.pem" >"$work/fixture.log" 2>&1 &
 pid=$!
 for i in $(seq 1 50);do
  grep -qx TEST_READY "$work/fixture.log" && break
  kill -0 "$pid" || { cat "$work/fixture.log";exit 1; }
  sleep .2
 done
 grep -qx TEST_READY "$work/fixture.log"
 MINI_BROWSER="$browser" node scripts/test_workspace_real_browser.cjs
 kill "$pid";wait "$pid" || true;unset pid
done
# WebAuthn requires the exact configured HTTPS origin. A virtual platform
# authenticator in real Chromium validates enrollment and sign-in end to end.
# Only this disposable hosted runner may change its low-port binding threshold.
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]]
# Test the exact bind address. An unrelated runner listener on 127.0.0.2
# does not occupy 127.0.0.1. Never stop or reconfigure that listener.
loopback_free() { sudo python3 -c 'import socket; s=socket.socket(socket.AF_INET,socket.SOCK_STREAM); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1); s.bind(("127.0.0.1",443)); s.listen(1); s.close()' 2>/dev/null; }
for i in $(seq 1 30);do
 loopback_free && break
 sleep 1
done
if ! loopback_free;then
 sudo ss -H -ltnp 'sport = :443' >&2
 echo MINI_PASSKEY_TEST_PORT_OCCUPIED >&2; exit 1
fi
old_unprivileged_port=$(sysctl -n net.ipv4.ip_unprivileged_port_start)
sudo sysctl -w net.ipv4.ip_unprivileged_port_start=0 >/dev/null
MINI_HOST=localhost MINI_TEST_HTTPS_PORT=443 MINI_DB="$work/browser-passkey.sqlite3" python -u scripts/test_web_fixture.py "$work/cert.pem" "$work/key.pem" >"$work/fixture.log" 2>&1 &
pid=$!
for i in $(seq 1 50);do
 grep -qx TEST_READY "$work/fixture.log" && break
 kill -0 "$pid" || { cat "$work/fixture.log";exit 1; }
 sleep .2
done
grep -qx TEST_READY "$work/fixture.log"
node scripts/test_passkey_browser.cjs
kill "$pid";wait "$pid" || true;unset pid
sudo sysctl -w "net.ipv4.ip_unprivileged_port_start=$old_unprivileged_port" >/dev/null
unset old_unprivileged_port
# Run the real rollout as a separate dedicated step on the same hosted runner.
# This stage tests the exact unpacked archive, not the live install.
# Regression: unquoted YAML comma syntax split tmpfs into five mount paths.
MINI_LOOKUP_IMAGE=mini1c-lookup:synthetic LOOKUP_BIND_IP=172.31.240.4 LOOKUP_APP_IP=172.31.240.3 \
 docker compose -p mini1c-lookup-synthetic -f deploy/lookup/compose.lookup.yaml config --format json | \
 python -c 'import json,sys; p=json.load(sys.stdin)["services"]["proxy"]; assert p["tmpfs"]==["/tmp:rw,noexec,nosuid,nodev,size=8m"]; print("MINI_LOOKUP_COMPOSE_TMPFS_OK")'
echo MINI_PACKAGED_BACKEND_PWA_OK
