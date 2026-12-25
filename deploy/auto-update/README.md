# Mini1C public updater

The clean distribution uses only the independently reviewed public GitHub
attestation channel, with a root-owned explicit trust bridge and immutable
build-time origin/owner IDs. It never uses the previous private repository as a
fallback or downloads from a user-configurable URL.

See [PUBLIC-CHANNEL.md](PUBLIC-CHANNEL.md) for the initial verified manual
transition, official GitHub CLI requirements, root activation, nightly and
manual Settings operation, stable release gating, signature/provenance checks,
and migration/backup/rollback protection. The previous privately distributed
updater and its root backup remain separate from this clean source.

Local regression suites:
- `PYTHONDONTWRITEBYTECODE=1 python3 tests/test_updater.py` (legacy signed
  mechanism tested using synthetic fixtures only; disabled for actual public
  runtime).
- `PYTHONDONTWRITEBYTECODE=1 python3 tests/test_public_channel.py`.

Actual public cryptographic attestation, fresh trust root retrieval, root-mode
activation, exact Docker rollback and independent release review must succeed
before reporting production readiness.
