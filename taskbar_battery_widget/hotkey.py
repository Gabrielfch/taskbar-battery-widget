"""Global hotkey (Win32 RegisterHotKey) delivered through a Qt native event filter.

Design note: the hotkey is registered for the GUI thread with a NULL window handle. Windows then posts
WM_HOTKEY to that thread's message queue, which Qt's own event dispatcher pumps, so a
QAbstractNativeEventFilter sees it ("windows_generic_MSG"). That needs no extra window and no window
procedure of our own (a message-only window would require subclassing or a second class registration
and would be one more thing to destroy on quit). The filter lives exactly as long as the registration.
"""
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes as wt

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
HOTKEY_ID = 0x7B21                      # thread-level ids may be 0x0000..0xBFFF

_MODIFIERS = {"ctrl": ("Ctrl", MOD_CONTROL), "control": ("Ctrl", MOD_CONTROL),
              "alt": ("Alt", MOD_ALT), "shift": ("Shift", MOD_SHIFT),
              "win": ("Win", MOD_WIN), "meta": ("Win", MOD_WIN)}
_ORDER = ("Ctrl", "Alt", "Shift", "Win")


def _vk_of(name: str) -> int | None:
    """Virtual-key code of "A".."Z", "0".."9" and "F1".."F24"; None for anything else."""
    if len(name) == 1 and (name.isascii() and (name.isalpha() or name.isdigit())):
        return ord(name.upper())
    if name[:1].upper() == "F" and name[1:].isdigit() and name[1:].isascii():
        n = int(name[1:])
        if 1 <= n <= 24:
            return 0x70 + n - 1
    return None


def parse_spec(spec) -> tuple[int, int] | None:
    """"Ctrl+Alt+B" -> (modifier flags, virtual key); None when the text is not a valid shortcut.

    At least one modifier and exactly one key are required; the order and the case do not matter.
    """
    if not isinstance(spec, str) or len(spec) > 40:
        return None
    parts = [p.strip() for p in spec.split("+")]
    if len(parts) < 2 or any(not p for p in parts):
        return None
    mods, seen, vk = 0, set(), None
    for p in parts:
        m = _MODIFIERS.get(p.lower())
        if m is not None:
            if m[0] in seen:
                return None
            seen.add(m[0])
            mods |= m[1]
        elif vk is None and _vk_of(p) is not None:
            vk = _vk_of(p)
        else:
            return None
    if vk is None or not mods:
        return None
    return mods, vk


def format_spec(mods: int, vk: int) -> str:
    """Inverse of parse_spec ("Ctrl+Alt+B"); modifiers come in a fixed order."""
    flags = {"Ctrl": MOD_CONTROL, "Alt": MOD_ALT, "Shift": MOD_SHIFT, "Win": MOD_WIN}
    names = [n for n in _ORDER if mods & flags[n]]
    if 0x70 <= vk <= 0x87:
        key = f"F{vk - 0x70 + 1}"
    else:
        key = chr(vk)
    return "+".join(names + [key])


def normalize_spec(spec) -> str | None:
    parsed = parse_spec(spec)
    return format_spec(*parsed) if parsed else None


def _user32():
    """The user32 DLL (a module-level seam so the tests can swap in a fake)."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
    u.RegisterHotKey.restype = wt.BOOL
    u.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
    u.UnregisterHotKey.restype = wt.BOOL
    return u


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        try:
            if bytes(event_type) == b"windows_generic_MSG":
                msg = wt.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self._callback()
        except Exception:  # noqa: BLE001 - never let a bad event break the Qt loop
            log.debug("hotkey filter failed", exc_info=True)
        return False, 0                 # never swallow the message


class HotkeyManager(QObject):
    """One global hotkey. `register()` returns False (and registers nothing) when it cannot."""

    pressed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._spec: str | None = None
        self._filter: _Filter | None = None

    @property
    def spec(self) -> str | None:
        """The registered shortcut, or None."""
        return self._spec

    @property
    def registered(self) -> bool:
        return self._spec is not None

    def register(self, spec) -> bool:
        self.unregister()
        parsed = parse_spec(spec)
        if parsed is None or sys.platform != "win32":
            return False
        mods, vk = parsed
        app = QCoreApplication.instance()
        if app is None:
            return False                # nothing could deliver WM_HOTKEY: don't reserve the combination
        try:
            ok = bool(_user32().RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk))
        except Exception:  # noqa: BLE001
            log.debug("RegisterHotKey failed", exc_info=True)
            return False
        if not ok:
            return False                # the combination belongs to another app
        self._filter = _Filter(self.pressed.emit)
        app.installNativeEventFilter(self._filter)
        self._spec = format_spec(mods, vk)
        return True

    def unregister(self) -> None:
        if self._filter is not None:
            app = QCoreApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._filter)
            self._filter = None
        if self._spec is not None:
            self._spec = None
            try:
                _user32().UnregisterHotKey(None, HOTKEY_ID)
            except Exception:  # noqa: BLE001
                log.debug("UnregisterHotKey failed", exc_info=True)
