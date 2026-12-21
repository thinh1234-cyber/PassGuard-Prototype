"""Secure in-app update download, SHA-256 verification, and Windows self-replace helpers."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from typing import Callable
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from src.update_checker import (
    ReleaseAsset,
    ReleaseInfo,
    build_ssl_context,
    parse_sha256sums,
    verify_file_sha256,
)
from src.version import APP_NAME, APP_VERSION


ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
)


class _ValidatedRedirectHandler(HTTPRedirectHandler):
    """Validate redirect targets against the download URL allowlist before following."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UpdateCancelledError(Exception):
    """Raised when the user cancels an active update download."""


def validate_download_url(url: str) -> str:
    """Allow only HTTPS URLs hosted on GitHub release domains."""
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"Insecure update download URL scheme: {parsed.scheme!r}")

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError("Update download URL is missing a hostname.")

    if hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise ValueError(f"Untrusted update download host: {hostname!r}")

    return url


def select_release_asset(
    release: ReleaseInfo,
    platform: str,
    arch: str = "arm64-v8a",
) -> ReleaseAsset | None:
    """Pick the best release asset for the given platform and architecture."""
    normalized_platform = platform.lower()
    if normalized_platform == "windows":
        exe_assets = [a for a in release.assets if a.name.lower().endswith(".exe")]
        for asset in exe_assets:
            if "windows" in asset.name.lower():
                return asset
        return exe_assets[0] if exe_assets else None

    if normalized_platform == "android":
        apk_assets = [a for a in release.assets if a.name.lower().endswith(".apk")]
        target_arch = arch.lower()
        for asset in apk_assets:
            if target_arch in asset.name.lower():
                return asset
        return apk_assets[0] if apk_assets else None

    return None


def find_checksums_asset(release: ReleaseInfo) -> ReleaseAsset | None:
    """Find the SHA256SUMS asset in a release, if present."""
    for asset in release.assets:
        if asset.name.lower() in {"sha256sums", "sha256sums.txt"}:
            return asset
    return None


def _fetch_validated_text(
    url: str,
    *,
    timeout: float = 15.0,
    max_bytes: int = 1024 * 1024,
) -> str:
    """Fetch UTF-8 text from a validated GitHub release URL with redirect validation."""
    validate_download_url(url)
    request = Request(
        url,
        headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"},
    )
    opener = build_opener(
        HTTPSHandler(context=build_ssl_context()),
        _ValidatedRedirectHandler(),
    )
    with opener.open(request, timeout=timeout) as response:
        final_url = response.geturl()
        if final_url:
            validate_download_url(final_url)
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"Update metadata response exceeded {max_bytes} bytes.")
    return data.decode("utf-8")


def resolve_expected_sha256(
    release: ReleaseInfo,
    asset: ReleaseAsset,
    text_fetcher: Callable[[str], str] = _fetch_validated_text,
) -> str:
    """Resolve the expected SHA-256 hex digest for a release asset."""
    if asset.sha256:
        return asset.sha256

    checksums_asset = find_checksums_asset(release)
    if checksums_asset is None:
        raise ValueError(f"Missing SHA-256 digest and SHA256SUMS file for {asset.name}.")

    validate_download_url(checksums_asset.browser_download_url)
    checksums_text = text_fetcher(checksums_asset.browser_download_url)
    checksums = parse_sha256sums(checksums_text)

    if asset.name in checksums:
        return checksums[asset.name]

    # Case-insensitive fallback if filename casing differs in checksums file.
    target_lower = asset.name.lower()
    for name, digest in checksums.items():
        if name.lower() == target_lower or Path(name).name.lower() == target_lower:
            return digest

    raise ValueError(f"SHA256SUMS does not contain a checksum for {asset.name}.")


