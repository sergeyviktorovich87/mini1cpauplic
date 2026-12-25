# Public attestation channel, separate owner-approved trust bridge

Draft: no repository visibility or production settings changed by this work.
The existing historical repository remains private. This mode is for a new
clean public GitHub repository with no copied private history, audited source
and a separately reviewed pinned identity. Do not accept arbitrary repository
names/config from the application. Public origin is pinned in reviewed source; no private repository endpoint is
compiled into this clean public distribution. A future origin change requires
a separately reviewed source bridge.

## Trust model

Public channel pins exact reviewed build-time origin
`sergeyviktorovich87/mini1cpauplic`, repository ID 1511372361,
owner ID 53120168, main, and the exact fixed
`sergeyviktorovich87/mini1cpauplic/.github/workflows/mini1c-public-release.yml`.
The previous private origin is deliberately absent from the clean export.
Its old updater remains in the previous private release and root-private host
backup only; the public build refuses any implicit private channel.
GitHub Actions identity and owner-controlled protected main/release-approved
refs are the trust boundary, rather than mutable tags. Enable 2FA and protect main
against force push/delete and unreviewed workflows; do not grant external
collaborators uncontrolled write access. Public visibility alone does not
make builds trusted or confer any approval to publish code/history.

Only a published, promoted non-prerelease GitHub Release is eligible (the
application version may still contain the numbered alpha suffix). The immediate
next alpha in the same version series must exist; never skip, downgrade, or
jump series. Tag and `release-approved/<version>` must identify the exact
source SHA, first parent must be the current root-pinned installed source SHA,
and candidate commit must be in main history. Repository/release graph is
rechecked before application. Candidate assets:

- `Mini-1C-v<version>-pilot.zip`
- same + `.sha256`
- same + `.intoto.jsonl`

The SHA256 must match the ZIP. GitHub CLI performs real Sigstore validation,
pins the exact repo and signer workflow, source ref refs/heads/main, tag's exact
source digest, SLSA provenance predicate, and denies self-hosted runners.
Current trusted roots are obtained separately via official GH CLI (TUF roots),
not from release assets. Verified certificate repository ID is checked, so a
repository renamed/deleted and replaced by another using its old name cannot
pass based on name alone. No GitHub secret or PAT is passed to the public
network/attestation path. Temporary GH config is isolated from root's normal
gh config. The updater does not execute package content before verification.

[Official GH CLI verification flags](https://cli.github.com/manual/gh_attestation_verify)
and [repository identity note for bundle verification](https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/verify-attestations-offline).

The public mode retains prior strict inner manifest, signed release-change
notes, check-request ID binding, expiry, exact checksum/source identity, one
transition per invocation, durable failure latch, root-only lock and directory
verification, exact migration set/hash vs running image-labeled manifest,
existing installer backup/rollback and no automatic schema migrations. The
root-pinned public anchor advances only after successful healthy exact version
installation. If manually installing a reviewed later release, explicit
re-anchor is required; no silent trust-mode switching or migration approval.

## One-time owner bridge

1. Confirm new clean repository privacy audit, actual public visibility and
   protected main/promotion workflow. Use a distinct next-version clean
   bootstrap package, preserving same schema and data. Its reviewed installer
   must accept the exact historical private installed image and runtime
   manifest, validate migration inventory, backup and rollback, then install
   the sanitized clean source. The clean source runtime may differ, so never
   claim it equals the private release. Test this exact clean package against
   the exact private predecessor in a private disposable stand; do not pass
   private repository credentials into public CI. The old Ed25519 host cannot
   trust a public attestation without the explicit root bridge.
2. Install a **current official** GitHub CLI package if needed. No user login,
   Termux, signing private key or GitHub token is required for public mode.
   See [official Linux package instructions](https://github.com/cli/cli/blob/trunk/docs/install_linux.md).
   Ubuntu's stale gh package may not support attestation verification. The
   transition checks required flags and refuses if missing. Never execute an
   arbitrary downloaded shell script or replace key material to bypass.
3. Root, from the exact reviewed installed package, run:

```text
sudo bash /opt/mini1c/releases/<installed-version>/deploy/auto-update/activate-public.sh <exact-reviewed-installed-source-commit>
```

The actual version/commit must be supplied by the release reviewer after
checking health and the installed image. This is format only, not a command
with valid parameters. The bridge verifies the exact installed manifest against
the running image label and GitHub source manifest (runtime excluding .github),
public repo/owner IDs, main history and GH CLI support. It refuses to interrupt
a running installer; preserves private keys/token/config and state; disables
timers while transitioning; writes root-private public channel marker and state
anchor under existing updater lock, re-enables timers only after success.
An interruption leaves the public mode fail-closed, not a fallback to Ed25519.
Keep old configuration securely; after transition no private read token is
used. No schema or business data is touched by the trust bridge.

Expected: `MINI1C_PUBLIC_AUTO_UPDATE_READY`; check
`sudo systemctl list-timers mini1c-update.timer mini1c-update-request.timer --no-pager`.
A release not yet promoted or missing attestation must never be shown as
available. Nightly installation and manual Settings controls use the same
verified path. The current bootstrap itself need not have an attestation:
it is installed once by separately verified manual bridge. Later releases
must have exact promoted, attested immediate predecessor sequence.

## Tests and verification boundary

`PYTHONDONTWRITEBYTECODE=1 python3 tests/test_public_channel.py`: 11 local
synthetic policy tests (stable-only, sequence, matching check/source/digest,
attestation rejection, schema guard, exact numeric repo/owner, tag/approval/main/
predecessor, attestation verified result identity, fixed GH command, exact
bootstrap and no fallback).
`python3 tests/test_updater.py`: 37 passed; root-only UID fixture skipped on
local nonroot executor. `bash -n activate-public.sh`: passed.

Synthetic tests do not establish cryptographic attestation trust. Required
before publication: real public GitHub-hosted run, exact candidate signed
attestation, official current CLI verifies anonymously with fresh TUF roots
and verifies source repository ID; induced wrong workflow/source/ref/repo/
digest rejected; exact Docker update, schema/backup/rollbacks/duplicate mailbox
and mode bridge tested on disposable runner. No actual production configuration
or release was changed.
