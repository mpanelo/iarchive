"""Guard the pinned upstream downloader. Only this process may authenticate."""

import argparse
import base64
from contextlib import ExitStack, contextmanager
from importlib.metadata import version
import inspect
import json
import logging
import os
from pathlib import Path
import shutil
import sys
import time
import unicodedata
from unittest.mock import patch
from urllib.parse import urlsplit

from archive import (Blocked, REPO, canonical, destination, digest, exclusive_lock, file_set, hash_file,
                     label, load_input, load_plan, move_new, safe_path, write_new)

sys.path.insert(0, str(REPO / 'tools/cloud-probe'))
from probe import AUTH_REQUESTS, PIN, authenticated_account
from auth_diagnostics import error_category
from cloud_prompts import Cancelled, account_email, password_prompt, verification_code
from session_cache import CachedService, session_cache

INTERVAL = 1.0

class ReadOnlyTransport:
    def __init__(self):
        self.root = None
        self.downloads = set()
        self.last = None
        self.stopped = False
        self.requests = 0

    def permit_download(self, url):
        from requests import Request
        parsed = urlsplit(url)
        if (parsed.scheme != 'https' or parsed.port not in (None, 443) or parsed.username or parsed.password
                or parsed.fragment or not parsed.hostname or not parsed.hostname.endswith('.icloud-content.com')):
            raise Blocked('Download URL is outside the read-only archive scope')
        self.downloads.add(Request('GET', url).prepare().url)

    def allowed(self, request):
        parsed = urlsplit(request.url)
        if parsed.scheme != 'https' or parsed.port not in (None, 443) or parsed.username or parsed.password or parsed.fragment:
            return False
        if (request.method, parsed.hostname, parsed.path) in AUTH_REQUESTS:
            return True
        if request.method == 'GET' and request.url in self.downloads and request.headers.get('Range') == 'bytes=0-':
            self.downloads.remove(request.url)
            return True
        if self.root is None:
            return False
        root = urlsplit(self.root)
        endpoints = {root.path.rstrip('/') + f'/database/1/com.apple.photos.cloud/production/{scope}/{suffix}'
                     for scope in ('private', 'shared')
                     for suffix in ('zones/list', 'records/query', 'internal/records/query/batch')}
        return request.method == 'POST' and parsed.hostname == root.hostname and parsed.path in endpoints

    @contextmanager
    def guard(self):
        from requests import Response
        from requests.adapters import HTTPAdapter
        send = HTTPAdapter.send
        chunks = Response.iter_content

        def guarded(adapter, request, **kwargs):
            if self.stopped or type(adapter) is not HTTPAdapter or adapter.max_retries.total != 0 or not self.allowed(request):
                self.stopped = True
                raise Blocked('A request was refused before sending; cloud modification is unavailable')
            if self.last is not None:
                delay = INTERVAL - (time.monotonic() - self.last)
                if delay > 0:
                    time.sleep(delay)
            self.last = time.monotonic()
            self.requests += 1
            kwargs.update(verify=True, cert=None, proxies={}, timeout=(10, 60))
            try:
                response = send(adapter, request, **kwargs)
            except Exception:
                self.stopped = True
                raise Blocked('Archive connection failed; no automatic retry') from None
            if 300 <= response.status_code < 400 or response.status_code in (429, 503) or response.headers.get('Retry-After'):
                self.stopped = True
                response.close()
                raise Blocked('Redirect or server-requested pause; no automatic archive retry')
            return response

        def bounded(response, *args, **kwargs):
            total = 0
            try:
                for chunk in chunks(response, *args, **kwargs):
                    total += len(chunk)
                    if response.request.method != 'GET' and total > 16 * 1024**2:
                        raise Blocked('Metadata response exceeds the archive bound')
                    yield chunk
            except Exception:
                self.stopped = True
                raise Blocked('Archive response was interrupted or exceeded its bound; no retry') from None

        with patch.object(HTTPAdapter, 'send', guarded), patch.object(Response, 'iter_content', bounded):
            yield


class StopOnFinding(logging.Handler):
    def emit(self, record):
        # Do not retain provider error text, signed URLs or response bodies.
        raise Blocked('The downloader reported a warning or failure; the archive is incomplete')


