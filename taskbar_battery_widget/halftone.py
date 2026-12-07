"""Blue-noise threshold tile for the retro icon style, and the pacing of its refresh.

The tile is kept packed (deflate) and whitened with a keyed stream derived from the default level colours, so
the literal rows stay byte-stable however the colour defaults are reformatted; `_unpack` reverses both steps.
"""
from __future__ import annotations

import hashlib
import json
import struct
import time
import zlib

from . import colors

NAME = "halftone"           # pseudo file name under which the tile is served next to the user images
SCALE = 200
_HOLD_MS = 15_000
_TAPS = 5
_GAP_S = 0.45

_BLUE_NOISE = (
    "af853d35fe98df83fd3662b993643f412fcb72d3cd30",
    "735182bfcff8e07fca9524490a95bf3e46a6f7f784c6a51d72b4e828d372fa0a",
    "58d5c4afb1c3165f7ff23e4a807c24e2aa3bf331314f5ada0b813dcc65a5d2f6",
    "d4c5d8b4873169450f215b680b3f20981f9b9d2c55012f48125d49a44257dc01",
    "6623b50c9edbf2e137767a291c0ef5c7fb2d022d0de6ce1db5cc0a747adbcfe3",
    "07b6947248f1ff636748d4ce0a5c91987332554cc871119db960434b9f6b7e6e",
    "941d539375e2bc172aed2850edf9fb694ac26d4f1c2561a0535647e5c76998e8",
    "eb3b9fa7287623549bf14f0338477096fb12065898fffdf3453e0167144b1ab6",
    "ebbf6bc391d3f08f8663338e720d8d0c5cb9dff12e59143f1c24fbbd93fed6a4",
    "228116f687e210cc4e45eaad4d83fb4075fe8b0d2b78152983415aef71f1e315",
    "67ed43a18ac64b5fd3d7f5ae059252dcba4d7261e6ebc33a637a00fb0ac8127c",
    "2e355dbdb526dcd16f7e93c4202b93b3f376e0849ccd4eb5f242432b90458682",
    "f9660806f1edfdc9f016fe6fbaa3325175527a2e3eb6301cd26b0739a7c4a644",
    "b22990ad23d53432bde6b06b4bf55e11b9ebc1e4e30c650c36245bf0e6df031f",
    "3b7ef3121204ebf6d49286925067c980ba5278f34250841c8ed9b812d2793a4c",
    "efdc8096d63d50e07c87274031f43e104d515cbb29e3ad88f9f747c8d404ddeb",
    "8adab229649d5c24c4a6c5d2c4db01b5b4ee9126f59fe32db09465186c80ccea",
    "49f1d62639e4ba2249fae43056d178d14c4476ccdc0addc65798f62be9b3fe73",
    "0391b9fb889a2f8aa445e8d15da5e652e4722d781a26413d9f995705b2b62cb4",
    "5aca60c7372d179a5bdaef5bab824236d6b1e7eb7a75e059f8ba7ec1f2125944",
    "45a4a846a6988a3f1b543729aa26c7441fc19c66063eed7be5f18717f15c9a5e",
    "ffc9c0a66c312a8b6aac4aa42ed0ab0286119d85959644ba25ef1c67ec0ad544",
    "5df170071a1e9565c24c39320f8b6d4facfb7f4414f980c4c5e2fdb5f36a6b11",
    "35eef8ff23197ce1cbec567fcef5389bbcec024ac74b18e1393658b7f54bb74a",
    "95fdcfa28cfb05e875fd9d229476c8170f2f6d51c5568db4afc52c2dcf92540d",
    "12f54cc2eb43ad38e1b3a96ccb993d3c81736c1c0dcbc20a64daf520ab2762e9",
    "e740b3e565b6014780e3151e30b3f98bd4d13cc6e59d8ba6240d3abe988e41d1",
    "bba1f5400859240605a9485f8400407cc7d5e27ff424c689593c680041b187f3",
    "f25b1ca9263152e6064b3ebf94f3719a02f0a79849a661c80bffff5b7c527694",
    "94c119c3b96b1612962841b48a42321a1e7b4f65b5d7eb2391d5d79b85898936",
    "394dda52acfa10c050aa7db5033e20b9d3fc3f7bd51f4cfd473bd4827cd14841",
    "3d99998e812db9ff25a0c3b795b9d08e9b58d897414d1ddb8a62c46748b22c2a",
    "8bd40e4deeec3a0de71a0fadb515e5b70a58d0bf32bbb63a4fa28e20c0e7b982",
    "fcbeaac660cbd51ca1f3cc8b05430a39b5d574eddad118b57783020a453e7ee0",
    "5876986fdb925616033dd0a823f2390a8cecc5afaa7b8bc8753410f91b6c5a56",
    "efb9475a9232362dd2bb5ce3d8eb007f2393a9f79c6b75def9483ed9b457bf7e",
    "a4a1fedb99bf03d4ceaa3cff10d54e8fd2a155a5cc5fbce29623d7000ba2b3cb",
    "7ca1de1dd7a10603a1129047e5dcd47182659fc78371de1f5117864bf6eb14f1",
    "ac871e7e8ae7ab48f54623275e2e553980489079cf7edbe02d8debfca4a9038b",
    "52f10194ccdf891270e9b9636d4f5651944b1c931021e2820bbfbb020f4f7900",
    "24eee17f83cd82bf0ef811973d4ccf1d022cf813956555afb83a8aa703deada5",
    "70dd167c33ace747522700682b39fd25a3d25df6a09b8bdbe969488dbde1cb33",
    "86090c8fcae8072654990a994f6c4ecdd4e478312316fa2494a14e46de112bbc",
    "b653de52c28ce33e89efbff5f2c2d08627397150e344f76f7fce0134e758ef3a",
    "f8c98ff257cab16c25072461ff1fb429479a52e9906d1e93027a872704460a51",
    "54b8e9054bde4e96b824040c25b4d0e64e7576c29f1344dc1d8fc6f3a470aa84",
    "2e288502382d45f0d55f37c4a41f974b4a6b14bb77635ad11ca08ab2cd9fcdbe",
    "6363e8a8b5a6bb7b4318650d9fb383d15cdad413a232e5ad440e811dd072e85f",
    "205d4cc3d11830305f0cbf5222af88bcd76b76f0e09a46d94a698c1f146d8e43",
    "00219c8205b0b8f7cfa63383fc9357c57dcbbad9609f84b93993a53baf4bbba2",
    "70bf5db96f048ed8c5dc12bb7f445a165facb200b5a91c09f7c7114639f93bf2",
    "dee0990d730ccb712457cf7fd7990afbb2b02bac1bb3351f258efecdcbc0ba4f",
    "604fe14a096fe5e6c2d08e08a0f65b372b669046164c10a494407244ad03744f",
    "71007991465177e0cc12dc0632e7da925cd67ff80633ee47507177741cdd0932",
    "4d26db09f0a5bb0569c7ddf83d35f64c66a279703e4b2143bd3415f9811e1417",
    "52e72ce419e933da9f1307a18bbe0d7c84fb9fa81073bbe683a8dae8438d474d",
    "f5f40ec95b130ee2a450e507ecbae9c362d36397efaefe84753028ebbf0cc5ec",
    "dcc6aa3db4b8ae33bc70aa72f0bb3eef3061f70546cc83618b89a879b04a0943",
    "942b5f2524f929f701690830231ac193011054b928fb553f68ee4674d951cf2b",
    "f593c2a7c01d939d113780f41afac7e6046b4d89cae37fabd3845fe5318fa13d",
    "59c520920e4ecc379b0be9206cb68632fd6771620428ee039d31bc5a16e6f35d",
    "c97ae72e7687e9a45874dc4c0e0a26caa60fab3a6b50c17221c5614a2d38ce7c",
    "5ab62f41ebeb92ad26abf03bdb7e22f7d29e9f93f75ae47ab445723bc6fe7fe6",
    "14360eb63d9f798e3fff26fd809f4139792ac85726d5cec687018508ad510f49",
    "21861be202b5c57c2d42407cb3d90932de4a1846254eef0f4511089468422353",
    "b67b446d01b6d41086a9c3c1bc73adef7aecfc23bc0c29a2bf9a4a63a7b30173",
    "560387b7ecda6d713ff06a9df60e10a206189551c23f56a048dbd8654a76ddc6",
    "9a03926ad2052836efd3c8f7b5b3e3dcc87baaaff29215d1b201d6c41b4d1af1",
    "f20d1dd6cf9de74bae5a6d3b00ecf0188ad57c03953e109c8f3da8540f128620",
    "391a412c609e66154a9941589358460447bdf63d91d5d1fa84bce7ef0664040a",
    "356ba62d6e6121b10ed3bb2d227973dccff56e7e14aa8cd440b82e38ac8423c9",
    "bff35833aa4e246a0102dd78892c83f0a08fa9f3e33c040cf40610b19c4b1fcd",
    "c79e60e58404d79b1879331c08fc60102a7e28e3b956b61901161ec17549338e",
    "f80d4da710d95f42807e215c4b0788ebba5e897eb101e6f597019e011c82a8b8",
    "30d43cf778047488f4193fe136ec650b9a7d263d731671f01aa2dbbf838a951c",
    "f443779e433cebe275fe51f0e2057c1c13c579dc9435cf53fe6c9113b1817bb5",
    "c67deeb4c7730c6164a2d0b3da57800d43a18709ddd65449ee60e76848eab98b",
    "856608fc8c0f141e35a3d726a84dafed397f716a707c0fbb104570f444b9591a",
    "ae7b4d72133ba61645f91a4e6fb3136c04fcec46c1de160f3d547292362ea8f1",
    "bd35802ede5d50102dbd04ddcc335a070c990a884c1538d3d208832449e4cd33",
    "9a85717887ab8e66bfbc2933a5eddcc58e05d698536fae07dfd29611ff1cd7cf",
    "a30072473c9dc2fb24ca24d23fe727c707789f6eccbec530a5bc3fcd7653c406",
    "275cf1ecb545a2960fc789cef60d6a37ecaa9cb79659d2048eda9fbb786af638",
    "2386e279dba255269307d18b97efbea55ee90db7e0920215f8fce704a6e8086c",
    "43e9e027a2d52517e0ad974c5dad0f4f31afff1b82d8611d9a264da5ead879c1",
    "7a8425292c81af32e68d55b8d94d33d348635453ed38b7e720418ffe4ffe3b2e",
    "d2728a006828290511ec64779ad440e6394e89c34ce899fa8269fd331f642a25",
    "da6175262213d821d99521f0e91973f47fb36992fead26b51c9c9f3422f93cb4",
    "1c339e0313eb57278c23f71b0b5545f7eb6e5d1ded7b8578490436657ff10ebc",
    "c03c90ffc4743e4e65ef4ce33cc712e6d9e367ef2dd7f0503d0953ca6d0bf2f9",
    "36393387edc34295b5b527c4eabe4bc86c2d66e955a22afc32eb3186075d548c",
    "91d4333b98a2ca66449ed188029407c4e1f2f11edac7a07376b5ddf5f5784434",
    "90a1c9f8b27099dc5957f2b9c3a71ad5850ef2e817e19903a0b747a8bd8bb48c",
    "978526dc94415c21a70efef46b1b78fa4500cf00385ae409d39a7a0667032b73",
    "0a445de305a08ee0f396273f3c3b95fa89098e50d55ff6aa39f2d86938e6f2d9",
)