def download_file_with_progress(
    url: str,
    destination: Path,
    expected_size: int | None = None,
    on_progress: Callable[[int, int | None], None] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: float = 30.0,
    chunk_size: int = 65536,
) -> Path:
    """Stream an HTTPS download to disk with progress reporting and cancellation."""
    validate_download_url(url)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.with_suffix(destination.suffix + ".part")

    request = Request(
        url,
        headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"},
    )
    opener = build_opener(
        HTTPSHandler(context=build_ssl_context()),
        _ValidatedRedirectHandler(),
    )
    downloaded = 0
    try:
        with opener.open(request, timeout=timeout) as response:
            final_url = response.geturl()
            if final_url:
                validate_download_url(final_url)

            total = expected_size
            if total is None:
                content_length = response.headers.get("Content-Length")
                if content_length and content_length.isdigit():
                    total = int(content_length)

            with part_path.open("wb") as handle:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise UpdateCancelledError("Update download cancelled.")
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    handle.write(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        on_progress(downloaded, total)

        os.replace(part_path, destination)
        return destination
    except Exception:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass
        raise


def _sanitize_download_filename(raw_name: str) -> str:
    """Validate a release asset filename to prevent path traversal."""
    if not raw_name or "\x00" in raw_name or "/" in raw_name or "\\" in raw_name:
        raise ValueError(f"Invalid update filename: {raw_name!r}")
    sanitized = Path(raw_name).name
    if not sanitized or sanitized in {".", ".."} or sanitized != raw_name:
        raise ValueError(f"Invalid update filename: {raw_name!r}")
    return sanitized


def download_and_verify_asset(
    release: ReleaseInfo,
    asset: ReleaseAsset,
    destination_dir: Path,
    filename: str | None = None,
    on_progress: Callable[[int, int | None], None] | None = None,
    on_stage: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    text_fetcher: Callable[[str], str] = _fetch_validated_text,
    downloader: Callable[..., Path] = download_file_with_progress,
) -> Path:
    """Resolve SHA-256, download the asset, and verify integrity before returning its path."""
    if on_stage is not None:
        on_stage("Resolving SHA-256 checksum...")
    expected_sha256 = resolve_expected_sha256(release, asset, text_fetcher=text_fetcher)

    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    raw_name = asset.name if filename is None else filename
    safe_name = _sanitize_download_filename(raw_name)
    target_path = destination_dir / safe_name
    if not target_path.resolve().is_relative_to(destination_dir.resolve()):
        raise ValueError(f"Update destination escapes directory: {safe_name!r}")

    if on_stage is not None:
        on_stage("Downloading update...")
    downloader(
        asset.browser_download_url,
        target_path,
        expected_size=asset.size,
        on_progress=on_progress,
        cancel_event=cancel_event,
    )

    if on_stage is not None:
        on_stage("Verifying SHA-256 integrity...")
    if not verify_file_sha256(target_path, expected_sha256):
        try:
            if target_path.exists():
                target_path.unlink()
        except OSError:
            pass
        raise ValueError("SHA-256 verification failed. Update aborted.")

    return target_path


def is_frozen_windows_exe() -> bool:
    """Return True when running as a packaged single-file Windows executable."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def cleanup_old_executable(current_exe: Path | None = None) -> None:
    """Remove leftover .old and .new executables from a previous self-update."""
    if current_exe is None:
        if not is_frozen_windows_exe():
            return
        current_exe = Path(sys.executable)

    current_exe = Path(current_exe)
    for suffix in (".old", ".new"):
        leftover = current_exe.with_name(f"{current_exe.name}{suffix}")
        try:
            if leftover.exists():
                leftover.unlink()
        except OSError:
            pass


def _escape_batch_value(value: str) -> str:
    """Escape percent signs for safe assignment in a Windows batch set statement."""
    return value.replace("%", "%%")


def build_windows_updater_script(
    pid: int,
    current_exe: Path,
    new_exe: Path,
    backup_exe: Path,
) -> str:
    """Build a detached Windows batch script that swaps the executable and restarts it."""
    current = _escape_batch_value(str(current_exe))
    new = _escape_batch_value(str(new_exe))
    backup = _escape_batch_value(str(backup_exe))
    return "\r\n".join(
        [
            "@echo off",
            "chcp 65001 >nul",
            "setlocal",
            f"set \"PID={int(pid)}\"",
            f"set \"CURRENT_EXE={current}\"",
            f"set \"NEW_EXE={new}\"",
            f"set \"BACKUP_EXE={backup}\"",
            "set /a TRIES=0",
            ":wait_loop",
            'tasklist /FI "PID eq %PID%" /NH 2>nul | findstr /R /C:" %PID% " >nul',
            "if not errorlevel 1 (",
            "    set /a TRIES+=1",
            "    if %TRIES% GEQ 30 goto do_swap",
            "    ping -n 2 127.0.0.1 >nul",
            "    goto wait_loop",
            ")",
            ":do_swap",
            "if exist \"%BACKUP_EXE%\" del /F /Q \"%BACKUP_EXE%\" >nul 2>&1",
            "set /a MOVE_TRIES=0",
            ":backup_loop",
            "move /Y \"%CURRENT_EXE%\" \"%BACKUP_EXE%\" >nul 2>&1",
            "if errorlevel 1 (",
            "    set /a MOVE_TRIES+=1",
            "    if %MOVE_TRIES% GEQ 10 exit /b 1",
            "    ping -n 2 127.0.0.1 >nul",
            "    goto backup_loop",
            ")",
            "set /a MOVE_TRIES=0",
            ":replace_loop",
            "move /Y \"%NEW_EXE%\" \"%CURRENT_EXE%\" >nul 2>&1",
            "if errorlevel 1 (",
            "    set /a MOVE_TRIES+=1",
            "    if %MOVE_TRIES% GEQ 10 (",
            "        move /Y \"%BACKUP_EXE%\" \"%CURRENT_EXE%\" >nul 2>&1",
            "        exit /b 1",
            "    )",
            "    ping -n 2 127.0.0.1 >nul",
            "    goto replace_loop",
            ")",
            "start \"\" \"%CURRENT_EXE%\"",
            "(goto) 2>nul & del /F /Q \"%~f0\"",
            "",
        ]
    )


def launch_windows_self_update(
    new_exe: Path,
    current_exe: Path | None = None,
    pid: int | None = None,
) -> Path:
    """Write and spawn a detached helper script that replaces current_exe and restarts it."""
    current_exe = Path(current_exe) if current_exe is not None else Path(sys.executable)
    new_exe = Path(new_exe)
    pid = os.getpid() if pid is None else int(pid)
    backup_exe = current_exe.with_name(f"{current_exe.name}.old")

    script_path = Path(tempfile.gettempdir()) / f"passguard_updater_{pid}.cmd"
    script_content = build_windows_updater_script(pid, current_exe, new_exe, backup_exe)
    script_path.write_text(script_content, encoding="utf-8", newline="")

    creationflags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    subprocess.Popen(
        ["cmd.exe", "/c", str(script_path)],
        creationflags=creationflags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return script_path
