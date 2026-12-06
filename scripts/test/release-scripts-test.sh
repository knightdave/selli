#!/usr/bin/env bash
# Tests for version.sh, check-release-ref.sh and public-audit.sh against throwaway
# Git repositories. Needs only git and a POSIX shell.
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
# CI removes the throwaway files; a local run keeps them for inspection.
if [ "${CI:-}" = true ]; then trap 'rm -rf -- "$tmp"' EXIT; else echo "test files kept in $tmp"; fi
failures=0
pass() { echo "ok - $1"; }
fail() { echo "FAIL - $1"; failures=$((failures + 1)); }
expect_ok() { local name=$1; shift; if "$@" >"$tmp/out" 2>"$tmp/err"; then pass "$name"; else fail "$name: $(cat "$tmp/err")"; fi; }
# expect_fail <name> <message pattern> <command...>: the command must fail with that message.
expect_fail() {
    local name=$1 pattern=$2; shift 2
    if "$@" >"$tmp/out" 2>"$tmp/err"; then fail "$name (accepted)"
    elif grep -q -E -e "$pattern" "$tmp/err"; then pass "$name"
    else fail "$name: wrong failure: $(cat "$tmp/err")"; fi
}
in_dir() { local dir=$1; shift; (cd "$dir" && "$@"); }
expect_out() { local name=$1 want=$2; shift 2; if "$@" >"$tmp/out" 2>"$tmp/err" && [ "$(cat "$tmp/out")" = "$want" ]; then pass "$name"; else fail "$name: got '$(cat "$tmp/out")' $(cat "$tmp/err")"; fi; }

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.invalid
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

repo=$tmp/repo
git init -q -b main "$repo"
cd "$repo"
commit() { echo "$1" > file; git add file; git commit -q -m "$1"; git rev-parse HEAD; }
# c0 stands for the Moshidon commit Selli started from; its v tags are upstream's.
c0=$(commit base)
export SELLI_UPSTREAM_BASE=$c0
git tag v9.9.9 "$c0"
c1=$(commit one)
c2=$(commit two)
git update-ref refs/remotes/origin/main "$c2"

# version.sh
expect_out "main without Selli v tags is 3.0.0-pre.N (upstream v tags ignored)" \
    "$(printf 'SELLI_CHANNEL=pre\nSELLI_RELEASE_TAG=v3.0.0-pre.7\nSELLI_VERSION_NAME=3.0.0-pre.7\nSELLI_VERSION_CODE=11008')" \
    "$here/version.sh" refs/heads/main 7
git tag v1.2.3 "$c1"
git tag v1.10.0-rc "$c1"
git tag -a -m old v1.2.9 "$c1"
git tag v7.0.0-pre.3 "$c1"
expect_out "main takes the patch after the highest reachable vX.Y.Z" \
    "$(printf 'SELLI_CHANNEL=pre\nSELLI_RELEASE_TAG=v1.2.10-pre.12\nSELLI_VERSION_NAME=1.2.10-pre.12\nSELLI_VERSION_CODE=11013')" \
    "$here/version.sh" refs/heads/main 12
git checkout -q -b side "$c1"
c3=$(commit side)
git tag v9.0.0 "$c3"
git checkout -q main
expect_out "an unreachable tag is ignored" \
    "$(printf 'SELLI_CHANNEL=pre\nSELLI_RELEASE_TAG=v1.2.10-pre.13\nSELLI_VERSION_NAME=1.2.10-pre.13\nSELLI_VERSION_CODE=11014')" \
    "$here/version.sh" refs/heads/main 13
expect_out "a tag run takes its name from the tag" \
    "$(printf 'SELLI_CHANNEL=stable\nSELLI_RELEASE_TAG=v2.0.1\nSELLI_VERSION_NAME=2.0.1\nSELLI_VERSION_CODE=11021')" \
    "$here/version.sh" refs/tags/v2.0.1 20
