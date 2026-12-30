"""Exercise the pinned upstream MFA helper with fake accounts and no network."""

from contextlib import redirect_stdout
import io
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from probe import verify_second_factor


class MfaTests(unittest.TestCase):
    def setUp(self):
        guard = patch.object(socket, "socket", side_effect=AssertionError("Network forbidden"))
        guard.start()
        self.addCleanup(guard.stop)
        self.calls = []
        calls = self.calls

        class FakeService:
            def get_trusted_phone_numbers(self):
                calls.append("phones")
                return [SimpleNamespace(id=7, obfuscated_number="***-***-0100")]

            def trigger_push_notification(self):
                calls.append("push")
                return True

            def send_2fa_code_sms(self, device_id):
                calls.append(("sms", device_id))
                return True

            def validate_2fa_code(self, code):
                calls.append(("validate_push", code))
                return True

            def validate_2fa_code_sms(self, device_id, code):
                calls.append(("validate_sms", device_id, code))
                return True

        self.service = FakeService()

    def test_visible_verification_uses_terminal_input(self):
        for answers, expected in [
            (["012345"], [("validate_push", "012345")]),
            (["a", "654321"], [("sms", 7), ("validate_sms", 7, "654321")]),
        ]:
            self.calls.clear()
            output = io.StringIO()
            with self.subTest(answers=answers), redirect_stdout(output), \
                    patch("builtins.input", side_effect=answers) as prompt, \
                    patch("probe.getpass.getpass", side_effect=AssertionError("Unexpected hidden prompt")):
                verify_second_factor(self.service, visible=True)
                self.assertEqual(self.calls, ["phones", "push", *expected])
                self.assertEqual(prompt.call_count, len(answers))
                for call in prompt.call_args_list:
                    self.assertIn("visible in terminal", call.args[0])
                self.assertNotIn(answers[-1], output.getvalue())

    def test_failed_push_still_offers_sms(self):
        output = io.StringIO()
        with patch.object(self.service, "trigger_push_notification", return_value=False), \
                patch("probe.getpass.getpass", side_effect=["a", "654321"]), redirect_stdout(output):
            verify_second_factor(self.service)
        self.assertIn(("sms", 7), self.calls)
        self.assertIn(("validate_sms", 7, "654321"), self.calls)


if __name__ == "__main__":
    unittest.main()
