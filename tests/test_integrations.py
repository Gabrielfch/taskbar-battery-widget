"""status.json, local HTTP API and the --json command line (integrations.py)."""
import http.client
import io
import json
import os
import socket
from pathlib import Path

import pytest

from taskbar_battery_widget import i18n, integrations as ig
from taskbar_battery_widget.config import Config
from taskbar_battery_widget.models import Device, visibility_key

MAC = "AA:BB:CC:DD:EE:FF"


class Cfg:
    def __init__(self, **kw):
        self.d = {"status_json_enabled": True, "local_api_enabled": False, "local_api_port": 47210,
                  "hidden_devices": [], "show_disconnected": False, "device_order": []}
        self.d.update(kw)

    def get(self, k):
        return self.d[k]


def dev(did="bt:" + MAC, name="Mouse", battery=80, connected=True, **kw):
    return Device(id=did, name=name, kind=kw.pop("kind", "mouse"), battery=battery, connected=connected,
                  address=MAC, **kw)


# ------------------------------------------------------------------ payload
def test_schema_and_no_identifiers():
    d = dev(charging=True, link="2.4ghz")
    st = ig.build_status([d], Cfg())
    assert st["schema"] == 1 and st["app_version"] and st["updated"]
    assert st["updated"][-6] in "+-" or st["updated"].endswith("Z")       # ISO with offset
    row = st["devices"][0]
    assert set(row) == {"id", "name", "kind", "battery", "charging", "connected", "link", "time_left_min"}
    assert row["battery"] == 80 and row["charging"] is True and row["link"] == "2.4ghz"
    assert row["time_left_min"] is None
    text = json.dumps(st)
    assert MAC not in text and MAC.lower() not in text and "bt:" not in text
    assert visibility_key(d.id) not in text
    assert row["id"] == ig.public_id(visibility_key(d.id)) and row["id"] != visibility_key(d.id)
    assert ig.build_status([d], Cfg())["devices"][0]["id"] == row["id"]       # stable


def test_hidden_and_disconnected_excluded_and_alias_used():
    a, b, c = dev("a", "Aliased"), dev("b", "Hidden"), dev("c", "Off", connected=False)
    st = ig.build_status([a, b, c], Cfg(hidden_devices=[visibility_key("b")]))
    assert [r["name"] for r in st["devices"]] == ["Aliased"]
    st = ig.build_status([a, b, c], Cfg(hidden_devices=[visibility_key("b")], show_disconnected=True))
    assert [r["name"] for r in st["devices"]] == ["Aliased", "Off"]


def test_time_left_from_estimator():
    from taskbar_battery_widget.log_stats import Rates
    d = dev("t", battery=50)
    r = Rates(discharge_pct_per_h=10.0, charge_pct_per_h=None)
    st = ig.build_status([d], Cfg(), {visibility_key("t"): r})
    assert st["devices"][0]["time_left_min"] == 300


# ------------------------------------------------------------------ file
def make(tmp_path, **kw):
    cfg = Cfg(**kw)
    return cfg, ig.Integrations(cfg, base=tmp_path), tmp_path / "status.json"


def test_file_written_unchanged_not_rewritten_and_removed(tmp_path, monkeypatch):
    cfg, c, path = make(tmp_path)
    c.update([dev()])
    first = json.loads(path.read_text(encoding="utf-8"))
    assert first["devices"][0]["battery"] == 80
    calls = []
    real = ig.write_atomic
    monkeypatch.setattr(ig, "write_atomic", lambda *a: (calls.append(1), real(*a)))
    c.update([dev()])                       # same content, new `updated` stamp: no rewrite
    assert calls == []
    c.update([dev(battery=79)])
    assert len(calls) == 1 and json.loads(path.read_text(encoding="utf-8"))["devices"][0]["battery"] == 79
    path.unlink()                           # deleted behind our back: written again
    c.update([dev(battery=79)])
    assert path.exists()
    cfg.d["status_json_enabled"] = False
    c.sync()
    assert not path.exists()


def test_atomic_write_reader_never_sees_partial(tmp_path, monkeypatch):
    path = tmp_path / "status.json"
    ig.write_atomic(path, b'{"old":1}')
    seen = []
    real_replace = os.replace

    def spy(src, dst):
        seen.append(path.read_bytes())                     # before the swap the reader still has the old file
        assert Path(src).parent == path.parent              # temp lives in the same folder (atomic replace)
        assert Path(src).read_bytes() == b'{"new":2}'       # and is complete before it is swapped in
        real_replace(src, dst)
    monkeypatch.setattr(os, "replace", spy)
    ig.write_atomic(path, b'{"new":2}')
    assert seen == [b'{"old":1}'] and path.read_bytes() == b'{"new":2}'
    assert [p.name for p in tmp_path.iterdir()] == ["status.json"]        # no temp left behind


