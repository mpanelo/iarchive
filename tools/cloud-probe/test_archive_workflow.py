"""Archive real synthetic bytes; model OS topology on single-volume CI hosts."""

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
import base64
import copy
import hashlib
import io
import json
import logging
import os
import secrets
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from requests import Request, Response, Session
from requests.adapters import HTTPAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud-archive'))
import archive
import downloader


class ArchiveFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(tempfile.gettempdir()).resolve(), prefix='iarchive-archive-test-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo, self.first, self.second = (self.root / name for name in ('checkout', 'drive-a', 'drive-b'))
        for path in (self.repo, self.first, self.second):
            path.mkdir()
        project = Path(__file__).resolve().parents[2]
        self.exe = Path(os.environ.get('CARGO_TARGET_DIR', project / 'target')) / 'debug' / ('iarchive.exe' if os.name == 'nt' else 'iarchive')
        self.assertTrue(self.exe.is_file(), 'Build the archive CLI before these integration tests')
        self.commands = []
        original = archive.native

        def modeled(data, *arguments):
            self.commands.append(arguments)
            extra = ['--allow-unverified-devices'] if 'replicate' in arguments or 'verify' in arguments else []
            report = original(data, *arguments, *extra)
            if extra:
                report['independent_physical_drives'] = 'VERIFIED BY OS TOPOLOGY'
                for number, key in enumerate(('source_identity', 'secondary_identity'), 1):
                    report[key]['volume_id'] = f'modeled-volume-{number}'
                    report[key]['physical_disks'] = [number]
                for folder in report.get('artifact_bundles', []):
                    path = Path(folder) / 'manifest.jsonl'
                    first, *rest = path.read_bytes().splitlines()
                    header = json.loads(first)
                    for key in ('source_identity', 'secondary_identity', 'independent_physical_drives'):
                        header[key] = report[key]
                    path.write_bytes((archive.canonical(header) + '\n').encode() + b''.join(line + b'\n' for line in rest))
                    report['manifest_sha256'] = archive.hash_file(path)[1]
            return report

        # Hashing, manifests, conflicts and state are native. Hardware proof is
        # explicitly modeled here; production has no byte-only bypass option.
        for override in (patch.object(archive, 'native', side_effect=modeled),
                         patch.object(socket, 'socket', side_effect=AssertionError('External network forbidden'))):
            override.start()
            self.addCleanup(override.stop)
        self.plan = archive.create_plan(self.repo, self.first, self.second, self.exe, 'Synthetic album', 'PrimarySync')
        self.data = self.plan.data()
        self.run = Path(self.data['run'])
        self.files = downloader.DownloadFiles(self.plan, downloader.ReadOnlyTransport())

    def seed(self):
        for number, name in enumerate(('original.heic', 'edited.heic', 'live.mov', 'video.mov', 'unknown.bin')):
            path = self.files.stage / name
            path.write_bytes(f'synthetic bytes {number}'.encode())
            self.files.files[name] = 'full-asset-' + str(number)
            self.files.assets['full-asset-' + str(number)] = ('invented',)
        return self.files.complete('modeled-account')

    def finish(self):
        with patch('builtins.input', side_effect=AssertionError('Unexpected confirmation')), redirect_stdout(io.StringIO()):
            return archive.finish(self.plan)


