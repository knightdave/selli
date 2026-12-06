#!/bin/sh
# Usage: check-signing-cert.sh <apksigner> <apk> [<digest file>]
# Exits non-zero unless the APK verifies with exactly one signer whose certificate
# SHA-256 equals the pinned digest (default: release/signing-cert.sha256 next to this
# script). A mismatch is a stop for the owner, never a reason to change the pin.
set -eu
LC_ALL=C
export LC_ALL
die() { echo "::error::Signing certificate check failed: $*" >&2; exit 1; }

[ $# -eq 2 ] || [ $# -eq 3 ] || die "usage: check-signing-cert.sh <apksigner> <apk> [<digest file>]"
pin=${3:-$(dirname "$0")/../release/signing-cert.sha256}
want=$(head -c 64 "$pin") || die "cannot read $pin"
if ! printf '%s\n' "$want" | grep -Eqx '[0-9a-f]{64}' || ! printf '%s\n' "$want" | cmp -s - "$pin"; then
    die "$pin must be exactly one line of 64 lower-case hex digits"
fi
out=$("$1" verify -v --print-certs "$2" 2>/dev/null) || die "apksigner verify failed for $2"
[ "$(printf '%s\n' "$out" | sed -n 's/^Number of signers: //p')" = 1 ] || die "$2 must have exactly one signer"
digests=$(printf '%s\n' "$out" | sed -n 's/^.*certificate SHA-256 digest: //p' | sort -u)
[ "$digests" = "$want" ] || die "$2 is signed by '$digests', expected $want"
echo "Signing certificate of $2 matches the pinned Selli certificate."