def test_failed_replace_leaves_old_file_and_no_temp(tmp_path, monkeypatch):
    path = tmp_path / "status.json"
    ig.write_atomic(path, b"old")
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(PermissionError):
        ig.write_atomic(path, b"new")
    assert path.read_bytes() == b"old" and [p.name for p in tmp_path.iterdir()] == ["status.json"]


def test_quit_removes_file(tmp_path):
    _cfg, c, path = make(tmp_path)
    c.update([dev()])
    assert path.exists()
    c.stop()
    assert not path.exists()


# ------------------------------------------------------------------ server
def request(port, method="GET", path="/api/v1/devices", host="default", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = dict(headers or {})
    conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
    if host == "default":
        host = f"127.0.0.1:{port}"
    if host is not None:
        conn.putheader("Host", host)
    for k, v in h.items():
        conn.putheader(k, v)
    conn.putheader("Content-Length", "0")
    conn.endheaders()
    r = conn.getresponse()
    body = r.read()
    out = (r.status, dict(r.getheaders()), body)
    conn.close()
    return out


@pytest.fixture
def api():
    a = ig.LocalApi()
    assert a.start(0)
    yield a
    a.stop()


def test_binds_loopback_only(api):
    assert api._server.server_address[0] == "127.0.0.1"
    port = api.port
    own = socket.gethostbyname(socket.gethostname())
    if not own.startswith("127."):
        with pytest.raises(OSError):
            socket.create_connection((own, port), timeout=1)


def test_get_endpoints_and_headers(api):
    body = json.dumps({"schema": 1, "devices": [{"name": "x"}]}).encode()
    api.set_snapshot(body)
    st, h, data = request(api.port)
    assert st == 200 and data == body
    assert h["Content-Type"] == "application/json; charset=utf-8" and h["Cache-Control"] == "no-store"
    st, h, data = request(api.port, path="/api/v1/health")
    assert st == 200 and json.loads(data) == {"ok": True, "version": ig.__version__}
    st, h, data = request(api.port, path="/api/v1/devices?x=1", host=f"localhost:{api.port}")
    assert st == 200


def test_404_405_no_cors(api):
    st, h, _ = request(api.port, path="/")
    assert st == 404
    assert request(api.port, path="/api/v1/devices/")[0] == 404
    for m in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
        st, h, _ = request(api.port, method=m)
        assert st == 405 and h.get("Allow") == "GET"
    for resp in (request(api.port), request(api.port, headers={"Origin": "http://evil.com"}),
                 request(api.port, method="OPTIONS", headers={"Origin": "http://evil.com"})):
        assert not [k for k in resp[1] if k.lower().startswith("access-control-")]


@pytest.mark.parametrize("host", ["evil.com", "evil.com:%d", "127.0.0.1", "127.0.0.1:1", "localhost.evil.com:%d",
                                  "192.168.1.5:%d", "", None])
def test_host_check_rejects(api, host):
    if isinstance(host, str) and "%d" in host:
        host = host % api.port
    st, _h, data = request(api.port, host=host)
    assert st == 421 and b"devices" not in data
    assert request(api.port, method="POST", host=host)[0] == 421


def test_no_stderr_logging(api, capfd):
    request(api.port)
    assert capfd.readouterr().err == ""


def test_busy_port_does_not_crash(tmp_path):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    port = blocker.getsockname()[1]
    try:
        a = ig.LocalApi()
        assert a.start(port) is False and not a.running
        cfg = Cfg(local_api_enabled=True, local_api_port=port, status_json_enabled=False)
        c = ig.Integrations(cfg, base=tmp_path, api=ig.LocalApi())
        c.update([dev()])
        assert c.api_busy is True
        c.update([dev()])                       # no retry storm, no exception
        assert c.api_busy is True
    finally:
        blocker.close()


def test_controller_starts_switches_and_stops_server(tmp_path):
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    free = s.getsockname()[1]
    s.close()
    cfg = Cfg(local_api_enabled=True, local_api_port=free, status_json_enabled=False)
    c = ig.Integrations(cfg, base=tmp_path)
    c.update([dev(name="Pad")])
    st, _h, data = request(free)
    assert st == 200 and json.loads(data)["devices"][0]["name"] == "Pad"
    c.update([dev(name="Pad2")])                # snapshot replaced
    assert json.loads(request(free)[2])["devices"][0]["name"] == "Pad2"
    assert not (tmp_path / "status.json").exists()      # file option is independent
    cfg.d["local_api_enabled"] = False
    c.sync()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", free), timeout=1)
    cfg.d["local_api_enabled"] = True
    c.sync()
    assert request(free)[0] == 200
    c.stop()                                    # quit
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", free), timeout=1)


# ------------------------------------------------------------------ config
def test_config_keys(tmp_path):
    cfg = Config(tmp_path / "c.json")
    assert cfg.get("status_json_enabled") is False and cfg.get("local_api_enabled") is False
    assert cfg.get("local_api_port") == 47210
    for bad in (80, 1023, 65536, True, "47210", None):
        with pytest.raises(ValueError):
            cfg.set("local_api_port", bad)
    cfg.set("local_api_port", 1024)
    cfg.set("local_api_port", 65535)
    (tmp_path / "c.json").write_text('{"local_api_port": 80, "local_api_enabled": "yes"}', encoding="utf-8")
    cfg2 = Config(tmp_path / "c.json")
    assert cfg2.get("local_api_port") == 47210 and cfg2.get("local_api_enabled") is False


# ------------------------------------------------------------------ --json
def cfg_file(tmp_path, enabled):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"status_json_enabled": enabled}), encoding="utf-8")
    return p