def configs(plan, account, cookies):
    from icloudpd.cli import parse
    data = plan.data()
    # No configuration files, arbitrary arguments, keyring, metadata edits,
    # pruning, deletion, watch mode or partial-library optimizations.
    result = parse(['--log-level', 'info', '--no-progress-bar', '--password-provider', 'console',
                  '--mfa-provider', 'console', '--directory', str(Path(data['primary']) / 'downloads'),
                  '--cookie-directory', str(cookies), '--library', label(data['library']), '--album', label(data['album']),
                  '--size', 'original', '--size', 'adjusted', '--size', 'alternative',
                  '--live-photo-size', 'original', '--file-match-policy', 'name-id7',
                  '--folder-structure', '{:%Y/%m/%d}', '--username', label(account)])
    global_config, users = result
    if len(users) != 1 or global_config.watch_with_interval is not None or global_config.webui_api:
        raise Blocked('Unexpected downloader configuration')
    forbidden = ('auth_only', 'auto_delete', 'prune_orphans', 'prune_orphans_adopt_existing', 'delete_after_download',
                 'keep_icloud_recent_days', 'delete_list', 'set_exif_datetime', 'xmp_sidecar', 'xmp_sidecar_only',
                 'skip_videos', 'skip_photos', 'skip_live_photos', 'skip_screenshots', 'skip_created_before', 'skip_created_after',
                 'recent', 'until_found', 'ignore_indexing_state', 'notification_script', 'exclude_filenames',
                 'notification_email', 'notification_email_from', 'smtp_username', 'smtp_password',
                 'live_photo_directory', 'screenshot_directory', 'video_directory', 'dry_run', 'force_size')
    if any(getattr(users[0], key) for key in forbidden):
        raise Blocked('Downloader attempted an excluded operation or filter')
    return result


class DownloadFiles:
    """Bind upstream paths to full IDs and never publish over existing bytes."""
    def __init__(self, plan, transport):
        self.plan, self.transport = plan, transport
        self.stage = safe_path(Path(plan.data()['primary']) / 'downloads')
        self.owners, self.assets, self.files, self.versions = {}, {}, {}, {}
        self.resource_starts = 0

    def relative(self, path):
        name = Path(os.path.abspath(path)).relative_to(self.stage).as_posix()
        destination(self.stage, name)
        return name

    def builder(self, original, *args, **kwargs):
        bound = inspect.signature(original).bind(*args, **kwargs).arguments
        photo = bound['photo']
        identity = tuple(record[key] for record in (photo._asset_record, photo._master_record)
                         for key in ('recordName', 'recordChangeTag'))
        if any(not isinstance(value, str) or not value or len(value) > 4096 for value in identity):
            raise Blocked('Full asset/master identity is unavailable')
        key = identity[0]
        if len(self.assets) >= 100_000 and key not in self.assets:
            raise Blocked('Album exceeds the 100,000-item archive pilot bound')
        if key in self.assets and self.assets[key] != identity:
            raise Blocked('An asset changed during the download')
        versions = sorted((str(kind), item.size, item.type, item.checksum) for kind, item in photo.versions.items())
        signature = digest(versions)  # Signed URL rotation is deliberately excluded.
        if key in self.versions and self.versions[key] != signature:
            raise Blocked('Observed asset resources changed during the download')
        self.versions[key] = signature
        self.assets[key] = identity
        preview = original(*args, **{**kwargs, 'inspect_only': True})
        for path in preview.expected_paths:
            name = self.relative(path)
            folded = unicodedata.normalize('NFC', name).casefold()
            if folded in self.owners and self.owners[folded] != key:
                raise Blocked('Different cloud assets collide at one filename; no files overwritten')
            self.owners[folded] = key
        result = original(*args, **kwargs)
        if not result.present or not result.expected_paths:
            raise Blocked('An observed asset was not completely downloaded')
        for path in result.expected_paths:
            self.files[self.relative(path)] = key
        if len(self.files) > 100_000:
            raise Blocked('Album exceeds the 100,000-file archive pilot bound')
        return result

    def media(self, original, *args, **kwargs):
        bound = inspect.signature(original).bind(*args, **kwargs).arguments
        self.relative(bound['download_path'])
        item = bound['version']
        if type(item.size) is not int or item.size <= 0 or shutil.disk_usage(self.stage).free < item.size + 64 * 1024**2:
            raise Blocked('Download size is unknown or primary free space is insufficient')
        temporary = Path(bound['download_path']).parent / (base64.b32encode(base64.b64decode(item.checksum)).decode() + '.part')
        self.relative(temporary)
        if os.path.lexists(temporary) or os.path.lexists(bound['download_path']):
            raise Blocked('An unexpected download or partial already exists; no overwrite or append')
        self.resource_starts += 1
        print(f'Downloading file {self.resource_starts} ({item.size:,} bytes)...', flush=True)
        self.transport.permit_download(item.url)
        return original(*args, **kwargs)

    def save_response(self, response, temp_download_path, append_mode, download_path, created_date, expected_size=None):
        from icloudpd.download import update_mtime
        self.relative(temp_download_path)
        self.relative(download_path)
        if append_mode or type(expected_size) is not int or expected_size <= 0:
            raise Blocked('Partial downloads are retained; use a fresh cycle instead of appending')
        target, temporary = Path(download_path), Path(temp_download_path)
        safe_path(temporary.parent)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        total = 0
        with os.fdopen(descriptor, 'wb') as stream:
            for block in response.iter_content(chunk_size=1024 * 1024):
                total += len(block)
                if total > expected_size:
                    raise Blocked('Download exceeded the observed resource size')
                stream.write(block)
            stream.flush()
            os.fsync(stream.fileno())
        if total != expected_size:
            raise Blocked('Incomplete download retained outside media')
        move_new(temporary, target)
        update_mtime(created_date, str(target))
        return True

    def complete(self, account_digest):
        data = self.plan.data()
        if not self.assets or not self.files or file_set(self.stage) != set(self.files):
            raise Blocked('Downloaded files are missing, extra or partial')
        manifest = Path(data['run']) / 'download-manifest.jsonl'
        total = 0
        with manifest.open('xb') as stream:
            for name, owner in sorted(self.files.items()):
                size, sha = hash_file(destination(self.stage, name))
                stream.write((canonical({'relative_path': name, 'bytes': size, 'sha256': sha, 'asset_id': owner,
                                         'asset_master_identity': self.assets[owner]}) + '\n').encode())
                total += size
            stream.flush()
            os.fsync(stream.fileno())
        receipt = {'schema': 1, 'complete': True, 'plan_sha256': self.plan.sha256, 'provider_version': PIN,
                   'account_sha256': account_digest, 'assets': len(self.assets), 'files': len(self.files), 'bytes': total,
                   'manifest_sha256': hash_file(manifest)[1], 'requests': self.transport.requests}
        write_new(Path(data['run']) / 'download-complete.json', canonical(receipt))
        return receipt


