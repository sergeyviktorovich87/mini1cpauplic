"""Run each approved feature's unmodified real HTTPS browser suite on one source tree.

Six independent disposable databases by default (three features × two engines).
Every runner's full UI and DB assertions, including importer overflow diagnostics,
remain enabled; no mocked browser fallback on launch/execution failure.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

p=argparse.ArgumentParser()
p.add_argument('--proof',type=Path,required=True)
p.add_argument('--browser',choices=('chromium','webkit'),action='append')
p.add_argument('--fixture-only',action='store_true',help='Only loopback HTTPS/DB fixture; not a browser pass.')
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
proof=a.proof.resolve()
proof.mkdir(parents=True,exist_ok=True)
engines=a.browser or (['chromium'] if a.fixture_only else ['chromium','webkit'])
if len(set(engines))!=len(engines):p.error('duplicate browser')
if len(engines)>1 and os.environ.get('MINI_BROWSER_PATH'):
    p.error('MINI_BROWSER_PATH is single-engine; run each engine separately or use Playwright default')
runners=(
    ('import','test_directory_import_runner.py'),
    ('contracts','test_contract_full_browser_runner.py'),
    ('constructor','test_constructor_full_runner.py'),
)
for engine in engines:
    for label,script in runners:
        dest=proof/engine/label
        dest.mkdir(parents=True,exist_ok=True)
        args=[sys.executable,str(root/'scripts'/script),'--browser',engine,'--proof',str(dest)]
        if a.fixture_only:args.append('--fixture-only')
        print('APPROVED_COMBINED_SUITE_START',engine,label,flush=True)
        subprocess.run(args,cwd=root,check=True)
        print('APPROVED_COMBINED_SUITE_OK',engine,label,flush=True)
print('APPROVED_COMBINED_FIXTURES_OK' if a.fixture_only else 'APPROVED_COMBINED_BROWSER_OK',','.join(engines),flush=True)
