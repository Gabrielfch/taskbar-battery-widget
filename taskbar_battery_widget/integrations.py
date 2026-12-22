"""Data output for other programs: status.json, the local HTTP API and the ``--json`` command line.

Everything here is opt-in (``status_json_enabled`` / ``local_api_enabled``, both off by default) and
carries no Bluetooth address, serial number or HID path: a device is identified by an HMAC-SHA256 of its
visibility key (see models.visibility_key) keyed with a random per-install secret (32 bytes in
``%LOCALAPPDATA%\\TaskbarBatteryWidget\\status_id_salt.bin``, created on first use and reused, so ids are stable
across restarts but cannot be brute-forced from a MAC) and its (alias-aware, redacted, sanitised) display name.

* status.json: ``%LOCALAPPDATA%\\TaskbarBatteryWidget\\status.json``, written atomically (temp file in the
  same folder + os.replace, no fsync: the file is ephemeral) when the values change and at least every 5 minutes
  (so ``updated`` shows the app is alive; it carries the ``pid``). Leftover ``status.*.tmp`` older than 1 h are
  deleted on start.
* Local API: ``http.server`` bound to 127.0.0.1 only, a daemon thread that reads an immutable snapshot
  (a ``bytes`` object) replaced atomically by the GUI thread. Requests whose Host header is not
  ``127.0.0.1:<port>`` / ``localhost:<port>`` are refused (DNS rebinding); no CORS headers; GET only; at most
  8 concurrent connections (extra ones are closed), 5 s socket timeout and a 10 s deadline per request; the port
  is bound with SO_EXCLUSIVEADDRUSE where available.
* ``--json``: prints status.json and exits (0, or 2 when the file is missing, the option is off, or ``updated`` is older than 15 min or unparsable). It never
  scans, never starts a second instance and runs before any Qt object is created (see app.main).
"""
from __future__ import annotations

import hashlib
import json
import logging
import hmac
import os
import secrets
import socket
import sys
import tempfile
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__

log = logging.getLogger(__name__)

SCHEMA = 1
STATUS_NAME = "status.json"
DEFAULT_PORT = 47210
PORT_MIN, PORT_MAX = 1024, 65535
PORT_PRESETS = (47210, 47211, 47212, 8765, 9876)
LOOPBACK = "127.0.0.1"
EMPTY_STATUS = {"schema": SCHEMA, "devices": []}
CLI_FLAG = "--json"
EXIT_OK, EXIT_NO_DATA = 0, 2
REQUEST_TIMEOUT_S = 5
REQUEST_DEADLINE_S = 10
MAX_CONNECTIONS = 8
TICK_MS = 60_000                   # how often the refresh below is considered
REFRESH_S = 240                    # rewrite status.json after this long; with TICK_MS it stays under 5 min
STALE_AFTER_S = 15 * 60            # --json: older than this = the app is not running
CLI_MAX_BYTES = 1024 * 1024
TMP_MAX_AGE_S = 3600
SALT_NAME = "status_id_salt.bin"


# ------------------------------------------------------------------ status payload
def status_path(base: Path | None = None) -> Path:
    from . import device_history
    return (Path(base) if base else device_history.base_dir()) / STATUS_NAME


_SALTS: dict[str, bytes] = {}


def load_salt(base: Path | None = None) -> bytes:
    """Per-install random secret for public ids; generated on first use, reused afterwards. If the file can't be
    read or written an in-memory one is used (ids then change on restart, which is harmless)."""
    folder = Path(base) if base else _default_base()
    k = str(folder)
    if k in _SALTS:
        return _SALTS[k]
    path = folder / SALT_NAME
    salt = None
    try:
        data = path.read_bytes()
        if len(data) == 32:
            salt = data
    except OSError:
        pass
    if salt is None:
        salt = secrets.token_bytes(32)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(salt)
        except OSError:
            log.debug("status id salt not persisted", exc_info=True)
    _SALTS[k] = salt
    return salt


