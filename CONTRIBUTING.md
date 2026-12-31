# Contributing

## Running the tests
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```
CI also runs `python -m ruff check .` (unused or undefined names; no style rules).

(`pip install -r requirements-dev.txt` and `python -m pytest -q` work the same in any activated venv.)

## New device readers
Follow `docs/reader-contract.md`. In short:
- Send only read/query commands from a module-level whitelist; building anything else must raise.
- Never set configuration and never send firmware/DFU commands. A reader that changes even a temporary mode
  must have its own switch or be beta, and be documented (see the exceptions in the contract).
- Add unit tests that use fake handles (no hardware needed), including the whitelist and bad-reply cases.
- Do not copy GPL code or tables. Protocol facts from public documentation are fine; write an
  independent implementation and say so in the module docstring.
- Unverified readers must be experimental (off by default) until confirmed on real hardware.

## Reporting a device
Open a "Device report" issue and fill in the form (model, connection, VID:PID, result). Do not paste
personal data; attach the file from *About > Create device report…* when the device is missing or shows a wrong
value. The app logs contain no MAC addresses or serial numbers, but check any snippet first.

## Releases (maintainer)
Releases are created by CI as drafts and signed offline with `tools/signing/sign_release.py`; never commit or
share the signing key. `sign_release.py` needs GitHub CLI >= 2.68 and verifies build provenance
(`gh attestation verify`) before signing. Hash-pinned requirements (`--require-hashes`) are deferred; see
the release notes README. See `docs/release-notes/README.md` for the full flow.

## Pull requests
Keep changes focused, make sure the tests pass and fill in the PR template.
