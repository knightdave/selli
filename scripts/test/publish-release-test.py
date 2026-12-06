#!/usr/bin/env python3
"""Tests for scripts/publish-release.py against scripts/test/fake_gh.py."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'publish-release.py')
REPO = 'owner/selli'
COMMIT = 'a' * 40
OTHER = 'b' * 40


class PublishReleaseTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='selli-publish-test.')
        bin_dir = os.path.join(self.dir, 'bin')
        os.mkdir(bin_dir)
        with open(os.path.join(bin_dir, 'gh'), 'w') as f:
            f.write(f'#!/bin/sh\nexec {sys.executable} {os.path.join(HERE, "fake_gh.py")} "$@"\n')
        os.chmod(os.path.join(bin_dir, 'gh'), 0o755)
        self.env = dict(os.environ, PATH=f'{bin_dir}:{os.environ["PATH"]}',
                        FAKE_GH_STATE=os.path.join(self.dir, 'state.json'),
                        FAKE_GH_LOG=os.path.join(self.dir, 'log'))
        self.apk = os.path.join(self.dir, 'selli.apk')
        with open(self.apk, 'wb') as f:
            f.write(b'signed apk bytes')
        self.notes = os.path.join(self.dir, 'notes.md')
        self.write_state({'releases': [], 'tags': {}, 'tag_objects': {}, 'next_id': 1})

    def tearDown(self):
        # CI removes the throwaway files; a local run keeps them for inspection.
        if os.environ.get('CI') == 'true':
            shutil.rmtree(self.dir)

    def write_state(self, state):
        with open(self.env['FAKE_GH_STATE'], 'w') as f:
            json.dump(state, f)

    def state(self):
        with open(self.env['FAKE_GH_STATE']) as f:
            return json.load(f)

    def calls(self):
        if not os.path.exists(self.env['FAKE_GH_LOG']):
            return []
        with open(self.env['FAKE_GH_LOG']) as f:
            return [json.loads(line) for line in f]

    def run_publish(self, channel, tag, code, commit=COMMIT, apk=None):
        with open(self.notes, 'w') as f:
            f.write(f'Selli test\n\nversionCode: {code}\n')
        return subprocess.run(
            [sys.executable, SCRIPT, '--repo', REPO, '--channel', channel, '--tag', tag,
             '--commit', commit, '--version-name', 'x', '--version-code', str(code),
             '--notes', self.notes, apk or self.apk],
            env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def published(self, tag):
        return [r for r in self.state()['releases'] if r['tag_name'] == tag]

    def asset(self, data=b'signed apk bytes'):
        return {'name': 'selli.apk', 'size': len(data), 'state': 'uploaded',
                'digest': 'sha256:' + hashlib.sha256(data).hexdigest()}

    def test_main_run_publishes_a_prerelease(self):
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        [release] = self.published('v3.0.0-pre.5')
        self.assertFalse(release['draft'])
        self.assertTrue(release['prerelease'])
        self.assertEqual(release['_make_latest'], 'false')
        self.assertEqual(self.state()['tags']['v3.0.0-pre.5'], {'type': 'commit', 'sha': COMMIT})

    def test_rerun_after_publication_changes_nothing(self):
        self.assertEqual(self.run_publish('pre', 'v3.0.0-pre.5', 11006).returncode, 0)
        before = self.state()
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('already published', result.stdout)
        self.assertEqual(self.state()['releases'], before['releases'])
        self.assertEqual(sum(1 for c in self.calls() if c[:2] == ['release', 'create']), 1)

    def test_published_release_with_other_bytes_fails_and_stays(self):
        self.assertEqual(self.run_publish('pre', 'v3.0.0-pre.5', 11006).returncode, 0)
        before = self.state()
        other = os.path.join(self.dir, 'other', 'selli.apk')
        os.mkdir(os.path.dirname(other))
        with open(other, 'wb') as f:
            f.write(b'rebuilt apk byte')  # same size, other bytes
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006, apk=other)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('SHA-256', result.stderr)
        self.assertEqual(self.state()['releases'], before['releases'])

    def test_left_draft_is_replaced_and_published(self):
        state = self.state()
        state['releases'].append({'id': 99, 'tag_name': 'v3.0.0-pre.5', 'draft': True, 'prerelease': True,
                                  'target_commitish': COMMIT, 'body': '', 'assets': []})
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        [release] = self.published('v3.0.0-pre.5')
        self.assertNotEqual(release['id'], 99)
        self.assertFalse(release['draft'])

    def test_newer_published_prerelease_skips_the_run(self):
        state = self.state()
        state['releases'].append({'id': 7, 'tag_name': 'v3.0.0-pre.6', 'draft': False, 'prerelease': True,
                                  'target_commitish': OTHER, 'body': 'versionCode: 11007', 'assets': [self.asset()]})
        state['tags']['v3.0.0-pre.6'] = {'type': 'commit', 'sha': OTHER}
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Skipping', result.stdout)
        self.assertEqual(self.published('v3.0.0-pre.5'), [])

    def test_prerelease_tag_without_release_fails(self):
        state = self.state()
        state['tags']['v3.0.0-pre.5'] = {'type': 'commit', 'sha': COMMIT}
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('without a release', result.stderr)
        self.assertEqual(self.published('v3.0.0-pre.5'), [])

    def test_stable_tag_publishes_the_latest_release(self):
        state = self.state()
        state['tags']['v3.0.0'] = {'type': 'tag', 'sha': 'c' * 40}
        state['tag_objects']['c' * 40] = COMMIT
        self.write_state(state)
        result = self.run_publish('stable', 'v3.0.0', 11010)
        self.assertEqual(result.returncode, 0, result.stderr)
        [release] = self.published('v3.0.0')
        self.assertFalse(release['draft'])
        self.assertFalse(release['prerelease'])
        self.assertEqual(release['_make_latest'], 'true')

    def test_stable_tag_missing_or_elsewhere_fails_before_any_release(self):
        result = self.run_publish('stable', 'v3.0.0', 11010)
        self.assertNotEqual(result.returncode, 0)
        state = self.state()
        state['tags']['v3.0.0'] = {'type': 'commit', 'sha': OTHER}
        self.write_state(state)
        result = self.run_publish('stable', 'v3.0.0', 11010)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('expected', result.stderr)
        self.assertEqual(self.state()['releases'], [])

    def test_missing_digest_is_checked_by_download(self):
        state = self.state()
        state['no_digest'] = True
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(any(c[:2] == ['release', 'download'] for c in self.calls()))

    def test_higher_stable_code_skips_a_prerelease(self):
        state = self.state()
        state['releases'].append({'id': 7, 'tag_name': 'v3.0.0', 'draft': False, 'prerelease': False,
                                  'target_commitish': OTHER, 'body': 'x\nversionCode: 11021\n', 'assets': [self.asset()]})
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.1-pre.19', 11020)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Skipping', result.stdout)
        self.assertEqual(self.published('v3.0.1-pre.19'), [])

    def test_skipped_prerelease_removes_its_own_draft(self):
        state = self.state()
        state['releases'].append({'id': 98, 'tag_name': 'v3.0.1-pre.19', 'draft': True, 'prerelease': True,
                                  'target_commitish': COMMIT, 'body': '', 'assets': []})
        state['releases'].append({'id': 7, 'tag_name': 'v3.0.1-pre.21', 'draft': False, 'prerelease': True,
                                  'target_commitish': OTHER, 'body': 'versionCode: 11022', 'assets': [self.asset()]})
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.1-pre.19', 11020)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Skipping', result.stdout)
        self.assertEqual(self.published('v3.0.1-pre.19'), [])

    def test_equal_or_higher_code_fails_a_stable_run(self):
        state = self.state()
        state['releases'].append({'id': 7, 'tag_name': 'v3.0.1-pre.20', 'draft': False, 'prerelease': True,
                                  'target_commitish': OTHER, 'body': 'versionCode: 11021\r\n', 'assets': [self.asset()]})
        state['tags']['v3.0.1'] = {'type': 'commit', 'sha': COMMIT}
        self.write_state(state)
        result = self.run_publish('stable', 'v3.0.1', 11021)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already records versionCode 11021', result.stderr)
        self.assertEqual(self.published('v3.0.1'), [])

    def test_stable_version_not_above_a_published_release_fails(self):
        state = self.state()
        # The first Selli release, tagged before CI, records no versionCode line.
        state['releases'].append({'id': 7, 'tag_name': '2.3.0+fork.110.selli.1', 'draft': False, 'prerelease': False,
                                  'target_commitish': OTHER, 'body': 'versionCode `11001`', 'assets': [self.asset()]})
        state['tags']['v1.0.0'] = {'type': 'commit', 'sha': COMMIT}
        state['tags']['v2.3.0'] = {'type': 'commit', 'sha': COMMIT}
        self.write_state(state)
        for tag in ('v1.0.0', 'v2.3.0'):
            result = self.run_publish('stable', tag, 11030)
            self.assertNotEqual(result.returncode, 0, tag)
            self.assertIn('Obtainium would not offer', result.stderr)
        self.assertEqual(len(self.state()['releases']), 1)

    def test_two_versioncode_lines_fail(self):
        state = self.state()
        state['releases'].append({'id': 7, 'tag_name': 'v3.0.0', 'draft': False, 'prerelease': False,
                                  'target_commitish': OTHER, 'body': 'versionCode: 11002\nversionCode: 11003',
                                  'assets': [self.asset()]})
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.1-pre.5', 11006)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('versionCode lines', result.stderr)

    def test_prerelease_tag_on_another_commit_fails_before_any_write(self):
        state = self.state()
        state['releases'].append({'id': 99, 'tag_name': 'v3.0.0-pre.5', 'draft': True, 'prerelease': True,
                                  'target_commitish': COMMIT, 'body': '', 'assets': []})
        state['tags']['v3.0.0-pre.5'] = {'type': 'commit', 'sha': OTHER}
        self.write_state(state)
        before = self.state()
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('settle this by hand', result.stderr)
        self.assertEqual(self.state()['releases'], before['releases'])

    def test_release_list_over_several_pages_is_read_whole(self):
        state = self.state()
        state['pages'] = True
        for rid, tag in ((7, 'v3.0.0-pre.3'), (8, 'v3.0.0-pre.9')):
            state['releases'].append({'id': rid, 'tag_name': tag, 'draft': False, 'prerelease': True,
                                      'target_commitish': OTHER, 'body': f'versionCode: {11001 + int(tag[-1])}',
                                      'assets': [self.asset()]})
        self.write_state(state)
        # pre.9 is on the second page and newer than this run.
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Skipping', result.stdout)

    def test_two_releases_with_one_tag_fail(self):
        state = self.state()
        for rid in (1, 2):
            state['releases'].append({'id': rid, 'tag_name': 'v3.0.0-pre.5', 'draft': True, 'prerelease': True,
                                      'target_commitish': COMMIT, 'body': '', 'assets': []})
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('settle this by hand', result.stderr)

    def test_failed_release_list_publishes_nothing(self):
        state = self.state()
        state['fail'] = ['--paginate']
        self.write_state(state)
        result = self.run_publish('pre', 'v3.0.0-pre.5', 11006)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.state()['releases'], [])

    def test_wrong_inputs_are_refused(self):
        self.assertNotEqual(self.run_publish('pre', 'v3.0.0', 11006).returncode, 0)
        self.assertNotEqual(self.run_publish('pre', 'pre-5', 11006).returncode, 0)
        self.assertNotEqual(self.run_publish('stable', 'v3.0.0-pre.5', 11006).returncode, 0)
        self.assertNotEqual(self.run_publish('pre', 'v3.0.0-pre.5', 11006, commit='abc').returncode, 0)
        self.assertEqual(self.calls(), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
