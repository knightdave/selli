#!/usr/bin/env python3
"""A stand-in for the few `gh` commands publish-release.py uses, backed by a JSON file.

State (FAKE_GH_STATE): {"releases": [...], "tags": {name: {"type": ..., "sha": ...}},
"tag_objects": {sha: commit sha}, "next_id": n, "files": {release id: path},
"no_digest": bool, "pages": bool, "fail": [command words]}. Every call is appended to FAKE_GH_LOG.
"""

import hashlib
import json
import os
import shutil
import sys


def load():
    with open(os.environ['FAKE_GH_STATE']) as f:
        return json.load(f)


def save(state):
    with open(os.environ['FAKE_GH_STATE'], 'w') as f:
        json.dump(state, f)


def die(message, code=1):
    print(message, file=sys.stderr)
    sys.exit(code)


def option(args, name):
    return args[args.index(name) + 1] if name in args else None


def public(release):
    return {k: v for k, v in release.items() if not k.startswith('_')}


def main():
    args = sys.argv[1:]
    with open(os.environ['FAKE_GH_LOG'], 'a') as log:
        log.write(json.dumps(args) + '\n')
    state = load()
    if any(word in args for word in state.get('fail', [])):
        die('gh: simulated failure (HTTP 500)')

    if args[0] == 'api':
        method = option(args, '-X') or 'GET'
        path = [a for a in args[1:] if a.startswith('repos/')][0]
        parts = path.split('?')[0].split('/')
        if parts[3] == 'releases' and len(parts) == 4:
            releases = [public(r) for r in state['releases']]
            if state.get('pages') and len(releases) > 1:
                # gh --paginate prints one JSON array per page, back to back.
                half = len(releases) // 2
                print(json.dumps(releases[:half]) + json.dumps(releases[half:]))
            else:
                print(json.dumps(releases))
            return
        if parts[3] == 'releases':
            rid = int(parts[4])
            release = next((r for r in state['releases'] if r['id'] == rid), None)
            if release is None:
                die('gh: Not Found (HTTP 404)')
            if method == 'DELETE':
                state['releases'].remove(release)
            elif method == 'PATCH':
                fields = dict(a.split('=', 1) for a in args if '=' in a and not a.startswith('repos/'))
                if fields.get('draft') == 'false':
                    release['draft'] = False
                    release['published_at'] = '2026-12-06T12:00:00Z'
                    if release['tag_name'] not in state['tags']:
                        state['tags'][release['tag_name']] = {'type': 'commit', 'sha': release['target_commitish']}
                release['prerelease'] = fields.get('prerelease') == 'true'
                release['_make_latest'] = fields.get('make_latest')
            else:
                print(json.dumps(public(release)))
                return
            save(state)
            return
        if parts[3] == 'git' and parts[4] == 'ref':
            name = '/'.join(parts[6:])
            if name not in state['tags']:
                die('gh: Not Found (HTTP 404)')
            print(json.dumps({'ref': f'refs/tags/{name}', 'object': state['tags'][name]}))
            return
        if parts[3] == 'git' and parts[4] == 'tags':
            print(json.dumps({'object': {'type': 'commit', 'sha': state['tag_objects'][parts[5]]}}))
            return
        die(f'fake gh: unsupported api call {args}', 2)

    if args[0] == 'release' and args[1] == 'create':
        tag, path = args[2], args[3]
        if '--verify-tag' in args and tag not in state['tags']:
            die(f'tag {tag} doesn\'t exist in the repo')
        rid = state['next_id']
        state['next_id'] += 1
        with open(path, 'rb') as f:
            data = f.read()
        asset = {'name': os.path.basename(path), 'size': len(data), 'state': 'uploaded',
                 'digest': None if state.get('no_digest') else 'sha256:' + hashlib.sha256(data).hexdigest()}
        with open(option(args, '--notes-file')) as f:
            body = f.read()
        state['releases'].append({
            'id': rid, 'tag_name': tag, 'name': option(args, '--title'), 'body': body,
            'draft': '--draft' in args, 'prerelease': '--prerelease' in args,
            'target_commitish': option(args, '--target'), 'assets': [asset],
            'html_url': f'https://example.invalid/releases/{rid}',
        })
        stored = os.path.join(os.path.dirname(os.environ['FAKE_GH_STATE']), f'asset-{rid}')
        shutil.copyfile(path, stored)
        state.setdefault('files', {})[str(rid)] = stored
        save(state)
        return

    if args[0] == 'release' and args[1] == 'download':
        tag = args[2]
        release = next(r for r in state['releases'] if r['tag_name'] == tag)
        shutil.copyfile(state['files'][str(release['id'])], os.path.join(option(args, '--dir'), 'selli.apk'))
        return

    die(f'fake gh: unsupported command {args}', 2)


if __name__ == '__main__':
    main()
