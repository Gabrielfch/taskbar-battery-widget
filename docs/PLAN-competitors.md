# Plan — improvements from the competitor review (2026-12-19)

Companion to [BACKLOG.md](BACKLOG.md) (items 18–24). Source: comparison with BatteryHub, BatteryTray, Pips,
LGSTrayEx, EasyBluetooth, Bluetooth Battery Level and XBatteryStatus.
Sizes: S = ≤2 production files and ~150 lines · M = 1–3 days · L = > 3 days.

**Out of scope (decided):** controlling devices (sidetone, lights, EQ, DPI, auto-off) — it breaks the
read-only contract ([reader-contract.md](reader-contract.md)); per-app volume mixer and audio hotkeys — not
the app's purpose; MQTT (needs a network dependency; Home Assistant can poll the local API of item 22).

## Release waves

| Wave | Version | Items | Why this order |
| --- | --- | --- | --- |
| A | 1.21.0 | 18, 19, 20 (alerts) + the Logitech charging fix already on `main` | One module (`alerts.py`), highest user value, no new OS integration |
| B | 1.22.0 | 21 (hotkey + overlay) | New Win32 integration, isolated in new files |
| C | 1.23.0 | 22 (status.json, `--json`, local API) | Needs a `security` review; builds on a stable device snapshot |
| D | 1.24.0 | 23 (languages), 24 (winget / Scoop) | Text and distribution only; can run in parallel with B/C |
| E | research | 25 (earbuds left / right / case) | Feasibility unknown; spike first, ship as a beta reader |

---

## 18. Per-device low-battery threshold — S/M
- **Today:** one global `low_threshold` (20) + `notification_cooldown_min` (60) in `config.py`;
  `AlertManager._check_low` uses it for every device.
- **Design:** new config key `device_thresholds: {visibility_key: int}` (5–50, same validation as
  `low_threshold`), stored like `device_aliases`. Effective threshold = per-device value or the global one.
  The pill's red state (`widget.py`) and the panel must use the same effective value (one helper,
  `alerts.threshold_for(cfg, dev)`).
- **UI:** device row context menu / statistics window ▸ *Low-battery alert…*: *Use global (20 %)*, 5…50 %.
  *Forget device* also removes the entry.
- **Accept:** a device with 30 % alerts at 30 % while others keep 20 %; red pill follows the same value;
  forgetting the device drops the key; invalid values in `config.json` fall back to global.

## 19. Stepped alerts + snooze "until charged" — M
- **Stepped:** besides the threshold, one more notice at **10 %** and at **5 %** (only those below the
  effective threshold), each once per discharge; re-armed by the existing hysteresis (`REARM_MARGIN`).
  Setting *Alerts ▸ Extra alerts at 10 % and 5 %* (on by default). The cooldown still applies to repeats
  of the *same* step, not across steps.
- **Snooze:** `QSystemTrayIcon.showMessage` has no buttons, so snooze lives in the app:
  - clicking the notification (`messageClicked`, already wired) opens the panel on that device;
  - device row context menu: *Mute alerts until charged* / *Mute for 1 h*.
  - State in memory + `config` key `alert_mutes: {key: {"until": ts | null, "until_charged": bool}}`,
    cleared when the device is seen charging or the time passes. Muted rows show a small bell-off icon.
- **Accept:** fake-clock tests for 20 → 10 → 5 sequence, no duplicate per step, re-arm after charging,
  mute until charged survives restart and clears on charging, timed mute expires.

## 20. "Unplug at N %" reminder (battery care) — S
- Setting *Alerts ▸ Remind me to unplug at*: Off (default) / 80 / 85 / 90 %.
- Reuses the full-charge state machine in `AlertManager._check_full`: a second, independent state per
  device; fires once per charge session when charging and `battery >= N`.
- Caveat in the hint: voltage-based devices (some Logitech, HyperX) estimate the level while charging.
- **Accept:** one notice per session, none when not charging, none when Off, independent of full-charge notice.

## 21. Global hotkey + game overlay — M/L
- **Hotkey:** new module `hotkey.py`: `RegisterHotKey` (ctypes) on a message-only window, delivered through
  a Qt native event filter; default **Ctrl+Alt+B** (configurable in *Settings ▸ Overlay*; Off possible).
  If the combination is taken, the setting shows "in use by another app" and nothing breaks.
