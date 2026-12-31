"""reader_match against the real readers: what it names must be what each reader tries to open (fake handles)."""
import time

import pytest

from taskbar_battery_widget import (areson, atk, audeze, aula, compx, corsair, dualsense, eightbitdo, hidpp,
                                    hyperx, jabra, lamzu, logitech_headsets, misc_headsets, razer, razer_odessa, razer_t3,
                                    reader_match, sony, steelseries)
from taskbar_battery_widget.hid_win import HidInfo

# name in wireless._scan_locked -> the real read function
READERS = {
    "logitech": lambda i, d, f: hidpp.scan_logitech(i, handle_factory=f, deadline=d),
    "logitech-headsets": lambda i, d, f: logitech_headsets.read(i, d, handle_factory=f, beta=True),
    "razer": lambda i, d, f: razer.scan_razer(i, handle_factory=f, deadline=d),
    "odessa": lambda i, d, f: razer_odessa.read_odessa(i, d, handle_factory=f),
    "razer-t3": lambda i, d, f: razer_t3.read(i, d, handle_factory=f),
    "hyperx": lambda i, d, f: hyperx.read_hyperx([x for x in i if x.vid == 0x0951], d, handle_factory=f, beta=True),
    "hyperx-extra": lambda i, d, f: hyperx.read_hyperx([x for x in i if x.vid == 0x03F0], d, handle_factory=f,
                                                       beta=True),
    "steelseries": lambda i, d, f: steelseries.read(i, d, handle_factory=f, beta=True),
    "corsair": lambda i, d, f: corsair.read(i, d, handle_factory=f, beta=True),
    "audeze": lambda i, d, f: audeze.read(i, d, handle_factory=f),
    "jabra": lambda i, d, f: jabra.read(i, d, handle_factory=f),
    "misc": lambda i, d, f: misc_headsets.read(i, d, handle_factory=f),
    "aula": lambda i, d, f: aula.read(i, d, handle_factory=f),
    "msi": lambda i, d, f: aula.read(i, d, handle_factory=f, msi=True),
    "eightbitdo": lambda i, d, f: eightbitdo.read(i, d, handle_factory=f, beta=True),
    "compx": lambda i, d, f: compx.read(i, d, handle_factory=f),
    "atk": lambda i, d, f: atk.read(i, d, handle_factory=f),
    "lamzu": lambda i, d, f: lamzu.read(i, d, handle_factory=f),
    "areson": lambda i, d, f: areson.read(i, d, handle_factory=f),
    "sony": lambda i, d, f: sony.read(i, d, handle_factory=f, beta=True),
    "dualsense": lambda i, d, f: dualsense.read_dualsense(i, d, handle_factory=f),
}

_serial = iter(range(10 ** 6))


def hid(vid, pid, page, usage, in_len=0, out_len=0, feat=0, mi=0, product="", path=None):
    if path is None:        # every info gets its own path: readers keep per-path state
        path = rf"\\?\hid#vid_{vid:04x}&pid_{pid:04x}&mi_{mi:02x}#7&{next(_serial):x}&0&0000#{{x}}"
    return HidInfo(path, vid, pid, page, usage, in_len, out_len, feat, product)


def _family(by_page: bool):
    return next((pid, f) for pid, f in sorted(steelseries._BY_PID.items()) if bool(f.usage_page) == by_page)


