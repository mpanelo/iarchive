"""Prepare the disposable five-item trial; stop at local review, never removal."""

import json
import os
from pathlib import Path
import re
import shutil
import sys
import webbrowser

from cloud_metadata import CloudMetadata
from download_observed import download, frozen
from album import find_album
from conflict import read_report
from originals import MAX_VARIANT_TOTAL_BYTES, open_new, read_file
from prepare_review import ReviewDraft
from probe import authenticated_account, save_new
from prompts import Cancelled, confirm
from prototype import Blocked, disjoint, file_set, hash_file, media_path, safe_path
import reconcile as evidence
from review import serve


ITEM_COUNT = 5
REPO = Path(__file__).resolve().parents[2]


class CapturedBaseline:
    """An immutable capture from this session, not a preflight approval receipt."""

    def __init__(self, repo, path):
        self.repo, self.path = repo, path
        value, self.sha256 = read_report(repo, path)
        self.payload = frozen(value)

    def data(self):
        return json.loads(self.payload)

    def check(self):
        if read_report(self.repo, self.path)[1] != self.sha256:
            raise Blocked('The approved preparation capture changed')


def drive_runs(first, second):
    """Only new empty runs in the launcher's marked working directories."""
    if first is None or second is None:
        raise Blocked('Use the Windows launcher to choose two drive roots')
    roots = tuple(safe_path(path) for path in (first, second))
    disjoint(roots)
    for root in roots:
        marker = safe_path(root.parent / '.iarchive-test-root')
        if (root.parent.name != 'iarchive-sandbox' or not re.fullmatch(r'run-[a-f0-9]{32}', root.name)
                or root.name != roots[0].name or not root.is_dir() or any(root.iterdir())
                or marker.stat().st_size != len(b'iarchive synthetic drive tests v1')
                or marker.read_bytes() != b'iarchive synthetic drive tests v1'):
            raise Blocked('Preparation requires fresh, empty marked drive runs')
    return roots


def capture_baseline(connected, repo, album):
    primary = [item['zone_id'] for item in connected.zones.get('private', [])
               if not item.get('deleted') and item['zone_id'].get('zoneName') == 'PrimarySync']
    if len(primary) != 1:
        raise Blocked('One private primary library is required')
    seed = {'scope': {'account_id': authenticated_account(connected.service), 'database': 'private',
                      'zone_id': primary[0], 'album_id': None}, 'assets': [None] * ITEM_COUNT}
    provider = CloudMetadata(connected.service, connected.root, connected.zones, album, seed, connected.pacer)
    # With no album ID the transport permits only the album-name locator query.
    with provider.transport():
        provider.scope['album_id'] = find_album(provider.service, provider.root, primary[0], album)
    data = provider.snapshot()
    frozen(data)  # Enforce every owner, resource and byte bound before asking to download.
    if len(data['assets']) != ITEM_COUNT:
        raise Blocked('The disposable album must contain exactly five items')
    path = connected.run / 'preparation-baseline-private.json'
    save_new(path, data)
    connected.summary['baseline_metadata_requests'] = provider.requests
    return CapturedBaseline(repo, path)


def primary_copy(run, first):
    """Stage outside media; publish a whole directory only after fresh hashes."""
    repo = run.parent.parent
    manifest, manifest_hash = read_report(repo, run / 'download-manifest-private.json')
    complete, _ = read_report(repo, run / 'complete.json')
    if manifest.get('complete') is not True or complete.get('manifest_sha256') != manifest_hash:
        raise Blocked('A completed unchanged download is required')
    items = manifest['resources']
    expected = set()
    for item in items:
        path = item['copy_a']
        if not re.fullmatch(r'copy-a/resource-[0-9]{2}\.(heic|heif|jpg|mov|mp4|bin)', path) or path in expected:
            raise Blocked('Download paths are not unique bounded resource names')
        expected.add(path)
    source = safe_path(run / 'copy-a')
    if file_set(source) != {path.removeprefix('copy-a/') for path in expected}:
        raise Blocked('Downloaded file set changed')
    staging, media = first / 'staging', first / 'media'
    if os.path.lexists(media):
        raise Blocked('Primary media destination already exists')
    safe_path(first)
    staging.mkdir(mode=0o700)
    for item in items:
        name = Path(item['copy_a']).name
        src, dst = media_path(source, name), staging / name
        wanted = (item['resource_size'], item['response_sha256'])
        if hash_file(src) != wanted:
            raise Blocked('Downloaded resource changed before drive copy')
        with read_file(src) as reader, open_new(dst) as writer:
            # Bounded even if a writer grows the source while it is being read.
            remaining = wanted[0]
            while remaining:
                block = reader.read(min(1024 * 1024, remaining))
                if not block:
                    raise Blocked('Downloaded resource shortened during drive copy')
                writer.write(block)
                remaining -= len(block)
            if reader.read(1):
                raise Blocked('Downloaded resource grew during drive copy')
            writer.flush()
            os.fsync(writer.fileno())
        if hash_file(src) != wanted or hash_file(dst) != wanted:
            raise Blocked('Drive staging bytes differ from the download')
    if read_report(repo, run / 'download-manifest-private.json')[1] != manifest_hash:
        raise Blocked('Download evidence changed during drive copy')
    safe_path(first)
    if os.path.lexists(media):
        raise Blocked('Primary media destination appeared during staging')
    # Windows rename refuses an existing destination. Interrupted staging remains
    # outside media and can never be imported as a completed archive.
    os.rename(staging, media)
    return safe_path(media)


