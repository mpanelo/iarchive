"""Guide synthetic downloads into real replicas; model only OS topology and UI."""

from contextlib import contextmanager, redirect_stdout
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from requests import Request, Response
from requests.adapters import HTTPAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud-cleanup'))
import prepare_trial as prep
import run as launcher
import test_album as album
import test_download_observed as fixtures
from prepare_review import ReviewDraft
from probe import new_run
from prototype import canonical, hash_file


class CloudPreparationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ObservedDownloadTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.metadata = self.fixture.fixture
        self.repo = self.metadata.fixture.root
        self.exe = self.metadata.fixture.fixture.exe
        self.service = self.metadata.service
        self.service.requires_2fa = self.service.requires_2sa = False
        self.service._get_webservice_url = lambda _: album.ROOT
        for number in range(3):
            records = album.pair(f'prepare-{number}')
            fields = records[1]['fields']
            fields['resOriginalFileType'] = {'value': 'public.jpeg'}
            url = f'https://cvws.icloud-content.com/preparation-{number}?token=fixture'
            fields['resOriginalRes']['value']['downloadURL'] = url
            self.fixture.bodies[Request('GET', url).prepare().url] = b'fixture'
            self.metadata.records.extend(records)
        self.count, self.directories, self.prepared, self.native = 5, [], None, []
        wire = patch.object(HTTPAdapter, 'send', autospec=True, side_effect=self.send)
        wire.start()
        self.addCleanup(wire.stop)

    def send(self, adapter, request, **kwargs):
        response = self.fixture.send(adapter, request, **kwargs)
        if request.method == 'POST':
            body = json.loads(request.body)
            if 'batch' in body:
                response.raw = io.BytesIO(json.dumps(album.count_response(self.count)).encode())
            elif body['query']['recordType'] == 'CPLAlbumByPositionLive':
                response.raw = io.BytesIO(json.dumps({'records': [album.album_record()]}).encode())
        return response

    def drives(self):
        roots = []
        for drive in ('drive-a', 'drive-b'):
            base = self.repo / f'{drive}-{len(self.directories)}' / 'iarchive-sandbox'
            base.mkdir(parents=True)
            (base / '.iarchive-test-root').write_bytes(b'iarchive synthetic drive tests v1')
            root = base / ('run-' + 'a' * 32)
            root.mkdir()
            roots.append(root)
        self.directories.append(roots)
        return roots

    @contextmanager
    def review_page(self, session):
        self.prepared = session
        self.assertEqual(session.current.data()['count'], 0)
        self.assertEqual(session.selected, ())
        session.draft(0, ['full-asset-live'])
        session.save(1)
        yield 'http://127.0.0.1:1234/synthetic-only'

    def modeled_commands(self, command, action):
        # Native import/copy/rehash and reconciliation are real. Only the OS disk
        # reports are modeled; no same-volume run claims hardware verification.
        self.native.append((list(command), action))
        if action == 'Fresh reconciliation':
            output = io.StringIO()
            with patch.object(sys, 'argv', command[1:]), redirect_stdout(output):
                code = prep.evidence.main()
            self.assertEqual(code, 0, output.getvalue())
            return json.loads(output.getvalue()), hashlib.sha256(output.getvalue().encode()).hexdigest()
        native = list(command)
        if action in ('Drive replication', 'Deep verification'):
            self.assertNotIn('--allow-unverified-devices', native)
            native.append('--allow-unverified-devices')  # Test-only synthetic volume.
        report, digest = self.real_command(native, action)
        if action in ('Drive replication', 'Deep verification'):
            report['source_identity'].update(volume_id='modeled-first', physical_disks=[1])
            report['secondary_identity'].update(volume_id='modeled-second', physical_disks=[2])
            report['independent_physical_drives'] = 'VERIFIED BY OS TOPOLOGY'
            for bundle in report['artifact_bundles']:
                path = Path(bundle) / 'manifest.jsonl'
                records, _ = prep.evidence.load_input(path, jsonl=True)
                for key in ('source_identity', 'secondary_identity', 'independent_physical_drives'):
                    records[0][key] = report[key]
                raw = ''.join(canonical(record) + '\n' for record in records).encode()
                path.write_bytes(raw)
                report['manifest_sha256'] = hashlib.sha256(raw).hexdigest()
        return report, digest

    def invoke(self, answers=('y', 'y', ''), *, roots=None, model_drives=True, sign_in=None):
        roots = roots or self.drives()
        runs, output = [], io.StringIO()
        def private_run(_repo):
            path = new_run(self.repo)
            runs.append(path)
            return path
        self.real_command = prep.evidence.command_report
        command = self.modeled_commands if model_drives else self.real_command
        answers = (*answers[:1], 'fake@example.invalid', *answers[1:])
        with patch.object(sys, 'argv', ['run.py', '--prepare', '--album', album.NAME, '--iarchive', str(self.exe),
                                       '--primary-run', str(roots[0]), '--secondary-run', str(roots[1])]), \
                patch.object(prep, 'REPO', self.repo), patch.object(launcher, 'new_run', side_effect=private_run), \
                patch.object(sys.stdin, 'isatty', return_value=True), patch.object(sys.stderr, 'isatty', return_value=True), \
                patch.object(launcher, 'CleanupService', return_value=self.service, side_effect=sign_in) as authenticate, \
                patch.object(launcher, 'password_prompt', return_value='SECRET_PASSWORD'), \
                patch.object(launcher, 'discover_zones', return_value=({**self.metadata.zones, 'shared': []}, [])), \
                patch('builtins.input', side_effect=answers), patch.object(prep, 'serve', side_effect=self.review_page), \
                patch.object(prep.webbrowser, 'open'), patch.object(prep.evidence, 'command_report', side_effect=command), \
                redirect_stdout(output):
            code = launcher.main()
        self.assertNotIn('SECRET', output.getvalue())
        self.assertNotIn('fake@example.invalid', output.getvalue())
        summaries = [json.loads((path / 'summary.json').read_text()) for path in runs]
        self.account_runs = runs
        return code, summaries, authenticate, output.getvalue()

    def test_sign_in_failure_reports_transport(self):
        def sign_in(*args, **kwargs):
            HTTPAdapter().send(Request('POST', url).prepare())
            raise RuntimeError('SECRET')

        for blocked in (False, True):
            url = 'https://idmsa.apple.com/appleauth/auth/signin/complete?token=SECRET'
            if blocked:
                url = 'https://example.invalid/SECRET'
            response = Response()
            response.status_code = 401
            with self.subTest(blocked=blocked), patch.object(HTTPAdapter, 'send', return_value=response) as send:
                code, summaries, _, output = self.invoke(('y',), sign_in=sign_in)
                self.assertEqual(code, 1, output)
                self.assertEqual(send.call_count, int(not blocked))
                self.assertEqual(summaries[0]['request_blocked'], blocked)
                self.assertEqual(summaries[0]['http_status'], None if blocked else 401)
                self.assertFalse(summaries[0]['rate_limited'])
                self.assertIn('REQUEST_BLOCKED' if blocked else 'sign-in completion (HTTP 401)', output)
                self.assertNotIn('SECRET', json.dumps(summaries))

    def test_sign_in_obeys_retry_signals(self):
        def sign_in(*args, **kwargs):
            request = Request('POST', f'https://{endpoint}?token=SECRET').prepare()
            HTTPAdapter().send(request)
            return self.service

        cases = (
            (503, None, 'setup.icloud.com/setup/ws/1/accountLogin', 'iCloud account login',
             'HTTP_SERVICE_UNAVAILABLE', b'SECRET', {}),
            (429, 17, 'idmsa.apple.com/appleauth/auth/signin/init', 'sign-in initiation',
             'HTTP_RATE_LIMIT', b'{"serverErrorCode":"SECRET"}', {'Retry-After': '17'}),
            (200, None, 'idmsa.apple.com/appleauth/auth/signin/complete', 'sign-in completion',
             'TRY_AGAIN_LATER', b'{"serverErrorCode":"TRY_AGAIN_LATER","retryAfter":null,"reason":"SECRET"}', {}),
            (200, None, 'setup.icloud.com/setup/ws/1/validate', 'session validation',
             'RETRY_HINT', b'{"retryAfter":"SECRET"}', {}),
            (429, None, 'idmsa.apple.com/appleauth/auth/signin/init', 'sign-in initiation',
             'HTTP_RATE_LIMIT', b'{"retryAfter":null}', {}),
            (503, None, 'setup.icloud.com/setup/ws/1/accountLogin', 'iCloud account login',
             'HTTP_SERVICE_UNAVAILABLE', b'{"retryAfter":null}', {}),
            (200, 0, 'setup.icloud.com/setup/ws/1/validate', 'session validation',
             'RETRY_HINT', b'{"retryAfter":0}', {}),
            (200, None, 'setup.icloud.com/setup/ws/1/accountLogin', 'iCloud account login',
             None, b'{"success":true,"retryAfter":null}', {}),
        )
        for status, delay, endpoint, stage, category, body, headers in cases:
            response = Response()
            response.status_code = status
            response.raw = io.BytesIO(body)
            response.headers['Content-Type'] = 'application/json'
            response.headers.update(headers)
            auth_requests = []
            def send(adapter, request, **kwargs):
                if request.url.startswith(f'https://{endpoint}?'):
                    auth_requests.append(request)
                    return response
                return self.send(adapter, request, **kwargs)
            with self.subTest(status=status, category=category, delay=delay), \
                    patch.object(HTTPAdapter, 'send', send):
                answers = ('y', '') if category is None else ('y',)
                code, summaries, authenticate, output = self.invoke(answers, sign_in=sign_in)
                authenticate.assert_called_once()
                self.assertEqual(len(auth_requests), 1)
                self.assertEqual(self.fixture.gets, [])
                self.assertEqual(summaries[0]['modification_requests'], 0)
                self.assertNotIn('SECRET', json.dumps(summaries))
                if category is None:
                    self.assertEqual(code, 0, output)
                    self.assertTrue(summaries[0]['authenticated'])
                    self.assertFalse(summaries[0]['rate_limited'])
                    self.assertEqual(summaries[0]['status'], 'cancelled')
                    self.assertTrue((self.account_runs[0] / 'preparation-baseline-private.json').is_file())
                    continue
                self.assertEqual(code, 1, output)
                self.assertTrue(summaries[0]['rate_limited'])
                self.assertEqual(summaries[0]['retry_after_seconds'], delay)
                self.assertEqual(summaries[0]['http_status'], status)
                self.assertEqual(summaries[0]['error_category'], category)
                self.assertEqual(summaries[0]['request_stage'], stage)
                self.assertIn(f'during {stage} (HTTP {status}, {category})', output)
                self.assertIn('No usable retry interval' if delay is None else f'{delay} seconds', output)
                self.assertIn('No automatic retry', output)
                self.assertIn('No Photos changes', output)

    def test_preparation_stops_at_saved_review(self):
        code, summaries, authenticate, output = self.invoke()
        self.assertEqual(code, 0, output)
        authenticate.assert_called_once()
        summary = summaries[0]
        self.assertEqual(summary['scope'], 'bounded_review_preparation')
        self.assertEqual(summary['status'], 'review_prepared')
        self.assertEqual((summary['media_gets'], summary['modification_requests']), (11, 0))
        self.assertTrue(summary['download_completed'])
        self.assertEqual(len(self.prepared.assets), 5)
        saved = Path(self.prepared.current.data()['outputs'][0]) / 'draft.json'
        reopened = ReviewDraft.reopen(saved)
        self.assertEqual(reopened.selected, ('full-asset-live',))
        for item in reopened.files:
            expected = (item['byte_count'], item['source_sha256'])
            self.assertTrue(all(hash_file(root / item['relative_path']) == expected for root in reopened.roots))
        self.assertEqual(len([action for _, action in self.native if action == 'Deep verification']), 1)
        self.assertIn('Nothing was removed', output)
        for root in reopened.roots:
            self.assertFalse(any(root.glob('*.partial')))
        reports = list(self.account_runs[0].glob('*.json'))
        self.assertGreater(len(reports), 5)
        for path in reports:
            self.assertNotIn('SECRET', path.read_text())

    def test_declining_stops_before_downloads(self):
        for stage, answers in (('signin', ('',)), ('download', ('y', ''))):
            with self.subTest(stage=stage):
                code, summaries, authenticate, output = self.invoke(answers)
                self.assertEqual(code, 0, output)
                self.assertEqual(len(self.fixture.gets), 0)
                self.assertIsNone(self.prepared)
                if stage == 'signin':
                    authenticate.assert_not_called()
                    self.assertEqual(summaries, [])
                else:
                    self.assertEqual(summaries[0]['status'], 'cancelled')
                    self.assertEqual(summaries[0]['modification_requests'], 0)
                self.assertTrue(all(not any(root.iterdir()) for root in self.directories[-1]))

    def test_invalid_capture_never_downloads(self):
        original = copy.deepcopy(self.metadata.records)
        for case in ('count', 'unknown', 'oversize'):
            with self.subTest(case=case):
                self.metadata.records = copy.deepcopy(original)
                self.count = 4 if case == 'count' else 5
                fields = self.metadata.records[-1]['fields']
                if case == 'unknown':
                    fields['resUnknownRes'] = copy.deepcopy(fields['resOriginalRes'])
                elif case == 'oversize':
                    fields['resOriginalRes']['value']['size'] = 32 * 1024 * 1024 + 1
                code, summaries, _, output = self.invoke(('y',))
                self.assertEqual(code, 1, output)
                self.assertEqual(self.fixture.gets, [])
                self.assertEqual(summaries[0]['status'], 'stopped')
                self.assertIsNone(self.prepared)

    def test_failed_evidence_never_opens_review(self):
        for case in ('drift', 'short', 'staging', 'topology'):
            with self.subTest(case=case):
                self.fixture.gets = []
                self.fixture.fault = 'short' if case == 'short' else None
                self.metadata.mutate = ((lambda value: value['records'][0].update(recordChangeTag='changed'))
                                        if case == 'drift' else None)
                if case == 'drift':
                    # Change only after the baseline; matching two passes alone
                    # must not authorize a different frozen download set.
                    snapshot = prep.capture_baseline
                    def change_after(*args):
                        self.metadata.mutate = None
                        result = snapshot(*args)
                        self.metadata.mutate = lambda value: value['records'][0].update(recordChangeTag='changed')
                        return result
                else:
                    change_after = prep.capture_baseline
                real_open = prep.open_new
                @contextmanager
                def stage_file(path):
                    with real_open(path) as writer:
                        yield writer
                        if case == 'staging':
                            raise OSError('Synthetic interruption before publication')
                with patch.object(prep, 'capture_baseline', side_effect=change_after), \
                        patch.object(prep, 'open_new', side_effect=stage_file):
                    code, summaries, _, output = self.invoke(('y', 'y'), model_drives=case != 'topology')
                self.assertEqual(code, 1, output)
                self.assertEqual(len(self.fixture.gets), {'drift': 0, 'short': 1, 'staging': 11, 'topology': 11}[case])
                self.assertIsNone(self.prepared)
                self.assertEqual(summaries[0]['modification_requests'], 0)
                self.assertNotEqual(summaries[0]['status'], 'review_prepared')
                if case == 'drift':
                    self.assertIn('Fresh metadata differs', output)
                elif case == 'topology':
                    self.assertIn('Drive replication failed', output)
                if case == 'staging':
                    primary = self.directories[-1][0]
                    self.assertFalse((primary / 'media').exists())
                    self.assertTrue(any((primary / 'staging').iterdir()))

    def test_existing_runs_prevent_account_access(self):
        for case in ('existing', 'marker'):
            with self.subTest(case=case):
                roots = self.drives()
                sentinel = roots[0] / 'do-not-change' if case == 'existing' else roots[0].parent / '.iarchive-test-root'
                sentinel.write_bytes(b'keep')
                code, summaries, authenticate, output = self.invoke((), roots=roots)
                self.assertEqual(code, 1, output)
                self.assertIn('fresh, empty', output)
                authenticate.assert_not_called()
                self.assertEqual(summaries, [])
                self.assertEqual(sentinel.read_bytes(), b'keep')


if __name__ == '__main__':
    unittest.main()
