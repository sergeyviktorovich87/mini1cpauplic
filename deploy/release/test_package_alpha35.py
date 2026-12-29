"""Synthetic package gate regression against the exact alpha35 source files."""
import importlib.util
from pathlib import Path
base=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('mini_package_checks',base/'deploy/release/package.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
files={f.relative_to(base).as_posix():(f.read_bytes(),'100755' if f.stat().st_mode&0o100 else '100644') for top in p.DIRS for f in (base/top).rglob('*') if f.is_file() and not p.BAD.search(f.relative_to(base).as_posix())}
for f in p.TOP:
    full=base/f
    if full.is_file():files[f]=(full.read_bytes(),'100755' if full.stat().st_mode&0o100 else '100644')
v='0.1.1-alpha35';p.verify_version(files,v)
required=('scripts/combined_documents_rollback_guard.py','scripts/historical_vat_rollback_guard.py','scripts/paper_rollback_guard.py','scripts/illustrated_copy_guard.py','scripts/upd_footer_guard.py','ledger/migrations/0022_realization_illustrated_copy.py','ledger/migrations/0023_upd_footer_template.py','ledger/migrations/0024_invoice_line_classification.py','ledger/migrations/0025_realization_signer_defaults.py','scripts/combined_0024_0025_graph_guard.py','scripts/test_realization_signer_defaults_client.cjs','scripts/test_rebuilt_statement_scope.cjs','scripts/test_rebuilt_transfer_scope.cjs','scripts/test_low_opacity_palette.cjs','scripts/historical_fixture_source.py','scripts/test_historical_vat_rollback_guard.py','scripts/test_paper_rollback_guard.py','scripts/test_illustrated_copy_guard.py')
for name in required:
    try:p.verify_version({k:entry for k,entry in files.items() if k!=name},v)
    except ValueError:pass
    else:raise AssertionError('missing requirement accepted: '+name)
for name in ('ledger/migrations/0024_invoice_line_classification.py','ledger/migrations/0025_realization_signer_defaults.py'):
    changed=dict(files);raw,mode=changed[name];changed[name]=(raw+b'\n# changed\n',mode)
    try:p.verify_version(changed,v)
    except ValueError as exc:assert 'migration bytes differ' in str(exc)
    else:raise AssertionError('modified migration accepted')
extra=dict(files);extra['ledger/migrations/0026_unreviewed.py']=(b'# extra','100644')
try:p.verify_version(extra,v)
except ValueError as exc:assert 'migration set' in str(exc)
else:raise AssertionError('unreviewed migration accepted')
print('MINI_ALPHA35_PACKAGE_GATES_OK')