def _default_base() -> Path:
    from . import device_history
    return device_history.base_dir()


def public_id(key: str, salt: bytes | None = None) -> str:
    """Stable id for the outside world: HMAC-SHA256(per-install secret, visibility key), truncated."""
    mac = hmac.new(salt if salt is not None else load_salt(), ("tbw-status|" + str(key)).encode("utf-8", "replace"),
                   hashlib.sha256)
    return "d" + mac.hexdigest()[:12]


def _public_name(name) -> str:
    from .device_history import redact_text
    from .naming import sanitize_name
    return sanitize_name(redact_text(str(name))) or "?"


def _time_left_min(dev, rates) -> int | None:
    if not rates or not dev.connected or getattr(dev, "stale", False) or getattr(dev, "idle", False):
        return None
    if dev.battery is None:
        return None
    from . import log_stats
    from .models import visibility_key
    r = rates.get(visibility_key(dev.id))
    if r is None:
        return None
    try:
        hours = log_stats.remaining_hours(dev.battery, bool(dev.charging), r)
    except Exception:  # noqa: BLE001 - an estimate must never break the output
        return None
    return None if hours is None else max(1, int(round(hours * 60)))


def _public_parts(parts):
    """Earbuds: {"left"|"right"|"case": {"battery": int|None, "charging": bool}}, or None."""
    if parts is None:
        return None
    try:
        out = {}
        for name in ("left", "right", "case"):
            level, charging = getattr(parts, name)
            ok = isinstance(level, int) and not isinstance(level, bool) and 0 <= level <= 100
            out[name] = {"battery": level if ok else None, "charging": bool(charging)}
        return out
    except Exception:  # noqa: BLE001
        return None


def build_status(devices, cfg, rates=None, now: datetime | None = None, salt: bytes | None = None) -> dict:
    """The JSON document: the devices the taskbar shows (hidden ones and, unless the user asked
    for them, disconnected ones are left out), in the user's order, with aliases applied."""
    from .device_order import apply_order
    from .models import visibility_key
    from .visibility import hidden_keys
    hidden = hidden_keys(cfg)
    salt = salt if salt is not None else load_salt()
    try:
        show_disc = bool(cfg.get("show_disconnected"))
    except Exception:  # noqa: BLE001
        show_disc = False
    try:
        order = cfg.get("device_order")
    except Exception:  # noqa: BLE001
        order = []
    out = []
    for d in apply_order(list(devices), order if isinstance(order, list) else []):
        key = visibility_key(d.id)
        if key in hidden or (not d.connected and not show_disc):
            continue
        entry = {
            "id": public_id(key, salt),
            "name": _public_name(d.name),
            "kind": str(d.kind),
            "battery": d.battery if isinstance(d.battery, int) and not isinstance(d.battery, bool) else None,
            "charging": bool(d.charging),
            "connected": bool(d.connected),
            "link": str(d.link),
            "time_left_min": _time_left_min(d, rates),
        }
        parts = _public_parts(getattr(d, "parts", None))
        if parts is not None:
            entry["parts"] = parts
        out.append(entry)
    stamp = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    return {"schema": SCHEMA, "app_version": __version__, "pid": os.getpid(), "updated": stamp, "devices": out}


def content_signature(status: dict) -> str:
    """Canonical text of a status without its `updated` stamp: equal signature = nothing to rewrite."""
    return json.dumps({k: v for k, v in status.items() if k != "updated"}, sort_keys=True, separators=(",", ":"))


def encode(status: dict) -> bytes:
    return json.dumps(status, ensure_ascii=False, indent=2).encode("utf-8")