def _positives() -> dict[str, list[HidInfo]]:
    out: dict[str, list[HidInfo]] = {}
    lg = hidpp.LOGITECH_VID
    out["logitech"] = [hid(lg, 0xC539, hidpp.HIDPP_PAGE, hidpp.USAGE_SHORT, 7, hidpp.SHORT_LEN),
                       hid(lg, 0xC539, hidpp.HIDPP_PAGE, hidpp.USAGE_LONG, 20, hidpp.LONG_LEN),
                       hid(lg, 0x1234, hidpp.HIDPP_PAGE, hidpp.USAGE_SHORT, 7, hidpp.SHORT_LEN)]  # unlisted PID
    heads = []
    for pid, m in sorted(logitech_headsets._BY_PID.items()):
        n = logitech_headsets.LEGACY_LEN if m.protocol == "legacy" else 64
        page, usage = m.collections[0]
        heads.append(hid(lg, pid, page, usage, n, n))
    out["logitech-headsets"] = heads
    rz = next(p for p in sorted(razer.KNOWN_DEVICES) if p not in razer_odessa.ODESSA_DONGLES
              and not razer.NO_BATTERY_PIDS[0] <= p <= razer.NO_BATTERY_PIDS[1])
    out["razer"] = [hid(razer.RAZER_VID, rz, 0xFF00, 1, feat=91), hid(razer.RAZER_VID, rz, 1, 2, feat=91),
                    hid(razer.RAZER_VID, 0x7777, 0xFF00, 1, feat=91)]                             # unlisted PID
    out["odessa"] = [
        hid(razer.RAZER_VID, p, razer_odessa.PA_VENDOR_PAGE if p in razer_odessa.PA_PIDS else razer_odessa.VENDOR_PAGE,
            razer_odessa.PA_USAGE, razer_odessa.REPORT_LEN, razer_odessa.REPORT_LEN)
        for p in sorted(razer_odessa.ODESSA_DONGLES)]
    out["razer-t3"] = [hid(razer.RAZER_VID, p, razer_t3.USAGE_PAGE, razer_t3.USAGE, 64, 64, razer_t3.FEATURE_LEN)
                       for p in (razer_t3.DONGLE_PID, razer_t3.WIRED_PID)]
    out["hyperx"] = [hid(hyperx.HYPERX_VID, p, hyperx.VENDOR_PAGE, 1, hyperx.REPORT_LEN, hyperx.REPORT_LEN)
                     for p in sorted(hyperx.HYPERX_PIDS)]
    out["hyperx-extra"] = []
    for m in hyperx.MODELS:
        for p in sorted(m.pids):
            name = "hyperx" if m.vid == hyperx.HYPERX_VID else "hyperx-extra"
            out[name].append(hid(m.vid, p, m.usage_page, m.usage, m.in_len, m.out_len))
    by_page_pid, by_page = _family(True)
    mi_pid, mi = _family(False)
    out["steelseries"] = [
        hid(steelseries.STEELSERIES_VID, by_page_pid, by_page.usage_page, by_page.usage, 64, 64),
        hid(steelseries.STEELSERIES_VID, mi_pid, 0xFFC0, 1, 64, 64, mi=mi.interface)]
    out["corsair"] = [hid(corsair.CORSAIR_VID, 0x0A14, corsair.VOID_PAGE, 1, 5, 2),
                      hid(corsair.CORSAIR_VID, 0x0A64, corsair.XT_PAGE, 1, 64, 64),
                      hid(corsair.CORSAIR_VID, 0x2A08, 0xFF42, 1, 64, 64)]
    out["audeze"] = [hid(audeze.AUDEZE_VID, p, audeze.VENDOR_PAGE, 1, 62, 62) for p in sorted(audeze.MODELS)]
    out["jabra"] = [hid(jabra.JABRA_VID, p, jabra.VENDOR_PAGE, m.usage, jabra.REPORT_LEN, jabra.REPORT_LEN)
                    for p, m in sorted(jabra.MODELS.items())]
    out["misc"] = [hid(v, p, m.usage_page, m.usage, m.in_len, m.out_len, m.feat_len)
                   for (v, p), m in sorted(misc_headsets.MODELS.items())]
    out["aula"] = [hid(aula.AULA_DONGLE_VID, aula.AULA_F108PRO_PID, aula.RF_USAGE_PAGE, aula.RF_USAGE, 33, 33,
                       product="F108Pro Dongle")]
    out["msi"] = [hid(aula.MSI_VID, aula.MSI_TKL_PID, aula.RF_USAGE_PAGE, aula.RF_USAGE, 33, 33)]
    out["eightbitdo"] = [hid(eightbitdo.EIGHTBITDO_VID, p, eightbitdo.VENDOR_DONGLE_PAGE,
                             eightbitdo.VENDOR_USAGE, 64, 64)
                         for p in (eightbitdo.U2_DONGLE_PID, eightbitdo.U3CP_DONGLE_PID)]
    out["eightbitdo"] += [hid(eightbitdo.EIGHTBITDO_VID, p, 1, 5, 64, 64) for p in sorted(eightbitdo.DINPUT_PIDS)]
    out["compx"] = [hid(compx.COMPX_VID, 0xFA09, compx.CONTROL_USAGE_PAGE, compx.CONTROL_USAGE, 20, 20)]
    out["atk"] = [hid(atk.ATK_VID, 0x1216, atk.USAGE_PAGE, atk.USAGE, atk.REPORT_LEN, atk.REPORT_LEN)]
    out["lamzu"] = [hid(lamzu.COMPX_VID, p, lamzu.USAGE_PAGE, lamzu.USAGE, 17, 17) for p in lamzu.PIDS]
    out["areson"] = [hid(areson.ARESON_VID, p, areson.SEND_USAGE_PAGE, 2, feat=17) for p in areson.PIDS]
    out["areson"] += [hid(areson.ARESON_VID, p, areson.RECV_USAGE_PAGE, 1, in_len=17) for p in areson.PIDS]
    out["dualsense"] = [hid(0x054C, p, 1, 5, 64, 48) for p in sorted(dualsense.DUALSENSE_PIDS)]
    out["sony"] = [hid(0x054C, p, 1, 5, 64, 32) for p in sorted(sony.DS4_PIDS | {sony.DS4_DONGLE_PID})]
    out["sony"] += [hid(0x054C, sony.PULSE_PID, sony.PULSE_PAGE, sony.PULSE_USAGE, 64, 64)]
    out["sony"] += [hid(0x054C, p, sony.INZONE_PAGE, u, sony.INZONE_LEN, sony.INZONE_LEN)
                    for p, u in sony.INZONE_USAGE.items()]
    out["sony"] += [hid(0x054C, sony.BUDS_PID, 0xFF00, 1, sony.BUDS_LEN, sony.BUDS_LEN)]
    return out


POSITIVES = _positives()


