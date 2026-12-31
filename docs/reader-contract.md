# Vendor reader contract

Every vendor module in `taskbar_battery_widget/` that reads battery over raw HID follows this contract so
`wireless.py` can run it inside the guarded scan budget.

```python
VENDOR_IDS: tuple[int, ...]          # USB vendor ids this module handles (used for HID enumeration)

def read(infos: list[hid_win.HidInfo], deadline: float, cancel: threading.Event | None,
         handle_factory=None) -> list[models.Device]:
    ...
```

Rules
- Never raises; logs at debug level and skips a device on any error.
- Checks `cancel` and `time.monotonic() < deadline` before every write and inside read loops; per-device
  budget <= 1.5 s.
- Opens only the exact collection(s) the protocol needs (match vid, pid, usage page, usage, report lengths).
- Sends only read/query commands from a module-level whitelist; building any other request raises
  `ValueError` (unit-tested). Never set configuration, never firmware/DFU commands.
- Exceptions: the only cases that change a temporary mode of a device. None of them writes saved settings
  or firmware. A new one must have its own switch or be a beta reader, and must be documented here and in
  the README.
  - DualSense over Bluetooth (`dualsense_bt_extended`, on by default, `dualsense.py`): reading feature
    report 0x05 once per connection switches it to extended reports. Games that use DirectInput may not work
    properly in that mode; turning the switch off and restarting the controller goes back.
  - DualShock 4 over Bluetooth (beta, `sony.py`): the same with feature report 0x02, under the same switch.
  - 8BitDo Pro 2, Pro 3, SN30 Pro and SF30 Pro over USB (beta, `eightbitdo.py`): reading feature report
    0x06 switches its input reports until the session ends.
  - Razer activation (`razer_dongle_wake`, opt-in, default off, `razer_odessa.py`), detailed below.
