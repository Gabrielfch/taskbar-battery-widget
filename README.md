# Taskbar Battery Widget

A Windows 11 taskbar widget that shows the battery level of your wireless devices, right next to the
notification area.

<img src="docs/images/hero.png" alt="Taskbar Battery Widget: pills on the taskbar and the device panel" width="520">

**[Download the latest release](https://github.com/Gabrielfch/taskbar-battery-widget/releases/latest)**

⭐ **If you like the project, please [give it a star](https://github.com/Gabrielfch/taskbar-battery-widget)**: it helps other people find it and keeps it growing.

[![Donate with PayPal](https://img.shields.io/badge/Donate-PayPal-00457C?logo=paypal&logoColor=white)](https://paypal.me/GabrielFChiarello)

## Download & install
Get one of these from the [Releases page](https://github.com/Gabrielfch/taskbar-battery-widget/releases/latest):
- `TaskbarBatteryWidget-Setup-x.y.z.exe`: per-user installer (no admin rights), optional start with Windows.
- `TaskbarBatteryWidget-portable-x.y.z.exe`: single file, no installation; just run it.

With [Scoop](https://scoop.sh) (portable build, checksum checked by Scoop):
```powershell
scoop install https://raw.githubusercontent.com/Gabrielfch/taskbar-battery-widget/main/packaging/scoop/taskbar-battery-widget.json
```

The builds are unsigned, so Windows SmartScreen may warn. Choose **More info -> Run anyway**.

Verify the download against `SHA256SUMS.txt` from the same release:
```powershell
Get-FileHash .\TaskbarBatteryWidget-Setup-x.y.z.exe -Algorithm SHA256
```
The hash printed must match the line for that file in `SHA256SUMS.txt`.

## Report a problem
You need a free GitHub account. English or Spanish is fine.

**A device is missing or shows a wrong battery level**
1. Turn the device on and use it for a moment.
2. In the app, open *About ▸ Create device report…* (also in *Settings ▸ Logs*; version 1.22.0 or later) and press
   *Create report*. If the device does not appear at all, tick the listening option first and do not type
   anything private while it runs.
3. Read the text, delete anything you do not want to share and press *Save…*. The app sends nothing by itself.
4. Open a [Device report](https://github.com/Gabrielfch/taskbar-battery-widget/issues/new?template=device_report.yml), fill in
   the form and drag the file into it. [Compatibility](#compatibility) explains what the file contains.

**Anything else** (the app closes, the pills look wrong, a setting does not work)
1. Check whether the [latest release](https://github.com/Gabrielfch/taskbar-battery-widget/releases/latest) already fixes it.
2. Open a [Bug report](https://github.com/Gabrielfch/taskbar-battery-widget/issues/new?template=bug_report.yml) with the
   app version (in *About*), your Windows version, what happened and the steps to repeat it. A screenshot helps.
3. If you can, add the last lines of `app.log`: *Settings ▸ Logs ▸ Open logs folder*.

Please do not post MAC addresses, serial numbers or other personal data: issues are public.

## Privacy
The app only connects to the internet when you look for updates: manually from *About* or through the
optional automatic check (off by default, at most once a day). The only hosts contacted are `api.github.com`
and `github.com` (the project's releases). What is sent is a plain HTTPS request with the User-Agent
`TaskbarBatteryWidget/<version>`; no device data, identifiers or personal data. Updates are downloaded only
after you confirm; `SHA256SUMS.txt` must carry a valid Ed25519 signature from the project's embedded key and the installer must match its hash before it runs (you confirm a second time before installing). Everything else runs
locally. It stores only:
- Settings: `%APPDATA%\TaskbarBatteryWidget\config.json` (if the file is ever invalid, a copy is kept next to
  it as `config.json.bad`)
- Logs: `%LOCALAPPDATA%\TaskbarBatteryWidget\logs` (`app.log`, `devices.log`), rotated at 1 MB x 3
- Optional detailed device logs: `%LOCALAPPDATA%\TaskbarBatteryWidget\logs\devices\`, one CSV file per device
  with one row per minute, capped at 4 MB per device (older rotated files are deleted after 90 days). Each
  file name is a sanitized device name followed by a salted hash of the device. The device name may be one
  you gave the device (for example its Bluetooth name), so check the file names before sharing them. The
  random per-install salt is stored outside the logs folder (`%LOCALAPPDATA%\TaskbarBatteryWidget\.detail_salt`),
  so the logs folder can be shared without it. This makes the hash hard to link back to a device, but
  it is not a guarantee that the hash cannot be guessed by someone who also has the salt and a candidate device id.
- Last known battery values: `%LOCALAPPDATA%\TaskbarBatteryWidget\last_known.json`

The contents of the logs, including the detailed device logs, never contain MAC addresses, serial numbers or
your user name.

Turning a source off in *Settings > Sources* (*2.4 GHz and USB* or *Bluetooth*) means the devices of that
source are not queried at all: they are not opened or read, not just hidden. (A device report you create
yourself still lists the HID interfaces Windows knows, from their descriptors, without asking for the battery.)

A *device report* (see [Compatibility](#compatibility)) is created only when you ask for it, shown to you first,
saved only where you choose and never sent by the app.

## Safety
Device readers send only read/query commands from a fixed whitelist. Three cases change a temporary mode of
a device; none of them writes saved settings or firmware (see [reader contract](docs/reader-contract.md)):

- **DualSense over Bluetooth** (on by default): one feature read switches it to extended reports, the only mode
  that reports the battery. Games that use DirectInput may not work properly in that mode. Turn off
  *Settings > Sources > PlayStation: battery over Bluetooth* and restart the controller to go back.
- **With beta readers on**: a DualShock 4 over Bluetooth (same effect and same switch) and an 8BitDo Pro 2,
  Pro 3, SN30 Pro or SF30 Pro over USB (feature report 0x06 switches its input reports until its session ends).
- **Razer activation** (opt-in, off by default): *Settings > Sources > Activate Razer dongles without Synapse*
  sends Razer's own activation command (the one Synapse sends; at most once per plug-in) to the BlackShark V2
  Pro 2.4 GHz dongle; it is reported to reset when the dongle is unplugged.

Most readers are on by default but are not yet confirmed on real hardware (🟢). Beta readers
(🧪) are **disabled by default** and only run when you turn on *Settings > Sources > Beta readers* (see [Configuration](#configuration)).

## Features
- One pill per device (kind icon + `NN%`), live updates, follows the light/dark taskbar theme.
- Turns red at or below a configurable low threshold; low-battery notifications with cooldown.
- Estimated "charging" state for devices that don't report it; hides over fullscreen apps.
- UI in 15 languages (English, Spanish, Portuguese, French, Russian, Simplified and Traditional Chinese, Japanese,
  German, Italian, Korean, Polish, Turkish, Ukrainian, Dutch), following the Windows language by default; see
  [Languages](#languages).
- Global hotkey (default `Ctrl+Alt+B`, configurable in *Settings > Overlay*) that shows every device's battery in a
  click-through overlay for 3/5/10 s in a screen corner; it never takes focus. It works over windowed and
  borderless-fullscreen apps, but not over games in exclusive fullscreen (DirectX), like the widget itself.
- *About* window (tray menu): version, license, third-party notices, links, logs folder, copyable technical
  info, and *Check for updates* (manual, or optional once-a-day automatic check). Installed copies can
  download and install a new release after signature and SHA-256 verification; portable/source copies only open the release page.
- Logs in `%LOCALAPPDATA%\TaskbarBatteryWidget\logs` (`app.log` for the app, `TBW_DEBUG=1` for debug level;
  `devices.log` with connect/disconnect/battery/charging/low events per device; both rotate at 1 MB x 3 and
  never contain MAC addresses or serial numbers). *Settings ▸ Logs*: *Open devices log* / *Open logs folder*.
- Last known value: a disconnected device (or one that reports no level) keeps its last battery reading,
  dimmed, with "Disconnected · last value 56% 2 h ago" on the hover card; it never triggers low-battery alerts.
  Stored in `%LOCALAPPDATA%\TaskbarBatteryWidget\last_known.json` (max. 200 devices, purged after 90 days).
- Device panel: left or right click on the tray icon (or right click on the pills) opens a scrollable panel
  with *Connected* and *Known* devices. An eye icon per device shows or hides it on the taskbar; an icon
  toolbar at the bottom gives *Refresh*, *Show all*, *Settings*, *Personalization* (a palette button that opens
  that page directly; its back arrow returns to the device list), *About* and *Quit*. A sun / moon button at the
  top right of the panel switches between the light and the dark theme in one click. The panel stays open
  while the *Settings* menu, *About* or a statistics window is open, and closes when you click outside the app.
- Device order: drag a row in the panel to reorder it inside *Connected* or *Known*, or use Alt+Up / Alt+Down
  on the focused row, or the row's context menu (*Move up* / *Move down*). The pills and the panel follow the
  same order; showing / hiding or connecting / disconnecting a device never reorders. New devices go last.
- *Settings* (gear button) opens inside the panel and is navigated there: a back arrow returns to the previous
  page, pages open with a chevron, check boxes toggle in place and choice lists unfold below and stay open.
  Pages: *Sources* (*2.4 GHz and USB* — USB dongles and wired controllers — and *Bluetooth*, both on by
  default, *PlayStation: battery over Bluetooth*, on by default, the opt-in
  *Activate Razer dongles without Synapse* and *Beta readers*), *Alerts*, *Logs*, *Start with Windows*, *Personalization*, *Tutorial* and *What's new*.
- Search settings: the field at the top of *Settings* finds any setting by its name, its options or its hint
  (accents optional, and a few English keywords such as "dark" or "autohide"). Each result shows where the
  setting lives; Enter or a click opens that page with the setting focused. Settings that don't apply right now
  are left out. Arrow keys move through the results and Esc clears the search.
- The panel has a fixed size, a fraction of the screen height (*Personalization ▸ Panel size*: compact, normal,
  large), and scrolls when the list or a page is longer.
- Theme (*Settings ▸ Personalization ▸ Theme*): **Automatic** (default, follows Windows), **Light** or **Dark**. It
  applies at once to the panel, its Settings pages and the app windows that use the system colours (About,
  statistics, tutorial, dialogs). The taskbar pills keep following the taskbar's own colours, except when the
  widget is floating, where they use the chosen theme. The sun / moon button of the panel sets it to light or dark.
- Personalization: colour palettes (classic, colour-blind friendly, pastel, high contrast, mono, or your own
  colours with automatic contrast correction), device icon styles (outline, filled, simple, retro pixel art,
  battery, none), pill style (**Classic**, **Soft**, **Transparent** — the default, no background, thin dividers
  between pills — or **Transparent compact**; low battery is then shown by the red value and a "!" and the critical
  pulse fades the text), interface scale (90–130 %, also for the taskbar pills) and language. The page is grouped
  into *Taskbar pills* and *App*, and the colour and icon-style lists show a preview of each option.
- Pill options (*Settings ▸ Personalization ▸ Taskbar pills*), applied at once: *Text weight* (regular,
  semibold — the default — or bold), *Show the % sign*, *Show device names* (cut at 12 characters), *Show the
  charge bar*, *Color the text by level* (when off, only the bar and icon are coloured) and *Dividers between
  devices* (Transparent style only). The defaults keep the usual look.
- Aliases: the pencil on a device row renames it (Enter saves, Esc cancels, empty restores the original name).
  Aliases are stored by device, so logs and statistics keep their history.
- First-run tutorial (six short illustrated steps; also in *Settings ▸ Tutorial*). Before installing an update,
  *About* shows the new version's notes; after updating, the app shows *What's new* once.
- Custom icons (*Settings ▸ Personalization ▸ Custom icons…*, or click the icon while editing an alias): PNG, JPG,
  BMP, ICO, GIF or SVG. An SVG (up to 512 KB; only basic shapes, paths, gradients and clip paths: no styles, text, filters, `<use>`, images or scripts, otherwise it is rejected) is converted to a 256×256 PNG on
  import. To create an icon with an AI chat, see the ready-made prompts in [docs/ICON_PROMPT.md](docs/ICON_PROMPT.md).
- Animated custom icons: a GIF or WebP with several frames works as an icon (up to 2 MB, 48 frames, 15 fps and 10 s; it is converted to a PNG strip on import, so the original file is not kept).
- Animations (*Settings ▸ Personalization ▸ Animations*): **Always**, **Follow Windows** (default; respects *Settings ▸ Accessibility ▸ Visual effects*) or **Never**. They drive animated icons, a soft pulse on the charging bolt and a slow pulse on the critical-battery pill. They pause in fullscreen apps and when nothing animated is visible.
- Forget device: in *Known devices* the trash button removes a device that is not connected, with its alias, custom icon and settings (after a confirmation; optionally also its detailed log). A paired Bluetooth device also stays out of the list. When it connects again it appears as new.
- Placement (*Settings ▸ Personalization ▸ Position*):
  - **Taskbar, right** (next to the tray, default) or **left** (needs centred Windows icons; otherwise the app
    warns and uses the right). Works with the taskbar on any edge; on vertical taskbars the pills go to the
    bottom end.
  - **Auto-hide taskbar**: the pills follow an auto-hiding taskbar as soon as it moves (a read-only Windows
    event on the taskbar windows; nothing is injected into Explorer).
  - **Attach to the taskbar (experimental)** (off by default): the pills are drawn by a click-through window
    inside the taskbar, so they slide in and out with an auto-hiding taskbar in the same frame. Hover, clicks,
    the menu and dragging work as usual. It turns itself off when floating, over a fullscreen app with
    *Visible in fullscreen* on, or if the taskbar window can't be used.
  - **Monitor**: primary or any other monitor, using that monitor's taskbar. A monitor without a taskbar shows
    the widget floating.
  - **Floating (draggable)**: drag it anywhere; it snaps to the nearest corner or edge and remembers its place
    per monitor. *Floating position* picks one of the 8 positions without dragging; *Reset position* brings it
    back to the bottom-right corner.
  - **Stack devices** (off by default): when floating (any position), shows one device per row in a column
    (every row as wide as the widest, growing away from its anchor; "+N" if it does not fit). On the taskbar
    the pills stay in a row.
  - **Visible in fullscreen** (off by default). Over a fullscreen app the widget lets clicks pass through and
    shows no hover card; hold **Shift** to use it.
  - **In fullscreen** (needs *Visible in fullscreen*): keep the usual position, or float on that monitor at a
    fixed corner/edge or at a draggable spot of its own (hold **Shift** and drag); it returns to the usual
    position when the fullscreen app closes. *Reset position* also forgets that spot.
- Optional detailed log per device: one CSV row per minute in `%LOCALAPPDATA%\TaskbarBatteryWidget\logs\devices\`
  (max. 4 MB per device, no MAC addresses or serial numbers).
  - **Statistics** (the *…* button of a recording device): number of charges, equivalent charge cycles,
    estimated runtime on a full charge, average time between charges, average drain (%/h), average charge time
    and gain, last charge, and charts of the battery level, daily drain and daily charges (24 h / 7 days /
    30 days / all). *Open log folder* is in the same window.
  - **Time left**: recording devices show "≈ 6 h left" (or "full in ≈ 40 min" while charging) in the panel
    and on the hover card, estimated from the last 7 days of their log (needs at least 6 h of discharge and a
    10 % drop).
- Device report (*About* or *Settings ▸ Logs ▸ Create device report…*): a text file to attach to an issue when a
  device is missing or shows a wrong value; see [Compatibility](#compatibility).
- Full-charge notification (*Settings ▸ Alerts ▸ Notify when fully charged*, on by default): once per charge,
  when a device reaches 100 % (or stops charging at 99 % or more).
- Per-device low-battery threshold (right-click a device row in the panel ▸ *Low-battery alert…*); the red pill and
  the panel use the same value as the notification.
- Extra alerts at 10 % and 5 % (*Settings ▸ Alerts*, on by default), each once per discharge; mute a device's alerts
  *until charged* or for 1 hour from its row menu (a bell-off mark shows on muted rows). Clicking a notification
  opens the panel.
- Optional "unplug now" reminder at 80 / 85 / 90 % while charging (battery care, once per charge; devices that
  estimate the level from voltage can read high while charging).

## Integrations
Two opt-in outputs for other programs (Rainmeter, scripts, Home Assistant), both **off by default** and in
*Settings > Integrations*. They never contain Bluetooth addresses, serial numbers or HID paths: a device `id` is an
HMAC of the app's internal device key with a random per-install secret, and `name` is the name shown in the taskbar (your alias, if you set one). Only
the devices the taskbar shows are listed (hidden ones are left out).

**status.json** (`status_json_enabled`): written to `%LOCALAPPDATA%\TaskbarBatteryWidget\status.json`, atomically
when a value changes and at least every 5 minutes (`updated`; it also carries the app's `pid`). It is removed when you turn the option off and when the app quits.
```json
{
  "schema": 1,
  "app_version": "1.23.1",
  "pid": 12345,
  "updated": "2026-01-31T18:20:05+01:00",
  "devices": [
    {"id": "d3f9a1c07b2e", "name": "MX Master 3S", "kind": "mouse", "battery": 82, "charging": false,
     "connected": true, "link": "bluetooth", "time_left_min": null}
  ]
}
```
`link` is `bluetooth`, `2.4ghz` or `usb`. `time_left_min` is the estimate shown in the panel (only for devices with
a detailed log) or `null`. Earbuds read by the beta Fast Pair reader also have
`"parts": {"left": {"battery": 100, "charging": false}, "right": {...}, "case": {...}}` (a `battery` of `null` means
unknown). `battery` is `null` when the device reports no level.

**Command line**: `TaskbarBatteryWidget.exe --json` prints that file and exits with code 0. If the option is off or
the file does not exist or is older than 15 minutes (the app is not running) it prints `{"schema":1,"devices":[]}` and exits with code 2. It never scans and never starts
a second instance. The packaged exe has no console window: redirect or pipe the output
(`TaskbarBatteryWidget.exe --json > status.txt`, `... | ConvertFrom-Json`) to be sure the shell waits for it.

**Local API** (`local_api_enabled`, port `local_api_port`, default 47210, 1024-65535): an HTTP server bound to
`127.0.0.1` only (not reachable from the network). `GET http://127.0.0.1:47210/api/v1/devices` returns the same
JSON as `status.json` (with `updated` refreshed on every device refresh), with at most 8 simultaneous connections and `GET /api/v1/health` returns
`{"ok":true,"version":"..."}`. Other paths answer 404 and other methods 405; there are no CORS headers, and requests
whose `Host` header is not `127.0.0.1:<port>` or `localhost:<port>` are refused (DNS-rebinding protection). If the
port is taken the app keeps running and *Settings > Integrations* shows a hint: pick another port.

Rainmeter (WebParser; reads the first device in the list):
```ini
[mDevices]
Measure=WebParser
URL=http://127.0.0.1:47210/api/v1/devices
UpdateRate=60
RegExp=(?siU)"name": "(.*)".*"battery": (\d+)

[mName]
Measure=WebParser
URL=[mDevices]
StringIndex=1

[mBattery]
Measure=WebParser
URL=[mDevices]
StringIndex=2

[sText]
Meter=String
MeasureName=mName
MeasureName2=mBattery
Text=%1: %2%%
```
Home Assistant (`configuration.yaml`, when Home Assistant runs on the same PC; the API does not accept other hosts):
```yaml
sensor:
  - platform: rest
    name: Mouse battery
    resource: http://127.0.0.1:47210/api/v1/devices
    value_template: "{{ value_json.devices[0].battery }}"
    unit_of_measurement: "%"
    device_class: battery
    scan_interval: 60
```

## Screenshots

All images use made-up devices and are generated by `tools/readme_screenshots.py`.

**Taskbar pills**, on a dark and on a light taskbar: a charging headset (bolt) and a low keyboard (red outline,
"!" before the level).

![Pills on a dark and a light taskbar](docs/images/taskbar-pills.png)

**Device panel**: connected and known devices, a hidden device (crossed eye), alias/forget buttons and the
bottom toolbar.

<img src="docs/images/device-panel.png" alt="Device panel" width="400">

**Colors**: every palette on a dark and a light taskbar.

![Colour palettes](docs/images/palettes.png)

**Icon styles**: outline, filled, simple, retro pixel art, battery and text only.

![Icon styles](docs/images/icon-styles.png)

**Custom icons**: your own images (PNG, GIF, WebP, SVG...) per device or per device type, in the pills and in
the panel.

![Custom icons](docs/images/custom-icons.png)

**Animations**: the charging bolt, the critical-level pulse and an animated custom icon. They follow the
Windows "Show animations" setting (or can be forced on/off).

<img src="docs/images/pulse-charging.gif" alt="Charging bolt pulse" height="44">
<img src="docs/images/pulse-critical.gif" alt="Critical level pulse" height="44">
<img src="docs/images/animated-custom-icon.gif" alt="Animated custom icon" height="44">

**Settings** live inside the panel: the *Personalization* page, and the colour choices.

<img src="docs/images/settings-personalization.png" alt="Personalization settings" width="300">
<img src="docs/images/settings-palette.png" alt="Colour choices" width="300">

**Statistics** window of a recording device.

![Statistics window](docs/images/statistics.png)

## Languages

Available languages: English, Español (Spanish), Português (Portuguese, Brazilian), Français (French),
Русский (Russian), 简体中文 (Simplified Chinese), 繁體中文 (Traditional Chinese, Taiwan), 日本語 (Japanese),
Deutsch (German), Italiano (Italian), 한국어 (Korean), Polski (Polish), Türkçe (Turkish), Українська (Ukrainian)
and Nederlands (Dutch).

Choose one in *Settings ▸ Personalization ▸ Language*. *Automatic* follows the Windows language and falls
back to English when it is not one of the above (Windows locales zh-TW, zh-HK, zh-MO and zh-Hant map to
Traditional Chinese; zh-CN, zh-SG and zh-Hans to Simplified). Dates, decimal separators and time units follow each
language.

> Portuguese, French, Russian, Simplified Chinese and Japanese were machine-translated (AI) and may contain
> mistakes; corrections are welcome. German, Italian, Korean, Polish, Turkish, Ukrainian, Dutch and Traditional
> Chinese are machine translations reviewed by AI; corrections from native speakers are especially welcome.

### Request a language

Open a [Translation / language request](https://github.com/Gabrielfch/taskbar-battery-widget/issues/new?template=translation.yml)
issue to ask for a new language or to correct a text.

### Contribute a translation

1. Copy the `EN = {...}` block of `taskbar_battery_widget/i18n.py` and translate every value, keeping the
   keys and the `{placeholders}` (such as `{name}` or `{n}`) unchanged.
2. Register it: add the language to `LANGUAGES`, assign your table to a name (for example `IT = {...}`) and add
   it to `_TABLES` (the newer languages live in `i18n_<code>.py` modules, plus their entries in `i18n_alerts.py`,
   `i18n_overlay.py`, `i18n_integrations.py` and `i18n_earbuds.py`). If its dates or decimals differ from English, add it to `DATE_STYLE` / `DECIMAL_COMMA`.
3. Run `.venv\Scripts\python.exe -m pytest tests\test_i18n_languages.py` (checks that all keys and placeholders match).
4. Open a pull request, or paste the translated block in an issue using the translation template.

### Translation credits

Your name here — help review a language!

## Compatibility

Legend: ✅ verified on real hardware · 🟢 implemented from public protocol notes, on by default, not yet tested
on real hardware · 🧪 beta reader, **off by default**: runs only when *Settings > Sources > Beta readers* is on (or
`"beta_readers": true` in `config.json`; see [Configuration](#configuration)) · ❌ not supported.

> **Most readers have not been tested on real hardware.** Those marked 🟢 are implemented from public protocol
> documentation and are on by default. Only the ✅ rows have been verified on a real device.
>
> **Beta readers** (🧪) are off by default. They run only when *Settings > Sources > Beta readers* is turned on (advanced alternative:
> `"beta_readers": true` in `config.json`). They are: Logitech PRO X 2 / PRO X 3 / G522 LIGHTSPEED headsets; Corsair Void Wireless V2,
> Virtuoso Max Wireless and HS80 Max Wireless; HyperX Cloud II Wireless
> Kingston (0951:1718); SteelSeries Arctis 1, 7 and 9 families, Arctis Pro Wireless, Arctis Nova Pro Wireless and Rival 3 Wireless mouse (1038:1830);
> DualShock 4 over Bluetooth (USB stays on by default); 8BitDo Pro 2, Pro 3, SN30 Pro and SF30 Pro over USB; Areson 2.4 GHz mice (25A7:FA07, 25A7:FA08); LAMZU Atlantis, Thorn and Maya mice (3554:F50F, 3554:F50D, 3554:F510); Scyrox V6 mouse (3554:F5F6, 3554:F5F7); 8BitDo Ultimate 3C+ through its 2.4 GHz dongle (2DC8:2069); MSI FORGE TKL W keyboard dongle (0DB0:0CA0); Razer BlackShark V3 X Xbox (dongle 1532:0A5B or USB cable 1532:0A54); earbuds that broadcast Google Fast Pair battery adverts (left / right / case; passive Bluetooth LE listening, nothing is ever sent; earbuds whose advert address is unrelated to the paired one are matched by proximity, only when exactly one such headset is connected and its signal is strong (about -65 dBm, roughly the same room or desk), and only when the advert agrees with the level Windows reports (within 10 points; without a Windows level the signal must be stronger, about -60 dBm); this is not authenticated, so it could be mistaken or faked, and nothing is shown when unsure); AirPods / Beats (beta, 10 % steps). The AirPods reading is matched by proximity (strongest nearby advert) and is NOT authenticated: another set very close by can be confused (then nothing is shown), and someone standing very close could fake the level, which would also reach alerts, history and the local API / `status.json`. When Windows already reports a level for the device, that level is kept and the advert only adds the left / right / case parts.
>
> **Tell us which devices work and which don't.** Open a
> [Device report](https://github.com/Gabrielfch/taskbar-battery-widget/issues/new?template=device_report.yml)
> and say whether the device **works**, shows a **wrong value**, or is **not shown** at all.
>
> If it is not shown or the value is wrong, attach the file from *About ▸ Create device report…* (also in
> *Settings ▸ Logs*). It lists the app and Windows versions, the HID interfaces (VID:PID, product name, usages,
> report lengths), which reader handles each one and its result, and the paired Bluetooth devices by type only.
> It sends no commands to the devices and leaves out MAC addresses, serial numbers, HID paths and your user name.
> Optionally it listens for 25 seconds to what the devices send on their manufacturer channels, not on the
> keyboard and mouse channels. Some keyboards repeat the keys there, so changing bytes of keyboards are hidden, but
> don't type anything private meanwhile. Known addresses and names are hidden in those lines too; an unusual serial
> number may not be recognised, so check them. You can read and edit the text before saving it.

No vendor software (Synapse, G HUB, NGENUITY…) is needed; it may stay open at the same time. Every reader
only sends read/query commands from a fixed whitelist; a device that doesn't answer keeps its last value
until the idle grace period ends.

### Bluetooth (Classic and BLE)
Any paired device whose battery level Windows itself shows in *Settings → Bluetooth & devices*
(standard battery property).

| Device | Status |
| --- | --- |
| Xbox Wireless Controller (Bluetooth) | ✅ |
| Razer BlackShark V2 HyperSpeed (Bluetooth mode) | ✅ |
| beyerdynamic MMX 130 (Bluetooth mode; no battery over its 2.4 GHz dongle) | ✅ |
| 8BitDo Ultimate 2C Wireless (Bluetooth) | ✅ |
| Headphones, earbuds, mice, keyboards and pens that report battery to Windows | 🟢 |
| Earbuds with Google Fast Pair battery adverts (e.g. Redmi Buds 6 Active): left / right / case | 🧪 |
| AirPods / Beats (AirPods 1-4, Pro, Max, Powerbeats, Beats Studio/Fit/Solo...): left / right / case from passive Apple BLE adverts, in 10 % steps | 🧪 |
| Devices that don't report battery to Windows (e.g. DualSense over BT → see Sony below) | ❌ via this path |

### Logitech (HID++ 2.0)
Devices behind a Logitech receiver or connected directly by USB, reporting battery through HID++ 2.0
features *Unified Battery* (0x1004), *Battery Status* (0x1000), *Battery Voltage* (0x1001) or
*ADC Measurement* (0x1F20).

| Device | Status |
| --- | --- |
| G903 LIGHTSPEED mouse (receiver C539) | ✅ |
| G915 WIRELESS keyboard (receiver C547) | ✅ |
| G502 X PLUS LIGHTSPEED mouse (receiver C547) | ✅ |
| Other LIGHTSPEED, Unifying and Bolt receivers: PIDs C52B, C52F, C531, C532, C534, C539, C53A, C53D, C53F, C541, C545, C547, C548, C54D, C70E, C713 (or any HID++ device named "Receiver") | 🟢 |
| Recent Logitech mice, keyboards and LIGHTSPEED headsets (G/MX/ERGO/POP series) with HID++ 2.0 | 🟢 |
| Old HID++ 1.0-only devices (pre-2013 Unifying) — battery registers 0x07 / 0x0D (read only) | 🟢 |
| Headsets G533, G535, G633 / G635 / G733 / G933 / G935, G PRO / PRO X (older) | 🟢 |
| Headsets PRO X 2 LIGHTSPEED, PRO X 3 LIGHTSPEED, G522 LIGHTSPEED (Centurion protocol) | 🧪 |
| Astro A50 Gen 5 | ✅ |
| G930, Astro A50 Gen 4 | ❌ not supported yet (a read-only battery query is published by other projects) |
| Older Astro | ❌ |

### Razer
| Device | Method | Status |
| --- | --- | --- |
| BlackShark V2 Pro (2023, RZ04-0453) — 2.4 GHz dongle 1532:0555 (battery + charging; pure GETs only: needs Razer Synapse to have initialised the dongle in the current USB session, or enable *Activate Razer dongles without Synapse*; if the dongle stays silent while that option is off, a one-time tray notice points to it) | Direct dongle protocol | ✅ |
| BlackShark V3 X Xbox — 2.4 GHz dongle 1532:0A5B and USB cable 1532:0A54 (battery level; charging not reported) | Direct feature-report protocol | 🧪 |
| BlackShark V2 HyperSpeed — 2.4 GHz dongle 1532:0565 (battery + charging) | Direct dongle protocol | ✅ |
| Basilisk V3 Pro — 2.4 GHz dongle 1532:00AB (confirmed in [#1](https://github.com/Gabrielfch/taskbar-battery-widget/issues/1)) | Classic 90-byte protocol (mouse collection) | ✅ |
| Basilisk V3 Pro wired (1532:00AA), Basilisk V3 X HyperSpeed, Basilisk X HyperSpeed, Basilisk Ultimate (+ dongle) | Classic 90-byte protocol (vendor or mouse collection) | 🟢 |
| DeathAdder V2 Pro (wired/wireless), DeathAdder V2 X HyperSpeed, DeathAdder V3 Pro (wired/wireless) | Classic 90-byte protocol | 🟢 |
| Naga V2 Pro (wired/wireless), Viper V2 Pro (wired/wireless), Viper Ultimate (wired/wireless/dongle) | Classic 90-byte protocol | 🟢 |
| Cobra Pro (wired/wireless), Mouse Dock Pro, HyperPolling Wireless Dongle | Classic 90-byte protocol | 🟢 |
| BlackShark V2 Pro (2020, RZ04-0322) | Classic 90-byte protocol | 🟢 |
| Other Razer devices exposing the classic 90-byte feature report | Classic protocol (generic) | 🟢 |
| BlackShark V2 Pro PlayStation edition (needs a mode-changing command) | — | ❌ |
| Other Razer headsets with their own dongle protocol | — | ❌ |

### HyperX
| Device | Status |
| --- | --- |
| Cloud Flight Wireless (0951:16C4) — battery estimated from voltage, charging detected | ✅ |
| Cloud Flight Wireless, newer revision (0951:1723) | 🟢 |
| Cloud II Wireless (HP 03F0:018B) — level and charging | ✅ |
| Cloud II Wireless (HP 03F0:0696) | 🟢 |
| Cloud II Wireless Kingston (0951:1718) | 🧪 |
| Cloud Alpha Wireless (03F0:098D) | ✅ |
| Cloud Alpha 2 Wireless (03F0:08BE) | 🟢 |
| Cloud Flight 2 Wireless (03F0:0AC1) | ✅ |
| Cloud III Wireless, Cloud III S Wireless, Cloud Stinger 2 Wireless | ❌ not supported yet (a read-only battery query is published by other projects) |
| Cloud Alpha S, Stinger | ❌ |

### SteelSeries (1038)
| Device | Status |
| --- | --- |
| Arctis 1 / 1 Xbox / 7X / 7P, Arctis 7 / 7 (2019), Arctis 9 | 🧪 |
| Arctis 7+ (and PlayStation / Xbox / Destiny editions) | 🟢 |
| Arctis Nova 3P / 3X, Nova 5 / 5X, Nova 7 / 7X / 7P (and Diablo / WoW editions) | 🟢 |
| Arctis Nova Pro Wireless, Arctis Pro Wireless | 🧪 |
| Arctis GameBuds | 🟢 |
| Rival 3 Wireless mouse (2.4 GHz dongle 1038:1830; battery level, verified on one unit) | 🧪 |

### Corsair (1B1C)
| Device | Status |
| --- | --- |
| Void / Void Pro / Void Elite / Void RGB wireless family (legacy protocol) | 🟢 |
| Virtuoso RGB Wireless XT / SE | 🟢 |
| Void Wireless V2, Virtuoso Max Wireless, HS80 Max Wireless | 🧪 |

### Audeze, Jabra, Lenovo, MCHOSE
| Device | Status |
| --- | --- |
| Audeze Maxwell, Maxwell 2 (PC and Xbox dongles) | 🟢 |
| Jabra Link 380, Jabra Link 390, Jabra Evolve2 65 Flex (USB) | 🟢 |
| Lenovo Wireless VoIP headset | 🟢 |
| MCHOSE V9 Pro (battery % and charging; the dongle can alternate between two 10 % steps, so the app shows a steadied level; after a charge it can keep the old level until the headset is switched off and on), MCHOSE X9 (same protocol assumed) | 🟢 |
| Plantronics / Poly BT600 (needs session commands), Roccat Elo 7.1 Air (no battery query) | ❌ |

### Sony
| Device | Status |
| --- | --- |
| DualSense over USB (battery in 10 % steps + charging) | ✅ |
| DualSense over Bluetooth (switched to extended reports once per connection; can be turned off, see [Safety](#safety)) | 🟢 |
| DualSense Edge (USB / Bluetooth) | 🟢 |
| DualShock 4 v1 / v2 and DS4 USB wireless adapter (USB) | 🟢 |
| DualShock 4 v1 / v2 over Bluetooth | 🧪 |
| PlayStation PULSE 3D headset (shown after the headset sends a status update) | 🟢 |
| INZONE H5, INZONE H9 II, INZONE Buds | 🟢 |

### Xbox
| Device | Status |
| --- | --- |
| Xbox controllers over Bluetooth | ✅ (see Bluetooth) |
| Xbox controllers through the Xbox Wireless Adapter (`045E:02FE`; battery in 4 steps: 5 / 30 / 65 / 100 %) | ✅ |
| Other XInput pads (same 4 steps) | 🟢 |
| Xbox controller on a USB cable (Windows reports no battery level) | ❌ |

### AULA
| Device | Status |
| --- | --- |
| AULA F108 Pro — 2.4 GHz dongle (`05AC:024F`, `"F108Pro Dongle"`, battery %) | ✅ |
| AULA F108 Pro — USB cable (`0C45:800A`, firmware reports no battery %) | ❌ |
| AULA F75 — Compx "2.4G Wireless Receiver" (`3554:FA09`, battery %; asked for once at start-up and on wake, and pushed by the keyboard when the level changes, the cable is plugged in or out, or it returns to 2.4 GHz; shown as disconnected while it sleeps or is off 2.4 GHz; last level remembered across restarts) | ✅ |
| Other keyboards on the same Compx receiver (`3554:FA09`; same pushes and battery query assumed; a keyboard that doesn't answer the query still works through its pushes) | 🟢 |
| Redragon K618 — Bluetooth (battery % through Windows) | ✅ |
| Redragon K618 — Compx 2.4 GHz receiver (`3554:FA09`) or USB cable (the keyboard sends no battery level and answers no battery query; Redragon's software shows none either) | ❌ |
### Areson mice (25A7)
| Device | Status |
| --- | --- |
| Redragon M913 / M915RGB-WL, Rytaki Gamspeed V8 Pro — 2.4 GHz receiver (`25A7:FA07`, `25A7:FA08`; battery %, in steps of 10 %, charging; protocol taken from public documentation, untested on real hardware) | 🧪 |

### ATK / VXE mice (373B)
| Device | Status |
| --- | --- |
| VXE R1 NearLink — "NK mouse NANO dongle" (`373B:1216`; battery % and charging, two read-only queries; matches ATK's web configurator) | ✅ |
| Other ATK-made mice on the same NearLink receiver (`373B:1216`, e.g. ATK X1S, A9 Plus NK; same protocol assumed) | 🟢 |

### LAMZU and Scyrox mice (3554)
| Device | Status |
| --- | --- |
| Atlantis, Thorn and Maya — USB cable (`3554:F50F`), 1K receiver (`3554:F50D`) or 4K receiver (`3554:F510`) (battery % and charging, one read-only query; protocol taken from public documentation, not confirmed with this app yet) | 🧪 |
| Scyrox V6 — USB cable (`3554:F5F6`) or "SCYROX 8K Dongle" (`3554:F5F7`) (battery % and charging, same read-only query; the level through the dongle is confirmed on a real mouse, the cable and charging are not yet) | 🧪 |
| Maya X and later models (other USB ids and another protocol) | ❌ |

### 8BitDo (2DC8)
| Device | Status |
| --- | --- |
| Ultimate 2C Wireless — Bluetooth | ✅ (see Bluetooth) |
| Ultimate 2C Wireless — 2.4 GHz dongle (`2DC8:310A`) or USB cable (firmware reports no battery %) | ❌ |
| Ultimate 2 Wireless — 2.4 GHz dongle (`2DC8:6013`) | 🟢 |
| Ultimate 2 Wireless (`2DC8:6012`), Ultimate 3 (`2DC8:202F`) — USB D-Input | 🟢 |
| Pro 2, Pro 3, SN30 Pro, SF30 Pro — USB D-Input (reads feature report `0x06`, which switches the controller to enhanced input reports for the session) | 🧪 |
| Ultimate 3C+ — 2.4 GHz dongle (`2DC8:2069`; battery %, charging not reported, one read-only query; nothing is read while the controller is off; not confirmed with this app yet) | 🧪 |

### MSI (0DB0)
| Device | Status |
| --- | --- |
| FORGE TKL W — 2.4 GHz dongle (`0DB0:0CA0`; battery %, one read-only query; protocol published by another project and untested on hardware there, not confirmed with this app yet) | 🧪 |

### Not supported yet
ASUS ROG, Turtle Beach, JBL and other vendor-specific dongles not listed above. Each needs its own protocol
reader.

## Run
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\pythonw -m taskbar_battery_widget
```
Settings: `%APPDATA%\TaskbarBatteryWidget\config.json` (settings from the previous
`%APPDATA%\BtBatteryBar` folder are copied over on first run).

## Configuration
Settings are stored in `%APPDATA%\TaskbarBatteryWidget\config.json`. Beta readers (🧪 in the
[compatibility tables](#compatibility)) are off by default. Turn them on in *Settings > Sources > Beta readers*,
or, as the advanced alternative, add this key to `config.json`:
```json
{
  "beta_readers": true
}
```

## Tests
Dependencies are pinned; tests and the installer build need the dev set (`pytest`, `pyinstaller`):
```powershell
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

## Build / Install
Users only need to run `TaskbarBatteryWidget-Setup-<version>.exe` (per-user install, no admin rights) or the
single-file `TaskbarBatteryWidget-portable-<version>.exe`. The builds are unsigned, so Windows SmartScreen
may warn ("More info" -> "Run anyway").

To build both (requires PyInstaller in the venv and Inno Setup 6):
```powershell
.\packaging\build.ps1
```
It runs the tests, generates the icon, builds the onedir and onefile apps and the installer, and writes
`dist\TaskbarBatteryWidget-Setup-<version>.exe` and `dist\TaskbarBatteryWidget-portable-<version>.exe`.

## Limitations
- While a Windows 11 shell flyout is open (Quick Settings, Start, notifications), the taskbar is drawn in a
  system layer above all normal windows, so the widget is hidden until the flyout closes. Avoiding this
  requires UIAccess (signed exe installed under Program Files).
- Windows 11 only. Bottom taskbars on two monitors verified on screen; other edges, vertical taskbars and
  mixed DPI are covered by unit tests only.
- *Visible in fullscreen* works over borderless/windowed fullscreen apps, not over exclusive DirectX fullscreen.
- The *left* position cannot know how many apps are on a centred taskbar; it keeps to the left quarter of the
  taskbar.
- Devices must expose their battery level through one of the supported methods above.

## Support the project
Taskbar Battery Widget is free and open source. If you like it, a
[star on GitHub](https://github.com/Gabrielfch/taskbar-battery-widget) helps other people find it. If you want to
support its development, you can make a donation via [PayPal](https://paypal.me/GabrielFChiarello). Reporting which
devices work (or don't) with the
[Device report](https://github.com/Gabrielfch/taskbar-battery-widget/issues/new?template=device_report.yml)
template helps just as much.

## Acknowledgements
Protocol facts come from public documentation; this is an independent implementation and no code was copied.
- [HeadsetControl](https://github.com/Sapd/HeadsetControl) (GPL-3.0): used only as a reference for protocol notes.
- [Solaar](https://github.com/pwr-Solaar/Solaar) and the Logitech HID++ documentation.
- Linux kernel drivers `hid-playstation`, `hid-sony` and `hid-logitech-hidpp`.
- [OpenRazer](https://github.com/openrazer/openrazer).
- [Tekk-Know/RazerBatteryTaskbar](https://github.com/Tekk-Know/RazerBatteryTaskbar).
- [Ashesh3/razer-device-control](https://github.com/Ashesh3/razer-device-control) (MIT): protocol notes for the BlackShark V2 Pro 2023 (`1532:0555`) `'PA'` framing.
- [parsiya/f108-pro](https://github.com/parsiya/f108-pro), [deddroid/ak820-rs](https://github.com/deddroid/ak820-rs), [wsclx/ak820pro-modder](https://github.com/wsclx/ak820pro-modder) and [gha-projects/ak820-mac](https://github.com/gha-projects/ak820-mac) (MIT): protocol documentation for the 2.4 GHz keyboard receiver and wired USB interface.
- [SDL](https://github.com/libsdl-org/SDL) (`SDL_hidapi_8bitdo.c`) and [8bitdo-ultimate2-linux](https://github.com/MiguelSanzBr/8bitdo-ultimate2-linux).
- [qu1ncky/BatteryTray](https://github.com/qu1ncky/BatteryTray) (MIT): the battery query of the Compx 2.4 GHz keyboard receiver (`3554:FA09`).
- [HeyOkay/HaloBattery](https://github.com/HeyOkay/HaloBattery) (GPL-3.0): used only as a reference for protocol notes (ATK NearLink mouse receiver `373B:1216`, 8BitDo Ultimate 3C+ dongle, Scyrox V6).
- [aipno/mchose-linux](https://github.com/aipno/mchose-linux) (MIT): the charge states of the MCHOSE V9 Pro headset (`291D:385D`).
- [lavandiI/lamzu-battery](https://github.com/lavandiI/lamzu-battery) (MIT): the battery query of the LAMZU Compx mice (`3554:F50F`).
- [krisgfx9/Wireless-Device-Battery-Monitor](https://github.com/krisgfx9/Wireless-Device-Battery-Monitor) (GPL-3.0-or-later): used only as a reference for protocol notes (MSI FORGE TKL W dongle, `0DB0:0CA0`).

Code contributions, thank you!
- [@Lucrilhas](https://github.com/Lucrilhas): AULA F108 Pro, 8BitDo and Razer BlackShark V2 Pro 2023 readers.
- [@Slackpartistic](https://github.com/Slackpartistic): HyperX Cloud Flight 2, the Compx 2.4 GHz keyboard receiver
  (AULA F75) and its battery query, and the ATK / VXE NearLink mouse reader.
- [@Sooeeren](https://github.com/Sooeeren): settings search, pill options, the auto-hide taskbar follow and the
  experimental attach mode.

## Disclaimer
Not affiliated with, endorsed or sponsored by Logitech, Razer, Sony, Microsoft, AULA, 8BitDo, HyperX/HP, SteelSeries,
Corsair, Audeze, Jabra, Lenovo, MCHOSE, Redragon, ATK, VXE, LAMZU, Scyrox or MSI. Brand and product names are used only to indicate compatibility
and belong to their respective owners.

## License
[MIT](LICENSE). Bundled third-party components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
See also [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).