@pytest.fixture(autouse=True)
def _clean_readers(tmp_path, monkeypatch):
    monkeypatch.setattr(compx, "LAST_KNOWN_PATH", tmp_path / "last_known.json")
    compx.stop_all()
    yield
    compx.stop_all()


def attempts(reader: str, infos) -> list[str]:
    """Paths the real reader tries to open; every open fails, so nothing is ever sent."""
    opened: list[str] = []

    def factory(path, *_a, **_k):
        opened.append(path)
        raise OSError("fake handle")

    READERS[reader](list(infos), time.monotonic() + 5.0, factory)
    if reader == "compx":                   # opens from its listener thread
        for listener in list(compx._listeners.values()):
            listener._thread.join(5.0)
        compx.stop_all()
    return opened


def names(info) -> set[str]:
    return {m.reader for m in reader_match.matching_readers(info)}


@pytest.mark.parametrize("reader", sorted(set(POSITIVES) - {"areson"}))
def test_a_matching_collection_is_named_and_opened(reader):
    assert POSITIVES[reader]
    for info in POSITIVES[reader]:
        assert reader in names(info), info
        assert set(attempts(reader, [info])) == {info.path}, info


def _variants(info: HidInfo):
    """Collections of the same vendor that no reader should take."""
    yield hid(info.vid, info.pid, 0x000C, 0x0001, 2, 0, 0, product=info.product)              # consumer control
    yield hid(info.vid, info.pid, 0x0001, 0x0006, 9, 2, 0, product=info.product)              # keyboard
    yield hid(info.vid, info.pid, 0xFF99, 0x0099, 3, 3, 3, mi=9, product=info.product)        # other vendor page


@pytest.mark.parametrize("reader", sorted(set(POSITIVES) - {"areson"}))
def test_other_collections_are_neither_named_nor_opened(reader):
    for info in POSITIVES[reader]:
        for other in _variants(info):
            assert reader not in names(other), other
            assert attempts(reader, [other]) == [], other


def test_areson_needs_both_collections():
    for pid in areson.PIDS:
        send = hid(areson.ARESON_VID, pid, areson.SEND_USAGE_PAGE, 2, feat=17, path=rf"\\?\hid#a{pid:x}&col02#1&1")
        recv = hid(areson.ARESON_VID, pid, areson.RECV_USAGE_PAGE, 1, in_len=17, path=rf"\\?\hid#a{pid:x}&col01#1&1")
        assert names(send) == names(recv) == {"areson"}
        assert attempts("areson", [send]) == [] and attempts("areson", [recv]) == []
        opened = attempts("areson", [send, recv])
        assert opened and set(opened) <= {send.path, recv.path}
        for other in _variants(send):
            assert "areson" not in names(other)


def test_every_known_model_and_collection_shape_agrees_with_every_reader():
    """Cross product of every listed VID:PID with every collection shape: names == readers that open."""
    everything = [i for group in POSITIVES.values() for i in group]
    ids = {(i.vid, i.pid) for i in everything}
    ids |= {(corsair.CORSAIR_VID, p) for p in corsair.MODELS}
    ids |= {(steelseries.STEELSERIES_VID, p) for p in steelseries._BY_PID}
    ids |= {(razer.RAZER_VID, p) for p in razer.KNOWN_DEVICES}
    ids |= {(hidpp.LOGITECH_VID, p) for p in hidpp.KNOWN_RECEIVERS}
    shapes = {(i.usage_page, i.usage, i.in_len, i.out_len, i.feat_len, int(i.path.split("&mi_")[1][:2], 16),
               i.product) for i in everything}
    shapes |= {(0x000C, 1, 2, 0, 0, 0, ""), (1, 6, 9, 2, 0, 0, ""), (1, 2, 8, 0, 0, 0, "")}
    mismatches = []
    for vid, pid in sorted(ids):
        for page, usage, in_len, out_len, feat, mi, product in sorted(shapes):
            info = hid(vid, pid, page, usage, in_len, out_len, feat, mi=mi, product=product)
            opened = {r for r in READERS if r != "areson" and attempts(r, [info])}
            expected = names(info) - {"areson"}
            if opened != expected:
                mismatches.append(f"{vid:04x}:{pid:04x} {page:04x}:{usage:04x} {in_len}/{out_len}/{feat} mi={mi}: "
                                  f"named {sorted(expected)}, opened {sorted(opened)}")
    assert not mismatches, f"{len(mismatches)} mismatches, first: {mismatches[:15]}"


def test_known_readers_covers_every_positive():
    for reader, infos in POSITIVES.items():
        for info in infos:
            listed = {m.reader for m in reader_match.known_readers(info)}
            unlisted_pid = reader in ("logitech", "razer") and info.pid in (0x1234, 0x7777)
            assert reader in listed or unlisted_pid, (reader, info)


@pytest.mark.parametrize("reader,pid", [("lamzu", 0xF5F7), ("eightbitdo", 0x2069), ("msi", 0x0CA0)])
def test_new_devices_are_reported_as_beta(reader, pid):
    matches = [m for i in POSITIVES[reader] if i.pid == pid for m in reader_match.matching_readers(i)]
    assert matches and all(m.reader == reader and m.beta for m in matches)
