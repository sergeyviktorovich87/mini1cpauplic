# Explicit reviewed alpha20 → alpha21 migration transaction (draft)

The public nightly and Settings update paths continue to prohibit every
migration-file change. This dedicated root-only path accepts only the exact
alpha21 release, independently reviewed source commit and approved runtime
manifest SHA256. The only permitted difference in migration files is
`ledger/migrations/0022_party_registry_details.py`; all prior migration path
bytes must remain identical. No generic migration flag is accepted from a web
request. The existing alpha21 installer independently validates schema, trial
copy, exact image, data/graph guards, durable backup, and rollback.

## One-time runtime bridge from installed alpha20

After alpha20 is healthy and its **public updater has actually been activated**,
and only after alpha21 is stable-promoted and independently verified, the
reviewer supplies the exact source SHA, runtime manifest SHA256 and SHA256 of
the reviewed `bootstrap-reviewed-migration.py` helper. Download that helper
from the exact reviewed public commit (never latest), verify its independently
provided SHA256 before execution. The format is:

```text
curl -fsS --proto '=https' --proto-redir '=https' --max-redirs 2 --max-time 60 'https://raw.githubusercontent.com/sergeyviktorovich87/mini1cpauplic/<REVIEWED_SHA>/deploy/auto-update/bootstrap-reviewed-migration.py' -o /tmp/mini21-reviewed-migration.py
printf '%s  %s\n' '<VERIFIED_HELPER_SHA256>' '/tmp/mini21-reviewed-migration.py' | sha256sum --strict -c -
sudo python3 /tmp/mini21-reviewed-migration.py 0.1.1-alpha21 '<REVIEWED_SHA>' '<APPROVED_RUNTIME_MANIFEST_SHA256>'
```

This is an explanatory template, not a command with valid review inputs.
Use a private unique root temp directory in the actual final command to avoid
an unrelated file or untrusted symlink under /tmp.

The helper uses the **already installed root-owned trusted alpha20 updater** to
verify the promoted package's signature, immutable public repo/owner ID, tag,
first-parent, approved promotion ref, main ancestry and archive hash. It also
checks exact installed public alpha20 manifest and schema migration bytes.
Only then does it atomically stage the new updater runtime from the attested
package. The old updater backup remains root-private. It does not update
business data itself. The explicit new root transaction then runs; lock
contention is a nonzero failure, never mistaken for successful activation.

## Explicit transaction and recovery

The installed root updater command is:

```text
sudo python3 /usr/local/lib/mini1c-update/updater.py --apply-reviewed-migration 0.1.1-alpha21 '<REVIEWED_SHA>' '<APPROVED_RUNTIME_MANIFEST_SHA256>'
```

The root supervisor holds the updater lock and passes exactly that inherited
open-file-description lock to the installer, which checks inode ownership and
the root-private transaction journal before taking its deploy lock. The
transaction re-verifies exact promoted GitHub provenance, package manifest,
old installed public commit manifest, running healthy alpha20 image ID and
applied ledger migration inventory. It records pending approval (old anchor,
target/source/archive/runtime hashes, old image and previous timer activity)
durably **before** stopping only the two updater timers and entering the
installer. The automatic path and generic re-anchor refuse to continue while
this journal remains. It never restores a database over live data.

Success requires exact target running healthy image and installed manifest,
HTTPS health 0.1.1-alpha21, and applied ledger history equal to old + 0022.
Only then is the public anchor atomically promoted; a receipt preserves prior
timer activity and the exact approval. Only previously active timers resume.
Expected marker: `MINI1C_REVIEWED_MIGRATION_OK 0.1.1-alpha21`.

If interrupted or failed, keep old image, data, backups, journal, and approved
release files. Inspect the error/root journal/health. Do not retry by deleting
the journal, modifying .env, running generic activate-public, or forcing a
different package. There is a dedicated **same-approval** recovery:

```text
sudo python3 /usr/local/lib/mini1c-update/updater.py --recover-reviewed-migration 0.1.1-alpha21 '<SAME_REVIEWED_SHA>' '<SAME_APPROVED_RUNTIME_MANIFEST_SHA256>'
```

It re-verifies the same approved archive digest, attestation, graph, old
retained image/manifest and migration scope. If healthy original alpha20 is
still running, both exact original schema and verified compatible additive
0022 are allowed only as the already-journaled recovery; the existing
installer rehearses/backs up again. If alpha21 appears healthy but anchor
promotion was interrupted, recovery runs the exact installer's idempotent
no-op and readback gates before promoting. If anchor was promoted and only
timer resume was interrupted, recovery verifies exact target and resumes only
the recorded timers without rerunning the installer. If actual app/image or
schema cannot be witnessed, it stops without touching database/anchor.

Generic `--activate-public` is now limited to same existing public anchor
repair or initial clean bootstrap. It cannot re-anchor a new application
version. Raw direct installer after public state exists is also refused;
the explicit audited transaction is necessary.

## Required verification

Local synthetic transaction tests:
`PYTHONDONTWRITEBYTECODE=1 python3 deploy/auto-update/tests/test_reviewed_migration.py`
(9/9), previous public tests (14/14) and old mechanism regression (37 passed,
one root-only local skip). Python syntax and shell syntax checked.

Still required: exact signed public GitHub artifact, official CLI real
attestation, exact runtime manifest/predecessor pins; independent review;
disposable real Docker activation and 0022 trial/backup/rollbacks including
compatible old schema recovery, already-applied 0022 exact retry, interrupted
after install before anchor promotion, and inherited lock test with actual
root ownership. Do not report production ready until gates pass.
