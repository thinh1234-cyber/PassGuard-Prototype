import hashlib
import threading

import pytest

from urllib.request import Request

from src.update_checker import ReleaseAsset, ReleaseInfo, parse_version
from src.updater import (
    UpdateCancelledError,
    _ValidatedRedirectHandler,
    _fetch_validated_text,
    build_windows_updater_script,
    cleanup_old_executable,
    download_and_verify_asset,
    resolve_expected_sha256,
    select_release_asset,
    validate_download_url,
)


def _make_release(assets):
    return ReleaseInfo(
        tag_name="v3.1.0",
        version=parse_version("3.1.0"),
        name="PassGuard Prototype v3.1.0",
        html_url="https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/tag/v3.1.0",
        published_at="2026-12-19T12:00:00Z",
        prerelease=False,
        draft=False,
        assets=tuple(assets),
    )


def test_validate_download_url_allows_github_https():
    assert validate_download_url("https://github.com/org/repo/releases/download/v1/app.exe")
    assert validate_download_url("https://api.github.com/repos/org/repo/releases/assets/1")
    assert validate_download_url("https://objects.githubusercontent.com/some/path/app.apk")
    assert validate_download_url("https://release-assets.githubusercontent.com/asset")
    assert validate_download_url("https://github-releases.githubusercontent.com/asset")


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://github.com/org/repo/releases/download/v1/app.exe",
        "https://evil.example.com/app.exe",
        "https://github.com.evil.example/app.exe",
        "https://raw.githubusercontent.com/org/repo/main/app.exe",
        "https://gist.github.com/user/12345",
        "file:///tmp/app.exe",
    ],
)
def test_validate_download_url_rejects_untrusted_urls(bad_url):
    with pytest.raises(ValueError):
        validate_download_url(bad_url)


def test_validated_redirect_handler_rejects_disallowed_target():
    handler = _ValidatedRedirectHandler()
    req = Request("https://github.com/org/repo/releases/download/v1/app.exe")
    with pytest.raises(ValueError, match="Untrusted update download host"):
        handler.redirect_request(
            req,
            None,
            302,
            "Found",
            {},
            "https://raw.githubusercontent.com/org/repo/main/evil.exe",
        )


def test_select_release_asset_picks_matching_platform_and_arch():
    exe_generic = ReleaseAsset("PassGuard.exe", "https://github.com/a/b/PassGuard.exe")
    exe_win = ReleaseAsset("PassGuardPrototype-windows-x64.exe", "https://github.com/a/b/win.exe")
    apk_v7 = ReleaseAsset("PassGuardPrototype-android-armeabi-v7a.apk", "https://github.com/a/b/v7.apk")
    apk_arm64 = ReleaseAsset("PassGuardPrototype-android-arm64-v8a.apk", "https://github.com/a/b/arm64.apk")

    release = _make_release([exe_generic, exe_win, apk_v7, apk_arm64])

    assert select_release_asset(release, "windows") == exe_win
    assert select_release_asset(release, "android", arch="arm64-v8a") == apk_arm64
    assert select_release_asset(release, "android", arch="armeabi-v7a") == apk_v7
    assert select_release_asset(release, "linux") is None


def test_resolve_expected_sha256_prefers_asset_digest():
    digest = "a" * 64
    asset = ReleaseAsset(
        "PassGuardPrototype-windows-x64.exe",
        "https://github.com/a/b/win.exe",
        digest=f"sha256:{digest}",
    )
    release = _make_release([asset])

    assert resolve_expected_sha256(release, asset, text_fetcher=lambda _: "") == digest


def test_resolve_expected_sha256_falls_back_to_sha256sums():
    digest = "b" * 64
    asset = ReleaseAsset("PassGuardPrototype-windows-x64.exe", "https://github.com/a/b/win.exe")
    sums = ReleaseAsset("SHA256SUMS.txt", "https://github.com/a/b/SHA256SUMS.txt")
    release = _make_release([asset, sums])

    resolved = resolve_expected_sha256(
        release,
        asset,
        text_fetcher=lambda _: f"{digest}  PassGuardPrototype-windows-x64.exe\n",
    )
    assert resolved == digest


def test_resolve_expected_sha256_raises_when_missing():
    asset = ReleaseAsset("PassGuardPrototype-windows-x64.exe", "https://github.com/a/b/win.exe")
    release = _make_release([asset])

    with pytest.raises(ValueError, match="Missing SHA-256"):
        resolve_expected_sha256(release, asset)


def test_download_and_verify_asset_succeeds_with_progress_and_stage(tmp_path):
    payload = b"binary-update-payload"
    digest = hashlib.sha256(payload).hexdigest()
    asset = ReleaseAsset(
        "PassGuardPrototype-windows-x64.exe",
        "https://github.com/a/b/win.exe",
        size=len(payload),
        digest=f"sha256:{digest}",
    )
    release = _make_release([asset])
    stages = []
    progress = []

    def fake_downloader(url, destination, expected_size=None, on_progress=None, cancel_event=None):
        destination.write_bytes(payload)
        if on_progress:
            on_progress(len(payload), expected_size)
        return destination

    path = download_and_verify_asset(
        release,
        asset,
        tmp_path,
        filename="PassGuardPrototype.exe.new",
        on_progress=lambda done, total: progress.append((done, total)),
        on_stage=stages.append,
        downloader=fake_downloader,
    )

    assert path == tmp_path / "PassGuardPrototype.exe.new"
    assert path.read_bytes() == payload
    assert progress == [(len(payload), len(payload))]
    assert any("Downloading" in s for s in stages)
    assert any("Verifying" in s for s in stages)


