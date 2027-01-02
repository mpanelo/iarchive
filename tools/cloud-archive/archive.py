"""Archive one named album through the pinned downloader and native verifier.

Separate from the archive CLI and cleanup transport. No removal or purge mode.
"""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import uuid

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / 'tools/cloud-prototype'))
sys.path.insert(0, str(REPO / 'tools/cloud-common'))
from cloud_prompts import Cancelled, confirm
from prototype import Blocked, Plan, canonical, digest, disjoint, file_set, hash_file, safe_path, write_new
from reconcile import command_report, independent, load_input, path_key, relative

MODE = 'ARCHIVE_ONLY'
MARKER = 'iarchive archive cycles v1\n'
LIMITS = {'cloud_coverage': 'NOT VERIFIED', 'completed_phone_uploads': 'NOT VERIFIED',
          'resource_completeness': 'NOT VERIFIED', 'cloud_removal': 'UNAVAILABLE'}


def fresh(path):
    safe_path(path.parent)
    path.mkdir(mode=0o700)
    return safe_path(path)


def destination(root, name):
    """Validate a portable relative path, including ancestors not yet created."""
    relative(name)
    if name.startswith('/') or any(ord(c) < 32 for c in name):
        raise Blocked('Unsafe archive filename')
    for part in name.split('/'):
        if (part.endswith((' ', '.')) or any(c in '<>"|?*' for c in part)
                or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', part)):
            raise Blocked('Unsafe Windows archive filename')
    path = safe_path(root).joinpath(*name.split('/'))
    for ancestor in (*reversed(path.parents), path):
        if os.path.lexists(ancestor):
            safe_path(ancestor)
    return path


def label(value):
    if not isinstance(value, str) or not value.strip() or value.startswith('-') or len(value) > 200 or any(ord(c) < 32 for c in value):
        raise Blocked('Supply a plain, nonempty album or library name of at most 200 characters')
    return value


def cycle_directory(drive, name):
    drive = safe_path(drive)
    base = drive / 'iarchive-archives'
    if not os.path.lexists(base):
        fresh(base)
        write_new(base / '.iarchive-root', MARKER.rstrip('\n'))
    if (safe_path(base / '.iarchive-root').read_text(encoding='utf-8') != MARKER):
        raise Blocked('Existing archive directory has no recognized marker; leave it unchanged')
    return fresh(base / name)


def native(data, *arguments):
    print('Checking archive paths and bytes...' if '--dry-run' in arguments else
          'Deep-verifying both copies...' if 'verify' in arguments else
          'Copying the archive...' if 'replicate' in arguments else 'Registering the new cycle...', flush=True)
    return command_report([data['executable'], '--json', '--state-dir', data['state'], *arguments], 'Archive step')[0]


def replica_args(data):
    return ['--cycle', data['cycle'], '--secondary', data['secondary'] + '/media',
            '--primary-artifacts', data['primary'] + '/artifacts',
            '--secondary-artifacts', data['secondary'] + '/artifacts']


def local_roots(data):
    result = []
    for key in ('primary', 'secondary'):
        info = safe_path(Path(data[key]) / 'media').stat()
        result.append([info.st_dev, info.st_ino])
    return result


def check_report(data, report, *, preview=False):
    if (report.get('cycle') != data['cycle'] or report.get('schema_version') != 1
            or report.get('dry_run') is not preview or report.get('issues') != []
            or report.get('independent_physical_drives') != 'VERIFIED BY OS TOPOLOGY'
            or not independent(report.get('source_identity', {}), report.get('secondary_identity', {}))):
        raise Blocked('Fresh independent physical-drive verification is required')
    for key, root in (('source_root', Path(data['primary']) / 'media'), ('secondary_root', Path(data['secondary']) / 'media')):
        if not os.path.samefile(safe_path(Path(report[key])), safe_path(root)):
            raise Blocked('Verifier returned a different media root')
    identities = [report[key] for key in ('source_identity', 'secondary_identity')]
    for old, current in zip(data.get('identities', identities), identities, strict=True):
        if any(not old.get(key) or old[key] != current.get(key) for key in ('volume_id', 'root_id')):
            raise Blocked('An archive volume or media folder changed')
    if not preview and (report.get('complete') is not True or report.get('local_replica') != 'LOCAL BYTES VERIFIED'
                        or any(report.get(key) != 0 for key in ('missing_files', 'extra_files', 'hash_mismatches', 'file_errors'))):
        raise Blocked('Both complete byte copies must verify without findings')


def create_plan(repo, primary, secondary, executable, album, library):
    primary, secondary, executable = map(safe_path, (primary, secondary, executable))
    disjoint((primary, secondary))
    name = 'archive-' + uuid.uuid4().hex
    smoke = repo / '.smoke'
    smoke.mkdir(mode=0o700, exist_ok=True)
    safe_path(smoke)
    run = fresh(smoke / name)
    first, second = (cycle_directory(root, name) for root in (primary, secondary))
    disjoint((first, second, repo))
    for root in (first, second):
        fresh(root / 'media')
        fresh(root / 'artifacts')
    fresh(first / 'downloads')
    fresh(run / 'state')
    data = {'schema': 1, 'mode': MODE, 'cycle': name, 'album': label(album), 'library': label(library),
            'primary': str(first), 'secondary': str(second), 'run': str(run), 'state': str(run / 'state'),
            'executable': str(executable), 'limits': dict(LIMITS),
            'outputs': list(map(str, (run, first / 'artifacts', second / 'artifacts')))}
    native(data, 'import', '--source', str(first / 'media'), '--cycle', name)
    # The native verifier deliberately rejects empty inventories. Use one owned
    # synthetic probe in this new empty directory, never weaken that guard.
    probe = first / 'media' / ('.drive-check-' + uuid.uuid4().hex)
    payload = canonical({'archive_drive_probe': name})
    write_new(probe, payload)
    try:
        preview = native(data, '--dry-run', 'replicate', *replica_args(data))
    finally:
        if safe_path(probe).read_text(encoding='utf-8') != payload + '\n':
            raise Blocked('Drive probe changed; leave the new cycle untouched')
        probe.unlink()
    check_report(data, preview, preview=True)
    data['identities'] = [preview[key] for key in ('source_identity', 'secondary_identity')]
    data['local_roots'] = local_roots(data)
    plan = Plan(canonical(data), digest(data))
    for output in data['outputs']:
        plan.save(Path(output) / 'archive-plan.json')
    return plan


def load_plan(run):
    run = safe_path(run)
    plan = Plan.load(run / 'archive-plan.json')
    data = plan.data()
    if (data.get('schema') != 1 or data.get('mode') != MODE or data.get('limits') != LIMITS
            or not re.fullmatch(r'archive-[a-f0-9]{32}', data.get('cycle', ''))
            or run.name != data['cycle'] or not os.path.samefile(run, safe_path(Path(data['run'])))):
        raise Blocked('Not an archive-only run')
    first, second = (safe_path(Path(data[key])) for key in ('primary', 'secondary'))
    if any(root.name != data['cycle'] or root.parent.name != 'iarchive-archives' for root in (first, second)):
        raise Blocked('Archive roots changed')
    expected = [str(run), str(first / 'artifacts'), str(second / 'artifacts')]
    if data['outputs'] != expected or data['state'] != str(run / 'state'):
        raise Blocked('Archive output locations changed')
    disjoint((first, second, run))
    for output in expected:
        if Plan.load(safe_path(Path(output)) / 'archive-plan.json') != plan:
            raise Blocked('Archive plans differ; preserve all copies')
    if data.get('local_roots') != local_roots(data):
        raise Blocked('A media folder identity changed; no files may be published')
    return plan


@contextmanager
def exclusive_lock(lock):
    """OS ownership releases after a crash; a stale PID never authorizes reuse."""
    if os.path.lexists(lock):
        safe_path(lock)
    descriptor = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(descriptor, 'r+b') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode) or os.fstat(stream.fileno()).st_nlink != 1:
            raise Blocked('Unsafe archive lock')
        if os.fstat(stream.fileno()).st_size == 0:
            stream.write(b'0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Blocked('This archive run is already open in another process') from None
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == 'nt':
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


@contextmanager
def owned_run(plan):
    with exclusive_lock(Path(plan.data()['run']) / 'process.lock'):
        yield


def move_new(source, target):
    safe_path(source)
    safe_path(target.parent)
    if os.name == 'nt':
        os.rename(source, target)  # Windows refuses an existing destination.
    else:
        os.link(source, target, follow_symlinks=False)  # Atomic no-replace on development filesystems.
        source.unlink()


def read_download(plan):
    data = plan.data()
    run = Path(data['run'])
    receipt = load_input(run / 'download-complete.json')[0]
    manifest = run / 'download-manifest.jsonl'
    if (receipt.get('plan_sha256') != plan.sha256 or receipt.get('complete') is not True
            or any(type(receipt.get(key)) is not int for key in ('files', 'bytes', 'assets'))
            or hash_file(manifest)[1] != receipt.get('manifest_sha256')):
        raise Blocked('Download receipt is missing or changed; never verify an incomplete download')
    entries, keys, total = [], set(), 0
    with safe_path(manifest).open('rb') as stream:
        while raw := stream.readline(65537):
            if len(raw) > 65536 or len(entries) >= 100_000:
                raise Blocked('Download manifest exceeds the archive pilot bound')
            item = json.loads(raw)
            key = path_key(item['relative_path'])
            destination(Path(data['primary']) / 'media', item['relative_path'])
            if key in keys or type(item.get('bytes')) is not int or item['bytes'] < 0 or not re.fullmatch('[a-f0-9]{64}', item.get('sha256', '')):
                raise Blocked('Invalid or colliding download manifest entry')
            keys.add(key)
            entries.append(item)
            total += item['bytes']
    if not entries or receipt.get('files') != len(entries) or receipt.get('bytes') != total:
        raise Blocked('Download receipt counts differ from the frozen files')
    return receipt, entries


def publish_media(plan, entries):
    first = Path(plan.data()['primary'])
    stage, media = first / 'downloads', first / 'media'
    expected = {item['relative_path'] for item in entries}
    staged, published = file_set(stage), file_set(media)
    if staged | published != expected:
        raise Blocked('Download file set changed; do not overwrite or remove anything')
    for item in entries:
        relative = item['relative_path']
        source, target = destination(stage, relative), destination(media, relative)
        wanted = (item['bytes'], item['sha256'])
        if relative in published:
            if hash_file(target) != wanted:
                raise Blocked('Existing primary bytes differ; never overwrite them')
            if relative in staged:
                if hash_file(source) != wanted:
                    raise Blocked('Staged bytes differ from published bytes')
                source.unlink()  # Finish an interrupted no-replace move of our own staging file.
            continue
        if hash_file(source) != wanted:
            raise Blocked('Staged download bytes changed')
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        safe_path(target.parent)
        move_new(source, target)
    if file_set(media) != expected or file_set(stage):
        raise Blocked('Primary publication is incomplete')


def verify_bundles(data, report, entries):
    bundles = report.get('artifact_bundles')
    parents = [Path(data['state']) / 'replica', Path(data['primary']) / 'artifacts', Path(data['secondary']) / 'artifacts']
    if not isinstance(bundles, list) or len(bundles) != 3:
        raise Blocked('Three fresh verification bundles are required')
    expected = {item['relative_path']: (item['bytes'], item['sha256']) for item in entries}
    for number, (path, parent) in enumerate(zip(bundles, parents, strict=True)):
        folder = safe_path(Path(path))
        if not os.path.samefile(folder.parent, safe_path(parent)) or hash_file(folder / 'manifest.jsonl')[1] != report['manifest_sha256']:
            raise Blocked('Published verification manifests differ')
        with (folder / 'manifest.jsonl').open('rb') as stream:
            header = json.loads(stream.readline(65537))
            if number == 0:
                seen = set()
                while raw := stream.readline(65537):
                    if len(raw) > 65536:
                        raise Blocked('Oversized verification manifest entry')
                    item = json.loads(raw)
                    name = item['relative_path']
                    if (name in seen or name not in expected or (item.get('byte_count'), item.get('source_sha256')) != expected[name]
                            or item.get('secondary_sha256') != expected[name][1]):
                        raise Blocked('Verified bytes differ from the frozen download')
                    seen.add(name)
                if seen != expected.keys():
                    raise Blocked('Fresh verification omitted a downloaded file')
        if (header.get('run_id') != report['run_id'] or header.get('archive_id') != data['cycle']
                or header.get('independent_physical_drives') != report['independent_physical_drives']
                or any(header.get(key) != report[key] for key in ('source_identity', 'secondary_identity'))):
            raise Blocked('Published manifest topology or run differs from fresh verification')


def preserve_download_evidence(plan, receipt):
    data = plan.data()
    for name in ('download-manifest.jsonl', 'download-complete.json'):
        source = Path(data['run']) / name
        wanted = hash_file(source)
        if ((name == 'download-manifest.jsonl' and wanted[1] != receipt['manifest_sha256'])
                or (name == 'download-complete.json' and load_input(source)[0] != receipt)):
            raise Blocked('Frozen download evidence changed before publication')
        for output in data['outputs'][1:]:
            target = Path(output) / name
            if os.path.lexists(target):
                if hash_file(target) != wanted:
                    raise Blocked('Retained download evidence differs; never overwrite it')
                continue
            partial = Path(output) / ('.archive-evidence-' + uuid.uuid4().hex)
            descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            reader = os.open(safe_path(source), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            with os.fdopen(reader, 'rb') as incoming, os.fdopen(descriptor, 'wb') as outgoing:
                shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
                outgoing.flush()
                os.fsync(outgoing.fileno())
            if hash_file(partial) != wanted or hash_file(source) != wanted:
                raise Blocked('Download evidence changed during publication')
            move_new(partial, target)
    for output in data['outputs']:
        if (load_input(Path(output) / 'download-complete.json')[0] != receipt
                or hash_file(Path(output) / 'download-manifest.jsonl')[1] != receipt['manifest_sha256']):
            raise Blocked('Published download evidence does not match its receipt')


def finish(plan):
    if load_plan(Path(plan.data()['run'])) != plan:
        raise Blocked('Archive plan changed')
    data = plan.data()
    receipt, entries = read_download(plan)
    publish_media(plan, entries)
    copies = [Path(p) / 'copy-complete.json' for p in data['outputs']]
    copied = None
    if any(os.path.lexists(path) for path in copies):
        records = [load_input(path)[0] for path in copies]
        if any(value != records[0] for value in records) or records[0]['plan_sha256'] != plan.sha256:
            raise Blocked('Copy receipts are incomplete or changed')
        copied = records[0]['report']
        check_report(data, copied)
    action = ['verify', '--deep'] if copied else ['replicate']
    preview = native(data, '--dry-run', *action, *replica_args(data))
    check_report(data, preview, preview=True)
    if preview.get('planned_files') != receipt['files'] or preview.get('bytes') != receipt['bytes']:
        raise Blocked('Current media differs from the completed download')
    print(f"Ready: {receipt['files']} files, {receipt['bytes']:,} bytes.")
    if copied is None:
        copied = native(data, 'replicate', *replica_args(data))
        check_report(data, copied)
        for path in copies:
            write_new(path, canonical({'plan_sha256': plan.sha256, 'report': copied}))
    report = native(data, 'verify', '--deep', *replica_args(data))
    check_report(data, report)
    if (report.get('operation') != 'verify' or type(report.get('run_id')) is not int
            or report['run_id'] <= copied['run_id'] or report.get('verified_files') != receipt['files']
            or report.get('bytes') != receipt['bytes']):
        raise Blocked('A fresh verification of every downloaded file is required')
    verify_bundles(data, report, entries)
    preserve_download_evidence(plan, receipt)
    result = {'schema': 1, 'mode': MODE, 'plan_sha256': plan.sha256, 'local_replica': 'LOCAL BYTES VERIFIED',
              'physical_drives': 'VERIFIED BY OS TOPOLOGY', 'files': receipt['files'], 'bytes': receipt['bytes'],
              'verification_run': report['run_id'], 'artifact_bundles': report['artifact_bundles'], 'limits': dict(LIMITS)}
    name = 'archive-result-' + uuid.uuid4().hex + '.json'
    for output in data['outputs']:
        write_new(Path(output) / name, canonical(result))
    for output in data['outputs']:
        if load_input(Path(output) / name)[0] != result:
            raise Blocked('Archive result publication is incomplete')
    print('Both local copies freshly verified on separate OS-reported physical drives.')
    print('iCloud is unchanged. Cloud coverage, complete variants and phone uploads remain NOT VERIFIED.')
    return result


def run_archive(plan, *, resume):
    data = plan.data()
    with owned_run(plan):
        if resume:
            confirm('Resume local copying if needed and deep-verify both drives?')
        else:
            confirm('Sign in, download this album, copy it to the second drive and deep-verify both copies?')
            write_new(Path(data['run']) / 'download-started.json', canonical({'plan_sha256': plan.sha256}))
            code = subprocess.call([sys.executable, str(Path(__file__).with_name('downloader.py')), '--run', data['run']], cwd=data['run'])
            if code != 0:
                raise Blocked('Download stopped. Keep this incomplete cycle; start a new cycle to download again')
        finish(plan)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--primary', type=Path)
    parser.add_argument('--secondary', type=Path)
    parser.add_argument('--iarchive', type=Path)
    parser.add_argument('--album')
    parser.add_argument('--library', default='PrimarySync')
    parser.add_argument('--resume', type=Path)
    args = parser.parse_args()
    plan = None
    mask = os.umask(0o077)
    try:
        if os.name != 'nt' or not sys.stdin.isatty() or not sys.stderr.isatty():
            raise Blocked('Use the Windows launcher in your interactive Terminal')
        if args.resume:
            if any((args.primary, args.secondary, args.iarchive, args.album)) or args.library != 'PrimarySync':
                raise Blocked('Use --resume alone; the saved scope cannot change')
            plan = load_plan(args.resume)
        else:
            if any(value is None for value in (args.primary, args.secondary, args.iarchive)):
                raise Blocked('Choose both drive roots with scripts/windows/archive.ps1')
            if any(len(path.parts) != 1 or not re.fullmatch('[A-Za-z]:', path.drive) for path in (args.primary, args.secondary)):
                raise Blocked('Choose local drive roots, not archive directories or network shares')
            album = args.album if args.album is not None else input('Exact album name (Enter cancels): ')
            if not album.strip():
                raise Cancelled
            album = label(album)
            plan = create_plan(REPO, args.primary, args.secondary, args.iarchive, album, args.library)
        data = plan.data()
        print(f"Archive run: {data['run']}\nAlbum: {data['album']}\nLibrary: {data['library']}")
        print(f"Primary: {data['primary']}\nSecondary: {data['secondary']}")
        print('Archive only. No cloud removal, local pruning or changes to earlier cycles.')
        run_archive(plan, resume=bool(args.resume))
        return 0
    except (Cancelled, EOFError, KeyboardInterrupt):
        print('Stopped. Existing files and any incomplete work are retained.')
    except Blocked as error:
        print(f'Archive stopped: {error}. No completion claimed; retain the run and both drive folders.', file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        print('Archive stopped: storage or saved records unavailable. No completion claimed; retain both drive folders.', file=sys.stderr)
        return 1
    finally:
        if plan:
            run = Path(plan.data()['run'])
            try:
                receipt = load_input(run / 'download-complete.json')[0]
                ready = (receipt.get('complete') is True and receipt.get('plan_sha256') == plan.sha256
                         and hash_file(run / 'download-manifest.jsonl')[1] == receipt.get('manifest_sha256'))
            except (Blocked, OSError, ValueError, KeyError, TypeError):
                ready = False
            if ready:
                quoted = str(run).replace("'", "''")
                print(f"Resume copying or reverify with: .\\scripts\\windows\\archive.ps1 -Resume '{quoted}'")
            else:
                print(f'Run retained: {run}. Start archive.ps1 again for a fresh download cycle.')
        os.umask(mask)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
