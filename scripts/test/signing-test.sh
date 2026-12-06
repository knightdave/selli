#!/usr/bin/env bash
# Usage: signing-test.sh <build-tools dir> <unsigned release apk> <debug apk>
# Checks the signing guards without any secret:
#   - check-signing-cert.sh refuses an APK signed by another key (the debug key),
#     accepts it when its certificate is the pinned one, and refuses a malformed
#     pin file;
#   - sign-apk.sh, given a throwaway key, refuses to write an output APK.
# Needs keytool (JDK) and the Android build-tools.
set -euo pipefail
[ $# -eq 3 ] || { echo "usage: signing-test.sh <build-tools dir> <unsigned release apk> <debug apk>" >&2; exit 2; }
tools=$1 unsigned=$2 debug=$3
here=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
# CI removes the throwaway files; a local run keeps them for inspection.
if [ "${CI:-}" = true ]; then trap 'rm -rf -- "$tmp"' EXIT; else echo "test files kept in $tmp"; fi
failures=0
pass() { echo "ok - $1"; }
fail() { echo "FAIL - $1"; failures=$((failures + 1)); }

if "$here/check-signing-cert.sh" "$tools/apksigner" "$debug" 2>"$tmp/err"; then
    fail "the debug-signed APK passes the certificate check"
elif grep -q 'is signed by' "$tmp/err"; then
    pass "the debug-signed APK is refused by the certificate check"
else
    fail "the debug-signed APK is refused for another reason: $(cat "$tmp/err")"
fi

debug_digest=$("$tools/apksigner" verify --print-certs "$debug" 2>/dev/null | sed -n 's/^Signer #1 certificate SHA-256 digest: //p')
printf '%s\n' "$debug_digest" > "$tmp/debug-pin"
if "$here/check-signing-cert.sh" "$tools/apksigner" "$debug" "$tmp/debug-pin" >"$tmp/log" 2>&1; then
    pass "an APK signed by the pinned certificate passes the certificate check"
else
    fail "an APK signed by the pinned certificate is refused: $(cat "$tmp/log")"
fi

printf 'not a digest\n' > "$tmp/bad-pin"
if "$here/check-signing-cert.sh" "$tools/apksigner" "$debug" "$tmp/bad-pin" 2>"$tmp/err"; then
    fail "a malformed pin file is accepted"
elif grep -q 'must be exactly one line' "$tmp/err"; then
    pass "a malformed pin file is refused"
else
    fail "a malformed pin file is refused for another reason: $(cat "$tmp/err")"
fi

mkdir -m 700 "$tmp/keys" "$tmp/out"
printf '%s' 'throwaway-password' > "$tmp/keys/keystore.pass"
keytool -genkeypair -noprompt -keystore "$tmp/keys/selli-release.p12" -storetype PKCS12 \
    -storepass:file "$tmp/keys/keystore.pass" -alias selli-release -keyalg RSA -keysize 2048 \
    -validity 1 -dname 'CN=Throwaway' >/dev/null 2>&1
if SELLI_SIGNING_DIR="$tmp/keys" "$here/sign-apk.sh" "$tools" "$unsigned" "$tmp/out/selli.apk" >"$tmp/log" 2>&1; then
    fail "sign-apk.sh accepts a key other than the Selli key"
elif [ -e "$tmp/out/selli.apk" ]; then
    fail "sign-apk.sh left an APK signed by another key"
elif ! grep -q 'is signed by' "$tmp/log"; then
    fail "sign-apk.sh failed for another reason: $(cat "$tmp/log")"
elif [ -n "$(ls -A "$tmp/out")" ]; then
    fail "sign-apk.sh left files behind: $(ls -A "$tmp/out")"
else
    pass "sign-apk.sh refuses a key other than the Selli key and writes nothing"
fi

if [ "$failures" -ne 0 ]; then
    echo "$failures test(s) failed"
    exit 1
fi
echo "all signing tests passed"
