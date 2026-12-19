import os
import threading

import flet as ft

from src.pin_store import PinStore
from src.storage import VaultStorage
from src.ui.dashboard import Dashboard
from src.ui.login_view import build_login_view
from src.ui.theme import DARK_TOKENS, LIGHT_TOKENS, build_flet_theme, get_tokens
from src.updater import cleanup_old_executable

COLORS = getattr(ft, "Colors", None) or getattr(ft, "colors")


def run_flet(target, **kwargs):
    if hasattr(ft, "run"):
        return ft.run(target, **kwargs)
    return ft.app(target=target, **kwargs)


def is_android_page(page: ft.Page) -> bool:
    return "android" in str(getattr(page, "platform", "")).lower()


def main(page: ft.Page):
    try:
        cleanup_old_executable()
    except Exception:
        pass

    page.title = "PassGuard Prototype"
    page.theme = build_flet_theme(LIGHT_TOKENS)
    page.dark_theme = build_flet_theme(DARK_TOKENS)
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = LIGHT_TOKENS.bg
    page.padding = 0
    page.spacing = 0
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    storage = VaultStorage()
    pin_store = PinStore(storage.filepath)
    current_password = [None]
    current_theme = ["light"]

    def show_login():
        tokens = get_tokens(current_theme[0])
        page.theme_mode = ft.ThemeMode.DARK if current_theme[0] == "dark" else ft.ThemeMode.LIGHT
        page.bgcolor = tokens.bg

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

        def on_import_vault(import_path, import_password):
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            imported_vault = storage.import_vault(import_path, import_password, current_password[0])
            active_vault[0] = imported_vault
            return imported_vault

        def on_import_vault_payload(import_payload, import_password):
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            imported_vault = storage.import_vault_payload(import_payload, import_password, current_password[0])
            active_vault[0] = imported_vault
            return imported_vault

        def on_verify_backups():
            if not current_password[0]:
                raise ValueError("Current vault session is locked.")
            return storage.verify_backups(current_password[0])

        def on_shutdown():
            current_password[0] = None
            if is_android_page(page):
                show_login()
                return

            tokens = get_tokens(current_theme[0])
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
            initial_theme=current_theme[0],
            on_theme_change=lambda mode: current_theme.__setitem__(0, mode),
        )
        page.add(dashboard)

    show_login()


if __name__ == "__main__":
    run_flet(main, assets_dir="assets")