def download(plan):
    # Serialize network work in this checkout, including an orphaned worker if
    # its launching process was interrupted. Authentication has a separate lock.
    with exclusive_lock(Path(plan.data()['run']).parent / 'archive-download.lock'):
        return _download(plan)


def _download(plan):
    if version('icloudpd') != PIN:
        raise Blocked('The locked downloader version is required')
    from icloudpd import authentication, base, download as upstream
    transport = ReadOnlyTransport()
    files = DownloadFiles(plan, transport)
    if file_set(files.stage):
        raise Blocked('Download staging must be empty; never reuse an interrupted download')
    data = plan.data()
    if load_input(Path(data['run']) / 'download-started.json')[0] != {'plan_sha256': plan.sha256}:
        raise Blocked('Download intent differs from the plan')
    write_new(Path(data['run']) / 'worker-started.json', canonical({'plan_sha256': plan.sha256}))
    account = label(account_email())
    fresh = False
    identity = []
    authenticate = base.authenticator

    def signed_in(*args, **kwargs):
        try:
            service = authenticate(*args, **kwargs)
        except (Cancelled, Blocked):
            raise
        except Exception as error:
            raise Blocked(f'Sign-in failed ({error_category(error)}). Check the account and connection') from None
        stack.callback(service.session.close)
        if service.requires_2fa or service.requires_2sa:
            raise Blocked('Account verification is incomplete')
        root = service._get_webservice_url('ckdatabasews').rstrip('/')
        parsed = urlsplit(root)
        if parsed.scheme != 'https' or not parsed.hostname or not parsed.hostname.endswith('.icloud.com') or parsed.query or parsed.fragment:
            raise Blocked('Authenticated Photos service is unavailable')
        transport.root = root
        account_id = authenticated_account(service)
        current = digest(account_id)
        if identity and current != identity[0]:
            raise Blocked('Authenticated account changed')
        if not identity:
            cached.accept(account_id, fresh=fresh)
            identity.append(current)
            print('Saved session validated.' if cached.previous and not fresh else 'Signed in.')
        return service

    def password(_account):
        nonlocal fresh
        fresh = True
        return password_prompt()

    finding = StopOnFinding(level=logging.WARNING)
    logs = [logging.getLogger(name) for name in ('icloudpd', 'pyicloud_ipd')]
    with session_cache(Path(data['run']).parent, account) as cached, ExitStack() as stack:
        global_config, users = configs(plan, account, cached.path)
        builder, media = base.download_builder, upstream.download_media
        for logger in logs:
            logger.addHandler(finding)
            stack.callback(logger.removeHandler, finding)
            previous = logger.propagate
            logger.propagate = False  # No raw account names, filenames or provider bodies in progress output.
            stack.callback(setattr, logger, 'propagate', previous)
        stack.enter_context(transport.guard())
        stack.enter_context(patch.object(authentication, 'PyiCloudService', CachedService))
        stack.enter_context(patch.object(authentication, 'prompt_string', verification_code))
        stack.enter_context(patch.object(base, 'authenticator', signed_in))
        stack.enter_context(patch.object(base, 'ask_password_in_console', password))
        stack.enter_context(patch.object(base, 'download_builder', lambda *a, **kw: files.builder(builder, *a, **kw)))
        stack.enter_context(patch.object(upstream, 'download_media', lambda *a, **kw: files.media(media, *a, **kw)))
        stack.enter_context(patch.object(upstream, 'download_response_to_path', files.save_response))
        code = base.run_with_configs(global_config, users)
        if code != 0 or transport.stopped or len(identity) != 1:
            raise Blocked('Downloader did not finish successfully')
    return files.complete(identity[0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True, type=Path)
    args = parser.parse_args()
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise Blocked('Interactive sign-in is required')
        download(load_plan(args.run))
        return 0
    except Cancelled:
        print('Sign-in cancelled.', file=sys.stderr)
        return 1
    except Blocked as error:
        print(f'Download stopped: {error}. No completion claimed; keep the run private.', file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print('Download stopped; no archive completion claimed. Keep the run private and start a fresh cycle.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
