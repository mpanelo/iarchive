"""Guide disposable review preparation, saved cleanup or read-only recovery."""

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import getpass
import logging
import os
from pathlib import Path
import sys
from types import SimpleNamespace

from cloud_metadata import require_provider
from cloud_workflow import CloudCleanup, recover_run, recovery_input
from conflict import Pacer, read_guard
from prepare_review import ReviewDraft
from probe import (PIN, ProbeBlocked, authenticated_account, discover_zones, new_run,
                   save_new, verify_second_factor)
from prompts import Cancelled, confirm
from prototype import Blocked, canonical
from supervised import Backups, Cleanup, MAX_TARGETS, postcheck_message
from session_cache import CleanupService, session_cache


def ask_path(question, value):
    if value is not None:
        return value
    try:
        answer = input(question + ' (Enter cancels): ').strip()
    except (EOFError, KeyboardInterrupt):
        raise Cancelled from None
    if not answer:
        raise Cancelled
    if len(answer) >= 2 and answer[0] == answer[-1] and answer[0] in ('"', "'"):
        answer = answer[1:-1]
    return Path(answer)


class AccountMismatch(Blocked):
    """The signed-in account differs from the saved selection."""


def sign_in_failure(error, stage, pacer, summary):
    from pyicloud_ipd import exceptions as provider
    from requests.exceptions import RequestException, Timeout
    from changes import ChangesBlocked
    from conflict import ConflictBlocked

    # Only fixed labels may reach the console or the saved summary.
    categories = (
        (KeyboardInterrupt, 'INTERRUPTED'),
        (Timeout, 'TIMEOUT'),
        ((RequestException, provider.PyiCloudConnectionErrorException,
          provider.PyiCloudConnectionException), 'CONNECTION_ERROR'),
        (provider.PyiCloudFailedLoginException, 'SIGN_IN_FAILED'),
        (provider.PyiCloudFailedMFAException, 'VERIFICATION_FAILED'),
        (provider.PyiCloudException, 'PROVIDER_ERROR'),
        ((ChangesBlocked, ConflictBlocked, ValueError), 'RESPONSE_ERROR'),
        (AccountMismatch, 'ACCOUNT_MISMATCH'),
        ((ProbeBlocked, Blocked), 'ACCOUNT_CHECK_FAILED'),
        (OSError, 'LOCAL_IO_ERROR'),
    )
    category = next((label for kind, label in categories if isinstance(error, kind)), 'UNEXPECTED_ERROR')
    if pacer.request_blocked:
        category = 'REQUEST_BLOCKED'
    summary.update(authentication_stage=stage, request_stage=pacer.request_stage,
                   http_status=pacer.http_status, request_blocked=pacer.request_blocked,
                   error_category=category, apple_error_code=pacer.apple_error_code)
    factor = {None: 'unknown', True: 'yes', False: 'no'}[summary['two_factor_requested']]
    status = f'HTTP {pacer.http_status}' if pacer.http_status is not None else 'no HTTP response'
    if pacer.apple_error_code is not None:
        status += f', Apple code {pacer.apple_error_code}'
    reason = 'Account does not match the saved selection. ' if category == 'ACCOUNT_MISMATCH' else ''
    return Blocked(
        f'{reason}Sign-in stopped during {stage} ({category}). '
        f'Last request: {pacer.request_stage or "none"} ({status}). '
        f'Two-factor verification requested: {factor}. '
        f'Request blocked locally: {"yes" if pacer.request_blocked else "no"}.'
    )


def password_prompt():
    if sys.platform == 'win32':
        from password_dialog import ask
        return ask('Sign in to Apple')
    return getpass.getpass('Apple password (hidden): ')


