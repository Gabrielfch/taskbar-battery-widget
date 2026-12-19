"""winget / Scoop manifest generator (tools/release/package_manifests.py)."""
import importlib.util
import json
from pathlib import Path

import pytest

_P = Path(__file__).resolve().parents[1] / "tools" / "release" / "package_manifests.py"
_spec = importlib.util.spec_from_file_location("package_manifests", _P)
pm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pm)

SUMS = ("e3936dc2a7f45a9b759a717e3f7e52d1c8f3829f83c47844c8ea37b76f58f041  TaskbarBatteryWidget-Setup-1.20.0.exe\n"
        "812fedbe2761e10bdb2639f467851129fade983905a4a91194a9ebdce070c912  TaskbarBatteryWidget-portable-1.20.0.exe\n")


def test_parse_sums_real_release_file():
    s = pm.parse_sums(SUMS + "garbage line\n")
    assert s["TaskbarBatteryWidget-Setup-1.20.0.exe"].startswith("E3936DC2")
    assert len(s) == 2


def test_write_all(tmp_path):
    out = pm.write_all("1.20.0", pm.parse_sums(SUMS), root=tmp_path)
    names = {p.name for p in out}
    assert names == {"Gabrielfch.TaskbarBatteryWidget.yaml", "Gabrielfch.TaskbarBatteryWidget.installer.yaml",
                     "Gabrielfch.TaskbarBatteryWidget.locale.en-US.yaml", "taskbar-battery-widget.json"}
    inst = (tmp_path / "packaging/winget/1.20.0/Gabrielfch.TaskbarBatteryWidget.installer.yaml").read_text()
    assert "InstallerType: inno" in inst and "Scope: user" in inst
    assert "InstallerSha256: E3936DC2A7F45A9B759A717E3F7E52D1C8F3829F83C47844C8EA37B76F58F041" in inst
    assert "/releases/download/v1.20.0/TaskbarBatteryWidget-Setup-1.20.0.exe" in inst
    assert "'{7B1E4C52-3A9D-4F68-9C0E-5D2A8F6B13E7}_is1'" in inst
    for p in out:
        if p.suffix == ".yaml":
            assert "PackageVersion: 1.20.0" in p.read_text()
    scoop = json.loads((tmp_path / "packaging/scoop/taskbar-battery-widget.json").read_text())
    arch = scoop["architecture"]["64bit"]
    assert scoop["version"] == "1.20.0" and arch["hash"].startswith("812fedbe")
    assert arch["url"].endswith("TaskbarBatteryWidget-portable-1.20.0.exe#/TaskbarBatteryWidget.exe")
    assert scoop["autoupdate"]["architecture"]["64bit"]["hash"]["url"].endswith("/SHA256SUMS.txt")


def test_installer_iss_app_id_matches_product_code():
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert "AppId={{7B1E4C52-3A9D-4F68-9C0E-5D2A8F6B13E7}" in iss and "PrivilegesRequired=lowest" in iss


@pytest.mark.parametrize("v", ["1.2", "v1.2.3", "1.2.3-beta", ""])
def test_rejects_bad_versions(tmp_path, v):
    with pytest.raises(ValueError):
        pm.write_all(v, pm.parse_sums(SUMS), root=tmp_path)


def test_missing_asset(tmp_path):
    with pytest.raises(ValueError):
        pm.write_all("1.21.0", pm.parse_sums(SUMS), root=tmp_path)
