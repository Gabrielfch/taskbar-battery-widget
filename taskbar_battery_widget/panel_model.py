"""Pure model of the device panel: rows grouped into Connected / Known (no widgets)."""
from __future__ import annotations

import time
from dataclasses import dataclass, replace

from . import i18n, i18n_earbuds
from .colors import RowStyle, row_style
from .device_order import apply_order
from .models import Device, visibility_key
from .naming import sanitize_name

def _lang(lang: str | None) -> str:
    return i18n.get_language() if lang is None else i18n.normalize_language(lang)


def _t(key: str, lang: str, **kw) -> str:
    return i18n.tr_in(lang, key, **kw)


def section_title(kind: str, lang: str | None = None) -> str:
    """Localised header text: kind is "connected" or "known"."""
    return _t("panel_connected" if kind == "connected" else "panel_known", _lang(lang))


@dataclass(frozen=True)
class PanelRow:
    key: str                # visibility_key(device_id)
    device_id: str
    name: str
    kind: str
    link: str
    battery: int | None
    charging: bool
    idle: bool
    stale: bool
    connected: bool
    style: RowStyle
    visible: bool           # False when the user hid it from the widget/tray
    status_text: str
    original_name: str = ""     # real name when the user gave the device an alias, else ""
    muted: bool = False         # its low-battery alerts are muted (shown as a small bell-off mark)
    parts_text: str = ""        # earbuds: "L 100 % - R 100 % - Case -" (also in status_text)


@dataclass(frozen=True)
class PanelModel:
    connected: tuple[PanelRow, ...]
    known: tuple[PanelRow, ...]
    show_disconnected: bool
    signature: tuple
    radio_on: bool = True
    order: tuple = ()           # config device_order (visibility keys) the rows were sorted with


def _status(d: Device, threshold: int, lang: str) -> str:
    if getattr(d, "stale", False) and d.battery is not None:
        from .device_history import format_ago
        last = getattr(d, "last_seen", None)
        ago = format_ago(time.time() - last) if last is not None else ""
        key = "last_value_disc" if not d.connected else "last_value_unknown"
        return _t(key, lang, level=d.battery, ago=ago).rstrip()
    if not d.connected:
        return _t("disconnected", lang)
    if d.battery is None:
        return _t("battery_unknown", lang)
    if getattr(d, "idle", False):
        return _t("idle", lang)
    if d.charging:
        return _t("charging", lang)
    if d.battery >= 100:
        return _t("status_full", lang)
    if d.battery <= threshold:
        return _t("status_low", lang)
    return _t("status_ok", lang)


def _row(d: Device, hidden: set, threshold, dark: bool, by_level: bool, lang: str,
         radio_on: bool = True, rates: dict | None = None, muted: frozenset = frozenset()) -> PanelRow:
    key = visibility_key(d.id)
    threshold = int(threshold(d)) if callable(threshold) else int(threshold)
    radio_off = not radio_on and getattr(d, "link", "bluetooth") == "bluetooth"
    if radio_off:       # a Bluetooth device cannot be connected while the radio is off
        d = replace(d, connected=False)
    status = _t("bluetooth_off", lang) if radio_off else _status(d, threshold, lang)
    if rates and not radio_off:
        from .remaining import remaining_text
        extra = remaining_text(d, rates, lang)
        if extra:
            status = f"{status} · {extra}"
    parts = i18n_earbuds.parts_text(getattr(d, "parts", None), lang) if not radio_off else ""
    if parts:
        status = f"{status} · {parts}"
    return PanelRow(
        key=key, device_id=d.id, name=sanitize_name(d.name) or "?", kind=d.kind,
        link=getattr(d, "link", "bluetooth"), battery=d.battery, charging=bool(d.charging),
        idle=bool(getattr(d, "idle", False)), stale=bool(getattr(d, "stale", False)),
        connected=bool(d.connected), style=row_style(d, threshold, dark, by_level),
        visible=key not in hidden,
        status_text=status,
        original_name=sanitize_name(getattr(d, "original_name", "") or ""), muted=key in muted,
        parts_text=parts)


def _row_sig(r: PanelRow) -> tuple:
    s = r.style
    return (r.key, r.name, r.kind, r.link, r.battery, r.charging, r.idle, r.stale, r.connected,
            r.visible, r.status_text, r.original_name, r.muted, s.fg.name(), s.bg.name(), s.band, s.cues)


def build_panel_model(devices, hidden_keys, show_disconnected: bool, threshold, dark: bool,
                      color_by_level: bool = True, lang: str | None = None,
                      radio_on: bool = True, rates: dict | None = None, order=None, muted=()) -> PanelModel:
    """Group devices into Connected / Known. Order inside each group follows `order` (config device_order,
    see device_order.apply_order); devices it does not list keep the input order, after the listed ones."""
    lg = _lang(lang)
    hidden = {x for x in (hidden_keys or ()) if isinstance(x, str)}
    order = tuple(x for x in (order or ()) if isinstance(x, str))
    muted = frozenset(x for x in (muted or ()) if isinstance(x, str))
    rows = [_row(d, hidden, threshold, bool(dark), bool(color_by_level), lg, bool(radio_on), rates, muted)
            for d in apply_order(devices, order)]
    connected = tuple(r for r in rows if r.connected)
    known = tuple(r for r in rows if not r.connected)
    sig = (bool(show_disconnected), bool(dark), lg, bool(radio_on),
           tuple(_row_sig(r) for r in connected), tuple(_row_sig(r) for r in known))
    return PanelModel(connected, known, bool(show_disconnected), sig, bool(radio_on), order)