class ArchiveTests(ArchiveFixture):
    def test_single_archive_confirmation(self):
        def worker(*args, **kwargs):
            self.seed()
            return 0

        with patch.object(archive.subprocess, 'call', side_effect=worker) as start, redirect_stdout(io.StringIO()):
            with patch('builtins.input', return_value=''), self.assertRaises(archive.Cancelled):
                archive.run_archive(self.plan, resume=False)
            start.assert_not_called()
            self.assertFalse((self.run / 'download-started.json').exists())
            with patch('builtins.input', side_effect=['y']) as choice:
                archive.run_archive(self.plan, resume=False)
            self.assertIn('copy it to the second drive and deep-verify', choice.call_args.args[0])
            with patch('builtins.input', side_effect=['y']) as resume:
                archive.run_archive(self.plan, resume=True)
            self.assertIn('Resume local', resume.call_args.args[0])
            start.assert_called_once()

    def test_archive_and_verify_only_resume(self):
        receipt = self.seed()
        result = self.finish()
        self.assertEqual(result['files'], 5)
        self.assertEqual(result['bytes'], receipt['bytes'])
        self.assertEqual(result['limits'], archive.LIMITS)
        self.assertEqual(result['limits']['cloud_removal'], 'UNAVAILABLE')
        for name in ('download-manifest.jsonl', 'download-complete.json'):
            self.assertEqual(len({archive.hash_file(Path(output) / name) for output in self.data['outputs']}), 1)
        self.assertEqual(archive.file_set(self.files.stage), set())
        for name in self.files.files:
            first = Path(self.data['primary']) / 'media' / name
            second = Path(self.data['secondary']) / 'media' / name
            self.assertEqual(archive.hash_file(first), archive.hash_file(second))
        self.assertTrue(all('--allow-unverified-devices' not in args for args in self.commands))
        self.plan = archive.load_plan(self.run)
        self.commands.clear()
        with patch.object(archive.subprocess, 'call', side_effect=AssertionError('Resume must not authenticate')):
            resumed = self.finish()
        self.assertGreater(resumed['verification_run'], result['verification_run'])
        self.assertFalse(any('replicate' in args for args in self.commands))

    def test_incomplete_download_never_copies(self):
        self.files.stage.joinpath('incomplete.part').write_bytes(b'partial')
        self.commands.clear()
        with self.assertRaises(FileNotFoundError):
            self.finish()
        self.assertEqual(self.commands, [])
        self.assertEqual(archive.file_set(Path(self.data['primary']) / 'media'), set())
        self.assertEqual(archive.file_set(Path(self.data['secondary']) / 'media'), set())

    def test_publication_resumes_without_overwrites(self):
        _, entries = (self.seed(), archive.read_download(self.plan)[1])
        move = archive.move_new
        seen = []
        def interrupted(source, target):
            if seen:
                raise OSError('Synthetic interruption')
            seen.append(target)
            move(source, target)
        with patch.object(archive, 'move_new', side_effect=interrupted), self.assertRaises(OSError):
            self.finish()
        before = archive.hash_file(seen[0])
        self.assertEqual(len(archive.file_set(Path(self.data['primary']) / 'media')), 1)
        self.finish()
        self.assertEqual(before, archive.hash_file(seen[0]))
        self.assertEqual(len(entries), 5)

    def test_changed_files_block_before_copy(self):
        self.seed()
        for case in ('bytes', 'extra', 'collision', 'manifest', 'link'):
            with self.subTest(case=case):
                # Fresh cycle/evidence keeps each failure at the intended guard.
                if case != 'bytes':
                    self.plan = archive.create_plan(self.repo, self.first, self.second, self.exe, 'Synthetic album', 'PrimarySync')
                    self.data = self.plan.data()
                    self.run = Path(self.data['run'])
                    self.files = downloader.DownloadFiles(self.plan, downloader.ReadOnlyTransport())
                    self.seed()
                target = Path(self.data['primary']) / 'media' / 'original.heic'
                expected = self.files.stage / 'original.heic'
                if case == 'bytes':
                    expected.write_bytes(b'changed')
                    finding = 'Staged download bytes changed'
                elif case == 'extra':
                    self.files.stage.joinpath('extra.bin').write_bytes(b'extra')
                    finding = 'file set changed'
                elif case == 'collision':
                    target.write_bytes(b'do not overwrite')
                    finding = 'Existing primary bytes differ'
                elif case == 'manifest':
                    self.run.joinpath('download-manifest.jsonl').write_bytes(b'changed')
                    finding = 'receipt is missing or changed'
                else:
                    expected.unlink()
                    if os.name == 'nt':
                        # Directory junctions exercise the reparse guard without Developer Mode.
                        subprocess.run(['cmd', '/C', 'mklink', '/J', str(expected), str(self.run)],
                                       check=True, capture_output=True)
                    else:
                        os.symlink(self.run / 'archive-plan.json', expected)
                    finding = 'link|reparse'
                self.commands.clear()
                with self.assertRaisesRegex(archive.Blocked, finding):
                    self.finish()
                self.assertEqual(self.commands, [])
                if case == 'collision':
                    self.assertEqual(target.read_bytes(), b'do not overwrite')

    def test_topology_and_binding_remain_required(self):
        self.seed()
        with patch.object(archive, 'independent', return_value=False), self.assertRaisesRegex(archive.Blocked, 'physical-drive'):
            self.finish()
        self.assertFalse(any(args[0] == 'replicate' for args in self.commands))
        plan_path = Path(self.data['outputs'][-1]) / 'archive-plan.json'
        plan_path.write_text('{}', encoding='utf-8')
        with self.assertRaises((archive.Blocked, KeyError)):
            archive.load_plan(self.run)

    def test_late_drift_cannot_claim_download(self):
        self.seed()
        native = archive.native
        changed = False
        def edit(data, *args):
            nonlocal changed
            if not changed:
                path = Path(data['primary']) / 'media' / 'original.heic'
                path.write_bytes(b'x' * path.stat().st_size)
                changed = True
            return native(data, *args)
        with patch.object(archive, 'native', side_effect=edit), self.assertRaisesRegex(archive.Blocked, 'frozen download'):
            self.finish()
        self.assertFalse(list(self.run.glob('archive-result-*.json')))

    def test_run_lock_excludes_other_writers(self):
        with archive.owned_run(self.plan):
            with self.assertRaisesRegex(archive.Blocked, 'another process'), archive.owned_run(self.plan):
                self.fail('Second writer acquired the lock')
        with archive.owned_run(self.plan):
            pass

    def test_failed_result_requires_fresh_verification(self):
        self.seed()
        write = archive.write_new
        def fail(path, value):
            if path.name.startswith('archive-result-') and path.parent == Path(self.data['outputs'][-1]):
                raise OSError('Synthetic result publication failure')
            write(path, value)
        with patch.object(archive, 'write_new', side_effect=fail), self.assertRaises(OSError):
            self.finish()
        before = {path: path.read_bytes() for path in self.run.glob('archive-result-*.json')}
        self.commands.clear()
        self.finish()
        self.assertFalse(any('replicate' in args for args in self.commands))
        self.assertEqual(before, {path: path.read_bytes() for path in before})

    def test_replaced_root_blocks_publication(self):
        self.seed()
        root = Path(self.data['primary']) / 'media'
        root.rename(root.with_name('previous-media'))
        root.mkdir()
        with self.assertRaisesRegex(archive.Blocked, 'folder identity changed'):
            self.finish()
        self.assertEqual(len(archive.file_set(self.files.stage)), 5)
        self.assertEqual(archive.file_set(root), set())


