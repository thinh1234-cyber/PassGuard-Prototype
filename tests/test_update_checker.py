import hashlib
import tomllib
from pathlib import Path

import pytest

from src.update_checker import (
    check_for_update,
    check_for_update_auto,
    check_for_update_from_github_api,
    compare_versions,
    fetch_json,
    fetch_text,
    git_remote_url,
    github_latest_release_api_url,
    github_release_api_url,
    github_releases_api_url,
    github_releases_url,
    latest_version_tag_from_git_refs,
    parse_git_tag_refs,
    is_newer_version,
    normalize_sha256,
    parse_github_release,
    parse_sha256sums,
    parse_version,
    sha256_file,
    verify_file_sha256,
)
from src.version import APP_METADATA, APP_VERSION


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_app_version_metadata_is_defined():
    assert APP_VERSION == "3.9.1"
    assert APP_METADATA["name"] == "PassGuard Prototype"
    assert APP_METADATA["repository"] == "thinh1234-cyber/PassGuard-Prototype"
    assert APP_METADATA["git_remote_url"] == "https://github.com/thinh1234-cyber/PassGuard-Prototype.git"


def test_android_build_metadata_matches_application_version():
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as project_file:
        project = tomllib.load(project_file)

    assert project["project"]["version"] == APP_VERSION
    assert project["project"]["requires-python"] == ">=3.12,<3.13"


def test_github_actions_android_workflow_builds_and_uploads_apk():
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "build-android.yml").read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "flet build apk" in workflow
    assert "--arch ${{ inputs.architecture }}" in workflow
    assert "actions/upload-artifact@v4" in workflow


