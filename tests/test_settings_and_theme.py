"""Tests for local UI settings persistence and Light/Dark accent presets."""

from __future__ import annotations

from src.settings_store import AppSettings, SettingsStore
from src.ui.theme import ACCENT_PRESETS, get_tokens, resolve_effective_mode


def test_settings_store_roundtrip_and_fallback(tmp_path):
    vault_path = tmp_path / "vault.passguard"
    store = SettingsStore(vault_path)

    # Defaults when file does not exist
    initial = store.load()
    assert initial == AppSettings()

    # Save valid preferences
    custom = AppSettings(
        theme_mode="system",
        accent="cobalt",
        default_sort="updated_desc",
        idle_lock_seconds=60,
        clipboard_clear_seconds=30,
    )
    store.save(custom)
    assert store.load() == custom

    # Corrupted JSON falls back cleanly
    store.filepath.write_text("{broken json", encoding="utf-8")
    assert store.load() == AppSettings()


def test_accent_presets_have_distinct_light_and_dark_values():
    assert set(ACCENT_PRESETS.keys()) >= {"teal", "cobalt", "sage", "indigo"}
    for accent_key in ACCENT_PRESETS:
        light = get_tokens("light", accent_key)
        dark = get_tokens("dark", accent_key)
        assert light.accent != dark.accent
        assert light.accent_soft != dark.accent_soft


def test_resolve_effective_mode():
    assert resolve_effective_mode("light", "dark") == "light"
    assert resolve_effective_mode("dark", "light") == "dark"
    assert resolve_effective_mode("system", "dark") == "dark"
    assert resolve_effective_mode("system", "light") == "light"
    assert resolve_effective_mode("system", None) == "light"
