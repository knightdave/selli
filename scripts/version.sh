#!/bin/sh
# Usage: version.sh <ref> <run number>
# Prints the release version of a CI run as key=value lines for $GITHUB_ENV:
#   SELLI_CHANNEL       stable for a vX.Y.Z tag, pre for main
#   SELLI_RELEASE_TAG   vX.Y.Z, or v<versionName> for main
#   SELLI_VERSION_NAME  X.Y.Z, or <next patch>-pre.<run number> for main
#   SELLI_VERSION_CODE  11001 + <run number>
# The versionCode stays above 11001, the code of the first Selli release
# (2.3.0+fork.110.selli.1), and grows with every run of the workflow. For main the
# name is the patch after the highest vX.Y.Z tag reachable from HEAD; with no such tag
# it is 3.0.0. Selli's own numbers start above 2.3.0 because Obtainium orders releases
# by the X.Y.Z in their tags, and the first release is tagged 2.3.0+fork.110.selli.1.
# Only Selli's tags count: tags up to the commit Selli started from, and tags outside
# the history of HEAD, are ignored. The repository also carries Mastodon's, Megalodon's
# and Moshidon's own vX.Y.Z tags, up to v2.13.1.
# Needs the full history and the tags (checkout with fetch-depth: 0).
# Prints nothing on stdout when it fails.
set -eu
LC_ALL=C
export LC_ALL
die() { echo "::error::No release version: $*" >&2; exit 1; }
# The upstream commit Selli started from; tests may name another one.
base=${SELLI_UPSTREAM_BASE:-b6a4211af93e3ae0b5b4baca6acce30cec601f5c}

[ $# -eq 2 ] || die "usage: version.sh <ref> <run number>"
ref=$1 run=$2
case $run in ''|0*|*[!0-9]*) die "the run number must be a positive decimal number without padding" ;; esac
[ "${#run}" -le 9 ] || die "the run number is too large"
code=$((11001 + run))

case $ref in
    refs/tags/v*)
        tag=${ref#refs/tags/}
        printf '%s\n' "$tag" | grep -Eqx 'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)' ||
            die "$tag is not vX.Y.Z"
        printf 'SELLI_CHANNEL=stable\nSELLI_RELEASE_TAG=%s\nSELLI_VERSION_NAME=%s\nSELLI_VERSION_CODE=%s\n' \
            "$tag" "${tag#v}" "$code"
        ;;
    refs/heads/main)
        [ "$(git rev-parse --is-shallow-repository)" = false ] ||
            die "the checkout is shallow; the tags need the full history (fetch-depth: 0)"
        git rev-parse -q --verify "$base^{commit}" >/dev/null || die "the Moshidon base $base is not here"
        tags=$(git for-each-ref --merged=HEAD --no-merged="$base" --format='%(refname:lstrip=2)' 'refs/tags/v*') ||
            die "could not list the tags reachable from HEAD"
        highest=$(printf '%s\n' "$tags" |
            sed -nE 's/^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$/\1.\2.\3/p' |
            sort -t. -k1,1n -k2,2n -k3,3n | tail -n 1)
        if [ -n "$highest" ]; then
            patch=${highest##*.}
            next=${highest%.*}.$((patch + 1))
        else
            next=3.0.0
        fi
        printf 'SELLI_CHANNEL=pre\nSELLI_RELEASE_TAG=v%s-pre.%s\nSELLI_VERSION_NAME=%s-pre.%s\nSELLI_VERSION_CODE=%s\n' \
            "$next" "$run" "$next" "$run" "$code"
        ;;
    *)
        die "releases are built only for main and vX.Y.Z tags, not $ref"
        ;;
esac