@contextmanager
def account_session(draft, *, recovery=False, preparation=False):
    """Separate from read-only preflight auth: writes may occur after yield."""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Blocked('Use an interactive Terminal for account access and confirmation')
    require_provider()
    if preparation:
        if draft is not None or recovery:
            raise Blocked('Preparation cannot use a saved cleanup selection')
        print('Read-only preparation: discover the private library and read five disposable album items.')
        print('Downloads need a separate y/N confirmation. No Photos changes are available in this mode.')
    elif recovery:
        print('Read-only recovery: look up the attempted target and master IDs. No writes or media downloads.')
    else:
        print('Cleanup moves only the saved selection to Recently Deleted on synced devices.')
        print('Concurrent iCloud edits cannot be prevented. No purge or automatic retry is available.')
    confirm('Sign in for read-only preparation?' if preparation else
            'Sign in for read-only recovery?' if recovery else 'Sign in for this cleanup?')
    stack = ExitStack()
    password = None

    def password_provider():
        nonlocal password
        if password is None:
            password = password_prompt()
            if not password:
                raise Cancelled
        return password

    old_logging = logging.root.manager.disable
    service, run = None, None
    summary = {'schema': 1, 'provider_version': PIN, 'authenticated': False,
               'scope': 'bounded_review_preparation' if preparation else
                        'read_only_cleanup_recovery' if recovery else 'supervised_cleanup',
               'authentication_attempted': False, 'status': 'stopped', 'modification_requests': 0,
               'started_at': datetime.now(timezone.utc).isoformat()}
    pacer = Pacer()
    stage = 'session setup'
    summary['two_factor_requested'] = None
    try:
        logging.disable(logging.CRITICAL)
        repo = Path(__file__).resolve().parents[2]
        run = new_run(repo)
        print(f'Private account-session output: {run}')
        account = input('Apple account email (visible as you type): ').strip()
        if not account:
            raise Cancelled
        cached = stack.enter_context(session_cache(run.parent, account))
        if cached.previous:
            print('Checking the saved session with Apple.')
        with read_guard(pacer, auth_only=True):
            summary['authentication_attempted'] = True
            stage = 'provider sign-in'
            service = CleanupService('com', account, password_provider,
                                     cookie_directory=str(cached.path), with_family=False, http_timeout=30)
            stack.callback(service.session.close)
            fresh = password is not None
            password = None
            stage = 'two-factor check'
            summary['two_factor_requested'] = bool(service.requires_2fa)
            if summary['two_factor_requested']:
                stage = 'two-factor verification'
                verify_second_factor(service, visible=sys.platform == 'win32')
            stage = 'account validation'
            account_id = authenticated_account(service)
            if service.requires_2sa:
                raise Blocked('Two-step authentication incomplete')
            if not preparation and account_id != draft['scope']['account_id']:
                raise AccountMismatch()
            stage = 'Photos service lookup'
            root = service._get_webservice_url('ckdatabasews')
            expires = cached.accept(account_id, fresh=fresh)
            summary['session_reused'] = cached.previous is not None and not fresh
            summary['session_expires_at'] = datetime.fromtimestamp(expires, timezone.utc).isoformat()
            summary['authenticated'] = True
        binding = {'account_id': account_id} if preparation else draft['scope']
        with read_guard(pacer, service, binding) as state:
            state['photo_root'] = root
            zones, errors = discover_zones(service, root)
            if errors or set(zones) != {'private', 'shared'}:
                raise Blocked('Library discovery was incomplete')
        yield SimpleNamespace(service=service, root=root, zones=zones, pacer=pacer, summary=summary, run=run)
    except Cancelled:
        summary['status'] = 'cancelled'
        raise
    except (Exception, KeyboardInterrupt) as error:
        if isinstance(error, Blocked) and (summary['authenticated'] or not summary['authentication_attempted']):
            raise
        if pacer.pause is not None:
            pause = pacer.pause
            delay = pause.retry_after_seconds
            timing = ('No usable retry interval was provided.' if delay is None else
                      f'Apple requested a pause of {delay} seconds.')
            raise Blocked(
                f'Apple requested a pause during {pause.stage} '
                f'(HTTP {pause.http_status}, {pause.category}). '
                f'{timing} No automatic retry was attempted.'
            ) from None
        if summary['authentication_attempted'] and not summary['authenticated']:
            raise sign_in_failure(error, stage, pacer, summary) from None
        raise Blocked('Cloud operation stopped. Inspect the retained cleanup records before any further action') from None
    finally:
        try:
            password = None
            stack.close()
        finally:
            try:
                summary['finished_at'] = datetime.now(timezone.utc).isoformat()
                summary['rate_limited'] = pacer.pause is not None
                if pacer.pause is not None:
                    if not summary['authenticated']:
                        summary.update(authentication_stage=stage, request_blocked=pacer.request_blocked)
                    summary.update(retry_after_seconds=pacer.pause.retry_after_seconds,
                                   http_status=pacer.pause.http_status,
                                   error_category=pacer.pause.category,
                                   request_stage=pacer.pause.stage)
                if run is not None:
                    save_new(run / 'summary.json', summary)
            finally:
                logging.disable(old_logging)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument('--draft', type=Path)
    choices.add_argument('--recover', action='store_true')
    choices.add_argument('--prepare', action='store_true')
    parser.add_argument('--primary-run', type=Path, help='Fresh marked drive-run directory for preparation')
    parser.add_argument('--secondary-run', type=Path)
    parser.add_argument('--run', type=Path, help='Attempted cleanup directory for read-only recovery')
    parser.add_argument('--album', help='Exact album name for preparation or cleanup; unused for recovery')
    parser.add_argument('--iarchive', type=Path)
    args = parser.parse_args()
    old_mask = os.umask(0o077)
    flow, connected = None, None
    try:
        if args.prepare:
            from prepare_trial import prepare
            if args.run is not None:
                raise Blocked('Preparation cannot use an attempted cleanup directory')
            return prepare(args, account_session)
        if args.primary_run is not None or args.secondary_run is not None:
            raise Blocked('Drive-run options require --prepare')
        recovery = args.recover
        if recovery:
            if args.album is not None or args.iarchive is not None:
                raise Blocked('Recovery uses the saved request only; omit --album and --iarchive')
            path = ask_path('Attempted cleanup directory', args.run)
            _, _, draft = recovery_input(path)
        else:
            if args.run is not None:
                raise Blocked('Use --run only with --recover')
            path = ask_path('Saved draft.json path', args.draft)
            review = ReviewDraft.reopen(path)
            draft = review.current
            if not 1 <= draft.data()['count'] <= MAX_TARGETS:
                raise Blocked('Select between one and 100 items before starting cleanup')
            repo = Path(__file__).resolve().parents[2]
            executable = args.iarchive or repo / 'target' / 'release' / ('iarchive.exe' if os.name == 'nt' else 'iarchive')
            backups = Backups(executable)
            proof = backups.check(review)
            if proof['physical_drives'] != 'VERIFIED BY OS TOPOLOGY':
                raise Blocked('Two physical drives must be verified before account access')
            print('Fresh local checks passed on two OS-verified physical drives.')
            album = args.album
            if album is None:
                try:
                    album = input('Exact iCloud album name (Enter cancels): ')
                except (EOFError, KeyboardInterrupt):
                    raise Cancelled from None
            if not album.strip():
                raise Cancelled
        with account_session(draft.data(), recovery=recovery) as connected:
            try:
                if recovery:
                    result = recover_run(path, connected.service, connected.root, connected.zones, connected.pacer)
                    connected.summary.update(status='read_only_recovery_recorded', lookup_requests=1)
                    print('Recovery observations saved beside all three cleanup records. Original outcomes are unchanged.')
                    print(f"Recovery records: {result['outputs'][0]}")
                    print('No removal or retry was attempted. Inspect the observations and Photos manually.')
                    return 0
                # Reopen after authentication: intervening selection/evidence edits must fail.
                review = ReviewDraft.reopen(path)
                if review.current != draft:
                    raise Blocked('The saved selection changed during account access')
                provider = CloudCleanup(connected.service, connected.root, connected.zones, album, draft, connected.pacer)
                flow = Cleanup(review, provider, backups)
                flow.prepare()
                result = flow.confirm_and_execute()
                connected.summary['status'] = 'completed' if result['complete'] else 'stopped'
                reason = postcheck_message(result.get('finding'))
                if reason:
                    print(f'Post-check stopped: {reason}.')
                print('Cleanup post-checks passed. Both local copies are preserved.' if result['complete'] else
                      'Cleanup stopped with unresolved or rejected items. Use read-only recovery; never retry this draft.')
                return int(not result['complete'])
            finally:
                if flow is not None:
                    connected.summary.update(modification_requests=flow.provider.writer.writes,
                                             lookup_requests=flow.provider.writer.lookups)
        return 1
    except Cancelled:
        print('Cancelled. No removal request was sent.')
        return 0
    except (Exception, KeyboardInterrupt) as error:
        if args.prepare:
            print('Preparation stopped. No Photos changes were made; retain the private records.')
        elif args.recover:
            print('Read-only recovery stopped. Original outcomes are unchanged; inspect the retained records.')
        elif connected is not None and connected.summary['modification_requests']:
            print('Stopped. Cloud changes may have occurred. Inspect the saved records and use read-only recovery; do not retry.')
        else:
            print('Stopped before removal. Check the saved draft, both drives and account access.')
        if isinstance(error, Blocked):
            print(str(error))
        return 1
    finally:
        if flow is not None and flow.outputs:
            print(f'Cleanup records: {flow.outputs[0]}')
        os.umask(old_mask)


if __name__ == '__main__':
    raise SystemExit(main())