def test_cli_prints_status_exit_0(tmp_path):
    _cfg, c, path = make(tmp_path)
    c.update([dev(name="Pad")])
    out = io.StringIO()
    assert ig.run_cli(["x", "--json"], out=out, base=tmp_path, config_path=cfg_file(tmp_path, True)) == 0
    assert json.loads(out.getvalue()) == json.loads(path.read_text(encoding="utf-8"))


def test_cli_missing_file_or_option_off_exit_2(tmp_path):
    _cfg, c, _path = make(tmp_path)
    out = io.StringIO()
    assert ig.run_cli(["x", "--json"], out=out, base=tmp_path, config_path=cfg_file(tmp_path, True)) == 2
    assert json.loads(out.getvalue()) == {"schema": 1, "devices": []}
    c.update([dev()])                           # file exists, but the option is off in config.json
    out = io.StringIO()
    assert ig.run_cli(["x", "--json"], out=out, base=tmp_path, config_path=cfg_file(tmp_path, False)) == 2
    assert json.loads(out.getvalue()) == {"schema": 1, "devices": []}
    out = io.StringIO()                         # no config.json at all
    assert ig.run_cli(["x", "--json"], out=out, base=tmp_path, config_path=tmp_path / "nope.json") == 2


def test_cli_corrupt_file_exit_2(tmp_path):
    (tmp_path / "status.json").write_text("{not json", encoding="utf-8")
    assert ig.run_cli(["x"], out=io.StringIO(), base=tmp_path, config_path=cfg_file(tmp_path, True)) == 2


def test_main_handles_json_before_qt(monkeypatch):
    from taskbar_battery_widget import app
    called = []
    monkeypatch.setattr(ig, "run_cli", lambda argv: called.append(argv) or 2)
    monkeypatch.setattr(app, "QApplication", lambda *a: pytest.fail("QApplication created"))
    monkeypatch.setattr(app, "QLockFile", lambda *a: pytest.fail("lock taken"))
    monkeypatch.setattr(app.sys, "argv", ["exe", "--json"])
    assert app.main() == 2 and called
    assert ig.is_cli(["exe", "--json"]) and not ig.is_cli(["exe"])


# ------------------------------------------------------------------ strings
def test_int_strings_parity_and_registered():
    from taskbar_battery_widget import i18n_integrations as t
    import re
    ph = lambda s: sorted(re.findall(r"\{(\w+)\}", s))
    assert set(t.STRINGS) == set(i18n.LANGUAGES)
    for lang, table in t.STRINGS.items():
        assert set(table) == set(t.STRINGS["en"]) and all(k.startswith("int_") for k in table)
        for k, v in table.items():
            assert v and ph(v) == ph(t.STRINGS["en"][k]), (lang, k)
    assert i18n.tr_in("ja", "int_menu") == t.STRINGS["ja"]["int_menu"]
