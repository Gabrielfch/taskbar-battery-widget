"""Hidden-device filtering shared by the alerts and the UI (config stores visibility keys only)."""
from __future__ import annotations

import logging

from .models import visibility_key

log = logging.getLogger(__name__)


def hidden_keys(cfg) -> set[str]:
    try:
        v = cfg.get("hidden_devices")
    except Exception:
        return set()
    return {x for x in v if isinstance(x, str)} if isinstance(v, (list, tuple, set)) else set()


def visible_devices(devices, cfg) -> list:
    """Devices that the user has not hidden (hidden ones get no alerts and no tray level)."""
    hidden = hidden_keys(cfg)
    if not hidden:
        return list(devices)
    return [d for d in devices if visibility_key(d.id) not in hidden]


HIDDEN_MAX = 200


def is_hidden(cfg, key: str) -> bool:
    return key in hidden_keys(cfg)


def _save_hidden(cfg, hidden: list[str]) -> bool:
    try:
        cfg.set("hidden_devices", hidden[-HIDDEN_MAX:])
    except Exception:
        log.exception("could not save hidden devices")
        return False
    return True


def set_hidden(cfg, key: str, hidden: bool) -> bool:
    """Hide/show the device with visibility key `key`; returns False when the config could not be saved."""
    if not isinstance(key, str) or not key:
        return False
    try:
        current = cfg.get("hidden_devices")
    except Exception:
        current = None
    keys = [x for x in current if isinstance(x, str)] if isinstance(current, list) else []
    keys = [x for x in keys if x != key]
    if hidden:
        keys.append(key)
    return _save_hidden(cfg, keys)


def show_all(cfg) -> bool:
    """Un-hide every device."""
    return _save_hidden(cfg, [])


FORGOTTEN_MAX = 200


def forgotten_keys(cfg) -> set[str]:
    try:
        v = cfg.get("forgotten_devices")
    except Exception:
        return set()
    return {x for x in v if isinstance(x, str)} if isinstance(v, (list, tuple, set)) else set()


def _save_forgotten(cfg, keys: list[str]) -> None:
    try:
        cfg.set("forgotten_devices", keys[-FORGOTTEN_MAX:])
    except Exception:
        log.exception("could not save forgotten devices")


def add_forgotten(cfg, key: str) -> None:
    """Keep `key` out of the list until it connects again (a paired Bluetooth device stays in every scan)."""
    current = cfg.get("forgotten_devices")
    keys = [x for x in current if isinstance(x, str) and x != key] if isinstance(current, list) else []
    _save_forgotten(cfg, keys + [key])


def drop_forgotten(cfg, devices) -> tuple[list, set[str]]:
    """(devices without the forgotten disconnected ones, keys still forgotten). A forgotten device that
    is connected leaves the list and shows up as a new one."""
    devices = list(devices)
    forgotten = forgotten_keys(cfg)
    if not forgotten:
        return devices, forgotten
    back = {visibility_key(d.id) for d in devices if d.connected} & forgotten
    if back:
        forgotten -= back
        _save_forgotten(cfg, [k for k in cfg.get("forgotten_devices") if k not in back])
    return [d for d in devices if visibility_key(d.id) not in forgotten], forgotten