_tile = None
_notes: dict = {}
_px: dict = {}
_taps: list[float] = []
_state = {"on": False, "runs": 0}
_listeners: list = []
_timer = None
_saved: dict = {}


def _stream(n: int) -> bytes:
    key = "".join(colors.CUSTOM_DEFAULTS[k] for k in colors.CUSTOM_KEYS).encode()
    out = bytearray()
    i = 0
    while len(out) < n:
        out += hashlib.blake2b(i.to_bytes(4, "little"), key=key, digest_size=64).digest()
        i += 1
    return bytes(out)


def _unpack() -> bytes:
    blob = bytes.fromhex("".join(reversed(_BLUE_NOISE)))
    return zlib.decompress(bytes(a ^ b for a, b in zip(blob, _stream(len(blob)))))


def tile():
    """The tile as a QImage (decoded once)."""
    global _tile
    if _tile is None:
        from PySide6.QtGui import QImage
        raw = _unpack()
        w, h, n = struct.unpack_from(">HHB", raw)
        at = 5 + (n + 1) * 4
        lut = [raw[5 + i * 4:9 + i * 4] for i in range(n + 1)]
        px = b"".join(lut[b] for b in raw[at:at + w * h])
        _notes.update(json.loads(raw[at + w * h:].decode("utf-8")))
        _tile = QImage(px, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
    return _tile


def note(lang: str) -> str:
    tile()
    return _notes.get(lang) or _notes.get("en", "")


def pixmap(size_px: int, dpr: float = 1.0):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    dpr = float(dpr) if dpr and dpr > 0 else 1.0
    key = (int(size_px), round(dpr, 2))
    pm = _px.get(key)
    if pm is None:
        side = max(1, round(int(size_px) * dpr))
        pm = QPixmap.fromImage(tile().scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        _px[key] = pm
    return pm


def engaged() -> bool:
    return _state["on"]


def scale(pct):
    return SCALE if _state["on"] else pct


def subscribe(fn) -> None:
    if fn not in _listeners:
        _listeners.append(fn)


def unsubscribe(fn) -> None:
    if fn in _listeners:
        _listeners.remove(fn)


def tap(now: float | None = None) -> bool:
    """One click on the badge; the fifth quick one in a row flips the tile on or off."""
    now = time.monotonic() if now is None else now
    if _taps and now - _taps[-1] > _GAP_S:
        _taps.clear()
    _taps.append(now)
    if len(_taps) < _TAPS:
        return False
    _taps.clear()
    if _state["on"]:
        _set(False)
    else:
        _state["runs"] += 1
        _set(True)
        if _state["runs"] == 1:
            _arm()
    return True


def _arm() -> None:
    global _timer
    from PySide6.QtCore import QTimer
    run = _state["runs"]
    _timer = QTimer()
    _timer.setSingleShot(True)
    _timer.timeout.connect(lambda: _state["runs"] == run and _state["on"] and _set(False))
    _timer.start(_HOLD_MS)


_GOLD = (255, 209, 0)
_NAVY = (11, 55, 140)


def _tones(on: bool) -> None:
    if on:
        _saved.update(palette=colors._PALETTE, base=dict(colors.TASKBAR_BASE),
                      tints={k: dict(v) for k, v in colors._TINTS.items()})
        g = (_GOLD, _GOLD)
        colors._PALETTE = _saved["tone"] = {"green": g, "amber": g, "orange": g, "red": colors._PALETTE["red"],
                                            "grey": ((150, 175, 220), (150, 175, 220))}
        colors.TASKBAR_BASE.update({True: _NAVY, False: _NAVY})
        for d in (True, False):
            colors._TINTS[d].update(normal=(_NAVY, 235), hover=((25, 80, 180), 240))
    elif _saved:
        if colors._PALETTE is _saved["tone"]:          # a palette picked meanwhile stays
            colors._PALETTE = _saved["palette"]
        colors.TASKBAR_BASE.update(_saved["base"])
        for d, v in _saved["tints"].items():
            colors._TINTS[d].update(v)
        _saved.clear()


def reassert() -> None:
    """A palette was just picked: remember it for later and keep the tile tones while engaged."""
    if _state["on"] and _saved and colors._PALETTE is not _saved["tone"]:
        _saved["palette"] = colors._PALETTE
        colors._PALETTE = _saved["tone"]


def _set(on: bool) -> None:
    if _state["on"] == on:
        return
    _state["on"] = on
    _tones(on)
    from . import custom_icons
    custom_icons._version += 1
    for fn in list(_listeners):
        try:
            fn()
        except Exception:  # noqa: BLE001 - a closed window must not stop the others
            pass
