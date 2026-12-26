"""Battery overlay: a click-through, never-activated window listing every visible device for a few seconds.

Shown by the global hotkey (hotkey.py) in a corner of the monitor under the cursor. It works over windowed
and borderless-fullscreen apps; a game in exclusive fullscreen (DirectX) covers it, like the widget.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import colors, i18n_overlay  # noqa: F401 - i18n_overlay registers the "ov_" strings
from . import hotkey as hk
from . import alerts, custom_icons, icons, win_window
from .config import OVERLAY_CORNERS, OVERLAY_HOTKEYS, OVERLAY_SECONDS, UI_SCALES
from .device_order import apply_order, order_keys
from .i18n import tr
from .models import visibility_key
from .visibility import visible_devices

log = logging.getLogger(__name__)

MARGIN = 16                     # px between the card and the screen edge (before scaling)
BG_ALPHA = 235                  # card opacity (readable over bright game scenes)
MAX_NAME_PX = 240               # name column limit (before scaling)


@dataclass(frozen=True)
class OverlayRow:
    name: str
    kind: str
    level: int | None
    charging: bool
    color: QColor
    dimmed: bool
    low: bool = False           # connected, not charging and at or below its own threshold ("!" mark)
    key: str = ""               # visibility key: the device's own icon is looked up with it


def _cfg(cfg, key):
    try:
        return cfg.get(key)
    except Exception:  # noqa: BLE001
        return None


def build_rows(devices, cfg) -> list[OverlayRow]:
    """One row per visible device (not hidden; connected unless "show disconnected" is on)."""
    by_level = _cfg(cfg, "color_mode") != "mono"
    show_off = bool(_cfg(cfg, "show_disconnected"))
    rows = []
    for d in apply_order(visible_devices(devices, cfg), order_keys(cfg)):    # same order as pills and panel
        if not d.connected and not show_off:
            continue
        threshold = alerts.threshold_for(cfg, d)
        st = colors.row_style(d, threshold, True, by_level)
        low = bool(d.connected and d.battery is not None and not d.charging and d.battery <= threshold)
        rows.append(OverlayRow(d.name, d.kind, d.battery, bool(d.charging), st.fg, st.dimmed, low,
                               visibility_key(d.id)))
    return rows


def _custom_file(row: OverlayRow) -> str | None:
    """User image for this row (device > kind) if one is set and loads, the same rule as the pills."""
    name = custom_icons.file_for(row.kind, row.key)
    return name if name is not None and custom_icons.usable(name) else None


def _scale(cfg) -> float:
    v = _cfg(cfg, "ui_scale")
    return (v if isinstance(v, int) and not isinstance(v, bool) and v in UI_SCALES else 100) / 100.0


class OverlayWindow(QWidget):
    FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
             | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(self.FLAGS)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._rows: list[OverlayRow] = []
        self._k = 1.0

    @property
    def rows(self) -> list[OverlayRow]:
        return list(self._rows)

    def _font(self, bold: bool = False) -> QFont:
        f = QFont(self.font())
        f.setPixelSize(max(8, round(14 * self._k)))
        f.setBold(bold)
        return f

    def _row_h(self) -> int:
        return round(30 * self._k)

    def set_rows(self, rows: list[OverlayRow], scale: float = 1.0) -> None:
        self._rows = list(rows)
        self._k = scale
        fm = QFontMetrics(self._font())
        pad = round(12 * self._k)
        name_w = min(round(MAX_NAME_PX * self._k),
                     max([fm.horizontalAdvance(r.name) for r in self._rows] or
                         [fm.horizontalAdvance(tr("ov_no_devices"))]))
        # style "none" draws no built-in icon: keep the column only when some row has a user image
        has_icons = icons.get_icon_style() != "none" or any(_custom_file(r) for r in self._rows)
        self._icon_w = icon_w = round(26 * self._k) if has_icons else 0
        pct_w = QFontMetrics(self._font(True)).horizontalAdvance("100%!") + round(22 * self._k)
        body = name_w if not self._rows else icon_w + name_w + round(10 * self._k) + pct_w
        self._name_w = name_w
        self.resize(body + 2 * pad, max(1, len(self._rows) or 1) * self._row_h() + 2 * pad)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.setBrush(QColor(24, 24, 28, BG_ALPHA))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12 * self._k, 12 * self._k)
        pad, rh = round(12 * self._k), self._row_h()
        fm = QFontMetrics(self._font())
        if not self._rows:
            p.setPen(QColor(235, 235, 235))
            p.setFont(self._font())
            w = self.width() - 2 * pad
            p.drawText(QRectF(pad, pad, w, rh), int(Qt.AlignmentFlag.AlignVCenter),
                       fm.elidedText(tr("ov_no_devices"), Qt.TextElideMode.ElideRight, w))
            return
        icon = round(20 * self._k)
        for i, r in enumerate(self._rows):
            y = pad + i * rh
            icon_rect = QRectF(pad, y + (rh - icon) / 2, icon, icon)
            fg = QColor(r.color)
            if r.dimmed:
                fg.setAlpha(colors.DIM_ALPHA)
            custom = _custom_file(r)
            if custom is not None:      # animations stay on their first frame: the card is up for a few seconds
                custom_icons.draw_custom_icon(p, icon_rect, custom, fg.alphaF())
            else:
                icons.draw_kind_icon(p, r.kind, icon_rect, fg, r.level, r.charging)
            x = pad + self._icon_w
            p.setFont(self._font())
            p.setPen(self._dim(QColor(235, 235, 235), r))
            p.drawText(QRectF(x, y, self._name_w, rh),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                       fm.elidedText(r.name, Qt.TextElideMode.ElideRight, self._name_w))
            right = self.width() - pad
            text = "—" if r.level is None else f"{r.level}%" + ("!" if r.low else "")
            p.setFont(self._font(True))
            p.setPen(self._dim(r.color, r))
            tw = QFontMetrics(self._font(True)).horizontalAdvance(text)
            p.drawText(QRectF(right - tw, y, tw, rh),
                       int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight), text)
            if r.charging:
                b = round(14 * self._k)
                icons.draw_bolt(p, QRectF(right - tw - b - round(4 * self._k), y + (rh - b) / 2, b * 0.7, b),
                                self._dim(r.color, r))

    @staticmethod
    def _dim(color: QColor, row: OverlayRow) -> QColor:
        c = QColor(color)
        if row.dimmed:
            c.setAlpha(colors.DIM_ALPHA)
        return c

    def place(self, corner: str, screen_rect) -> None:
        m = round(MARGIN * self._k)
        x = screen_rect.left() + m if corner.endswith("left") else screen_rect.right() - self.width() - m + 1
        y = screen_rect.top() + m if corner.startswith("top") else screen_rect.bottom() - self.height() - m + 1
        self.move(QPoint(x, y))

    def show_passive(self) -> None:
        """Show without activating; the extended styles are set after the native window exists."""
        self.show()
        try:
            hwnd = int(self.winId())
            win_window._apply_ex_styles(hwnd)           # WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            win_window.set_click_through(hwnd, True)    # WS_EX_LAYERED | WS_EX_TRANSPARENT
            win_window._assert_topmost(hwnd)
        except Exception:  # noqa: BLE001
            log.debug("overlay window styles failed", exc_info=True)


class OverlayController(QObject):
    """Owns the hotkey and the window: press shows, press again (or the timeout) hides."""

    def __init__(self, cfg, parent=None, hotkey_manager=None):
        super().__init__(parent)
        self._cfg = cfg
        self._devices: list = []
        self._hotkey = hotkey_manager or hk.HotkeyManager(self)
        self._hotkey.pressed.connect(self.toggle)
        self._window: OverlayWindow | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._busy = False

    # ---- state
    @property
    def window(self) -> OverlayWindow | None:
        return self._window

    @property
    def visible(self) -> bool:
        return self._window is not None and self._window.isVisible()

    @property
    def in_use_by_other_app(self) -> bool:
        """The enabled shortcut could not be registered (taken by another app)."""
        return self._busy

    def set_devices(self, devices) -> None:
        self._devices = list(devices)
        if self.visible:
            self._fill()

    # ---- hotkey
    def apply_config(self) -> None:
        """(Re)register according to the settings; unregisters when the hotkey is off."""
        self._hotkey.unregister()
        self._busy = False
        if not _cfg(self._cfg, "overlay_hotkey_enabled"):
            self.hide()
            return
        spec = _cfg(self._cfg, "overlay_hotkey")
        spec = spec if spec in OVERLAY_HOTKEYS else OVERLAY_HOTKEYS[0]
        self._busy = not self._hotkey.register(spec)

    def shutdown(self) -> None:
        self._timer.stop()
        self._hotkey.unregister()
        if self._window is not None:
            self._window.hide()
            self._window.deleteLater()
            self._window = None

    # ---- window
    def toggle(self) -> None:
        if self.visible:
            self.hide()
        else:
            self.show()

    def _fill(self) -> None:
        w = self._window
        w.set_rows(build_rows(self._devices, self._cfg), _scale(self._cfg))
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        corner = _cfg(self._cfg, "overlay_corner")
        if screen is not None:
            w.place(corner if corner in OVERLAY_CORNERS else OVERLAY_CORNERS[0], screen.availableGeometry())
        w.update()

    def show(self) -> None:
        if self._window is None:
            self._window = OverlayWindow()
        self._fill()
        self._window.show_passive()
        secs = _cfg(self._cfg, "overlay_seconds")
        self._timer.start((secs if secs in OVERLAY_SECONDS else 5) * 1000)

    def hide(self) -> None:
        self._timer.stop()
        if self._window is not None:
            self._window.hide()