- **Overlay:** new `overlay.py`: frameless, topmost, click-through (`WS_EX_TRANSPARENT | WS_EX_LAYERED |
  WS_EX_NOACTIVATE`), never takes focus; shows every visible device (icon, name, %, charging) for 5 s
  (3/5/10 s setting) at a chosen corner of the monitor under the cursor. Uses the current palette/scale.
  Pressing the hotkey again hides it.
- **Limit (document):** works over windowed / borderless fullscreen; exclusive fullscreen (DirectX)
  covers it — same limitation as the widget (League of Legends note).
- **Accept:** hotkey registers/unregisters on toggle and on quit; overlay never steals focus (test with
  `GetForegroundWindow` before/after); `ui-reviewer` pass; no crash when registration fails.

## 22. Data output: status.json, `--json`, local API — M
- **status.json** (opt-in, *Settings ▸ Integrations*): `%LOCALAPPDATA%\TaskbarBatteryWidget\status.json`,
  written atomically (temp + replace) only when values change, schema versioned:
  `{"schema":1,"updated":"ISO","devices":[{"id","name","kind","battery","charging","connected","link","time_left_min"}]}`.
  No MAC addresses or serial numbers (same rule as the logs); `id` is the hashed visibility key.
- **CLI:** `TaskbarBatteryWidget.exe --json` prints the current status.json (or `{"devices":[]}` with exit
  code 2 when the app is not running / the option is off) — no second HID scan, no second instance.
- **Local HTTP API** (separate opt-in, off by default): `http.server` on **127.0.0.1 only**, port 47210
  (configurable), `GET /api/v1/devices` and `GET /api/v1/health`; every other method → 405; no CORS
  headers; reject requests whose `Host` is not `127.0.0.1:<port>`/`localhost:<port>` (DNS rebinding).
  Daemon thread, stops on quit. Enables Rainmeter, RTSS/AIDA64 plugins, YASB, Home Assistant (REST sensor).
- **Docs:** README *Integrations* section with Rainmeter and Home Assistant examples.
- **Review:** `security` agent is mandatory (local server, file output).
- **Accept:** atomic writes (no partial file seen by a reader test), schema test, API binds only loopback,
  Host check, 405 on POST, server stops on quit, `--json` exit codes.

## 23. More languages — M (mostly translation)
- Today 7 (`i18n.LANGUAGES`). Add, in this order: **German, Italian, Korean, Polish, Turkish**; then
  Ukrainian, Dutch, Traditional Chinese if requested.
- Machine translation + glossary from the existing tables; native review requested through the
  `translation.yml` issue template; README *Translation credits*.
- **Accept:** key-parity test (every table has every key, same placeholders), date-format entry per
  language, screenshots of the longest strings in the panel (no clipping).

## 24. winget and Scoop — S (per release: a manifest)
- **winget:** manifest for `Gabrielfch.TaskbarBatteryWidget` using the signed Setup exe (Inno Setup,
  silent switches `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`) and SHA256 from `SHA256SUMS.txt`. Submitting
  is a PR to `microsoft/winget-pkgs` — **needs the user's approval each time**; optional later: a workflow
  with `wingetcreate` after publishing.
- **Scoop:** own bucket repo (`scoop-bucket`) with a manifest for the portable exe + `checkver`/`autoupdate`.
- The in-app updater must keep working for winget installs (same install path) and stay disabled for Scoop
  (portable → opens the release page, already the behaviour).
- **Accept:** `winget validate` and `winget install --manifest` on a clean user; `scoop install` from the bucket.

## 25. Earbuds: left / right / case — research spike (L if feasible)
- Windows only exposes one battery value per Bluetooth device. Per-bud levels need vendor data:
  - AirPods / Beats: passive **BLE advertisement** (Apple manufacturer data) via WinRT
    `BluetoothLEAdvertisementWatcher` — read-only, no connection, no pairing change.
  - Galaxy Buds / others: vendor RFCOMM / GATT protocols — evaluate case by case.
- **Spike output:** a probe (like the Razer one) with real captures; go/no-go per brand. If go, ship as a
  **beta reader** with a split pill (L · R · case) in the panel and hover card.

## Cross-cutting
- Each item: feature branch, tests with the fake clock, `reviewer` + `codex-reviewer`; `ui-reviewer` for
  18/19/21; `security` for 22. All new strings in the 7 (or more) languages.
- Release notes per wave; the easter egg is never mentioned.
