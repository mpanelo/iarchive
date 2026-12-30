"""Synthetic sessions only. No Apple traffic or real account records."""

from contextlib import contextmanager
import io
import json
import os
import secrets
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from requests import Response
from requests.adapters import HTTPAdapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud-cleanup'))
import run as launcher
import session_cache as cache
from prototype import Blocked


class CleanupSessionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.now = 1700000000

    @contextmanager
    def session(self, email='first@example.invalid'):
        with patch('session_cache.time.time', side_effect=lambda: self.now), cache.session_cache(self.root, email) as session:
            yield session

    def seed(self, email='first@example.invalid'):
        with self.session(email) as session:
            (session.path / 'session.json').write_text(json.dumps({'session_token': secrets.token_urlsafe(24)}))
            (session.path / 'cookies.lwp').write_text('#LWP-Cookies-2.0\n')
            session.accept('123', fresh=True)
            return session.path

    def test_reuse_never_extends_expiration(self):
        start = self.now
        path = self.seed()
        self.now += 7 * 86400 - 1
        with self.session() as session:
            self.assertIsNotNone(session.previous)
            self.assertEqual(session.accept('123', fresh=False), start + 7 * 86400)
        self.now += 1
        with self.session() as session:
            self.assertIsNone(session.previous)
            self.assertEqual(list(path.iterdir()), [])

    def test_expiry_preserves_other_accounts(self):
        old = self.seed()
        self.now += 86400
        recent = self.seed('second@example.invalid')
        evidence = self.root / 'summary.json'
        evidence.write_text('retained')
        self.now += 6 * 86400
        with self.session('third@example.invalid') as session:
            self.assertIsNone(session.previous)
            self.assertFalse(old.exists())
            self.assertTrue((recent / cache.MARKER).exists())
            self.assertEqual(evidence.read_text(), 'retained')

    def test_failed_validation_discards_session(self):
        path = self.seed()
        with self.assertRaisesRegex(Blocked, 'account changed'), self.session() as session:
            session.accept('other', fresh=False)
        self.assertFalse(path.exists())

    def test_partial_sessions_are_ineligible(self):
        for invalid in ('missing', 'malformed', 'future'):
            with self.subTest(invalid=invalid):
                marker = self.seed() / cache.MARKER
                if invalid == 'missing':
                    marker.unlink()
                elif invalid == 'malformed':
                    marker.write_text('{')
                else:
                    self.now -= 1
                with self.session() as session:
                    self.assertIsNone(session.previous)
                    self.assertFalse((session.path / 'session.json').exists())

    def test_expiry_rejects_linked_files(self):
        path = self.seed()
        outside = self.root / 'untouched'
        os.link(path / 'cookies.lwp', outside)
        self.now += cache.LIFETIME
        with self.assertRaisesRegex(Blocked, 'Unsafe entry'), self.session():
            self.fail('Linked file accepted')
        self.assertTrue(outside.exists())
        self.assertTrue((path / 'cookies.lwp').exists())

    def test_provider_validates_before_password(self):
        self.seed()
        for status in (200, 401):
            response = Response()
            response.status_code = status
            response.headers['Content-Type'] = 'application/json'
            response.raw = io.BytesIO(json.dumps(
                {'dsInfo': {'dsid': '123'}, 'webservices': {}} if status == 200 else
                {'errorMessage': 'expired'}).encode())
            prompt = Mock(side_effect=launcher.Cancelled)
            with self.subTest(status=status), self.session() as session, \
                    patch.object(socket, 'socket', side_effect=AssertionError('Network forbidden')), \
                    patch.object(HTTPAdapter, 'send', return_value=response) as send, \
                    launcher.read_guard(launcher.Pacer(), auth_only=True):
                def connect():
                    return cache.CleanupService('com', 'first@example.invalid', prompt,
                                                cookie_directory=str(session.path), with_family=False)
                if status == 200:
                    service = connect()
                    service.session.close()
                    prompt.assert_not_called()
                    session.accept(launcher.authenticated_account(service), fresh=False)
                else:
                    with self.assertRaises(launcher.Cancelled):
                        connect()
                    prompt.assert_called_once()
                send.assert_called_once()
                self.assertEqual(send.call_args.args[1].url, 'https://setup.icloud.com/setup/ws/1/validate')
