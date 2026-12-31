"""Which vendor reader handles a HID interface (device report). Pure lookups: no device I/O.

Every rule reuses the reader's own tables and collection checks, so a new model needs no change here.
`tests/test_reader_match.py` runs the readers against fake handles to keep both sides in step.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import (areson, atk, audeze, aula, compx, corsair, dualsense, eightbitdo, hidpp, hyperx, jabra,
               lamzu, logitech_headsets, misc_headsets, razer, razer_odessa, razer_t3, sony, steelseries)


@dataclass(frozen=True)
class Match:
    reader: str             # name of the reader in wireless._scan_locked
    beta: bool = False      # only read while beta readers are enabled


def _hyperx_reader(vid: int) -> str:
    return "hyperx" if vid == hyperx.HYPERX_VID else "hyperx-extra"


def _is_flight(i) -> bool:
    return i.vid == hyperx.HYPERX_VID and i.pid in hyperx.HYPERX_PIDS


def _odessa(i) -> bool:
    return i.vid == razer.RAZER_VID and i.pid in razer_odessa.ODESSA_DONGLES


def _classic_razer(i) -> bool:
    return (i.vid == razer.RAZER_VID and not _odessa(i)
            and not razer.NO_BATTERY_PIDS[0] <= i.pid <= razer.NO_BATTERY_PIDS[1])


def known_readers(i) -> list[Match]:
    """Readers that list this VID:PID, whatever the collection."""
    out: list[Match] = []
    vid, pid = i.vid, i.pid
    if vid == hidpp.LOGITECH_VID and pid in logitech_headsets._BY_PID:
        out.append(Match("logitech-headsets", logitech_headsets._BY_PID[pid].beta))
    elif vid == hidpp.LOGITECH_VID and pid in hidpp.KNOWN_RECEIVERS:
        out.append(Match("logitech"))
    if _classic_razer(i) and pid in razer.KNOWN_DEVICES:
        out.append(Match("razer"))
    if _odessa(i):
        out.append(Match("odessa"))
    if vid == razer.RAZER_VID and pid in (razer_t3.DONGLE_PID, razer_t3.WIRED_PID):
        out.append(Match("razer-t3", True))
    if _is_flight(i):
        out.append(Match("hyperx"))
    elif (m := hyperx._model_for(i)) is not None:
        out.append(Match(_hyperx_reader(vid), m.beta))
    if vid == steelseries.STEELSERIES_VID and pid in steelseries._BY_PID:
        out.append(Match("steelseries", steelseries._BY_PID[pid].beta))
    if vid == corsair.CORSAIR_VID and pid in corsair.MODELS:
        out.append(Match("corsair", corsair.MODELS[pid].beta))
    if vid == audeze.AUDEZE_VID and pid in audeze.MODELS:
        out.append(Match("audeze"))
    if vid == jabra.JABRA_VID and pid in jabra.MODELS:
        out.append(Match("jabra"))
    if (vid, pid) in misc_headsets.MODELS:
        out.append(Match("misc"))
    if (vid, pid) == (aula.AULA_DONGLE_VID, aula.AULA_F108PRO_PID):
        out.append(Match("aula"))
    if (vid, pid) == (aula.MSI_VID, aula.MSI_TKL_PID):
        out.append(Match("msi", True))
    if vid == eightbitdo.EIGHTBITDO_VID and (pid in (eightbitdo.U2_DONGLE_PID, eightbitdo.U3CP_DONGLE_PID)
                                             or pid in eightbitdo.DINPUT_PIDS):
        out.append(Match("eightbitdo", pid in eightbitdo.BETA_PIDS))
    if vid == compx.COMPX_VID and pid in compx.KEYBOARD_RECEIVER_PIDS:
        out.append(Match("compx"))
    if vid == atk.ATK_VID and pid in atk.PIDS:
        out.append(Match("atk"))
    if vid == lamzu.COMPX_VID and pid in lamzu.PIDS:
        out.append(Match("lamzu", True))
    if areson._is_mine(i):
        out.append(Match("areson", True))
    if vid == dualsense.SONY_VID:
        if pid in dualsense.DUALSENSE_PIDS:
            out.append(Match("dualsense"))
        elif pid in sony.DS4_PIDS or pid in (sony.DS4_DONGLE_PID, sony.PULSE_PID, sony.BUDS_PID) \
                or pid in sony.INZONE_USAGE:
            out.append(Match("sony"))
    return out


def matching_readers(i) -> list[Match]:
    """Readers that would open exactly this collection (Areson needs both of its collections)."""
    out: list[Match] = []
    if hidpp.find_hidpp_groups([i]):
        out.append(Match("logitech"))
    if _classic_razer(i) and razer._supports_feature_report(i):
        out.append(Match("razer"))
    for m in known_readers(i):
        if m.reader in ("logitech", "razer"):
            continue                        # both also take unlisted PIDs: decided above
        if _CHECKS[m.reader](i):
            out.append(Match("sony", True) if m.reader == "sony" and sony._is_beta_info(i) else m)
    return out


def _hyperx_ok(i) -> bool:
    if _is_flight(i):
        return hyperx._flight_ok(i)
    m = hyperx._model_for(i)
    return hyperx._collection_ok(m, i) or hyperx._fallback_ok(m, i)


def _areson_ok(i) -> bool:
    return (i.usage_page == areson.SEND_USAGE_PAGE and i.feat_len >= areson.FRAME_LEN
            or i.usage_page == areson.RECV_USAGE_PAGE and i.in_len >= areson.FRAME_LEN)


_CHECKS = {
    "logitech-headsets": lambda i: logitech_headsets._matches(i, logitech_headsets._BY_PID[i.pid]),
    "odessa": razer_odessa._matches_collection,
    "razer-t3": razer_t3._matches_collection,
    "hyperx": _hyperx_ok,
    "hyperx-extra": _hyperx_ok,
    "steelseries": lambda i: steelseries._matches(i, steelseries._BY_PID[i.pid]),
    "corsair": lambda i: corsair._collection_ok(corsair.MODELS[i.pid], i),
    "audeze": audeze._collection_ok,
    "jabra": lambda i: jabra._collection_ok(jabra.MODELS[i.pid], i),
    "misc": lambda i: misc_headsets._matches(i) is not None,
    "aula": aula._matches,
    "msi": aula._matches_msi,
    "eightbitdo": lambda i: eightbitdo._select(i, beta=True) is not None,
    "compx": compx._matches,
    "atk": atk._collection_ok,
    "lamzu": lamzu._collection_ok,
    "areson": _areson_ok,
    "sony": lambda i: sony._select(i) is not None,
    "dualsense": lambda i: dualsense._collection_ok(i) and dualsense._transport(i) is not None,
}