def write_atomic(path: Path, data: bytes) -> None:
    """Temp file next to `path`, then os.replace: a reader sees the old or the new file. No fsync (ephemeral)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.stem + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
        tmp = None
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def cleanup_tmp(folder: Path, max_age_s: float = TMP_MAX_AGE_S) -> None:
    """Delete leftover ``status.*.tmp`` files (a crash between mkstemp and replace) older than `max_age_s`."""
    try:
        for p in Path(folder).glob(Path(STATUS_NAME).stem + ".*.tmp"):
            try:
                if time.time() - p.stat().st_mtime > max_age_s:
                    p.unlink()
            except OSError:
                pass
    except OSError:
        pass


# ------------------------------------------------------------------ local HTTP API
class _Handler(BaseHTTPRequestHandler):
    server_version = "TaskbarBatteryWidget"
    sys_version = ""
    timeout = REQUEST_TIMEOUT_S

    def log_message(self, fmt, *args) -> None:      # never to stderr (there is none in the windowed build)
        log.debug("api: " + fmt, *args)

    def _send(self, code: int, body: bytes, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, code: int, text: str, extra: dict | None = None) -> None:
        self._send(code, json.dumps({"error": text}).encode("utf-8"), extra)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in (f"{LOOPBACK}:{port}", f"localhost:{port}")

    def _handle(self) -> None:
        try:
            if not self._host_ok():
                self._error(421, "misdirected request")
                return
            if self.command != "GET":
                self._error(405, "method not allowed", {"Allow": "GET"})
                return
            path = urlsplit(self.path).path
            if path == "/api/v1/devices":
                self._send(200, self.server.snapshot)
            elif path == "/api/v1/health":
                self._send(200, json.dumps({"ok": True, "version": __version__}).encode("utf-8"))
            else:
                self._error(404, "not found")
        except (OSError, ValueError):
            log.debug("api: connection error", exc_info=True)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _handle


class _Server(ThreadingHTTPServer):
    allow_reuse_address = False        # on Windows SO_REUSEADDR would let another process share the port
    daemon_threads = True
    request_queue_size = 16
    snapshot: bytes = b"{}"

    def __init__(self, *a, **kw) -> None:
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        super().__init__(*a, **kw)

    def server_bind(self) -> None:
        excl = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)     # Windows: nobody else may bind this port
        if excl is not None:
            self.socket.setsockopt(socket.SOL_SOCKET, excl, 1)
        super().server_bind()

    def process_request(self, request, client_address) -> None:
        if not self._slots.acquire(blocking=False):             # too many open connections: drop this one
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address) -> None:
        def _cut() -> None:                                     # overall per-request deadline
            try:
                request.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        timer = threading.Timer(REQUEST_DEADLINE_S, _cut)
        timer.daemon = True
        timer.start()
        try:
            super().process_request_thread(request, client_address)
        finally:
            timer.cancel()
            self._slots.release()


class LocalApi:
    """Start/stop wrapper: the GUI thread calls set_snapshot, the server thread only reads it."""

    def __init__(self) -> None:
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None
        self.snapshot = json.dumps(EMPTY_STATUS).encode("utf-8")

    @property
    def running(self) -> bool:
        return self._server is not None

    @property
    def port(self) -> int | None:
        return self._server.server_address[1] if self._server else None

    def start(self, port: int, host: str = LOOPBACK) -> bool:
        """Bind `host:port` (loopback only) and serve in a daemon thread. False when the port is busy."""
        self.stop()
        try:
            srv = _Server((host, int(port)), _Handler)
        except OSError as e:
            log.warning("local API: could not bind the port (%s)", type(e).__name__)
            return False
        srv.snapshot = self.snapshot
        t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2},
                             name="local-api", daemon=True)
        t.start()
        self._server, self._thread = srv, t
        log.info("local API listening on %s:%s", host, srv.server_address[1])
        return True

    def set_snapshot(self, body: bytes) -> None:
        self.snapshot = body                       # a single reference assignment: atomic
        if self._server is not None:
            self._server.snapshot = body

    def stop(self) -> None:
        srv, t = self._server, self._thread
        self._server = self._thread = None
        if srv is None:
            return
        try:
            srv.shutdown()
            srv.server_close()
        except Exception:  # noqa: BLE001
            log.debug("local API stop failed", exc_info=True)
        if t is not None:
            t.join(2)
        log.info("local API stopped")


# ------------------------------------------------------------------ controller (GUI thread)
def configured_port(cfg) -> int:
    try:
        p = cfg.get("local_api_port")
    except Exception:  # noqa: BLE001
        return DEFAULT_PORT
    return p if isinstance(p, int) and not isinstance(p, bool) and PORT_MIN <= p <= PORT_MAX else DEFAULT_PORT


def api_url(cfg) -> str:
    return f"http://{LOOPBACK}:{configured_port(cfg)}/api/v1/devices"


class Integrations:
    """Keeps status.json and the local API in line with the config and the latest device list."""

    def __init__(self, cfg, base: Path | None = None, api: LocalApi | None = None) -> None:
        self._cfg = cfg
        self._path = status_path(base)
        self._api = api or LocalApi()
        self._devices: list = []
        self._rates: dict | None = None
        self._last_sig: str | None = None
        self._last_write = 0.0
        self._removed = False              # the file is known to be gone: don't unlink on every update
        self._tmp_cleaned = False
        self._timer = None
        self._api_port: int | None = None
        self.api_busy = False              # the configured port could not be bound (shown as a hint)

    def _flag(self, key: str) -> bool:
        try:
            return bool(self._cfg.get(key))
        except Exception:  # noqa: BLE001
            return False

    def update(self, devices, rates=None) -> None:
        """New device list (aliases already applied) from the GUI thread; never raises."""
        self._devices = list(devices)
        self._rates = dict(rates) if rates else None
        self.sync()

    def set_rates(self, rates) -> None:
        self._rates = dict(rates) if rates else None

    def sync(self) -> None:
        """Re-read the options and bring the file and the server in line. Never raises."""
        try:
            self._sync()
        except Exception:  # noqa: BLE001
            log.exception("integrations sync failed")

    def start(self) -> None:
        """First sync, then a periodic one: devices whose level does not move trigger no update(), and without
        it `updated` would grow old and ``--json`` would report a running app as closed."""
        from PySide6.QtCore import QTimer      # only the running app needs a timer
        if self._timer is None:
            self._timer = QTimer()
            self._timer.setInterval(TICK_MS)
            self._timer.timeout.connect(self.sync)
        self._timer.start()
        self.sync()

    def _sync(self) -> None:
        want_file, want_api = self._flag("status_json_enabled"), self._flag("local_api_enabled")
        if not (want_file or want_api):
            self._remove_file()
            self._stop_api()
            return
        status = build_status(self._devices, self._cfg, self._rates, salt=load_salt(self._path.parent))
        if want_file:
            self._write_file(status)
        else:
            self._remove_file()
        if want_api:
            self._ensure_api(encode(status))
        else:
            self._stop_api()

    def _write_file(self, status: dict) -> None:
        if not self._tmp_cleaned:
            self._tmp_cleaned = True
            cleanup_tmp(self._path.parent)
        sig = content_signature(status)
        if (sig == self._last_sig and time.monotonic() - self._last_write < REFRESH_S
                and self._path.exists()):
            return
        try:
            write_atomic(self._path, encode(status))
        except OSError as e:
            log.warning("status.json not written (%s)", type(e).__name__)
            return
        self._last_sig = sig
        self._last_write = time.monotonic()
        self._removed = False

    def _remove_file(self) -> None:
        self._last_sig = None
        if self._removed:
            return
        try:
            self._path.unlink()
            self._removed = True
        except FileNotFoundError:
            self._removed = True
        except OSError as e:
            log.warning("status.json not removed (%s)", type(e).__name__)

    def _ensure_api(self, body: bytes) -> None:
        port = configured_port(self._cfg)
        if self._api_port != port:             # first start, port changed, or retry_api(): (re)bind
            self.api_busy = not self._api.start(port)
            self._api_port = port
        # a busy port is not retried on every refresh: only after a port change or retry_api()
        self._api.set_snapshot(body)

    def _stop_api(self) -> None:
        self._api.stop()
        self._api_port = None
        self.api_busy = False

    def retry_api(self) -> None:
        """Forget a busy-port failure so the next sync tries to bind again."""
        self._api_port = None

    def stop(self) -> None:
        """App quit: the server stops and status.json goes away (a stale file would claim the app is running)."""
        if self._timer is not None:
            self._timer.stop()
        self._stop_api()
        self._remove_file()


# ------------------------------------------------------------------ command line: --json
def is_cli(argv) -> bool:
    return CLI_FLAG in list(argv)[1:]


def read_status_for_cli(base: Path | None = None, config_path: Path | None = None) -> tuple[str, int]:
    """(text to print, exit code): status.json as written by the running app, or the empty document + 2."""
    empty = json.dumps(EMPTY_STATUS, separators=(",", ":"))
    try:
        from . import config
        cfg_file = Path(config_path) if config_path else config.default_path()
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))
        if not (isinstance(raw, dict) and raw.get("status_json_enabled") is True):
            return empty, EXIT_NO_DATA
        with open(status_path(base), "rb") as f:
            blob = f.read(CLI_MAX_BYTES + 1)
        if len(blob) > CLI_MAX_BYTES:
            return empty, EXIT_NO_DATA
        data = json.loads(blob.decode("utf-8"))
    except (OSError, ValueError):
        return empty, EXIT_NO_DATA
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("devices"), list):
        return empty, EXIT_NO_DATA
    try:
        stamp = datetime.fromisoformat(str(data.get("updated")))
        if stamp.tzinfo is None:
            stamp = stamp.astimezone()
        age = (datetime.now().astimezone() - stamp).total_seconds()
    except (ValueError, OverflowError):
        return empty, EXIT_NO_DATA
    if age > STALE_AFTER_S:
        return empty, EXIT_NO_DATA
    return json.dumps(data, ensure_ascii=False, indent=2), EXIT_OK


def _open_stdout():
    """A text stream on the real stdout. The packaged exe is a windowed (no console) PyInstaller build, so
    sys.stdout is None there. Order: (1) a usable sys.stdout; (2) the inherited standard handle (output
    redirected to a pipe/file: ``> out.json``, ``| ConvertFrom-Json``); (3) AttachConsole(ATTACH_PARENT_PROCESS)
    and the console's own CONOUT$. Run from a console without redirection, the shell does not wait for a
    windowed exe, so the prompt may come back before the text; pipe or redirect the output to avoid that."""
    out = sys.stdout
    if out is not None:
        try:
            out.write("")
            return out
        except (OSError, ValueError, AttributeError):
            pass
    if os.name != "nt":
        return None
    try:
        import ctypes
        import msvcrt
        k32 = ctypes.windll.kernel32
        k32.GetStdHandle.restype = ctypes.c_void_p
        h = k32.GetStdHandle(-11)                       # STD_OUTPUT_HANDLE
        if h not in (None, 0, ctypes.c_void_p(-1).value):
            return os.fdopen(msvcrt.open_osfhandle(h, 0), "w", encoding="utf-8", newline="\n")
        if k32.AttachConsole(-1):                       # ATTACH_PARENT_PROCESS
            return open("CONOUT$", "w", encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001
        log.debug("could not open stdout", exc_info=True)
    return None


def run_cli(argv=None, out=None, base: Path | None = None, config_path: Path | None = None) -> int:
    """Handle ``--json``. Called first thing in app.main(): no QApplication, no lock, no scan."""
    text, code = read_status_for_cli(base, config_path)
    stream = out if out is not None else _open_stdout()
    if stream is not None:
        try:
            stream.write(text + "\n")
            stream.flush()
        except (OSError, ValueError):
            pass
    return code
