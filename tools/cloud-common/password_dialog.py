"""In-process Windows password dialog. No clipboard access outside the edit controls."""

import ctypes as ct
import struct

from cloud_prompts import Cancelled


WM_INITDIALOG, WM_COMMAND, WM_CLOSE = 0x110, 0x111, 0x10
WM_SHOWWINDOW, FOCUS_PASSWORD = 0x18, 0x8001
IDOK, IDCANCEL, PASSWORD, SHOW, NOTICE = 1, 2, 101, 103, 104
EM_SETPASSWORDCHAR = 0xCC
MASK = 0x25CF


def template(title):
    """Build a standard DLGTEMPLATE in dialog units so Windows handles font scaling."""
    def wide(text):
        return (text + '\0').encode('utf-16-le')

    # Popup, caption, system menu, centered, modal frame and custom font.
    style = 0x80000000 | 0x00C00000 | 0x00080000 | 0x0800 | 0x0080 | 0x0040
    button, edit, label = 0x80, 0x81, 0x82
    tab = 0x10000
    field = tab | 0x800000 | 0x20 | 0x80  # border, ES_PASSWORD, horizontal scroll
    controls = [
        (label, 0, 12, 10, 240, 11, -1, '&Apple Account password'),
        (edit, field, 12, 22, 240, 16, PASSWORD, ''),
        (button, tab | 3, 12, 44, 150, 13, SHOW, '&Show password'),
        (label, 0, 12, 61, 240, 12, NOTICE, ''),
        (button, tab | 1, 140, 78, 54, 16, IDOK, 'OK'),
        (button, tab, 198, 78, 54, 16, IDCANCEL, 'Cancel'),
    ]
    data = struct.pack('<IIHhhhhHH', style, 0, len(controls), 0, 0, 264, 105, 0, 0)
    data += wide('iarchive — ' + title) + struct.pack('<H', 9) + wide('Segoe UI')
    for kind, flags, x, y, width, height, ident, text in controls:
        # Each DLGITEMTEMPLATE starts at a DWORD boundary.
        data += bytes(-len(data) % 4)
        data += struct.pack('<IIhhhhHHH', 0x50000000 | flags, 0, x, y, width, height,
                            ident & 0xffff, 0xffff, kind)
        data += wide(text) + b'\0\0'
    return ct.create_string_buffer(data)


def show(user, data, handler):
    from ctypes import wintypes as wt

    dialog = user.DialogBoxIndirectParamW
    dialog.argtypes = (wt.HINSTANCE, ct.c_void_p, wt.HWND, type(handler), wt.LPARAM)
    dialog.restype = ct.c_ssize_t
    return dialog(None, data, None, handler, 0)


def ask(title):
    from ctypes import wintypes as wt

    user = ct.WinDLL('user32', use_last_error=True)
    proc = ct.WINFUNCTYPE(ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    def bind(name, result, *args):
        function = getattr(user, name)
        function.argtypes = (wt.HWND, *args)
        function.restype = result
        return function

    send = bind('SendDlgItemMessageW', wt.LPARAM, ct.c_int, wt.UINT, wt.WPARAM, wt.LPARAM)
    checked = bind('IsDlgButtonChecked', wt.UINT, ct.c_int)
    set_text = bind('SetDlgItemTextW', wt.BOOL, ct.c_int, wt.LPCWSTR)
    get_text = bind('GetDlgItemTextW', wt.UINT, ct.c_int, wt.LPWSTR, ct.c_int)
    end = bind('EndDialog', wt.BOOL, ct.c_ssize_t)
    field = bind('GetDlgItem', wt.HWND, ct.c_int)
    focus = bind('SetFocus', wt.HWND)
    foreground = bind('SetForegroundWindow', wt.BOOL)
    post = bind('PostMessageW', wt.BOOL, wt.UINT, wt.WPARAM, wt.LPARAM)
    result = None
    shown = False

    def read(hwnd, field):
        length = send(hwnd, field, 0x000E, 0, 0)  # WM_GETTEXTLENGTH
        buffer = ct.create_unicode_buffer(length + 1)
        try:
            if get_text(hwnd, field, buffer, len(buffer)) != length:
                raise ValueError('Could not read password field')
            return buffer.value
        finally:
            ct.memset(ct.addressof(buffer), 0, ct.sizeof(buffer))

    @proc
    def handle(hwnd, message, wparam, lparam):
        nonlocal result, shown
        try:
            command = wparam & 0xffff if message == WM_COMMAND else None
            if message == WM_INITDIALOG or command == SHOW:
                visible = checked(hwnd, SHOW) == 1
                send(hwnd, PASSWORD, EM_SETPASSWORDCHAR, 0 if visible else MASK, 0)
                if message == WM_INITDIALOG:
                    focus(field(hwnd, PASSWORD))
                    return False  # We assigned focus explicitly.
            elif message == WM_SHOWWINDOW and wparam and not shown:
                shown = True
                post(hwnd, FOCUS_PASSWORD, 0, 0)
                return False
            elif message == FOCUS_PASSWORD:
                # Request activation once, after Windows has shown the dialog.
                foreground(hwnd)
                focus(field(hwnd, PASSWORD))
            elif message == WM_CLOSE or command == IDCANCEL:
                end(hwnd, IDCANCEL)
            elif command == IDOK:
                value = read(hwnd, PASSWORD)
                if not value:
                    set_text(hwnd, NOTICE, 'Enter a password or choose Cancel.')
                    focus(field(hwnd, PASSWORD))
                else:
                    result = value
                    end(hwnd, IDOK)
            else:
                return False
            return True
        except BaseException:
            # ctypes callbacks must not leak exceptions or leave the dialog open.
            end(hwnd, -1)
            return True

    status = show(user, template(title), handle)
    if status == IDCANCEL:
        raise Cancelled
    if status != IDOK or result is None:
        raise OSError('Windows could not complete the password dialog.')
    return result
