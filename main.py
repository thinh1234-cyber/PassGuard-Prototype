import os
import threading

import flet as ft

from src.lan_transfer import parse_pairing_uri
from src.pin_store import PinStore
from src.settings_store import AppSettings, SettingsStore
from src.storage import VaultStorage
from src.ui.dashboard import Dashboard
from src.ui.login_view import build_login_view
from src.ui.theme import (
    build_flet_theme,
    get_tokens,
    resolve_effective_mode,
)
from src.updater import cleanup_old_executable
from src.vault_merge import merge_vaults

COLORS = getattr(ft, "Colors", None) or getattr(ft, "colors")


def run_flet(target, **kwargs):
    if hasattr(ft, "run"):
        return ft.run(target, **kwargs)
    return ft.app(target=target, **kwargs)


def is_android_page(page: ft.Page) -> bool:
    return "android" in str(getattr(page, "platform", "")).lower()


def _extract_lan_pairing_uri(route_value: str) -> str | None:
    """Normalize a full or Flet-stripped LAN pairing route and validate it."""
    text = (route_value or "").strip() if isinstance(route_value, str) else str(route_value or "").strip()
    if not text:
        return None
    lower = text.lower()
    if lower.startswith("passguard://lan"):
        candidate = text
    elif lower.startswith(("/lan?", "/lan/?")):
        candidate = f"passguard://lan?{text.split('?', 1)[1]}"
    elif text.startswith("/?"):
        candidate = f"passguard://lan?{text.split('?', 1)[1]}"
    else:
        return None
    if parse_pairing_uri(candidate) is None:
        return None
    return candidate


