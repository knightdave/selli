#!/bin/sh
# Usage: public-audit.sh [<commit>]
# Selli is a public repository: no file and no Selli commit message may describe the
# maintainer's machines. Fails when a tracked file at <commit> (default HEAD), or the
# message of a commit made after the Moshidon base, contains
#   - a home directory path (/home/<user>/, /Users/<user>/) or a Nix store path,
#   - a private or carrier-grade NAT IPv4 address (10/8, 172.16/12, 192.168/16,
#     100.64/10), an IPv6 unique local address (fdXX:) or a private DNS suffix
#     (.lan, .home.arpa, .ts.net),
#   - a private key block,
# or when a key or keystore file is tracked. Needs the full history (fetch-depth: 0).
set -eu
LC_ALL=C
export LC_ALL
die() { echo "::error::Public audit failed: $*" >&2; exit 1; }

commit=${1:-HEAD}
git rev-parse -q --verify "$commit^{commit}" >/dev/null || die "$commit is not a commit"
# The upstream commit Selli started from; older history is Moshidon's.
base=b6a4211af93e3ae0b5b4baca6acce30cec601f5c
git rev-parse -q --verify "$base^{commit}" >/dev/null || die "the Moshidon base $base is not here (fetch-depth: 0)"

pattern='/home/[a-z_][a-z0-9_.-]*/|/Users/[A-Za-z][A-Za-z0-9_.-]*/|/nix/store/[a-z0-9]{32}-'
pattern="$pattern"'|(^|[^0-9.])(10\.[0-9]{1,3}|192\.168|172\.(1[6-9]|2[0-9]|3[01])|100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7]))\.[0-9]{1,3}\.[0-9]{1,3}([^0-9.]|$)'
pattern="$pattern"'|(^|[^0-9a-z])fd[0-9a-f]{2}:[0-9a-f]{0,4}:|[a-z0-9]\.(lan|home\.arpa|ts\.net)([^A-Za-z0-9_.-]|$)'
pattern="$pattern"'|-----BEGIN [A-Z ]*PRIVATE KEY-----'
# This script and its test name the patterns, so they are the only files not searched.
status=0
files=$(git grep -l -I -E -e "$pattern" "$commit" -- . \
    ':(exclude)scripts/public-audit.sh' ':(exclude)scripts/test/release-scripts-test.sh' || true)
if [ -n "$files" ]; then
    printf '%s\n' "$files" | sed 's/^/::error::Environment detail in /' >&2
    status=1
fi
keys=$(git ls-tree -r --name-only "$commit" | grep -E '\.(jks|keystore|p12|pfx|pk8|pem|key)$' || true)
if [ -n "$keys" ]; then
    printf '%s\n' "$keys" | sed 's/^/::error::Key file tracked: /' >&2
    status=1
fi
for c in $(git rev-list "$base..$commit"); do
    if git log -1 --format=%B "$c" | grep -q -E -e "$pattern"; then
        echo "::error::Environment detail in the message of commit $c" >&2
        status=1
    fi
done
[ "$status" -eq 0 ] || die "see the errors above"
echo "Public audit passed for $(git rev-parse "$commit")."