expect_fail "a padded run number is refused" 'No release version' "$here/version.sh" refs/heads/main 07
expect_fail "a zero run number is refused" 'No release version' "$here/version.sh" refs/heads/main 0
expect_fail "a malformed tag is refused" 'No release version' "$here/version.sh" refs/tags/v1.2 3
expect_fail "a leading zero in a tag is refused" 'No release version' "$here/version.sh" refs/tags/v1.02.3 3
expect_fail "another branch is refused" 'No release version' "$here/version.sh" refs/heads/side 3
git clone -q --depth 1 "file://$repo" "$tmp/shallow"
expect_fail "a shallow checkout is refused" 'shallow' in_dir "$tmp/shallow" "$here/version.sh" refs/heads/main 3

# check-release-ref.sh
expect_ok "main head is accepted" "$here/check-release-ref.sh" refs/heads/main "$c2"
expect_ok "an older main commit is accepted" "$here/check-release-ref.sh" refs/heads/main "$c1"
expect_fail "a commit outside main is refused for main" 'Release ref refused' "$here/check-release-ref.sh" refs/heads/main "$c3"
expect_ok "a lightweight tag on main is accepted" "$here/check-release-ref.sh" refs/tags/v1.2.3 "$c1"
expect_ok "an annotated tag on main is accepted" "$here/check-release-ref.sh" refs/tags/v1.2.9 "$c1"
expect_fail "a tag outside main is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/tags/v9.0.0 "$c3"
expect_fail "a tag on another commit is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/tags/v1.2.3 "$c2"
expect_fail "a non-release tag name is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/tags/v1.10.0-rc "$c1"
expect_fail "a pre-release tag is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/tags/v7.0.0-pre.3 "$c1"
expect_fail "a missing tag is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/tags/v3.0.0 "$c2"
expect_fail "another branch is refused" 'Release ref refused' "$here/check-release-ref.sh" refs/heads/side "$c3"
expect_fail "an upstream tag on Moshidon's history is refused" "on Moshidon's history" "$here/check-release-ref.sh" refs/tags/v9.9.9 "$c0"

# public-audit.sh: the Moshidon base must exist, so the audit runs in a copy of this repository.
audit=$tmp/audit
git clone -q --no-local "$here/.." "$audit"
cd "$audit"
git checkout -q -b audit-test
expect_ok "the repository itself passes the audit" "$here/public-audit.sh" HEAD
for bad in 'see /home/someone/project' 'path /Users/someone/x' '/nix/store/0123456789abcdefghijklmnopqrstuv-pkg' \
    'host 192.168.1.20 here' 'net 10.1.2.3:22' 'peer 172.20.0.5' 'vpn 100.101.2.3' 'ula fd12:3456::1' \
    'box.lan' 'nas.home.arpa:8080' 'node.tail1234.ts.net' '-----BEGIN OPENSSH PRIVATE KEY-----'; do
    git checkout -q audit-test
    git checkout -q -b "bad-$RANDOM"
    printf '%s\n' "$bad" > docs-test.txt
    git add docs-test.txt
    git commit -q -m "add test file"
    expect_fail "a file with '$bad' fails the audit" 'Environment detail in HEAD:docs-test.txt' "$here/public-audit.sh" HEAD
done
git checkout -q audit-test
git checkout -q -b bad-message
git commit -q --allow-empty -m "built on /home/someone/src"
expect_fail "a commit message with a home path fails the audit" 'in the message of commit' "$here/public-audit.sh" HEAD
git checkout -q audit-test
git checkout -q -b bad-key
echo x > release.p12
git add -f release.p12
git commit -q -m "add key"
expect_fail "a tracked keystore fails the audit" 'Key file tracked: release.p12' "$here/public-audit.sh" HEAD
git checkout -q audit-test
git checkout -q -b fine
printf 'version 10.1.2, 1.10.0.1 and 100.200.1.1 are not private, nor org.jsoup.internal or plan.lan_x\n' > docs-test.txt
git add docs-test.txt
git commit -q -m "add version numbers"
expect_ok "version numbers pass the audit" "$here/public-audit.sh" HEAD

if [ "$failures" -ne 0 ]; then
    echo "$failures test(s) failed"
    exit 1
fi
echo "all release script tests passed"
