"""Drops the stale wired-only Known entry of a Logitech unit once its receiver link is known.

A wireless Logitech device first seen over its USB cable (before ``unit_links`` learned it) leaves a
wired-only entry in the history. When a scan later merges that USB entry into the receiver entry, the
old entry is removed from *Known devices*; its alias / custom icon / order slot / detailed-log recording
move to the receiver entry only when that entry has none of its own. Detailed log files are never touched,
the hidden flag is dropped, not carried (hiding the duplicate must not hide the real device), unused icon
files are cleaned up and a connected entry is never removed.
"""
from __future__ import annotations

import logging

from .models import visibility_key

log = logging.getLogger(__name__)


def _move_in_dict(cfg, setting: str, old: str, new: str) -> None:
    d = cfg.get(setting)
    if old not in d:
        return
    d = dict(d)
    val = d.pop(old)
    d.setdefault(new, val)                  # keep the receiver entry's own value when it has one
    cfg.set(setting, d)


def _move_in_list(cfg, setting: str, old: str, new: str) -> None:
    items = list(cfg.get(setting))
    if old not in items:
        return
    if new in items:
        items.remove(old)
    else:
        items[items.index(old)] = new
    cfg.set(setting, items)


def _drop_from_list(cfg, setting: str, old: str) -> None:
    items = list(cfg.get(setting))
    if old in items:
        cfg.set(setting, [k for k in items if k != old])


def _cleanup_icons(cfg) -> None:
    from . import custom_icons
    custom_icons.cleanup_unused(set(cfg.get("custom_icons_kind").values())
                                | set(cfg.get("custom_icons_device").values()))


def drop_stale_wired(history, cfg, absorbed: dict, devices) -> list[str]:
    """`absorbed`: USB device id -> receiver device id (hidpp.take_absorbed_map()); `devices`: the latest
    scan. Returns the visibility keys of the entries removed. Idempotent; never raises."""
    removed: list[str] = []
    try:
        live = {visibility_key(d.id) for d in devices if getattr(d, "connected", False)}
        for usb_id, rx_id in dict(absorbed or {}).items():
            old, new = visibility_key(usb_id), visibility_key(rx_id)
            if old == new or old in live or not history.knows(old):
                continue
            try:
                for setting in ("device_aliases", "custom_icons_device"):
                    _move_in_dict(cfg, setting, old, new)
                for setting in ("device_order", "detail_log_devices"):
                    _move_in_list(cfg, setting, old, new)
                _drop_from_list(cfg, "hidden_devices", old)
            except ValueError:
                log.exception("could not move the settings of a stale wired entry")
                continue                    # keep the entry: the next scan retries instead of orphaning
            if history.forget(old):
                removed.append(old)
        if removed:
            _cleanup_icons(cfg)
    except Exception:
        log.exception("stale wired entry cleanup failed")
    return removed