def test_download_and_verify_asset_deletes_file_on_sha256_mismatch(tmp_path):
    payload = b"tampered-bytes"
    expected_digest = "0" * 64
    asset = ReleaseAsset(
        "PassGuardPrototype-windows-x64.exe",
        "https://github.com/a/b/win.exe",
        digest=f"sha256:{expected_digest}",
    )
    release = _make_release([asset])

    def fake_downloader(url, destination, **kwargs):
        destination.write_bytes(payload)
        return destination

    with pytest.raises(ValueError, match="SHA-256 verification failed"):
        download_and_verify_asset(release, asset, tmp_path, downloader=fake_downloader)

    assert not (tmp_path / asset.name).exists()


def test_download_and_verify_asset_propagates_cancellation(tmp_path):
    digest = "c" * 64
    asset = ReleaseAsset(
        "PassGuardPrototype-windows-x64.exe",
        "https://github.com/a/b/win.exe",
        digest=f"sha256:{digest}",
    )
    release = _make_release([asset])
    cancel_event = threading.Event()
    cancel_event.set()

    def fake_downloader(url, destination, cancel_event=None, **kwargs):
        part = destination.with_suffix(destination.suffix + ".part")
        part.write_bytes(b"partial")
        if cancel_event and cancel_event.is_set():
            part.unlink()
            raise UpdateCancelledError("cancelled")
        return destination

    with pytest.raises(UpdateCancelledError):
        download_and_verify_asset(
            release,
            asset,
            tmp_path,
            cancel_event=cancel_event,
            downloader=fake_downloader,
        )

    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        ".",
        "..",
        "../evil.exe",
        "..\\evil.exe",
        "sub/evil.exe",
        "sub\\evil.exe",
        "evil.exe\x00.txt",
    ],
)
def test_download_and_verify_asset_rejects_path_traversal(tmp_path, bad_name):
    asset = ReleaseAsset(
        "PassGuardPrototype-windows-x64.exe",
        "https://github.com/a/b/win.exe",
        digest=f"sha256:{'a' * 64}",
    )
    release = _make_release([asset])

    with pytest.raises(ValueError, match="Invalid update filename"):
        download_and_verify_asset(
            release,
            asset,
            tmp_path,
            filename=bad_name,
            downloader=lambda *a, **kw: pytest.fail("downloader should not be called"),
        )


def test_build_windows_updater_script_has_safe_swap_and_restart(tmp_path):
    current_exe = tmp_path / "PassGuard%Prototype.exe"
    new_exe = tmp_path / "PassGuardPrototype.exe.new"
    backup_exe = tmp_path / "PassGuardPrototype.exe.old"

    script = build_windows_updater_script(12345, current_exe, new_exe, backup_exe)
    escaped_current = str(current_exe).replace("%", "%%")

    assert "chcp 65001 >nul" in script
    assert "12345" in script
    assert 'tasklist /FI "PID eq %PID%" /NH 2>nul | findstr /R /C:" %PID% " >nul' in script
    assert 'find "%PID%"' not in script
    assert "ping -n 2 127.0.0.1 >nul" in script
    assert "timeout /t 1" not in script
    assert "GEQ 10" in script
    assert f'set "CURRENT_EXE={escaped_current}"' in script
    assert f'set "NEW_EXE={new_exe}"' in script
    assert f'set "BACKUP_EXE={backup_exe}"' in script
    assert 'move /Y "%CURRENT_EXE%" "%BACKUP_EXE%"' in script
    assert 'move /Y "%NEW_EXE%" "%CURRENT_EXE%"' in script
    assert 'start "" "%CURRENT_EXE%"' in script
    assert 'del /F /Q "%~f0"' in script


def test_cleanup_old_executable_removes_leftovers(tmp_path):
    current_exe = tmp_path / "PassGuardPrototype.exe"
    old_exe = tmp_path / "PassGuardPrototype.exe.old"
    new_exe = tmp_path / "PassGuardPrototype.exe.new"
    current_exe.write_bytes(b"current")
    old_exe.write_bytes(b"old")
    new_exe.write_bytes(b"new")

    cleanup_old_executable(current_exe)

    assert current_exe.exists()
    assert not old_exe.exists()
    assert not new_exe.exists()


def test_fetch_validated_text_rejects_disallowed_url():
    with pytest.raises(ValueError, match="Untrusted update download host"):
        _fetch_validated_text("https://raw.githubusercontent.com/org/repo/main/SHA256SUMS.txt")


def test_fetch_validated_text_rejects_oversized_response(monkeypatch):
    class _FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def geturl(self):
            return "https://github.com/org/repo/releases/download/v1/SHA256SUMS.txt"

        def read(self, n):
            return b"x" * n

    class _FakeOpener:
        def open(self, request, timeout=15.0):
            return _FakeResponse()

    monkeypatch.setattr("src.updater.build_opener", lambda *handlers: _FakeOpener())

    with pytest.raises(ValueError, match="exceeded 10 bytes"):
        _fetch_validated_text(
            "https://github.com/org/repo/releases/download/v1/SHA256SUMS.txt",
            max_bytes=10,
        )