class DownloaderTests(ArchiveFixture):
    def setUp(self):
        super().setUp()
        override = patch.object(downloader, 'INTERVAL', 0)
        override.start()
        self.addCleanup(override.stop)

    def test_pinned_configuration_excludes_mutations(self):
        global_config, users = downloader.configs(self.plan, 'fake@example.invalid', self.run)
        user, = users
        self.assertEqual([s.value for s in user.sizes], ['original', 'adjusted', 'alternative'])
        self.assertEqual(user.live_photo_size.value, 'original')
        self.assertEqual(user.albums, ['Synthetic album'])
        self.assertEqual(user.library, 'PrimarySync')
        self.assertEqual([p.value for p in global_config.password_providers], ['console'])
        for flag in ('auto_delete', 'prune_orphans', 'delete_after_download', 'delete_list', 'keep_icloud_recent_days',
                     'xmp_sidecar', 'set_exif_datetime', 'skip_photos', 'skip_videos', 'skip_live_photos'):
            self.assertFalse(getattr(user, flag), flag)

    def photo(self, identity='ABCDEFG-first', name='IMG_0001.HEIC'):
        from pyicloud_ipd.version_size import AssetVersionSize, LivePhotoVersionSize
        from pyicloud_ipd.item_type import AssetItemType
        self.bodies = {}
        versions = {}
        for key, kind in ((AssetVersionSize.ORIGINAL, 'public.heic'), (AssetVersionSize.ADJUSTED, 'public.heic'),
                          (AssetVersionSize.ALTERNATIVE, 'public.jpeg'), (LivePhotoVersionSize.ORIGINAL, 'com.apple.quicktime-movie')):
            payload = f'unchanged {key} bytes'.encode()
            url = 'https://cvws.icloud-content.com/' + str(len(versions))
            self.bodies[url] = payload
            versions[key] = SimpleNamespace(size=len(payload), url=url, type=kind,
                                           checksum=base64.b64encode(hashlib.sha1(payload).digest()).decode())
        from pyicloud_ipd.services.photos import download_asset, apply_raw_policy
        return SimpleNamespace(filename=name, id=identity, versions=versions, created=datetime(2001, 1, 1, tzinfo=timezone.utc),
                               item_type=AssetItemType.IMAGE, item_type_extension='HEIC', is_screenshot=False, download=download_asset,
                               calculate_filename=lambda: name,
                               versions_with_raw_policy=lambda policy: apply_raw_policy(versions, policy),
                               _asset_record={'recordName': identity, 'recordChangeTag': 'asset-tag'},
                               _master_record={'recordName': 'master-' + identity, 'recordChangeTag': 'master-tag'})

    def arguments(self, photo, session):
        from icloudpd import base
        from icloudpd.counter import Counter
        global_config, (user,) = downloader.configs(self.plan, 'fake@example.invalid', self.run)
        return dict(logger=logging.getLogger('icloudpd'), folder_structure=user.folder_structure, directory=user.directory,
                    primary_sizes=user.sizes, force_size=user.force_size, only_print_filenames=False, set_exif_datetime=False,
                    skip_live_photos=False, live_photo_size=user.live_photo_size, dry_run=False, file_match_policy=user.file_match_policy,
                    xmp_sidecar=False, lp_filename_generator=base.lp_filename_concatinator,
                    filename_builder=base.create_filename_builder(user.file_match_policy, lambda name: name), raw_policy=user.align_raw,
                    icloud=SimpleNamespace(photos=SimpleNamespace(session=session)), counter=Counter(), photo=photo)

    def response(self, _adapter, request, **kwargs):
        self.calls.append(request.url)
        self.assertIs(kwargs['verify'], True)
        self.assertEqual(kwargs['proxies'], {})
        response = Response()
        response.status_code = getattr(self, 'status', 200)
        payload = self.bodies.get(request.url, b'{}')
        if getattr(self, 'short', False):
            payload = payload[:-1]
        response.raw = io.BytesIO(payload)
        response.request, response.url = request, request.url
        self.addCleanup(response.raw.close)
        return response

    def test_variants_and_full_identity_collisions(self):
        from icloudpd import base, download as upstream
        photo = self.photo()
        self.calls = []
        transport = self.files.transport
        media = upstream.download_media
        with Session() as session, patch.object(HTTPAdapter, 'send', side_effect=self.response, autospec=True), transport.guard(), \
                patch.object(upstream, 'download_media', lambda *a, **kw: self.files.media(media, *a, **kw)), \
                patch.object(upstream, 'download_response_to_path', self.files.save_response):
            result = self.files.builder(base.download_builder, **self.arguments(photo, session))
            self.assertTrue(result.present)
            self.assertEqual(len(result.expected_paths), 4)
            self.assertEqual(len(self.calls), 4)
            self.assertEqual({Path(p).read_bytes() for p in result.expected_paths}, set(self.bodies.values()))
            changed = copy.deepcopy(photo)
            next(iter(changed.versions.values())).size += 1
            with self.assertRaisesRegex(archive.Blocked, 'resources changed'):
                self.files.builder(base.download_builder, **self.arguments(changed, session))
            self.assertEqual(len(self.calls), 4)
            collision = self.photo('ABCDEFG-second')  # Same seven-character naming prefix; different full ID.
            with self.assertRaisesRegex(archive.Blocked, 'collide'):
                self.files.builder(base.download_builder, **self.arguments(collision, session))
            self.assertEqual(len(self.calls), 4)

    def test_failed_stream_never_publishes_receipt(self):
        from icloudpd import base, download as upstream
        photo = self.photo()
        self.calls, self.short = [], True
        media = upstream.download_media
        with Session() as session, patch.object(HTTPAdapter, 'send', side_effect=self.response, autospec=True), self.files.transport.guard(), \
                patch.object(upstream, 'download_media', lambda *a, **kw: self.files.media(media, *a, **kw)), \
                patch.object(upstream, 'download_response_to_path', self.files.save_response), \
                self.assertRaisesRegex(archive.Blocked, 'Incomplete download'):
            self.files.builder(base.download_builder, **self.arguments(photo, session))
        self.assertEqual(len(self.calls), 1)
        with self.assertRaisesRegex(archive.Blocked, 'missing, extra or partial'):
            self.files.complete('modeled-account')
        self.assertFalse(self.run.joinpath('download-complete.json').exists())
        self.assertEqual(archive.file_set(Path(self.data['primary']) / 'media'), set())

    def test_transport_blocks_modification_and_throttling(self):
        transport = self.files.transport
        transport.root = 'https://p01-ckdatabasews.icloud.com'
        self.calls, self.bodies, self.status = [], {}, 429
        adapter = HTTPAdapter()
        with patch.object(HTTPAdapter, 'send', side_effect=self.response, autospec=True), transport.guard():
            query = Request('POST', transport.root + '/database/1/com.apple.photos.cloud/production/private/records/query', data='{}').prepare()
            with self.assertRaisesRegex(archive.Blocked, 'server-requested pause'):
                adapter.send(query)
            with self.assertRaisesRegex(archive.Blocked, 'refused before sending'):
                adapter.send(query)
        self.assertEqual(len(self.calls), 1)
        for suffix in ('records/modify', 'records/delete', 'records/expunge'):
            transport = downloader.ReadOnlyTransport()
            transport.root = 'https://p01-ckdatabasews.icloud.com'
            request = Request('POST', transport.root + '/database/1/com.apple.photos.cloud/production/private/' + suffix, data='{}').prepare()
            with self.subTest(suffix=suffix), patch.object(HTTPAdapter, 'send') as send, transport.guard(), \
                    self.assertRaisesRegex(archive.Blocked, 'refused before sending'):
                adapter.send(request)
            send.assert_not_called()
        clock, starts = [10.0], []
        transport = downloader.ReadOnlyTransport()
        self.status = 200
        request = Request('POST', 'https://setup.icloud.com/setup/ws/1/validate', data='{}').prepare()
        def timed(*args, **kwargs):
            starts.append(clock[0])
            return self.response(*args, **kwargs)
        with patch.object(downloader, 'INTERVAL', 1.0), patch.object(downloader.time, 'monotonic', side_effect=lambda: clock[0]), \
                patch.object(downloader.time, 'sleep', side_effect=lambda seconds: clock.__setitem__(0, clock[0] + seconds)), \
                patch.object(HTTPAdapter, 'send', side_effect=timed, autospec=True), transport.guard():
            adapter.send(request).close()
            adapter.send(request).close()
        self.assertEqual(starts, [10.0, 11.0])

    def test_archive_validates_shared_session(self):
        from icloudpd import base
        import session_cache
        email = 'fake@example.invalid'
        archive.write_new(self.run / 'download-started.json', archive.canonical({'plan_sha256': self.plan.sha256}))
        with session_cache.session_cache(self.run.parent, email) as cached:
            (cached.path / 'session.json').write_text(json.dumps({'session_token': secrets.token_urlsafe(24)}))
            (cached.path / 'cookies.lwp').write_text('#LWP-Cookies-2.0\n')
            expiry = cached.accept('123', fresh=True)

        def core(logger, status, config, user, providers, *_args):
            base.authenticator(logger, config.domain, {k.value: v for k, v in providers.items()},
                               config.mfa_provider, status, user.username, lambda: None,
                               cookie_directory=user.cookie_directory)
            return 0

        response = Response()
        response.status_code = 200
        response.request = Request('POST', 'https://setup.icloud.com/setup/ws/1/validate').prepare()
        response.headers['Content-Type'] = 'application/json'
        response.raw = io.BytesIO(json.dumps({'dsInfo': {'dsid': '123'}, 'webservices': {
            'ckdatabasews': {'url': 'https://p01-ckdatabasews.icloud.com'}}}).encode())
        with patch.object(base, 'core_single_run', side_effect=core), \
                patch.object(HTTPAdapter, 'send', return_value=response) as send, \
                patch('builtins.input', side_effect=[email]), patch.object(downloader, 'password_prompt') as password, \
                patch.object(downloader.DownloadFiles, 'complete') as complete, redirect_stdout(io.StringIO()), \
                patch('session_cache.time.time', return_value=expiry - 60):
            downloader.download(self.plan)
            password.assert_not_called()
            send.assert_called_once()
            self.assertEqual(send.call_args.args[1].url, 'https://setup.icloud.com/setup/ws/1/validate')
            complete.assert_called_once_with(archive.digest('123'))
            self.assertEqual(session_cache.valid_marker(cached.path, expiry - 1)['authenticated_at'],
                             expiry - session_cache.LIFETIME)
            self.assertIsNone(session_cache.valid_marker(cached.path, expiry))

    def test_first_sign_in_uses_shared_prompts(self):
        from icloudpd import authentication, base
        from pyicloud_ipd.exceptions import PyiCloudFailedLoginException

        archive.write_new(self.run / 'download-started.json', archive.canonical({'plan_sha256': self.plan.sha256}))

        def authenticate(*args, **kwargs):
            self.assertEqual(base.ask_password_in_console('unused'), ' synthetic password ')
            self.assertEqual(authentication.prompt_string('Verification'), '012345')
            raise PyiCloudFailedLoginException('SECRET')

        def core(*args, **kwargs):
            base.authenticator()

        with patch.object(base, 'core_single_run', side_effect=core), \
                patch.object(base, 'authenticator', side_effect=authenticate), \
                patch('builtins.input', side_effect=['fake@example.invalid', '012345']) as visible, \
                patch.object(downloader, 'password_prompt', return_value=' synthetic password ') as password, \
                self.assertRaisesRegex(archive.Blocked, 'SIGN_IN_FAILED') as failure:
            downloader.download(self.plan)
        password.assert_called_once_with()
        self.assertIn('visible as you type', visible.call_args_list[0].args[0])
        self.assertIn('visible in terminal', visible.call_args_list[1].args[0])
        self.assertNotIn('SECRET', str(failure.exception))
        self.assertFalse((self.run / 'download-complete.json').exists())

    def test_worker_failure_hides_provider_details(self):
        for case in ('exception', 'warning'):
            plan = archive.create_plan(self.repo, self.first, self.second, self.exe, 'Synthetic album', 'PrimarySync')
            run = Path(plan.data()['run'])
            archive.write_new(run / 'download-started.json', archive.canonical({'plan_sha256': plan.sha256}))
            def failed(global_config, users):
                if case == 'warning':
                    from icloudpd import base
                    base.create_logger(global_config).warning('SECRET_SIGNED_URL')
                raise RuntimeError('SECRET_SIGNED_URL')
            with self.subTest(case=case), redirect_stderr(io.StringIO()) as output, \
                    patch.object(sys, 'argv', ['downloader.py', '--run', str(run)]), \
                    patch.object(sys.stdin, 'isatty', return_value=True), patch.object(sys.stderr, 'isatty', return_value=True), \
                    patch('builtins.input', return_value='fake@example.invalid') as email, \
                    patch('icloudpd.base.run_with_configs', side_effect=failed) as provider:
                self.assertEqual(downloader.main(), 1)
            provider.assert_called_once()
            self.assertIn('visible as you type', email.call_args.args[0])
            self.assertNotIn('SECRET', output.getvalue())
            if case == 'warning':
                self.assertIn('warning or failure', output.getvalue())
            self.assertFalse(run.joinpath('download-complete.json').exists())
            self.assertFalse(list(run.glob('archive-auth-*')))

    def test_worker_downloads_then_verifies_locally(self):
        from icloudpd import base
        from icloudpd.counter import Counter
        photo = self.photo()
        self.calls = []
        archive.write_new(self.run / 'download-started.json', archive.canonical({'plan_sha256': self.plan.sha256}))
        with Session() as session:
            service = SimpleNamespace(data={'dsInfo': {'dsid': 'synthetic-account'}}, params={'dsid': 'synthetic-account'}, session=session,
                                      requires_2fa=False, requires_2sa=False, photos=SimpleNamespace(session=session),
                                      _get_webservice_url=lambda _: 'https://p01-ckdatabasews.icloud.com')
            def core(logger, status, global_config, user, providers, passer, download_photo, notifier, lp_filename):
                connected = base.authenticator()  # Worker validates the returned account and service root.
                self.assertIs(connected, service)
                self.assertIsNone(user.delete_list)
                self.assertEqual(set(providers), {global_config.password_providers[0]})
                result = download_photo(connected, Counter(), photo)
                self.assertTrue(result.present)
                return 0
            with patch.object(base, 'authenticator', return_value=service), patch.object(base, 'core_single_run', side_effect=core), \
                    patch.object(HTTPAdapter, 'send', side_effect=self.response, autospec=True), \
                    patch('builtins.input', return_value='fake@example.invalid') as email, redirect_stdout(io.StringIO()) as output:
                receipt = downloader.download(self.plan)
                self.assertNotIn('fake@example.invalid', output.getvalue())
        self.assertEqual((receipt['assets'], receipt['files'], len(self.calls)), (1, 4, 4))
        self.assertFalse(list(self.run.glob('archive-auth-*')))
        result = self.finish()
        self.assertEqual(result['files'], 4)
        self.assertEqual(result['limits']['cloud_coverage'], 'NOT VERIFIED')


if __name__ == '__main__':
    unittest.main()
