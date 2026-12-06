#!/usr/bin/env bash
# Sign the unsigned Selli release APK with the dedicated Selli release key.
#
# Usage (from the repository root, inside `nix develop` or with Android
# build-tools on PATH):
#   SELLI_SIGNING_DIR=/path/to/private/selli-signing tools/sign-selli-apk.sh [unsigned.apk] [out.apk]
#
# SELLI_SIGNING_DIR is a private directory outside the repository that holds:
#   selli-release.p12  PKCS12 keystore with the key alias "selli-release"
#   keystore.pass      the keystore password on its first line
# The password is passed to apksigner as a file reference, so it never appears
# on the command line, in the environment or in the output.
#
# The script refuses to produce an APK whose signing certificate differs from
# the pinned Selli certificate below, so every release keeps the same signer
# and Obtainium can upgrade it in place.
set -euo pipefail

expected_cert_sha256="52a509a204ba4fb33821661a74336cee8ad71759085ecc89ce106b7dd3785cba"
key_alias="selli-release"

: "${SELLI_SIGNING_DIR:?set SELLI_SIGNING_DIR to the private directory with the Selli release key}"
keystore="$SELLI_SIGNING_DIR/selli-release.p12"
password_file="$SELLI_SIGNING_DIR/keystore.pass"
in_apk="${1:-mastodon/build/outputs/apk/release/selli-release-unsigned.apk}"
out_apk="${2:-mastodon/build/outputs/apk/release/selli.apk}"

tools_prefix="${SELLI_BUILD_TOOLS:+$SELLI_BUILD_TOOLS/}"
zipalign="${tools_prefix}zipalign"
apksigner="${tools_prefix}apksigner"

for f in "$keystore" "$password_file" "$in_apk"; do
	if [ ! -f "$f" ]; then
		echo "error: missing file: $f" >&2
		exit 1
	fi
done

work_dir="$(mktemp -d "$(dirname "$out_apk")/.sign.XXXXXX")"
trap 'rm -f "$work_dir/aligned.apk" "$work_dir/signed.apk"; rmdir "$work_dir"' EXIT

"$zipalign" -p -f 4 "$in_apk" "$work_dir/aligned.apk"
"$apksigner" sign \
	--ks "$keystore" --ks-type PKCS12 --ks-key-alias "$key_alias" \
	--ks-pass "file:$password_file" \
	--v4-signing-enabled false \
	--out "$work_dir/signed.apk" "$work_dir/aligned.apk"

"$apksigner" verify "$work_dir/signed.apk"
actual_cert_sha256="$("$apksigner" verify --print-certs "$work_dir/signed.apk" \
	| sed -n 's/^Signer #1 certificate SHA-256 digest: //p')"
if [ "$actual_cert_sha256" != "$expected_cert_sha256" ]; then
	echo "error: signing certificate is $actual_cert_sha256, expected $expected_cert_sha256" >&2
	exit 1
fi

mv -f "$work_dir/signed.apk" "$out_apk"
echo "signed: $out_apk"
echo "certificate SHA-256: $actual_cert_sha256"
sha256sum "$out_apk"
