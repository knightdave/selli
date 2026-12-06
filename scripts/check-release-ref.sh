#!/bin/sh
# Usage: check-release-ref.sh <ref> <commit>
# The release job's guard, run before any signing secret is used. It accepts
#   refs/heads/main, when <commit> is in the history of origin/main, and
#   refs/tags/vX.Y.Z, when that tag (annotated or lightweight) points at <commit>
#   and <commit> is in the history of origin/main.
# Any other ref is refused. Needs the full history (checkout with fetch-depth: 0).
set -eu
LC_ALL=C
export LC_ALL
die() { echo "::error::Release ref refused: $*" >&2; exit 1; }

[ $# -eq 2 ] || die "usage: check-release-ref.sh <ref> <commit>"
ref=$1
commit=$(git rev-parse -q --verify "$2^{commit}") || die "$2 is not a commit"
main=$(git rev-parse -q --verify "refs/remotes/origin/main^{commit}") || die "origin/main is not available"

case $ref in
    refs/heads/main)
        git merge-base --is-ancestor "$commit" "$main" || die "$commit is not in the history of origin/main"
        ;;
    refs/tags/v*)
        tag=${ref#refs/tags/}
        printf '%s\n' "$tag" | grep -Eqx 'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)' ||
            die "$tag is not vX.Y.Z"
        tagged=$(git rev-parse -q --verify "$ref^{commit}") || die "$tag does not exist here"
        [ "$tagged" = "$commit" ] || die "$tag points at $tagged, not at $commit"
        git merge-base --is-ancestor "$commit" "$main" || die "$commit is not in the history of origin/main"
        ;;
    *)
        die "releases are built only for main and vX.Y.Z tags, not $ref"
        ;;
esac
echo "Release ref $ref on $commit accepted."
