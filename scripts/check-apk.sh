#!/bin/sh
# Usage: check-apk.sh <aapt2> <apk> <release|debug> [<versionCode> <versionName>]
# Checks the identity of a built Selli APK:
#   - package pl.rycerz.selli (debug: pl.rycerz.selli.debug) and, when given, the
#     expected versionCode and versionName;
#   - the OAuth callback scheme selli-android-auth (debug: selli-android-debug-auth);
#   - no REQUEST_INSTALL_PACKAGES permission and no self-update provider, because
#     Selli is updated through Obtainium only;
#   - no upstream release feed in the code.
set -eu
LC_ALL=C
export LC_ALL
die() { echo "::error::APK check failed: $*" >&2; exit 1; }

[ $# -eq 3 ] || [ $# -eq 5 ] || die "usage: check-apk.sh <aapt2> <apk> <release|debug> [<versionCode> <versionName>]"
aapt2=$1 apk=$2 kind=$3
case $kind in
    release) package=pl.rycerz.selli scheme=selli-android-auth ;;
    debug) package=pl.rycerz.selli.debug scheme=selli-android-debug-auth ;;
    *) die "the kind must be release or debug" ;;
esac

badging=$("$aapt2" dump badging "$apk") || die "aapt2 cannot read $apk"
first=$(printf '%s\n' "$badging" | sed -n '1p')
name=$(printf '%s\n' "$first" | sed -n "s/^package: name='\([^']*\)'.*/\1/p")
[ "$name" = "$package" ] || die "package is '$name', expected $package"
if [ $# -eq 5 ]; then
    code=$(printf '%s\n' "$first" | sed -n "s/.* versionCode='\([^']*\)'.*/\1/p")
    vname=$(printf '%s\n' "$first" | sed -n "s/.* versionName='\([^']*\)'.*/\1/p")
    [ "$code" = "$4" ] || die "versionCode is '$code', expected $4"
    [ "$vname" = "$5" ] || die "versionName is '$vname', expected $5"
fi

manifest=$("$aapt2" dump xmltree --file AndroidManifest.xml "$apk") || die "aapt2 cannot read the manifest of $apk"
printf '%s\n' "$manifest" | grep -q "android:scheme([^)]*)=\"$scheme\"" || die "no OAuth scheme $scheme"
if printf '%s\n' "$manifest" | grep -q 'REQUEST_INSTALL_PACKAGES'; then
    die "the APK requests REQUEST_INSTALL_PACKAGES"
fi
if printf '%s\n' "$manifest" | grep -q 'self_update_provider'; then
    die "the APK declares a self-update provider"
fi

dex=$(mktemp -d)
trap 'rm -f "$dex"/*.dex; rmdir "$dex"' EXIT
unzip -q -o "$apk" 'classes*.dex' -d "$dex" || die "cannot extract the code of $apk"
for pattern in api.github.com/repos/ moshidon.apk moshidon-nightly; do
    if LC_ALL=C grep -a -q -F "$pattern" "$dex"/classes*.dex; then
        die "the code contains '$pattern'"
    fi
done
echo "APK check passed: $apk ($package${4:+, versionCode $4, versionName $5})"