- Razer activation: the Razer
  BlackShark V2 Pro 2.4 GHz dongle (`1532:0555`) only answers GETs after Razer's own `set_remote_mode`
  frame (`0x02/0xE1 = 1`) has been sent in the current USB session (normally by Synapse). When the user
  enables *Settings > Sources > Activate Razer dongles without Synapse* and the dongle gives no reply to
  the connection GET, the reader sends that fixed frame (twice, 35 ms apart, as Synapse does), waits
  briefly (inside the device budget) and retries the GETs. According to the contributor's hardware tests
  (PR #3) the state is volatile: it is lost when the dongle is unplugged or power-cycled. It is sent at most
  once per device path per app run; a scan that no longer sees the path allows it again (a very quick
  re-plug between two scans may therefore not resend it). If no frame could be written, a later scan may
  try again. Never after a dropped battery GET, and never when the option is off.
  The frame is kept out of the GET whitelist (`ALLOWED_PA_FRAMES`) and only `_send_wake` can write it,
  which raises `ValueError` unless the flag is on. Any other SET still raises `ValueError`.
- `handle_factory(path, in_len) -> handle` lets tests inject a fake handle with
  `write(data, timeout_ms)`, `read(timeout_ms)`, `drain()`, `get_feature(report_id, length)`,
  `set_feature(data)` (only if the protocol requires a feature *query*), `get_input_report(id, length)`,
  `close()` / context manager. Default: `hid_win.HidHandle`.
- Device: `Device(id=f"<vendor>:{pid:04x}", name=naming.sanitize_name(product) or "<model name>",
  kind=..., battery=0..100 or None, charging=bool, connected=bool, link="2.4ghz"|"usb"|"bluetooth",
  source="hid")`. Headset/controller powered off but dongle present -> `connected=False, battery=None`.
- Voltage-based devices: write an original piecewise-linear curve; do not copy curve constants.
- Protocol facts may come from public references (e.g. HeadsetControl, Solaar, Linux drivers). Do not copy
  their code, comments or tables verbatim; GPL code must not be pasted.
- Tests in `tests/test_<module>.py` with fake handles only (no real HID): request bytes per model,
  reply parsing (valid, short, unrelated, error), whitelist refusal, deadline/cancel before write,
  device-off path, collection selection.

## Beta reader: Areson mice (`areson.py`, `25A7:FA07` / `25A7:FA08`)
- Experimental and off by default: registered by `wireless.py` only when beta readers are enabled; without
  the flag it does no I/O. Issue #9 (Redragon M913 / M915RGB-WL, Rytaki Gamspeed V8 Pro).
- Transport: `HidD_SetFeature` on the `0xFF02` collection (feature length >= 17, opened feature-only) and
  input reports from the `0xFF01` collection of the same USB interface (`mi_XX`); other interfaces are never
  paired.
- The ONLY frame that can ever be sent is GetPower, `08 04 00 ... 00 49` (17 bytes, checksum makes the sum
  `0x55`), zero-padded to the collection's feature length. Any other feature write, any output report and any
  feature read raises `ValueError`. The link command (`03`) is never sent for FA07/FA08.
- Reply: command `04`, status 0, valid checksum, data length >= 1; level = `b[6] * 10`, charging =
  `b[5] >= 2 and b[7] != 0`; level 0 without charging yields no reading. The first reply (or its absence)
  per receiver is logged once per run at INFO as hex for diagnosis.

## Beta reader: LAMZU and Scyrox Compx mice (`lamzu.py`, `3554:F50F` / `F50D` / `F510` / `F5F6` / `F5F7`)
- Experimental and off by default: registered by `wireless.py` only when beta readers are enabled. Issues #24
  (LAMZU Maya on its cable) and #28 (Scyrox V6: cable `F5F6`, receiver `F5F7`). Only the level through the
  Scyrox receiver is confirmed on a real mouse. Both brands keep the `lamzu:` id prefix.
- Collection: usage page `0xFF02`, usage `0x02`, input and output reports of 17 bytes.
- The ONLY frame that can ever be sent is `08 04 00 ... 00 49`; `_send` raises `ValueError` for anything else
  (other commands on this channel write the mouse's flash).
- Reply: report id `08`, command `04`, status 0, bytes adding up to `0x55`; level `b[6]` 1..100, state `b[7]`
  (0 discharging, 1 charging, 2 full). Anything else yields no reading and the cached value is kept.
- Cable and one receiver of the same brand together: both are asked (brands are never merged). One entry (the receiver's id, the cable's reading) when the
  receiver is silent or its level is within 15 points; two entries otherwise. To confirm a receiver, test it
  with the cable unplugged. Limits: with two mice of one brand and the one on the receiver asleep, the cable reading
  shows under the receiver's entry; of two receivers with the same id only the first is asked.
- The first reply (and the first silence) per interface is logged once per run at INFO as hex.

## Beta reader: 8BitDo Ultimate 3C+ dongle (`eightbitdo.py`, `2DC8:2069`)
- Experimental and off by default, not confirmed with this app yet. Issue #25.
- Collection: usage page `0xFFA0`, usage `0x01`, 64-byte input and output reports.
- The ONLY frame that can be sent to this dongle is `81 85 C0` zero-padded to 64 bytes (repeated once when
  unanswered), and no other device receives it.
- Reply: `[0]` `02`, `[1]` `04` or `05`, `[4]` `C0`, `[6]` payload length 6..46, `[8..9]` CRC-16/MODBUS
  (little-endian) over the payload that starts at byte 18; battery at `[21]` (1..100). No charging state.
- No reply means no reading, not "disconnected" (with the controller off the dongle becomes `207D`). The first
  reply (or silence) per interface is logged once per run at INFO, with the bytes from 26 on masked.

## Beta reader: MSI FORGE TKL W (`aula.py`, `0DB0:0CA0`)
- Experimental and off by default: registered by `wireless.py` as reader `msi` only when beta readers are
  enabled. Issue #27. Untested on hardware, not confirmed with this app yet.
- Collection: exact VID:PID, usage page `0xFF60`, usage `0x61`, 33-byte reports; no product string required.
- Same protocol and single whitelisted `0x20` query as the AULA F108 Pro; level 0 means unknown (no reading).
- The first reply (or silence) per interface is logged once per run at INFO as hex (32 bytes).

## Beta family: SteelSeries Rival 3 Wireless (`steelseries.py`, family `rival3`, `1038:1830`)
- Experimental and off by default (`beta=True`): `steelseries.read` skips it unless beta readers are enabled.
  Protocol facts come from public reverse-engineering notes (rivalcfg, GPL: facts only, no code copied).
- Collection: usage page `0xFFC0`, usage `0x01` (USB interface 3), input and output length >= 1.
- The ONLY frame that can be sent is `00 AA 01` (report id 0 + battery query), zero padded to the output
  report length; `build_request` / `_send` raise `ValueError` for anything else.
- Reply (report id 0 dropped): `[0]` level 0..100. Level > 100 and level 0 yield no reading (cached value
  kept). The mouse uses replaceable batteries and cannot charge, so `[2]` (a charging flag in the reference
  notes) is ignored and `charging` is always false. Observed on one unit: `04` with a nearly empty battery,
  `25` after a battery swap.
- The first reply (or its absence) per run is logged once at INFO as hex for diagnosis.

## Beta reader: earbuds via Google Fast Pair adverts (`fastpair.py`, `ble_adverts.py`)
- Experimental and off by default: the advert watcher only runs while beta readers AND the Bluetooth source
  are on; it is stopped when either is turned off and on quit. Without the flag it does no I/O.
- Read-only by construction: ONE passive `BluetoothLEAdvertisementWatcher` (scanning mode PASSIVE). It never
  connects, pairs, requests a scan response or writes anything; there is no GATT or HID access.
- Only Service Data for UUID `0xFE2C` (AD type `0x16`) is parsed: "not discoverable" advert = flags byte, then
  fields `0bLLLLTTTT` (account key filter 0/2, salt 1, battery 3/4). Battery = 3 bytes (left, right, case),
  `0bSVVVVVVV` (S charging, V 0..100, `0x7F` unknown). Values 101..126, truncated or discoverable-mode
  (model id only) adverts yield nothing.
- A paired Bluetooth device whose 48-bit address matches an advert newer than 120 s gets its level and
  charging state from it (lowest bud, else case) plus the three parts for the UI. Entries older than 10 min
  are dropped. Addresses are held in memory only: never logged, never written to a file.
- Proximity fallback: many Fast Pair earbuds advertise from a rotating private address unrelated to the paired
  one, so they never match by address. Such adverts (RSSI known, -126..-1) are recorded in a separate bounded
  store (32 entries, 30 s, smoothed RSSI) ONLY while armed: exactly ONE connected Bluetooth `headset`/`earbuds`/
  `headphones` device that is not AirPods/Beats-named has no address entry at all (any entry younger than 10 min
  rules a device out, not only the 120 s fresh window). Two or more candidates connected: nothing. The store is
  emptied when the single candidate changes. The strongest fresh advert with smoothed RSSI >= -65 dBm (roughly
  the same room / desk) is used; another advert within 6 dB with a different left/right reading makes it
  ambiguous and nothing is shown (the last pick is held 15 s while something fresh is still heard).
- Consistency gate (any connected Classic headset is a candidate, so another device's adverts must not leak in):
  when Windows reports a level for the device, the advert's level (lowest bud, else case) must be within 10
  points of it (charging may differ), otherwise it is ignored and not held; when Windows reports no level, the
  smoothed RSSI must be >= -60 dBm. The address match always wins; a level already reported by Windows is kept
  and only the parts are attached. UNAUTHENTICATED: a nearby device could be mistaken for the paired one, or
  fake the level; nothing is shown when unsure.

## Beta reader: AirPods / Beats via Apple proximity pairing adverts (`apple_pods.py`, `ble_adverts.py`)

- Gated by the beta readers flag AND the Bluetooth source, and additionally armed only while a CONNECTED
  Bluetooth device is named like AirPods/Beats. A SECOND passive `BluetoothLEAdvertisementWatcher` (PASSIVE, no
  connect/pair/scan request/write) filters Manufacturer Specific Data (AD `0xFF`) starting with `4C 00 07`; it
  is created when the first such device connects and stopped (and its store emptied) when none is left or
  beta readers / Bluetooth are turned off. Starts respect a 60 s restart spacing. If the OS-side filter cannot
  be applied the watcher is not started. Per event the gate is checked before any buffer is read and at most
  32 bytes of manufacturer data are copied. The Fast Pair watcher is unchanged. `stop()` stops both.
- Parsed (offsets after the company id): model id (LITTLE endian: `0E 20` is `0x200E`, AirPods Pro), status
  byte (bit `0x20` decides whether the pod nibbles are swapped), pod nibbles, case nibble and charging flags.
  Nibble 0..10 = value x 10 % (10 % steps), `0xF` and 11..14 unknown. Single-unit headphones (AirPods Max,
  Beats Solo3/Studio3/Studio Pro) report one level as `left`. The lid counter and the encrypted tail are ignored.
- Matching is by PROXIMITY and UNAUTHENTICATED: AirPods advertise from a rotating random address unrelated to
  the Classic address, so nothing is matched by address, and anyone can broadcast such a frame. Someone very
  close can therefore fake the shown level, and that level also reaches alerts, history and the local API /
  `status.json`. Cap 32 entries, entries older than 30 s dropped, sweep every 5 s, addresses never logged or
  stored.
- Selection: each address keeps an exponential moving average of its RSSI (alpha 0.3; samples >= 0 or <= -127
  are ignored). A connected device of that family takes the strongest advert >= -80 dBm whose known model
  family fits its name (name matching uses word boundaries: "Heartbeats" or "Fair Pods" never match). Adverts of
  unknown models are used only when nothing else is in range. Adverts within 6 dB that are the SAME set (equal
  model, left/right equal where both known; case/charging ignored, each bud may use its own address) are
  merged; a DIFFERENT set within 6 dB means nothing is shown. The last pick per device is held for 15 s when
  it would flicker to nothing. Two connected devices of the same family are not guessed.
- Fast Pair data always wins. When Windows already reports a level for the device it is kept (battery and
  charging); the advert then only adds the left / right / case parts, and fills the level only when Windows has none.

## Device report (`device_report.py`, `reader_match.py`)
- Created only on the user's request. It sends no report or command: the inventory reads HID descriptors
  (including the USB product string) on query-only handles (`hid_win.enumerate_hid`, all vendors), and the reader results are those of the latest ordinary scan
  (`wireless.last_scan`).
- Optional listening: input reports of vendor-defined collections (usage page >= `0xFF00`), on handles opened
  with `HidHandle(listen_only=True)` (no write access; `write`, `set_feature`, `get_feature` and
  `get_input_report` raise). Never keyboard, mouse or other standard collections, the QMK console (`0xFF31/0x74`),
  VIA (`0xFF60/0x61`), Logitech HID++ / Centurion and the 8BitDo `0xFFA0` channel (replies may carry a unit id), known security keys and
  hardware wallets, nor a source that is switched off.
- Some keyboards repeat keystrokes in a vendor collection: for a device that has a keyboard or keypad collection
  only the bytes that never changed are shown (`??` for the others) and no report count. For the rest, contents
  are kept without order or time and dropped once a report id shows more than 8 different ones.
- The app never writes HID paths, device ids, exception messages or names of Bluetooth devices. In captured
  bytes it masks every address Windows lists for the paired devices (also with the Bluetooth source off), the
  user and computer name and runs of text; if those addresses are not known, contents are left out. A binary
  serial number cannot be recognised: the text says so.
- A new reader must be added to `reader_match.py` (tested against the real `read` in `tests/test_reader_match.py`).
