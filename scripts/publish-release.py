#!/usr/bin/env python3
"""Publish the signed selli.apk of one CI run as a GitHub release.

The release is made as a draft with the APK, the uploaded asset is checked against
the local file (name, size, SHA-256), and only then is the draft published, so a
published Selli release always carries its complete asset. A rerun of a run that
already published verifies that release and changes nothing.

  --channel pre     main build: tag vX.Y.Z-pre.<run>, marked as a pre-release, never
                    latest. Skipped when a published release already records a
                    versionCode as high or higher, so an older build never follows a
                    newer one.
  --channel stable  vX.Y.Z tag build: the tag must already point at --commit; the
                    release is marked as the latest release. Refused when a published
                    release records a versionCode as high as this run's, or when a
                    published normal release has a version X.Y.Z as high (Obtainium
                    orders releases by the X.Y.Z in their tags).

Every release records its versionCode as one line `versionCode: N` in its notes.

Uses the GitHub CLI (`gh`) with GH_TOKEN.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

ASSET = 'selli.apk'
PRE_TAG = re.compile(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-pre\.([1-9][0-9]{0,8})')
STABLE_TAG = re.compile(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')
LEADING_VERSION = re.compile(r'v?([0-9]+)\.([0-9]+)\.([0-9]+)')
VERSION_CODE_LINE = re.compile(r'versionCode: ([1-9][0-9]{0,9})')


class Failure(Exception):
    pass


def gh(*args):
    result = subprocess.run(['gh', *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise Failure(f'gh {args[0]} {args[1] if len(args) > 1 else ""} failed: {result.stderr.strip()}')
    return result.stdout


def gh_json_documents(*args):
    """Parse the output of `gh api --paginate`, which is one JSON document per page."""
    text = gh(*args)
    decoder = json.JSONDecoder()
    documents, index = [], 0
    while True:
        while index < len(text) and text[index].isspace():
            index += 1
        if index == len(text):
            return documents
        document, index = decoder.raw_decode(text, index)
        documents.append(document)


def all_releases(repo):
    releases = []
    for page in gh_json_documents('api', '--paginate', f'repos/{repo}/releases?per_page=100'):
        if not isinstance(page, list):
            raise Failure('the release list is not a list')
        releases.extend(page)
    return releases


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def tag_commit(repo, tag):
    """The commit a tag points at on GitHub, or None when the tag does not exist."""
    result = subprocess.run(['gh', 'api', f'repos/{repo}/git/ref/tags/{tag}'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        if 'HTTP 404' in result.stderr or 'Not Found' in result.stderr:
            return None
        raise Failure(f'the tag {tag} could not be read: {result.stderr.strip()}')
    obj = json.loads(result.stdout)['object']
    for _ in range(5):
        if obj['type'] == 'commit':
            return obj['sha']
        if obj['type'] != 'tag':
            raise Failure(f'the tag {tag} points at a {obj["type"]}')
        obj = json.loads(gh('api', f'repos/{repo}/git/tags/{obj["sha"]}'))['object']
    raise Failure(f'the tag {tag} is nested too deeply')


def check_asset(repo, release, apk_size, apk_sha256):
    assets = release.get('assets') or []
    if len(assets) != 1 or assets[0].get('name') != ASSET:
        names = ', '.join(str(a.get('name')) for a in assets) or 'none'
        raise Failure(f'release {release["tag_name"]} must have exactly one asset {ASSET}, it has: {names}')
    asset = assets[0]
    if asset.get('state') != 'uploaded':
        raise Failure(f'asset {ASSET} of {release["tag_name"]} is in state {asset.get("state")}')
    if asset.get('size') != apk_size:
        raise Failure(f'asset {ASSET} of {release["tag_name"]} has {asset.get("size")} bytes, the build has {apk_size}')
    digest = asset.get('digest')
    if digest is None:
        with tempfile.TemporaryDirectory() as tmp:
            gh('release', 'download', release['tag_name'], '--repo', repo, '--pattern', ASSET, '--dir', tmp)
            remote = sha256_of(os.path.join(tmp, ASSET))
    elif isinstance(digest, str) and re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
        remote = digest[len('sha256:'):]
    else:
        raise Failure(f'asset {ASSET} of {release["tag_name"]} has an unexpected digest {digest!r}')
    if remote != apk_sha256:
        raise Failure(f'asset {ASSET} of {release["tag_name"]} has SHA-256 {remote}, the build has {apk_sha256}')


def check_published(repo, release, args, apk_size, apk_sha256):
    if release.get('draft') is not False:
        raise Failure(f'release {args.tag} is still a draft')
    if release.get('prerelease') is not (args.channel == 'pre'):
        raise Failure(f'release {args.tag} has prerelease={release.get("prerelease")}, expected {args.channel == "pre"}')
    if f'versionCode: {args.version_code}' not in (release.get('body') or '').splitlines():
        raise Failure(f'release {args.tag} does not record versionCode: {args.version_code}')
    commit = tag_commit(repo, args.tag)
    if commit != args.commit:
        raise Failure(f'tag {args.tag} points at {commit}, expected {args.commit}')
    check_asset(repo, release, apk_size, apk_sha256)


def recorded_code(release):
    """The versionCode a release records in its notes, or None when it records none."""
    lines = (release.get('body') or '').split('\n')
    codes = [m.group(1) for m in (VERSION_CODE_LINE.fullmatch(line.rstrip('\r')) for line in lines) if m]
    if len(codes) > 1:
        raise Failure(f'release {release.get("tag_name")} records {len(codes)} versionCode lines; settle this by hand')
    return int(codes[0]) if codes else None


def release_by_tag(repo, tag):
    matches = [r for r in all_releases(repo) if r.get('tag_name') == tag]
    if len(matches) > 1:
        raise Failure(f'{len(matches)} releases carry the tag {tag}; settle this by hand')
    return matches[0] if matches else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--channel', required=True, choices=['pre', 'stable'])
    parser.add_argument('--tag', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--version-name', required=True)
    parser.add_argument('--version-code', required=True, type=int)
    parser.add_argument('--notes', required=True)
    parser.add_argument('apk')
    args = parser.parse_args()

    if not re.fullmatch(r'[0-9a-f]{40}', args.commit):
        raise Failure(f'{args.commit} is not a full commit id')
    pattern = PRE_TAG if args.channel == 'pre' else STABLE_TAG
    if not pattern.fullmatch(args.tag):
        raise Failure(f'{args.tag} is not a valid {args.channel} tag')
    if os.path.basename(args.apk) != ASSET:
        raise Failure(f'the APK must be named {ASSET}')
    apk_size = os.path.getsize(args.apk)
    apk_sha256 = sha256_of(args.apk)
    print(f'This run built {ASSET}: {apk_size} bytes, sha256 {apk_sha256}')

    existing = release_by_tag(args.repo, args.tag)
    if existing is not None and existing.get('draft') is False:
        check_published(args.repo, existing, args, apk_size, apk_sha256)
        print(f'Release {args.tag} is already published with this APK; nothing to do.')
        return

    public_releases = [r for r in all_releases(args.repo) if r.get('draft') is False]
    higher = [r for r in public_releases if (recorded_code(r) or 0) >= args.version_code]
    if args.channel == 'pre':
        if higher:
            print(f'::notice::Skipping pre-release {args.tag}: {higher[0]["tag_name"]} already records '
                  f'versionCode {recorded_code(higher[0])}, this run has {args.version_code}.')
            if existing is not None:
                print(f'Removing the unpublished draft of {args.tag} (release id {existing["id"]}).')
                gh('api', '-X', 'DELETE', f'repos/{args.repo}/releases/{existing["id"]}')
            return
        commit = tag_commit(args.repo, args.tag)
        if commit is not None and existing is None:
            raise Failure(f'tag {args.tag} exists without a release; settle this by hand')
        if commit is not None and commit != args.commit:
            raise Failure(f'tag {args.tag} points at {commit}, expected {args.commit}; settle this by hand')
    else:
        if higher:
            raise Failure(f'{higher[0]["tag_name"]} already records versionCode {recorded_code(higher[0])}, '
                          f'this run has {args.version_code}; push the next version tag instead')
        own = tuple(int(x) for x in STABLE_TAG.fullmatch(args.tag).groups())
        for release in public_releases:
            match = LEADING_VERSION.match(release.get('tag_name') or '')
            if release.get('prerelease') is False and match and tuple(int(x) for x in match.groups()) >= own:
                raise Failure(f'published release {release["tag_name"]} has a version as high as {args.tag}; '
                              f'Obtainium would not offer {args.tag}, push a higher version tag')
        commit = tag_commit(args.repo, args.tag)
        if commit != args.commit:
            raise Failure(f'tag {args.tag} points at {commit}, expected {args.commit}')

    if existing is not None:
        # A draft of this tag is left by an earlier attempt of this workflow; it was never public.
        print(f'Removing the unpublished draft of {args.tag} (release id {existing["id"]}).')
        gh('api', '-X', 'DELETE', f'repos/{args.repo}/releases/{existing["id"]}')

    create = ['release', 'create', args.tag, args.apk, '--repo', args.repo, '--draft',
              '--title', f'Selli {args.version_name}', '--notes-file', args.notes, '--target', args.commit]
    if args.channel == 'pre':
        create.append('--prerelease')
    else:
        create.append('--verify-tag')
    gh(*create)

    draft = release_by_tag(args.repo, args.tag)
    if draft is None or draft.get('draft') is not True:
        raise Failure(f'the draft of {args.tag} cannot be found after creating it')
    check_asset(args.repo, draft, apk_size, apk_sha256)

    gh('api', '-X', 'PATCH', f'repos/{args.repo}/releases/{draft["id"]}',
       '-F', 'draft=false',
       '-F', f'prerelease={"true" if args.channel == "pre" else "false"}',
       '-f', f'make_latest={"false" if args.channel == "pre" else "true"}')

    published = json.loads(gh('api', f'repos/{args.repo}/releases/{draft["id"]}'))
    check_published(args.repo, published, args, apk_size, apk_sha256)
    print(f'Published {published.get("html_url")}')


if __name__ == '__main__':
    try:
        main()
    except Failure as error:
        print(f'::error::Release not published: {error}', file=sys.stderr)
        sys.exit(1)
