"""Console and Windows input conventions for guided cloud workflows."""

import getpass
import sys


class Cancelled(Exception):
    """The user declined before account access or downloads."""


def confirm(question):
    try:
        answer = input(question + ' [y/N] ').strip().casefold()
    except (EOFError, KeyboardInterrupt):
        raise Cancelled from None
    if answer not in ('y', 'yes'):
        raise Cancelled


def account_email():
    value = input('Apple account email (visible as you type): ').strip()
    if not value:
        raise Cancelled
    return value


def verification_code(message):
    return input(f'{message} (visible in terminal): ')


def password_prompt():
    if sys.platform == 'win32':
        from password_dialog import ask
        return ask('Sign in to Apple')
    return getpass.getpass('Apple password (hidden): ')
