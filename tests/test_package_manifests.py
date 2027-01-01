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
            # winget-pkgs rejects old schemas: the header and the version must both be the current one
            assert p.read_text().count("1.28.0") == 2 and "ManifestVersion: 1.28.0" in p.read_text()
    scoop = json.loads((tmp_path / "packaging/scoop/taskbar-battery-widget.json").read_text())
    arch = scoop["architecture"]["64bit"]
    assert scoop["version"] == "1.20.0" and arch["hash"].startswith("812fedbe")
    assert arch["url"].endswith("TaskbarBatteryWidget-portable-1.20.0.exe#/TaskbarBatteryWidget.exe")
    assert scoop["autoupdate"]["architecture"]["64bit"]["hash"]["url"].endswith("/SHA256SUMS.txt")


def test_installer_iss_app_id_matches_product_code():
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert "AppId={{7B1E4C52-3A9D-4F68-9C0E-5D2A8F6B13E7}" in iss and "PrivilegesRequired=lowest" in iss


def test_uninstaller_never_deletes_the_whole_folder():
    """Updating must also drop the rule of older versions: appending to their log would keep it active."""
    iss = (Path(__file__).resolve().parents[1] / "packaging" / "installer.iss").read_text(encoding="utf-8")
    lines = [ln.strip() for ln in iss.splitlines()]
    assert "UninstallLogMode=overwrite" in lines
    rules = [ln for ln in lines[lines.index("[UninstallDelete]"):lines.index("[Code]")] if ln.startswith("Type:")]
    assert rules == [r'Type: filesandordirs; Name: "{app}\_internal"', 'Type: dirifempty; Name: "{app}"',
                     r'Type: files; Name: "{autodesktop}\{#AppName}.lnk"; Check: DesktopIconExists']
    # what only the overwritten log knew about
    assert r"Result := FileExists(ExpandConstant('{autodesktop}\{#AppName}.lnk'));" in lines
    assert "RegDeleteValue(HKEY_CURRENT_USER, ApprovedKey, 'TaskbarBatteryWidget');" in lines


@pytest.mark.parametrize("v", ["1.2", "v1.2.3", "1.2.3-beta", "", "1.20.0\n", "\u0661.\u0662.\u0663"])
def test_rejects_bad_versions(tmp_path, v):
    with pytest.raises(ValueError):
        pm.write_all(v, pm.parse_sums(SUMS), root=tmp_path)


def test_missing_asset(tmp_path):
    with pytest.raises(ValueError):
        pm.write_all("1.21.0", pm.parse_sums(SUMS), root=tmp_path)


def test_parse_sums_duplicate_name_raises():
    with pytest.raises(ValueError):
        pm.parse_sums(SUMS + SUMS)


@pytest.mark.parametrize("raw, want", [("1.20.0", "1.20.0"), ("v1.20.0", "1.20.0"), ("vv1.20.0", None),
                                       ("1.20.0\n", None), ("\u0661.\u0662.\u0663", None), ("1.20", None)])
def test_clean_version(raw, want):
    if want is None:
        with pytest.raises(ValueError):
            pm.clean_version(raw)
    else:
        assert pm.clean_version(raw) == want


def test_real_verifier_rejects_garbage_signature():
    assert pm.verify_signature(SUMS.encode(), b"not a signature") is False


@pytest.fixture
def fake_root(tmp_path, monkeypatch):
    monkeypatch.setattr(pm, "ROOT", tmp_path)
    return tmp_path


@pytest.fixture
def sums_files(tmp_path):
    s, g = tmp_path / "SHA256SUMS.txt", tmp_path / "SHA256SUMS.txt.sig"
    s.write_bytes(SUMS.encode())
    g.write_bytes(b"sig")
    return s, g


def _no_gh(*a, **k):
    raise AssertionError("gh must not be called")


def _packaging_exists(root):
    return (root / "packaging").exists()


def test_main_valid_signature_writes(fake_root, sums_files, monkeypatch, capsys):
    s, g = sums_files
    seen = {}
    def ok(sums, sig):
        seen["args"] = (sums, sig)
        return True
    monkeypatch.setattr(pm, "verify_signature", ok)
    assert pm.main(["v1.20.0", "--sums", str(s), "--sig", str(g)]) == 0
    assert seen["args"] == (SUMS.encode(), b"sig")
    assert (fake_root / "packaging/scoop/taskbar-battery-widget.json").exists()


def test_main_bad_signature_writes_nothing(fake_root, sums_files, monkeypatch, capsys):
    s, g = sums_files
    monkeypatch.setattr(pm, "verify_signature", lambda sums, sig: False)
    assert pm.main(["1.20.0", "--sums", str(s), "--sig", str(g)]) == 1
    assert not _packaging_exists(fake_root)
    assert "signature" in capsys.readouterr().err


def test_main_sums_without_sig_fails(fake_root, sums_files, monkeypatch):
    s, _ = sums_files
    called = []
    monkeypatch.setattr(pm, "verify_signature", lambda sums, sig: called.append(1) or True)
    assert pm.main(["1.20.0", "--sums", str(s)]) == 1
    assert called == [] and not _packaging_exists(fake_root)


def test_main_no_verify_warns_and_skips(fake_root, sums_files, monkeypatch, capsys):
    s, _ = sums_files
    monkeypatch.setattr(pm, "verify_signature", lambda sums, sig: pytest.fail("verifier must not run"))
    assert pm.main(["1.20.0", "--sums", str(s), "--no-verify"]) == 0
    assert "WARNING" in capsys.readouterr().err
    assert (fake_root / "packaging/scoop/taskbar-battery-widget.json").exists()


def test_main_download_verifies_both_assets(fake_root, monkeypatch):
    calls = []
    def fake_run(cmd, check, capture_output):
        calls.append(cmd)
        name = cmd[cmd.index("-p") + 1]
        assert cmd[cmd.index("-O") + 1] == "-"
        class R:
            stdout = SUMS.encode() if name == "SHA256SUMS.txt" else b"sig-bytes"
        return R()
    monkeypatch.setattr(pm.subprocess, "run", fake_run)
    monkeypatch.setattr(pm, "verify_signature", lambda sums, sig: sums == SUMS.encode() and sig == b"sig-bytes")
    assert pm.main(["1.20.0"]) == 0
    assert [c[c.index("-p") + 1] for c in calls] == ["SHA256SUMS.txt", "SHA256SUMS.txt.sig"]
    assert (fake_root / "packaging/winget/1.20.0/Gabrielfch.TaskbarBatteryWidget.yaml").exists()


def test_main_download_bad_signature_writes_nothing(fake_root, monkeypatch):
    class R:
        stdout = SUMS.encode()
    monkeypatch.setattr(pm.subprocess, "run", lambda cmd, check, capture_output: R())
    monkeypatch.setattr(pm, "verify_signature", lambda sums, sig: False)
    assert pm.main(["1.20.0"]) == 1
    assert not _packaging_exists(fake_root)


@pytest.mark.parametrize("v", ["1.20.0\n", "\u0661.\u0662.\u0663", "vv1.20.0", "1.20"])
def test_main_bad_version_never_calls_gh(fake_root, monkeypatch, v):
    monkeypatch.setattr(pm.subprocess, "run", _no_gh)
    assert pm.main([v]) == 1
    assert not _packaging_exists(fake_root)
