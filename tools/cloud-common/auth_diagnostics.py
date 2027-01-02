"""Fixed authentication labels. Never print raw provider errors."""

from probe import ProbeBlocked
from prototype import Blocked


class AccountMismatch(Blocked):
    """The signed-in account differs from the saved selection."""


def error_category(error):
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
    return next((label for kind, label in categories if isinstance(error, kind)), 'UNEXPECTED_ERROR')


def sign_in_failure(error, stage, pacer, summary):
    category = error_category(error)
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