def test_runtime_is_native_only_without_web_or_termux_dependencies():
    main_source = (PROJECT_ROOT / "main.py").read_text(encoding="utf-8")
    dashboard_source = (PROJECT_ROOT / "src" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    runtime_requirements = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
    development_requirements = (PROJECT_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")

    assert "--web" not in main_source
    assert "127.0.0.1" not in main_source
    assert "page.web" not in dashboard_source
    assert "flet-web" not in development_requirements
    assert "pydantic-core" not in runtime_requirements
    assert "argon2-cffi-bindings" not in runtime_requirements


def test_parse_version_normalizes_v_prefix_and_missing_patch():
    assert parse_version("v3.1").normalized == "3.1.0"
    assert parse_version("3.1.4+build.7").normalized == "3.1.4"
    assert parse_version("3.1.4-beta.2").normalized == "3.1.4-beta.2"


@pytest.mark.parametrize(
    ("left", "right", "expected"),
    [
        ("3.0.1", "3.0.0", 1),
        ("3.0.0", "3.0.0", 0),
        ("2.9.9", "3.0.0", -1),
        ("3.0.0-beta.1", "3.0.0", -1),
        ("3.0.0", "3.0.0-rc.1", 1),
        ("3.0.0-beta.2", "3.0.0-beta.10", -1),
        ("3.0.0-beta.10", "3.0.0-beta.2", 1),
    ],
)
def test_compare_versions(left, right, expected):
    assert compare_versions(left, right) == expected


def test_github_actions_release_workflow_builds_and_publishes_release():
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")

    assert 'tags:' in workflow
    assert '"v*"' in workflow
    assert "build-windows:" in workflow
    assert "build-android:" in workflow
    assert "pip install pyinstaller" in workflow
    assert "REQUEST_INSTALL_PACKAGES=true" in workflow
    assert "SHA256SUMS.txt" in workflow
    assert "gh release create" in workflow


def test_android_installer_extension_and_jni_override_configured():
    with (PROJECT_ROOT / "pyproject.toml").open("rb") as project_file:
        project = tomllib.load(project_file)

    assert project["tool"]["flet"]["android"]["dependencies"] == ["passguard-apk-installer"]
    assert project["tool"]["flet"]["android"]["dev_packages"]["passguard-apk-installer"] == "extensions/passguard_apk_installer"
    overrides = project["tool"]["flet"]["flutter"]["pubspec"]["dependency_overrides"]
    assert overrides["jni"] == "1.3.0"
    assert overrides["jni_flutter"] == "1.1.1"

    ext_root = PROJECT_ROOT / "extensions" / "passguard_apk_installer" / "src" / "flutter" / "passguard_apk_installer"
    kotlin_dir = ext_root / "android" / "src" / "main" / "kotlin" / "com" / "thinh1234" / "passguard_apk_installer"
    manifest = (ext_root / "android" / "src" / "main" / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert (ext_root / "pubspec.yaml").exists()
    assert (kotlin_dir / "PassguardApkInstallerPlugin.kt").exists()
    assert (kotlin_dir / "PassguardApkFileProvider.kt").exists()
    assert 'android:name="com.thinh1234.passguard_apk_installer.PassguardApkFileProvider"' in manifest
    assert 'android:name="androidx.core.content.FileProvider"' not in manifest


def test_is_newer_version_uses_current_version_default():
    assert is_newer_version("3.9.2") is True
    assert is_newer_version("3.9.1") is False


def test_github_release_urls_use_project_repository():
    assert github_releases_url() == "https://github.com/thinh1234-cyber/PassGuard-Prototype/releases"
    assert git_remote_url() == "https://github.com/thinh1234-cyber/PassGuard-Prototype.git"
    assert github_releases_api_url() == "https://api.github.com/repos/thinh1234-cyber/PassGuard-Prototype/releases"
    assert github_latest_release_api_url() == "https://api.github.com/repos/thinh1234-cyber/PassGuard-Prototype/releases/latest"
    assert github_release_api_url("v3.0.1") == "https://api.github.com/repos/thinh1234-cyber/PassGuard-Prototype/releases/tags/v3.0.1"


def test_parse_github_release_metadata_and_asset_digest():
    digest = "a" * 64
    release = parse_github_release(
        {
            "tag_name": "v3.0.1",
            "name": "PassGuard Prototype 3.0.1",
            "html_url": "https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/tag/v3.0.1",
            "published_at": "2026-06-24T00:00:00Z",
            "prerelease": False,
            "draft": False,
            "assets": [
                {
                    "name": "PassGuardPrototype.exe",
                    "browser_download_url": "https://example.invalid/PassGuardPrototype.exe",
                    "size": 123,
                    "digest": f"sha256:{digest}",
                }
            ],
        }
    )

    assert release.version.normalized == "3.0.1"
    assert release.assets[0].sha256 == digest
    assert release.assets[0].size == 123


def test_check_for_update_auto_prefers_github_api():
    def fake_fetcher(url):
        return {"tag_name": "v3.1.0", "html_url": "https://github.com/thinh1234-cyber/PassGuard-Prototype/releases/tag/v3.1.0"}

    def failing_runner(*args, **kwargs):
        raise AssertionError("git fallback should not run when GitHub API succeeds")

    result = check_for_update_auto(current_version="3.0.1", fetcher=fake_fetcher, runner=failing_runner)

    assert result.source == "github-api"
    assert result.update_available is True
    assert result.latest_release.version.normalized == "3.1.0"


def test_check_for_update_auto_falls_back_to_git_when_api_fails():
    class Result:
        stdout = "abc123\trefs/tags/v3.0.5\n"

    def failing_fetcher(url):
        raise RuntimeError("rate limited")

    def fake_runner(args, **kwargs):
        return Result()

    result = check_for_update_auto(current_version="3.0.1", fetcher=failing_fetcher, runner=fake_runner)

    assert result.source == "git-tags"
    assert result.update_available is True
    assert result.latest_release.version.normalized == "3.0.5"
    assert result.fallback_reason == "rate limited"


def test_check_for_update_from_github_api_uses_injected_fetcher_without_network():
    requested_urls = []

    def fake_fetcher(url):
        requested_urls.append(url)
        return {"tag_name": "v3.0.1", "html_url": "https://example.invalid/release"}

    result = check_for_update_from_github_api(current_version="3.0.0", fetcher=fake_fetcher)

    assert result.update_available is True
    assert result.latest_release.version.normalized == "3.0.1"
    assert requested_urls == [github_latest_release_api_url()]


def test_parse_git_tag_refs_extracts_tags():
    output = """
    abc123\trefs/tags/v2.9.0
    def456\trefs/tags/v3.0.0
    bad\trefs/heads/main
    """

    assert parse_git_tag_refs(output) == ["v2.9.0", "v3.0.0"]


def test_latest_version_tag_from_git_refs_ignores_invalid_and_prerelease_by_default():
    output = """
    abc123\trefs/tags/not-a-version
    def456\trefs/tags/v3.0.1-beta.1
    feed00\trefs/tags/v3.0.0
    cafe00\trefs/tags/v3.0.2
    """

    assert latest_version_tag_from_git_refs(output) == "v3.0.2"
    assert latest_version_tag_from_git_refs(output, include_prerelease=True) == "v3.0.2"


def test_check_for_update_uses_git_ls_remote_runner_without_github_api():
    calls = []

    class Result:
        stdout = "abc123\trefs/tags/v3.0.1\n"

    def fake_runner(args, **kwargs):
        calls.append((args, kwargs))
        return Result()

    result = check_for_update(current_version="3.0.0", runner=fake_runner)

    assert result.update_available is True
    assert result.latest_release.tag_name == "v3.0.1"
    assert result.latest_release.version.normalized == "3.0.1"
    assert calls[0][0] == ["git", "ls-remote", "--tags", "--refs", "https://github.com/thinh1234-cyber/PassGuard-Prototype.git"]
    assert calls[0][1]["check"] is True


def test_check_for_update_falls_back_to_remote_head_when_repo_has_no_tags():
    remote = "a" * 40
    local = "b" * 40

    class Result:
        def __init__(self, stdout):
            self.stdout = stdout

    def fake_runner(args, **kwargs):
        if args[:4] == ["git", "ls-remote", "--tags", "--refs"]:
            return Result("")
        if args == ["git", "ls-remote", "https://github.com/thinh1234-cyber/PassGuard-Prototype.git", "HEAD"]:
            return Result(f"{remote}\tHEAD\n")
        if args == ["git", "rev-parse", "HEAD"]:
            return Result(f"{local}\n")
        raise AssertionError(args)

    result = check_for_update(current_version="3.0.0", runner=fake_runner)

    assert result.source == "git-head"
    assert result.update_available is True
    assert result.remote_commit == remote
    assert result.local_commit == local
    assert result.latest_release.tag_name == "HEAD " + remote[:12]


def test_sha256_file_and_verify(tmp_path):
    file_path = tmp_path / "artifact.bin"
    payload = b"passguard release artifact"
    file_path.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()

    assert sha256_file(file_path) == expected
    assert verify_file_sha256(file_path, expected) is True
    assert verify_file_sha256(file_path, "sha256:" + expected) is True


def test_parse_sha256sums_supports_gnu_and_bsd_formats():
    first_digest = "1" * 64
    second_digest = "ABCDEF" * 10 + "ABCD"
    checksums = parse_sha256sums(
        f"""
        # release checksums
        {first_digest}  PassGuardPrototype.exe
        SHA256 (PassGuardPrototype.zip) = {second_digest}
        """
    )

    assert checksums == {
        "PassGuardPrototype.exe": first_digest,
        "PassGuardPrototype.zip": second_digest.lower(),
    }


def test_parse_sha256sums_rejects_invalid_lines():
    with pytest.raises(ValueError, match="Invalid SHA256SUMS line"):
        parse_sha256sums("not-a-checksum  PassGuardPrototype.exe")


def test_normalize_sha256_rejects_invalid_digest():
    with pytest.raises(ValueError, match="Invalid SHA256 digest"):
        normalize_sha256("abc")


def test_fetch_text_and_json_reject_non_https_urls():
    with pytest.raises(ValueError, match="Only https URLs are allowed"):
        fetch_text("http://example.invalid/file.txt")
    with pytest.raises(ValueError, match="Only https URLs are allowed"):
        fetch_json("http://example.invalid/data.json")


def test_fetch_text_and_json_reject_oversized_response(monkeypatch):
    class FakeHeaders:
        def get_content_charset(self, default="utf-8"):
            return "utf-8"

    class FakeResponse:
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def geturl(self):
            return "https://example.invalid/file.txt"

        def read(self, size=-1):
            return b"0123456789"[:size]

    class FakeOpener:
        def open(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("src.update_checker.build_opener", lambda *args, **kwargs: FakeOpener())

    with pytest.raises(ValueError, match="maximum allowed size"):
        fetch_text("https://example.invalid/file.txt", max_bytes=5)
    with pytest.raises(ValueError, match="maximum allowed size"):
        fetch_json("https://example.invalid/data.json", max_bytes=5)


def test_fetch_text_falls_back_to_utf8_on_unknown_charset(monkeypatch):
    class FakeHeaders:
        def get_content_charset(self, default="utf-8"):
            return "definitely-not-a-charset"

    class FakeResponse:
        headers = FakeHeaders()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def geturl(self):
            return "https://example.invalid/file.txt"

        def read(self, size=-1):
            return b"hello"

    class FakeOpener:
        def open(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("src.update_checker.build_opener", lambda *args, **kwargs: FakeOpener())

    assert fetch_text("https://example.invalid/file.txt") == "hello"


def test_https_only_redirect_handler_rejects_downgrade():
    from src.update_checker import _HttpsOnlyRedirectHandler

    handler = _HttpsOnlyRedirectHandler()
    with pytest.raises(ValueError, match="Only https redirect URLs are allowed"):
        handler.redirect_request(None, None, 302, "Found", {}, "http://example.invalid/downgrade")