def main(page: ft.Page):
    try:
        cleanup_old_executable()
    except Exception:
        pass

    storage = VaultStorage()
    pin_store = PinStore(storage.filepath)
    settings_store = SettingsStore(storage.filepath)
    app_settings: AppSettings = settings_store.load()

    def _effective_mode() -> str:
        return resolve_effective_mode(
            app_settings.theme_mode,
            getattr(page, "platform_brightness", None),
        )

    def _apply_page_theme() -> None:
        eff = _effective_mode()
        active_tokens = get_tokens(eff, app_settings.accent)
        page.theme = build_flet_theme(get_tokens("light", app_settings.accent))
        page.dark_theme = build_flet_theme(get_tokens("dark", app_settings.accent))
        if app_settings.theme_mode == "system":
            page.theme_mode = ft.ThemeMode.SYSTEM
        elif eff == "dark":
            page.theme_mode = ft.ThemeMode.DARK
        else:
            page.theme_mode = ft.ThemeMode.LIGHT
        page.bgcolor = active_tokens.bg

    page.title = "PassGuard Prototype"
    page.padding = 0
    page.spacing = 0
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
    _apply_page_theme()

    current_password = [None]
    pending_lan_uri = [None]
    active_dashboard = [None]

    def handle_route_change(event=None):
        route_val = getattr(event, "route", None) if event is not None else None
        if not route_val:
            route_val = getattr(page, "route", "") or ""
        uri = _extract_lan_pairing_uri(route_val)
        if not uri:
            return
        dash = active_dashboard[0]
        if dash is not None and current_password[0]:
            open_fn = getattr(dash, "open_lan_transfer", None)
            if callable(open_fn):
                open_fn(initial_uri=uri)
        else:
            pending_lan_uri[0] = uri

    page.on_route_change = handle_route_change

    def show_login():
        active_dashboard[0] = None
        _apply_page_theme()
        tokens = get_tokens(_effective_mode(), app_settings.accent)

        def on_unlocked(vault, password):
            current_password[0] = password
            show_dashboard(vault)

        build_login_view(page, storage, on_unlocked, tokens=tokens, pin_store=pin_store)

    def show_dashboard(vault):
        active_vault = [vault]
        page.controls.clear()
        page.vertical_alignment = ft.MainAxisAlignment.START
        page.horizontal_alignment = ft.CrossAxisAlignment.START

        def on_save(updated_vault):
            active_vault[0] = updated_vault
            if current_password[0]:
                storage.save(updated_vault, current_password[0])

        def on_lock():
            current_password[0] = None
            show_login()

        def on_change_password(current_password_attempt, new_password, updated_vault):
            if current_password_attempt != current_password[0]:
                raise ValueError("Current password is incorrect.")
            if active_vault[0]:
                storage.change_password(updated_vault, current_password[0], new_password)
                active_vault[0] = updated_vault
                current_password[0] = new_password
                pin_store.clear()

        def on_import_vault(import_path, import_password, merge=False, use_current_password=False):
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            effective_password = current_password[0] if use_current_password else import_password
            if merge:
                incoming = storage.validate_import_file(import_path, effective_password)
                merged, stats = merge_vaults(active_vault[0], incoming)
                storage.save(merged, current_password[0], keep_backups=True)
                active_vault[0] = merged
                return merged, stats
            imported_vault = storage.import_vault(import_path, effective_password, current_password[0])
            active_vault[0] = imported_vault
            return imported_vault

        def on_import_vault_payload(import_payload, import_password, merge=False, use_current_password=False):
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            effective_password = current_password[0] if use_current_password else import_password
            if merge:
                incoming = storage.validate_import_payload(import_payload, effective_password)
                merged, stats = merge_vaults(active_vault[0], incoming)
                storage.save(merged, current_password[0], keep_backups=True)
                active_vault[0] = merged
                return merged, stats
            imported_vault = storage.import_vault_payload(import_payload, effective_password, current_password[0])
            active_vault[0] = imported_vault
            return imported_vault

        def try_auto_decrypt_import(import_path=None, import_payload=None):
            pw = current_password[0]
            if not pw:
                return None
            try:
                if import_payload is not None:
                    incoming = storage.validate_import_payload(import_payload, pw)
                elif import_path:
                    incoming = storage.validate_import_file(import_path, pw)
                else:
                    return None
                _, stats = merge_vaults(active_vault[0], incoming)
                return incoming, stats
            except Exception:
                return None

        def on_verify_backups():
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            return storage.verify_backups(current_password[0])

        def on_shutdown():
            current_password[0] = None
            if is_android_page(page):
                show_login()
                return

            tokens = get_tokens(_effective_mode(), app_settings.accent)
            page.controls.clear()
            page.bgcolor = tokens.bg
            page.add(ft.Text("PassGuard Prototype has shut down.", color=tokens.accent))
            page.update()

            window = getattr(page, "window", None)
            if window:
                close_window = getattr(window, "destroy", None) or getattr(window, "close", None)
                if close_window:
                    close_window()
                    return

            threading.Timer(0.2, lambda: os._exit(0)).start()

        def on_save_pin(new_pin: str):
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            pin_store.save_pin(new_pin, current_password[0])

        def on_remove_pin():
            pin_store.clear()

        def on_preferences_change(**changes):
            for key, value in changes.items():
                if hasattr(app_settings, key):
                    setattr(app_settings, key, value)
            try:
                settings_store.save(app_settings)
            except Exception:
                pass

        def remember_lan_host(host: str, name: str = ""):
            app_settings.last_lan_host = (host or "").strip()[:64] if isinstance(host, str) else ""
            app_settings.last_lan_name = (name or "").strip()[:32] if isinstance(name, str) else ""
            try:
                settings_store.save(app_settings)
            except Exception:
                pass

        dashboard = Dashboard(
            vault,
            storage.filepath,
            on_save,
            on_lock,
            on_change_password,
            on_import_vault,
            on_import_vault_payload,
            on_verify_backups,
            on_shutdown,
            initial_theme=_effective_mode(),
            initial_theme_mode=app_settings.theme_mode,
            initial_accent=app_settings.accent,
            initial_sort_mode=app_settings.default_sort,
            initial_idle_lock_seconds=app_settings.idle_lock_seconds,
            initial_clipboard_clear_seconds=app_settings.clipboard_clear_seconds,
            on_theme_change=lambda mode: on_preferences_change(theme_mode=mode),
            on_preferences_change=on_preferences_change,
            pin_store=pin_store,
            on_save_pin=on_save_pin,
            on_remove_pin=on_remove_pin,
            initial_last_lan_host=app_settings.last_lan_host,
            initial_last_lan_name=app_settings.last_lan_name,
            on_remember_lan_host=remember_lan_host,
            on_try_auto_decrypt_import=try_auto_decrypt_import,
        )
        active_dashboard[0] = dashboard
        page.add(dashboard)

        if pending_lan_uri[0]:
            uri = pending_lan_uri[0]
            pending_lan_uri[0] = None
            open_fn = getattr(dashboard, "open_lan_transfer", None)
            if callable(open_fn):
                open_fn(initial_uri=uri)

    show_login()
    handle_route_change()


if __name__ == "__main__":
    run_flet(main, assets_dir="assets")
