"""Exercise real Win32 controls during initialization, before the window appears."""

import ctypes as ct
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'cloud-common'))
import password_dialog as dialog
from cloud_prompts import Cancelled


@unittest.skipUnless(sys.platform == 'win32', 'Windows dialog controls')
class PasswordDialogTests(unittest.TestCase):
    def prompt(self, exercise):
        show = dialog.show
        failures = []

        def drive(user, data, handler):
            @type(handler)
            def dispatch(hwnd, message, wparam, lparam):
                result = handler(hwnd, message, wparam, lparam)
                if message == dialog.WM_INITDIALOG:
                    try:
                        exercise(user, hwnd)
                    except BaseException as error:
                        failures.append(error)
                    finally:
                        # Ensure failed assertions cannot leave CI waiting for input.
                        user.PostMessageW(ct.c_void_p(hwnd), dialog.WM_CLOSE, 0, 0)
                return result
            return show(user, data, dispatch)

        with patch.object(dialog, 'show', drive):
            try:
                return dialog.ask('Synthetic test')
            finally:
                if failures:
                    raise failures[0]

    def test_mask_and_exact_text(self):
        value = '  É!$漢字  '
        def exercise(user, hwnd):
            user.GetFocus.restype = ct.c_void_p
            self.assertEqual(user.GetFocus(), user.GetDlgItem(hwnd, dialog.PASSWORD))
            def click(control):
                user.SendDlgItemMessageW(hwnd, control, 0xF5, 0, 0)  # BM_CLICK
            for step, expected in enumerate((dialog.MASK, 0, dialog.MASK)):
                if step:
                    click(dialog.SHOW)
                self.assertEqual(user.SendDlgItemMessageW(hwnd, dialog.PASSWORD, 0xD2, 0, 0), expected)
            click(dialog.IDOK)
            self.assertGreater(user.SendDlgItemMessageW(hwnd, dialog.NOTICE, 0xE, 0, 0), 0)
            user.SetDlgItemTextW(hwnd, dialog.PASSWORD, value)
            click(dialog.IDOK)
        self.assertEqual(self.prompt(exercise), value)

    def test_single_field_cancel(self):
        def exercise(user, hwnd):
            self.assertEqual(user.SendDlgItemMessageW(hwnd, dialog.PASSWORD, 0xD2, 0, 0), dialog.MASK)
            user.SendDlgItemMessageW(hwnd, dialog.IDCANCEL, 0xF5, 0, 0)
        with self.assertRaises(Cancelled):
            self.prompt(exercise)
