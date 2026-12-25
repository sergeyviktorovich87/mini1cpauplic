#!/usr/bin/env bash
# Clean public distribution: the public source has no private origin or secret.
# Use the explicit reviewed trust bridge, never enable a private token path.
set -Eeuo pipefail
echo 'MINI_PUBLIC_ACTIVATION_REQUIRED: use activate-public.sh with the independently reviewed installed source commit' >&2
exit 2