def prepare_review(run, first, second, executable):
    source = primary_copy(run, first)
    target, a, b, state = second / 'media', first / 'artifacts', second / 'artifacts', run / 'state'
    for path in (target, a, b):
        safe_path(path.parent)
        path.mkdir(mode=0o700)
    cycle = 'disposable-' + first.name.removeprefix('run-')
    command = [str(executable), '--json', '--state-dir', str(state)]
    evidence.command_report([*command, 'import', '--cycle', cycle, '--source', str(source)], 'Drive import')
    replica, _ = evidence.command_report([*command, 'replicate', '--cycle', cycle, '--secondary', str(target),
                                          '--primary-artifacts', str(a), '--secondary-artifacts', str(b)], 'Drive replication')
    if replica.get('complete') is not True or replica.get('independent_physical_drives') != 'VERIFIED BY OS TOPOLOGY':
        raise Blocked('Two complete physical drive copies are required')
    report_path, downloads = run / 'resource-report-private.json', run / 'download-manifest-private.json'
    # Invoke the existing reconciliation entrypoint so its input rechecks and
    # fresh three-bundle verification remain the authoritative boundary.
    result, _ = evidence.command_report([
        sys.executable, str(Path(evidence.__file__)), '--verify-local', '--iarchive', str(executable),
        '--state-dir', str(state), '--primary-artifacts', str(a), '--secondary-artifacts', str(b),
        '--resource-report', str(report_path), '--download-manifest', str(downloads),
        '--replica-manifest', str(Path(replica['artifact_bundles'][0]) / 'manifest.jsonl')], 'Fresh reconciliation')
    if (result.get('findings') != [] or result.get('limits', {}).get('physical_drive_independence')
            != 'VERIFIED BY OS TOPOLOGY'):
        raise Blocked('Fresh physical-drive reconciliation is required')
    reconciliation = run / 'reconciliation-private.json'
    save_new(reconciliation, result)
    session = ReviewDraft(reconciliation, report_path, downloads)
    session.save(0)  # Keep all by default; nothing is selected for removal.
    return session


def prepare(args, account_session):
    first, second = drive_runs(args.primary_run, args.secondary_run)
    executable = safe_path(args.iarchive) if args.iarchive else None
    if executable is None or not executable.is_file():
        raise Blocked('Run Windows setup and tests before preparation')
    if any(shutil.disk_usage(root).free < MAX_VARIANT_TOTAL_BYTES + 32 * 1024 * 1024 for root in (first, second)):
        raise Blocked('Each drive needs at least 96 MiB free for this bounded trial')
    repo = REPO
    try:
        album = args.album if args.album is not None else input('Exact disposable album name (Enter cancels): ')
    except (EOFError, KeyboardInterrupt):
        raise Cancelled from None
    if not album.strip():
        raise Cancelled
    if len(album) > 200 or any(ord(char) < 32 for char in album):
        raise Blocked('Supply a plain album name of at most 200 characters')
    print('Prepare only five disposable album items. No Photos changes or cleanup will run.')
    print(f'Fresh drive runs: {first}\n{second}')
    print('Requests start one second apart; throttling stops without retry.')
    session = None
    try:
        with account_session(None, preparation=True) as connected:
            baseline = capture_baseline(connected, repo, album)
            resources = [item for asset in baseline.data()['assets'] for item in asset['resources']]
            print(f"Captured: {ITEM_COUNT} items, {len(resources)} resources, {sum(item['size'] for item in resources):,} bytes.")
            print('Limits: 21 resources, 32 MiB each, 64 MiB total. Private downloads also stay in this checkout.')
            confirm('Download these disposable resources and prepare both drive copies?')
            provider = CloudMetadata(connected.service, connected.root, connected.zones, album, baseline.data(), connected.pacer)
            progress = {}
            try:
                download(provider, baseline, connected.run, progress)
            finally:
                connected.summary.update({key: value for key, value in progress.items() if key != 'completed'})
                connected.summary['download_completed'] = progress.get('completed', False)
            # Completion here means downloads only; the whole preparation still
            # requires native physical-drive verification and a published review.
            connected.summary['status'] = 'verifying_drives'
            session = prepare_review(connected.run, first, second, executable)
            connected.summary['status'] = 'review_prepared'
        # Close the authenticated session before serving a local review page.
        print(f"Initial keep-all draft: {Path(session.current.data()['outputs'][0]) / 'draft.json'}", flush=True)
        with serve(session) as url:
            print(f'Open the review: {url}', flush=True)
            try:
                webbrowser.open(url)
            except (webbrowser.Error, OSError):
                print('Open the printed review URL in your browser.')
            print('All items start kept. Choose items and save a draft. Press Enter here to close; no cleanup runs.', flush=True)
            input()
        if session.phase == 'stopped' or session.current is None:
            raise Blocked('Review stopped without a usable saved draft')
        path = Path(session.current.data()['outputs'][0]) / 'draft.json'
        print(f'Saved draft: {path}')
        print('Use cloud-cleanup.ps1 -Reopen to review again with both drives connected.')
        print('Preparation finished. Nothing was removed. A separate approved cleanup trial is required.')
        return 0
    finally:
        if session is not None:
            session.close()
