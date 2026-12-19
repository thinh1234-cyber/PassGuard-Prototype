"""Local non-sensitive UI preference store for PassGuard Prototype.

Stores only appearance and workflow defaults (`theme_mode`, `accent`,
`default_sort`, `idle_lock_seconds`, `clipboard_clear_seconds`).
Never stores master passwords, PINs, or vault contents.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path

from src.ui.theme import DEFAULT_ACCENT, normalize_accent, normalize_theme_mode


SETTINGS_FILENAME = "settings.json"
_VALID_SORTS = {"title_asc", "title_desc", "accounts_desc", "weakest_first", "updated_desc"}
_VALID_IDLE = {0, 60, 300, 900}
_VALID_CLIPBOARD = {15, 30, 60}


@dataclass
class AppSettings:
    theme_mode: str = "light"  # "light" | "dark" | "system"
    accent: str = DEFAULT_ACCENT  # "teal" | "cobalt" | "sage" | "indigo"
    default_sort: str = "title_asc"
    idle_lock_seconds: int = 300
    clipboard_clear_seconds: int = 15


def default_settings_path(vault_filepath: str | os.PathLike[str]) -> Path:
    return Path(vault_filepath).with_name(SETTINGS_FILENAME)


class SettingsStore:
    def __init__(self, vault_filepath: str | os.PathLike[str]):
        self.filepath = default_settings_path(vault_filepath)

    def load(self) -> AppSettings:
        if not self.filepath.exists():
            return AppSettings()
        try:
            raw = json.loads(self.filepath.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppSettings()
        except Exception:
            return AppSettings()

        theme_mode = normalize_theme_mode(raw.get("theme_mode"))
        accent = normalize_accent(raw.get("accent"))

        default_sort = str(raw.get("default_sort") or "title_asc").strip().lower()
        if default_sort not in _VALID_SORTS:
            default_sort = "title_asc"

        try:
            idle_lock = int(raw.get("idle_lock_seconds", 300))
        except (TypeError, ValueError):
            idle_lock = 300
        if idle_lock not in _VALID_IDLE:
            idle_lock = 300

        try:
            clipboard_clear = int(raw.get("clipboard_clear_seconds", 15))
        except (TypeError, ValueError):
            clipboard_clear = 15
        if clipboard_clear not in _VALID_CLIPBOARD:
            clipboard_clear = 15

        return AppSettings(
            theme_mode=theme_mode,
            accent=accent,
            default_sort=default_sort,
            idle_lock_seconds=idle_lock,
            clipboard_clear_seconds=clipboard_clear,
        )

    def save(self, settings: AppSettings) -> None:
        self.filepath.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.filepath.with_name(f"{self.filepath.name}.tmp")
        tmp_path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
        os.replace(tmp_path, self.filepath)
