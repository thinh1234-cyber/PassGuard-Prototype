<div align="center">

<img src="assets/icon.png" alt="PassGuard Logo" width="84" height="84" />

# PassGuard Prototype

**Offline-first password manager for Windows & Android with direct Wi-Fi sync.**

[![Latest Release](https://img.shields.io/github/v/release/thinh1234-cyber/PassGuard-Prototype?label=Release&color=0f766e)](https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/latest)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20Android-1f2937)](https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/latest)
[![Website](https://img.shields.io/badge/Website-github.io-0d9488)](https://thinh1234-cyber.github.io/PassGuard-Prototype/)
[![Tests](https://img.shields.io/badge/Tests-Pytest-2563eb)](#development)

[Website](https://thinh1234-cyber.github.io/PassGuard-Prototype/) ·
[Download Latest](https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/latest) ·
[Wi-Fi Sync](#wi-fi-sync) ·
[Build](#build) ·
[Security](#security)

</div>

---

## Overview

PassGuard Prototype keeps your credentials in a single encrypted local vault (`.passguard`). There is no cloud account, no telemetry, and no third-party server — updates move directly between your Windows PC and Android phone over local Wi-Fi.

## Highlights

- **Local-first encryption** — single `.passguard` file secured with `Argon2id` + `AES-256-GCM`.
- **Quick PIN unlock** — 6-digit local PIN for daily use; Master Password stays required for backups and sync.
- **Direct Wi-Fi sync** — push or pull between Windows and Android via QR code and one-time PIN.
- **Smart merge** — preview changes before merging, with 1-click merge when passwords match.
- **Groups & recovery** — custom groups, built-in brand icons (including Vietnamese services), Trash, and rotating backups.
- **In-app updates** — opt-in GitHub Releases check with SHA-256 verification.

## Quick Download

Get the latest binaries (with `SHA256SUMS.txt`) from the [Releases page](https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/latest):

- **Windows (x64):** `PassGuardPrototype-vX.Y.Z-windows-x64.exe`
- **Android (arm64-v8a):** `PassGuardPrototype-vX.Y.Z-android-arm64-v8a.apk`

## Wi-Fi Sync

1. Open **Wi-Fi Sync** on the host device to show a QR code and temporary 6-digit PIN.
2. Scan the QR code with your Android camera to launch PassGuard pre-filled with host details and PIN.
3. Choose **Pull** or **Send**, approve the request on the host, and review the **Merge** preview.

> Transfers carry only the already-encrypted vault payload. Pull mode works smoothly on most home, office, and public Wi-Fi networks without Windows Firewall tweaks.

## Development

**Requirements:** Python 3.12+ (Git recommended for update checks).

```bash
git clone https://github.com/thinh1234-cyber/PassGuard-Prototype.git
cd PassGuard-Prototype
python -m pip install -r requirements-dev.txt
python main.py
```

Run tests:

```bash
pytest -q
```

## Build

### Windows EXE

```powershell
.\build.ps1
# Output: release\PassGuardPrototype.exe
```

Use `.\build.ps1 -Clean -DebugConsole` when debugging runtime output.

### Android APK

- **GitHub Actions (recommended):** Push a `vX.Y.Z` tag to trigger `.github/workflows/release.yml` (runs tests, builds EXE + APK, publishes `SHA256SUMS.txt`), or run `.github/workflows/build-android.yml` manually.
- **Local (Windows):**

```powershell
.\build.ps1 -Target Apk -Arch arm64-v8a -Clean
# Output: release\android\
```

To support in-place Android upgrades without signature conflicts, configure these optional GitHub Actions secrets: `ANDROID_KEYSTORE_BASE64`, `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_PASSWORD`, and `ANDROID_KEY_ALIAS`.

## Security

- When locked, an attacker with a copy of `vault.passguard` still needs the Master Password to decrypt its contents.
- When unlocked, plaintext credentials exist temporarily in memory/UI/clipboard for display and copy (with idle auto-lock and clipboard auto-clear when supported).
- Never commit local vaults, backups, or signing keys (`*.passguard`, `*.passguard.bak*`, `settings.json`, `*.jks`, `release/` are gitignored).

---

<div align="center">
  Built by <b>Kyle</b>
</div>
