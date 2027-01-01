"""Write the winget and Scoop manifests for a published release.

Usage (after the release is signed and published):
    .venv\\Scripts\\python tools\\release\\package_manifests.py 1.21.0 [--sums path\\to\\SHA256SUMS.txt --sig path\\to\\SHA256SUMS.txt.sig]

Without --sums both SHA256SUMS.txt and SHA256SUMS.txt.sig are fetched with `gh release download vX -p <name> -O -`.
SHA256SUMS.txt must carry a valid Ed25519 signature from the app's embedded PUBLIC_KEYS (the same check the in-app
updater uses) BEFORE any hash in it is written. --no-verify skips that check (unsafe, prints a warning).
Outputs:
    packaging/winget/<version>/Gabrielfch.TaskbarBatteryWidget*.yaml   (copy into a winget-pkgs PR)
    packaging/scoop/taskbar-battery-widget.json                        (install straight from the repo URL)
Nothing is submitted anywhere: publishing to winget-pkgs is a manual, approved step.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from taskbar_battery_widget import updater  # noqa: E402  (embedded PUBLIC_KEYS + Ed25519 check)

REPO = "Gabrielfch/taskbar-battery-widget"
PACKAGE_ID = "Gabrielfch.TaskbarBatteryWidget"
MANIFEST_VERSION = "1.28.0"
SETUP = "TaskbarBatteryWidget-Setup-{v}.exe"
PORTABLE = "TaskbarBatteryWidget-portable-{v}.exe"
SUMS_NAME = "SHA256SUMS.txt"
SIG_NAME = "SHA256SUMS.txt.sig"
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SUM_LINE = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(\S+)$")


def clean_version(raw: str) -> str:
    """Strip one leading 'v' and require plain ASCII X.Y.Z (checked before any gh call)."""
    v = raw[1:] if raw.startswith("v") else raw
    if not _VERSION.fullmatch(v):
        raise ValueError(f"bad version: {raw!r}")
    return v


def verify_signature(sums: bytes, sig: bytes) -> bool:
    """True when ``sig`` is a valid Ed25519 signature of the exact bytes ``sums`` by an embedded key."""
    return updater.verify_sums_signature(sums, sig)


def parse_sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        m = _SUM_LINE.match(line.strip())
        if m:
            name = m.group(2)
            if name in out:
                raise ValueError(f"SHA256SUMS.txt lists {name} more than once")
            out[name] = m.group(1).upper()
    return out


def _url(v: str, name: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{v}/{name}"


def winget_manifests(v: str, setup_sha: str) -> dict[str, str]:
    head = f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.{{kind}}.{MANIFEST_VERSION}.schema.json\n"
    common = f"PackageIdentifier: {PACKAGE_ID}\nPackageVersion: {v}\n"
    version = (head.format(kind="version") + common +
               f"DefaultLocale: en-US\nManifestType: version\nManifestVersion: {MANIFEST_VERSION}\n")
    installer = (head.format(kind="installer") + common +
                 "InstallerType: inno\nScope: user\nUpgradeBehavior: install\n"
                 "ProductCode: '{7B1E4C52-3A9D-4F68-9C0E-5D2A8F6B13E7}_is1'\n"
                 "InstallerSwitches:\n  Silent: /VERYSILENT /SUPPRESSMSGBOXES /NORESTART\n"
                 "  SilentWithProgress: /SILENT /SUPPRESSMSGBOXES /NORESTART\n"
                 "Installers:\n- Architecture: x64\n"
                 f"  InstallerUrl: {_url(v, SETUP.format(v=v))}\n"
                 f"  InstallerSha256: {setup_sha}\n"
                 f"ManifestType: installer\nManifestVersion: {MANIFEST_VERSION}\n")
    locale = (head.format(kind="defaultLocale") + common +
              "PackageLocale: en-US\nPublisher: Gabrielfch\n"
              f"PublisherUrl: https://github.com/{REPO.split('/')[0]}\n"
              f"PackageUrl: https://github.com/{REPO}\n"
              f"PublisherSupportUrl: https://github.com/{REPO}/issues\n"
              "PackageName: Taskbar Battery Widget\nLicense: MIT\n"
              f"LicenseUrl: https://github.com/{REPO}/blob/main/LICENSE\n"
              "ShortDescription: Battery level of wireless mice, keyboards, headsets and controllers on the Windows taskbar.\n"
              "Tags:\n- battery\n- bluetooth\n- headset\n- logitech\n- mouse\n- razer\n- taskbar\n"
              f"ReleaseNotesUrl: https://github.com/{REPO}/releases/tag/v{v}\n"
              f"ManifestType: defaultLocale\nManifestVersion: {MANIFEST_VERSION}\n")
    return {f"{PACKAGE_ID}.yaml": version,
            f"{PACKAGE_ID}.installer.yaml": installer,
            f"{PACKAGE_ID}.locale.en-US.yaml": locale}


def scoop_manifest(v: str, portable_sha: str) -> dict:
    exe = "TaskbarBatteryWidget.exe"
    base = f"https://github.com/{REPO}/releases/download/v$version"
    return {
        "version": v,
        "description": "Battery level of wireless mice, keyboards, headsets and controllers on the Windows taskbar.",
        "homepage": f"https://github.com/{REPO}",
        "license": "MIT",
        "architecture": {"64bit": {"url": f"{_url(v, PORTABLE.format(v=v))}#/{exe}",
                                   "hash": portable_sha.lower()}},
        "bin": exe,
        "shortcuts": [[exe, "Taskbar Battery Widget"]],
        "checkver": {"github": f"https://github.com/{REPO}"},
        "autoupdate": {"architecture": {"64bit": {
            "url": f"{base}/TaskbarBatteryWidget-portable-$version.exe#/{exe}",
            "hash": {"url": f"{base}/SHA256SUMS.txt", "regex": "$sha256\\s+$basename"}}}},
    }


def write_all(v: str, sums: dict[str, str], root: Path = ROOT) -> list[Path]:
    if not _VERSION.fullmatch(v):
        raise ValueError(f"bad version: {v!r}")
    try:
        setup_sha, portable_sha = sums[SETUP.format(v=v)], sums[PORTABLE.format(v=v)]
    except KeyError as e:
        raise ValueError(f"SHA256SUMS.txt has no entry for {e.args[0]}") from None
    written = []
    wdir = root / "packaging" / "winget" / v
    wdir.mkdir(parents=True, exist_ok=True)
    for name, text in winget_manifests(v, setup_sha).items():
        p = wdir / name
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    sp = root / "packaging" / "scoop" / "taskbar-battery-widget.json"
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(scoop_manifest(v, portable_sha), indent=4) + "\n", encoding="utf-8", newline="\n")
    written.append(sp)
    return written


def _gh_download(v: str, name: str) -> bytes:
    return subprocess.run(["gh", "release", "download", f"v{v}", "-R", REPO, "-p", name, "-O", "-"],
                          check=True, capture_output=True).stdout


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version")
    ap.add_argument("--sums", type=Path, help="local SHA256SUMS.txt (default: download from the release)")
    ap.add_argument("--sig", type=Path, help="local SHA256SUMS.txt.sig (required with --sums unless --no-verify)")
    ap.add_argument("--no-verify", action="store_true", help="skip the Ed25519 check of SHA256SUMS.txt (unsafe)")
    a = ap.parse_args(argv)
    try:
        v = clean_version(a.version)
        sig = None
        if a.sums:
            sums = a.sums.read_bytes()
            if a.sig is not None:
                sig = a.sig.read_bytes()
            elif not a.no_verify:
                print("error: --sums requires --sig (or --no-verify)", file=sys.stderr)
                return 1
        else:
            sums = _gh_download(v, SUMS_NAME)
            if not a.no_verify:
                sig = a.sig.read_bytes() if a.sig is not None else _gh_download(v, SIG_NAME)
        if a.no_verify:
            print("WARNING: --no-verify set: SHA256SUMS.txt is NOT authenticated; hashes are trusted blindly.",
                  file=sys.stderr)
        elif not verify_signature(sums, sig):
            print(f"error: {SUMS_NAME} signature is missing or invalid; nothing written.", file=sys.stderr)
            return 1
        for p in write_all(v, parse_sums(sums.decode("utf-8")), root=ROOT):
            print(p.relative_to(ROOT))
    except subprocess.CalledProcessError as e:
        print(f"error: gh release download failed (exit {e.returncode})", file=sys.stderr)
        return 1
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
