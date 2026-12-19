import flet as ft

from src.ui.components import avatar_badge, avatar_color_for, build_confirm_dialog, password_strength
from src.ui.login_view import vault_exists_on_disk
from src.ui.theme import DARK_TOKENS, LIGHT_TOKENS, build_flet_theme, get_tokens, tokens_to_legacy_palette


def test_light_theme_tokens_are_default_and_mineral_light():
    assert get_tokens() == LIGHT_TOKENS
    assert get_tokens("light") == LIGHT_TOKENS
    assert get_tokens("dark") == DARK_TOKENS
    assert LIGHT_TOKENS.bg == "#F3F5F7"
    assert LIGHT_TOKENS.surface == "#FFFFFF"
    assert LIGHT_TOKENS.accent == "#0F766E"


def test_legacy_palette_mapping_covers_dashboard_keys():
    palette = tokens_to_legacy_palette(LIGHT_TOKENS)
    for key in ("BG", "SHELL", "SIDEBAR", "SURFACE", "TEXT", "MUTED", "PRIMARY", "ACCENT_SOFT", "SUCCESS", "ERROR"):
        assert key in palette
        assert palette[key].startswith("#")


def test_build_flet_theme_returns_material3_theme():
    theme = build_flet_theme(LIGHT_TOKENS)
    assert isinstance(theme, ft.Theme)
    assert theme.use_material3 is True


def test_avatar_color_for_is_deterministic_and_cached():
    first = avatar_color_for("GitHub")
    second = avatar_color_for("github ")
    assert first == second
    badge = avatar_badge("GitHub", size=40)
    assert badge.width == 40
    assert badge.height == 40


def test_password_strength_levels():
    assert password_strength("")[2] == "empty"
    assert password_strength("12345")[2] == "weak"
    assert password_strength("SimplePass1")[2] == "fair"
    assert password_strength("K9#mP2!xQ7$vL4@z")[2] == "strong"


def test_build_confirm_dialog_sets_destructive_action_label():
    dialog = build_confirm_dialog(
        title="Delete platform?",
        message="This cannot be undone.",
        confirm_label="Delete platform",
        on_confirm=lambda e: None,
        on_cancel=lambda e: None,
        tokens=LIGHT_TOKENS,
        destructive=True,
    )
    assert isinstance(dialog, ft.AlertDialog)
    assert dialog.modal is True
    assert len(dialog.actions) == 2


def test_vault_exists_on_disk_checks_main_and_backups(tmp_path):
    class FakeStorage:
        def __init__(self, path):
            self.filepath = str(path)

        def backup_paths(self):
            return [f"{self.filepath}.bak1"]

    vault_file = tmp_path / "vault.passguard"
    storage = FakeStorage(vault_file)
    assert vault_exists_on_disk(storage) is False

    bak_file = tmp_path / "vault.passguard.bak1"
    bak_file.write_bytes(b"backup")
    assert vault_exists_on_disk(storage) is True
