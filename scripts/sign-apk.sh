#!/usr/bin/env bash
# Usage: sign-apk.sh <apksigner dir> <unsigned.apk> <out.apk>
# Signs the release APK with the Selli release key. CI runs it in the release job
# only; there is no local signing key.
#
# SELLI_SIGNING_DIR names a private directory that holds
#   selli-release.p12  PKCS12 keystore (key alias from SELLI_KEY_ALIAS, default selli-release)
#   keystore.pass      the keystore password on its first line
# The password reaches apksigner as a file reference only, so it never appears on a
# command line or in the output. The result must carry the pinned certificate of
# release/signing-cert.sha256, otherwise no output file is written.
set -euo pipefail

[ $# -eq 3 ] || { echo "usage: sign-apk.sh <apksigner dir> <unsigned.apk> <out.apk>" >&2; exit 2; }
tools=$1 in_apk=$2 out_apk=$3
: "${SELLI_SIGNING_DIR:?set SELLI_SIGNING_DIR to the private directory with the Selli release key}"
keystore="$SELLI_SIGNING_DIR/selli-release.p12"
password_file="$SELLI_SIGNING_DIR/keystore.pass"
key_alias=${SELLI_KEY_ALIAS:-selli-release}
here=$(cd "$(dirname "$0")" && pwd)

for f in "$keystore" "$password_file" "$in_apk"; do
	[ -f "$f" ] || { echo "::error::missing file: $f" >&2; exit 1; }
done

work_dir=$(mktemp -d "$(dirname "$out_apk")/.sign.XXXXXX")
trap 'rm -f "$work_dir/aligned.apk" "$work_dir/signed.apk"; rmdir "$work_dir"' EXIT

"$tools/zipalign" -p -f 4 "$in_apk" "$work_dir/aligned.apk"
"$tools/apksigner" sign \
	--ks "$keystore" --ks-type PKCS12 --ks-key-alias "$key_alias" \
	--ks-pass "file:$password_file" \
	--v4-signing-enabled false \
	--out "$work_dir/signed.apk" "$work_dir/aligned.apk"
"$here/check-signing-cert.sh" "$tools/apksigner" "$work_dir/signed.apk"

mv -f "$work_dir/signed.apk" "$out_apk"
echo "Signed $out_apk"
