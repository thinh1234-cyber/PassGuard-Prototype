import asyncio
from datetime import datetime, timezone
import hashlib
import inspect
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading

import flet as ft

from src.models import Account, Entry, Vault, VaultGroup
from src.passwords import generate_password
from src.ui.components import avatar_badge, build_confirm_dialog, group_glyph_badge
from src.ui.entry_view import (
    SORT_OPTIONS,
    UNGROUPED_FILTER,
    build_entry_detail_view,
    count_vault_health,
    filter_and_sort_entries,
    find_reused_passwords,
    sort_label,
)
from src.ui.generator_dialog import build_generator_content, open_generator_dialog
from src.ui.group_dialog import open_group_editor_dialog, open_manage_groups_dialog
from src.ui.lan_transfer_dialog import open_lan_transfer_dialog
from src.ui.settings_view import (
    build_settings_view as render_settings_view,
    open_change_password_dialog,
    open_pin_setup_dialog,
    open_trash_dialog,
    open_vault_health_dialog,
)
from src.ui.theme import (
    COLORS,
    DEFAULT_ACCENT,
    ICONS,
    LIGHT_TOKENS,
    MONO_FONT,
    build_flet_theme,
    get_tokens,
    normalize_accent,
    normalize_theme_mode,
    outlined_button_style,
    primary_button_style,
    resolve_effective_mode,
    smooth_anim,
    tokens_to_legacy_palette,
)
from src.update_checker import check_for_update_auto, github_releases_url
from src.updater import (
    UpdateCancelledError,
    download_and_verify_asset,
    is_frozen_windows_exe,
    launch_windows_self_update,
    select_release_asset,
)
from src.version import APP_VERSION


BG = SURFACE = SURFACE_LOW = SURFACE_HIGH = SURFACE_HIGHEST = TEXT = MUTED = OUTLINE = PRIMARY = PRIMARY_CONTAINER = ON_PRIMARY = SUCCESS = ERROR = "#000000"
SHELL = SIDEBAR = BORDER = WARNING_BG = WARNING_BORDER = ACCENT_SOFT = "#000000"


def apply_palette(mode="light", accent=DEFAULT_ACCENT):
    tokens = get_tokens(mode, accent)
    globals().update(tokens_to_legacy_palette(tokens))


apply_palette("light")


def padding_symmetric(horizontal=0, vertical=0):
    return ft.Padding(horizontal, vertical, horizontal, vertical)


def padding_only(**kwargs):
    left = kwargs.get("left", 0)
    top = kwargs.get("top", 0)
    right = kwargs.get("right", 0)
    bottom = kwargs.get("bottom", 0)
    return ft.Padding(left, top, right, bottom)


def margin_only(**kwargs):
    left = kwargs.get("left", 0)
    top = kwargs.get("top", 0)
    right = kwargs.get("right", 0)
    bottom = kwargs.get("bottom", 0)
    return ft.Margin(left, top, right, bottom)


def border_all(width=1, color=OUTLINE):
    if hasattr(ft, "Border") and hasattr(ft, "BorderSide"):
        side = ft.BorderSide(width, color)
        return ft.Border(top=side, right=side, bottom=side, left=side)
    return ft.border.all(width, color)


def _is_mounted(control) -> bool:
    """Return True if a Flet control is currently attached to a page."""
    try:
        return control is not None and control.page is not None
    except Exception:
        return False


def _responsive_dialog_width(page, desktop_width: int) -> int:
    """Clamp dialog width so it fits narrow mobile viewports (e.g. 360dp)."""
    raw_width = getattr(page, "width", None) if page is not None else None
    if isinstance(raw_width, (int, float)) and raw_width > 0:
        return min(desktop_width, max(248, int(raw_width) - 80))
    return desktop_width


def border_only(**kwargs):
    if hasattr(ft, "Border"):
        return ft.Border(
            top=kwargs.get("top"),
            right=kwargs.get("right"),
            bottom=kwargs.get("bottom"),
            left=kwargs.get("left"),
        )
    return ft.border.only(**kwargs)


def alignment_center():
    if hasattr(ft, "Alignment") and hasattr(ft.Alignment, "CENTER"):
        return ft.Alignment.CENTER
    return ft.alignment.center


def flet_button(content, **kwargs):
    if hasattr(ft, "Button"):
        return ft.Button(content=content, **kwargs)
    return ft.ElevatedButton(content, **kwargs)


def file_type_custom():
    picker_type = getattr(ft, "FilePickerFileType", None)
    return picker_type.CUSTOM if picker_type else None


def icon_or(name, fallback):
    return getattr(ICONS, name, fallback)


def default_export_dir():
    candidates = [
        os.environ.get("LUUPASS_EXPORT_DIR"),
        os.path.expanduser("~/Downloads"),
    ]
    for path in candidates:
        if path and os.path.isdir(path):
            return path

    return os.path.expanduser("~/Downloads")


class Dashboard(ft.Container):
    def __init__(
        self,
        vault: Vault,
        vault_filepath,
        on_save,
        on_lock,
        on_change_password,
        on_import_vault,
        on_import_vault_payload=None,
        on_verify_backups=None,
        on_shutdown=None,
        initial_theme="light",
        initial_theme_mode=None,
        initial_accent=DEFAULT_ACCENT,
        initial_sort_mode="title_asc",
        initial_idle_lock_seconds=None,
        initial_clipboard_clear_seconds=15,
        on_theme_change=None,
        on_preferences_change=None,
        pin_store=None,
        on_save_pin=None,
        on_remove_pin=None,
        initial_last_lan_host: str = "",
        initial_last_lan_name: str = "",
        on_remember_lan_host=None,
        on_try_auto_decrypt_import=None,
    ):
        self.ui_theme_mode = normalize_theme_mode(initial_theme_mode or initial_theme)
        self.ui_accent = normalize_accent(initial_accent)
        self.ui_theme = initial_theme if initial_theme in ("light", "dark") else "light"
        self.on_theme_change = on_theme_change
        self.on_preferences_change = on_preferences_change
        self.pin_store = pin_store
        self.on_save_pin = on_save_pin
        self.on_remove_pin = on_remove_pin
        self.last_lan_host = initial_last_lan_host or ""
        self.last_lan_name = initial_last_lan_name or ""
        self.on_remember_lan_host = on_remember_lan_host
        self.on_try_auto_decrypt_import = on_try_auto_decrypt_import
        self.tokens = get_tokens(self.ui_theme, self.ui_accent)
        apply_palette(self.ui_theme, self.ui_accent)
        super().__init__(expand=True, bgcolor=BG)
        self.vault = vault
        self.vault_filepath = vault_filepath
        self.on_save = on_save
        self.on_lock = on_lock
        self.on_change_password = on_change_password
        self.on_import_vault = on_import_vault
        self.on_import_vault_payload = on_import_vault_payload
        self.on_verify_backups = on_verify_backups
        self.on_shutdown = on_shutdown

        self.selected_entry = None
        self.selected_entry_snapshot = None
        self.selected_entry_is_new = False
        self.show_settings = False
        self.show_generator = False
        self.edit_mode = False
        self.filter_mode = "all"
        self.selected_group_id = ""
        self.group_sections = False
        self.sort_mode = initial_sort_mode or "title_asc"
        self.search_query = ""
        self.pending_import_path = None
        self.pending_import_payload = None
        self.export_dir = default_export_dir()
        self.export_path_field = None
        self.clipboard_clear_timer = None
        self.idle_lock_timer = None
        self.search_timer = None
        self.is_mobile = False
        self.is_dirty = False
        self.is_busy = False
        self.busy_message = ""
        default_idle = int(os.environ.get("LUUPASS_IDLE_LOCK_SECONDS", "300"))
        self.idle_lock_seconds = int(initial_idle_lock_seconds) if initial_idle_lock_seconds is not None else default_idle
        self.clipboard_clear_seconds = int(initial_clipboard_clear_seconds or 15)
        self._layout_initialized = False
        self._entry_list_view = None
        self._entry_list_column = None
        self._group_chip_row = None
        self._list_scroll_offset = 0.0
        self._group_chip_scroll_offset = 0.0
        self._search_input = None
        self._dirty_badge_control = None

        self.export_picker = self.create_file_picker(self.export_result)
        self.export_folder_picker = self.create_file_picker(self.export_folder_result)
        self.import_picker = self.create_file_picker(self.import_result)

        self.content = ft.Container(expand=True, bgcolor=BG)

    def did_mount(self):
        page = self.get_page()
        if not page:
            return
        if self.uses_legacy_file_picker():
            page.overlay.extend([self.export_picker, self.export_folder_picker, self.import_picker])
        page.on_resize = self.handle_resize
        page.on_keyboard_event = self.handle_keyboard_shortcut
        page.padding = 0
        page.spacing = 0
        page.bgcolor = BG
        self.reset_idle_lock_timer()
        self.handle_resize(force=True)

    def will_unmount(self):
        page = self.get_page()
        if page is not None:
            try:
                # Only clear our own handler; login_view may already have mounted a new one on lock.
                if getattr(page, "on_keyboard_event", None) == self.handle_keyboard_shortcut:
                    page.on_keyboard_event = None
            except Exception:
                pass
        self.clear_clipboard_now()
        self.cancel_timers()

    def handle_keyboard_shortcut(self, e):
        if self.is_mobile:
            return
        key = str(getattr(e, "key", "") or "").lower()
        ctrl = bool(getattr(e, "ctrl", False))
        if ctrl and key == "f":
            if _is_mounted(self._search_input):
                try:
                    self._search_input.focus()
                except Exception:
                    pass
        elif ctrl and key == "n":
            self.add_new_entry(e)
        elif ctrl and key == "s":
            if self.selected_entry and self.edit_mode:
                self.save_current_entry(e)
        elif ctrl and key == "l":
            self.request_lock(e)
        elif key == "escape" and self.edit_mode and self.selected_entry:
            self.cancel_entry_edit()

    def get_page(self):
        try:
            return self.page
        except RuntimeError:
            return None

    def create_file_picker(self, handler):
        picker = ft.FilePicker()
        try:
            picker.on_result = handler
        except Exception:
            pass
        return picker

    async def maybe_await(self, value):
        if inspect.isawaitable(value):
            return await value
        return value

    def uses_legacy_file_picker(self):
        return not inspect.iscoroutinefunction(self.import_picker.pick_files)

    def is_android(self):
        page = self.get_page()
        return "android" in str(getattr(page, "platform", "")).lower()

    def show_snack(self, message, bgcolor=None):
        page = self.get_page()
        if not page:
            return
        snack_bar = ft.SnackBar(ft.Text(message), bgcolor=bgcolor)
        if hasattr(page, "show_snack_bar"):
            page.show_snack_bar(snack_bar)
        elif hasattr(page, "open"):
            page.open(snack_bar)
        elif hasattr(page, "show_dialog"):
            page.show_dialog(snack_bar)
        else:
            page.snack_bar = snack_bar
            snack_bar.open = True
            page.update()

    def show_dialog(self, dialog):
        page = self.get_page()
        if not page:
            return
        if hasattr(page, "show_dialog"):
            page.show_dialog(dialog)
        elif hasattr(page, "open"):
            page.open(dialog)
        else:
            page.dialog = dialog
            dialog.open = True
            page.update()

    def close_dialog(self, dialog):
        page = self.get_page()
        if not page:
            return
        if hasattr(page, "close_dialog"):
            page.close_dialog()
        elif hasattr(page, "pop_dialog"):
            page.pop_dialog()
        elif hasattr(page, "close"):
            page.close(dialog)
        else:
            dialog.open = False
            page.update()

    def cancel_timers(self):
        for timer_name in ("clipboard_clear_timer", "idle_lock_timer", "search_timer"):
            timer = getattr(self, timer_name, None)
            if timer:
                timer.cancel()
                setattr(self, timer_name, None)

    async def idle_lock_if_current(self, timer):
        if self.idle_lock_timer is not timer:
            return

        if self.is_dirty:
            self.save_dirty_changes(show_message=False)
        self.show_snack("Vault auto-locked after inactivity.", bgcolor=SUCCESS)
        self.lock_now()

    def reset_idle_lock_timer(self):
        if self.idle_lock_timer:
            self.idle_lock_timer.cancel()

        if self.idle_lock_seconds <= 0:
            self.idle_lock_timer = None
            return

        def auto_lock():
            page = self.get_page()
            if not page or self.idle_lock_timer is not timer:
                return
            if hasattr(page, "run_task"):
                page.run_task(self.idle_lock_if_current, timer)
            else:
                self.lock_now()

        timer = threading.Timer(float(self.idle_lock_seconds), auto_lock)
        timer.daemon = True
        self.idle_lock_timer = timer
        timer.start()

    def record_activity(self):
        self.reset_idle_lock_timer()

    def with_busy_overlay(self, control):
        if not self.is_busy:
            return control

        return ft.Stack(
            [
                control,
                ft.Container(
                    expand=True,
                    bgcolor="#99000000",
                    alignment=alignment_center(),
                    content=ft.Container(
                        padding=20,
                        border_radius=14,
                        bgcolor=SURFACE,
                        border=border_all(1, BORDER),
                        content=ft.Column(
                            [
                                ft.ProgressRing(width=28, height=28, color=PRIMARY),
                                ft.Text(self.busy_message or "Working...", color=TEXT, size=14),
                            ],
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            tight=True,
                            spacing=12,
                        ),
                    ),
                ),
            ],
            expand=True,
        )

    def set_busy(self, message=None):
        self.is_busy = message is not None
        self.busy_message = message or ""
        if self.get_page():
            self.handle_resize(force=True)

    def handle_resize(self, e=None, force=False):
        page = self.get_page()
        if not page:
            return
        raw_w = getattr(page, "width", None)
        is_mobile = bool(isinstance(raw_w, (int, float)) and raw_w < 820)
        if self._layout_initialized and not force and self.is_mobile == is_mobile:
            return
        self.is_mobile = is_mobile
        shell = self.build_mobile_shell() if self.is_mobile else self.build_desktop_shell()
        self.content = self.with_busy_overlay(shell)
        self._layout_initialized = True
        self.update()
        self._schedule_restore_scroll(page)

    def _on_list_scroll(self, e):
        pixels = getattr(e, "pixels", None)
        if isinstance(pixels, (int, float)) and pixels >= 0:
            self._list_scroll_offset = float(pixels)

    def _on_group_chip_scroll(self, e):
        pixels = getattr(e, "pixels", None)
        if isinstance(pixels, (int, float)) and pixels >= 0:
            self._group_chip_scroll_offset = float(pixels)

    def _schedule_restore_scroll(self, page):
        list_offset = self._list_scroll_offset
        group_offset = self._group_chip_scroll_offset
        if list_offset <= 0 and group_offset <= 0:
            return
        if not hasattr(page, "run_task"):
            return
        list_col = self._entry_list_column
        group_row = self._group_chip_row

        async def _restore():
            await asyncio.sleep(0.05)
            if list_offset > 0 and _is_mounted(list_col):
                try:
                    await list_col.scroll_to(offset=list_offset, duration=0)
                except Exception:
                    pass
            if group_offset > 0 and _is_mounted(group_row):
                try:
                    await group_row.scroll_to(offset=group_offset, duration=0)
                except Exception:
                    pass

        try:
            page.run_task(_restore)
        except Exception:
            pass

    def refresh(self):
        if self.get_page():
            self.handle_resize(force=True)

    def capture_entry_snapshot(self, entry, is_new=False):
        self.selected_entry = entry
        self.selected_entry_is_new = is_new
        self.selected_entry_snapshot = None if is_new or entry is None else entry.model_dump_json()

    def mark_dirty(self):
        self.is_dirty = True
        self.record_activity()
        badge = self._dirty_badge_control
        if badge is not None and not badge.visible:
            badge.visible = True
            if _is_mounted(badge):
                badge.update()

    def revert_dirty_entry(self):
        if not self.is_dirty or not self.selected_entry:
            self.is_dirty = False
            return

        if self.selected_entry_is_new:
            if self.selected_entry in self.vault.entries:
                self.vault.entries.remove(self.selected_entry)
            self.selected_entry = None
        elif self.selected_entry_snapshot:
            restored = Entry.model_validate_json(self.selected_entry_snapshot)
            self.selected_entry.id = restored.id
            self.selected_entry.title = restored.title
            self.selected_entry.url = restored.url
            self.selected_entry.notes = restored.notes
            self.selected_entry.group_id = restored.group_id
            self.selected_entry.pinned = restored.pinned
            self.selected_entry.updated_at = restored.updated_at
            self.selected_entry.accounts = restored.accounts

        self.is_dirty = False
        self.selected_entry_snapshot = None
        self.selected_entry_is_new = False

    def save_dirty_changes(self, show_message=True):
        if not self.is_dirty:
            return

        if self.selected_entry is not None:
            self.selected_entry.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.on_save(self.vault)
        self.is_dirty = False
        self.selected_entry_snapshot = self.selected_entry.model_dump_json() if self.selected_entry else None
        self.selected_entry_is_new = False
        if show_message:
            self.show_snack("Changes saved.", bgcolor=SUCCESS)

    def guard_dirty(self, action, title="Unsaved Changes"):
        if not self.is_dirty:
            action()
            return

        def save_and_continue(e=None):
            self.save_dirty_changes(show_message=False)
            self.close_dialog(dialog)
            action()

        def discard_and_continue(e=None):
            self.revert_dirty_entry()
            self.close_dialog(dialog)
            action()

        def cancel(e=None):
            self.close_dialog(dialog)

        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(title),
            content=ft.Text("Save changes before leaving this item?"),
            actions=[
                ft.TextButton("Cancel", on_click=cancel),
                ft.TextButton("Discard", on_click=discard_and_continue),
                flet_button("Save", icon=ICONS.SAVE, on_click=save_and_continue),
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.show_dialog(dialog)

    def lock_now(self):
        self.clear_clipboard_now()
        self.cancel_timers()
        self.on_lock()

    def request_lock(self, e=None):
        self.record_activity()

        def lock_after_save():
            self.lock_now()

        self.guard_dirty(lock_after_save, title="Lock Vault")

    def shutdown_now(self):
        self.clear_clipboard_now()
        self.cancel_timers()
        if self.on_shutdown:
            self.on_shutdown()
        else:
            self.on_lock()

    def request_shutdown(self, e=None):
        self.record_activity()
        self.guard_dirty(self.shutdown_now, title="Shutdown PassGuard Prototype")

    def filtered_entries(self):
        reused = find_reused_passwords(self.vault)
        group_names = {g.id: g.name for g in self.vault.groups}
        return filter_and_sort_entries(
            self.vault.entries,
            query=self.search_query,
            filter_mode=self.filter_mode,
            reused_passwords=reused,
            sort_mode=self.sort_mode,
            group_id=self.selected_group_id,
            group_names=group_names,
        )

    def set_group_filter(self, group_id: str):
        self.record_activity()
        self.selected_group_id = group_id or ""
        self.refresh()

    def create_group(self, name: str, icon_key: str, color: str, *, on_done=None):
        self.record_activity()

        def do_create():
            self.vault.groups.append(VaultGroup(name=name, icon_key=icon_key, color=color))
            self.on_save(self.vault)
            self.refresh()
            if on_done:
                on_done()
            self.show_snack(f"Created group '{name}'.", bgcolor=SUCCESS)

        if self.is_dirty:
            self.guard_dirty(do_create)
        else:
            do_create()

    def update_group(self, group_id: str, name: str, icon_key: str, color: str, *, on_done=None):
        self.record_activity()

        def do_update():
            for group in self.vault.groups:
                if group.id == group_id:
                    group.name = name
                    group.icon_key = icon_key
                    group.color = color
                    break
            self.on_save(self.vault)
            self.refresh()
            if on_done:
                on_done()

        if self.is_dirty:
            self.guard_dirty(do_update)
        else:
            do_update()

    def move_group(self, group_id: str, direction: int, *, on_done=None):
        self.record_activity()
        groups = self.vault.groups
        idx = next((i for i, g in enumerate(groups) if g.id == group_id), -1)
        target = idx + direction
        if idx < 0 or target < 0 or target >= len(groups):
            return

        def do_move():
            current_groups = self.vault.groups
            cur_idx = next((i for i, g in enumerate(current_groups) if g.id == group_id), -1)
            cur_target = cur_idx + direction
            if cur_idx < 0 or cur_target < 0 or cur_target >= len(current_groups):
                return
            current_groups[cur_idx], current_groups[cur_target] = current_groups[cur_target], current_groups[cur_idx]
            self.on_save(self.vault)
            self.refresh()
            if on_done:
                on_done()

        if self.is_dirty:
            self.guard_dirty(do_move)
        else:
            do_move()

    def delete_group(self, group_id: str, *, on_done=None):
        self.record_activity()

        def do_delete():
            self.vault.groups = [g for g in self.vault.groups if g.id != group_id]
            for entry in self.vault.entries:
                if entry.group_id == group_id:
                    entry.group_id = ""
            if self.selected_group_id == group_id:
                self.selected_group_id = ""
            self.on_save(self.vault)
            self.refresh()
            if on_done:
                on_done()
            self.show_snack("Group deleted. Entries kept as ungrouped.", bgcolor=SUCCESS)

        if self.is_dirty:
            self.guard_dirty(do_delete)
        else:
            do_delete()

    def open_new_group_dialog(self, _e=None):
        page = self.get_page()
        if not page:
            return
        open_group_editor_dialog(page, tokens=self.tokens, on_save=self.create_group)

    def open_manage_groups_dialog(self, _e=None):
        page = self.get_page()
        if not page:
            return
        open_manage_groups_dialog(
            page,
            self.vault,
            tokens=self.tokens,
            on_create_group=self.create_group,
            on_update_group=self.update_group,
            on_move_group=self.move_group,
            on_delete_group=self.delete_group,
        )

    def toggle_entry_pin(self, entry):
        self.record_activity()
        entry.pinned = not bool(entry.pinned)
        entry.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.on_save(self.vault)
        self.refresh()

    def assign_entry_group(self, entry, group_id: str, *, on_done=None):
        self.record_activity()

        def do_assign():
            if entry not in self.vault.entries:
                return
            entry.group_id = group_id or ""
            entry.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            self.on_save(self.vault)
            self.refresh()
            if on_done:
                on_done()

        if self.is_dirty:
            self.guard_dirty(do_assign)
        else:
            do_assign()

    def handle_entry_drop_on_group(self, e, target_group_id: str):
        page = self.get_page()
        src = getattr(e, "src", None)
        if src is None and page is not None and getattr(e, "src_id", None) is not None:
            try:
                src = page.get_control(e.src_id)
            except Exception:
                src = None
        entry_id = getattr(src, "data", None) if src is not None else None
        if not entry_id:
            return
        entry = next((item for item in self.vault.entries if item.id == entry_id), None)
        if entry is None:
            return
        new_gid = "" if target_group_id == UNGROUPED_FILTER else target_group_id
        if entry.group_id == new_gid:
            return
        if new_gid:
            grp = next((g for g in self.vault.groups if g.id == new_gid), None)
            dest = grp.name if grp else "group"
        else:
            dest = "Ungrouped"
        title = entry.title or "Untitled"
        self.assign_entry_group(
            entry,
            new_gid,
            on_done=lambda: self.show_snack(f"Moved '{title}' to {dest}.", bgcolor=SUCCESS),
        )

    def toggle_group_sections(self, _e=None):
        self.record_activity()
        self.group_sections = not bool(self.group_sections)
        self.refresh()

    def open_all_items(self, _e=None):
        self.record_activity()
        self.selected_group_id = ""
        self.filter_mode = "all"
        self.select_entry(None)

    def _copy_sync(self, val):
        page = self.get_page()
        if page and hasattr(page, "run_task"):
            page.run_task(self.copy_to_clipboard, val)
        else:
            asyncio.create_task(self.copy_to_clipboard(val))

    def _open_url_sync(self, url):
        target = (url or "").strip()
        if not target:
            return
        if not target.startswith(("http://", "https://")):
            target = f"https://{target}"

        async def _launch():
            page = self.get_page()
            try:
                launcher = getattr(ft, "UrlLauncher", None)
                if launcher:
                    await self.maybe_await(launcher().launch_url(target))
                elif page and hasattr(page, "launch_url"):
                    await self.maybe_await(page.launch_url(target))
            except Exception as ex:
                self.show_snack(f"Could not open URL: {ex}", bgcolor=ERROR)

        page = self.get_page()
        if page and hasattr(page, "run_task"):
            page.run_task(_launch)
        else:
            asyncio.create_task(_launch())

    def quick_copy_entry(self, entry):
        self.record_activity()
        accounts = [acc for acc in entry.accounts if acc.password]
        if not accounts:
            self.show_snack("No saved password for this platform.", bgcolor=ERROR)
            return
        if len(accounts) == 1:
            self._copy_sync(accounts[0].password)
            return

        def pick(account):
            self.close_dialog(dialog)
            self._copy_sync(account.password)

        rows = [
            ft.ListTile(
                leading=ft.Icon(ICONS.PERSON, color=PRIMARY, size=20),
                title=ft.Text(
                    acc.username or f"Account {idx + 1}",
                    color=TEXT,
                    font_family=MONO_FONT,
                    size=14,
                ),
                trailing=ft.Icon(ICONS.COPY, color=PRIMARY, size=18),
                on_click=lambda e, a=acc: pick(a),
            )
            for idx, acc in enumerate(accounts)
        ]
        dialog = ft.AlertDialog(
            modal=False,
            bgcolor=SURFACE,
            inset_padding=padding_symmetric(horizontal=16, vertical=16),
            title=ft.Text(f"Copy password — {entry.title or 'Untitled'}", color=TEXT, size=16),
            content=ft.Container(
                width=_responsive_dialog_width(self.get_page(), 340),
                content=ft.Column(rows, tight=True, spacing=2),
            ),
            actions=[ft.TextButton("Cancel", on_click=lambda e: self.close_dialog(dialog))],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.show_dialog(dialog)

    def set_filter_mode(self, mode):
        self.record_activity()
        self.filter_mode = mode
        self.refresh()

    def set_sort_mode(self, mode):
        self.record_activity()
        if mode != self.sort_mode:
            self.sort_mode = mode
            if self.on_preferences_change:
                self.on_preferences_change(default_sort=mode)
            self.refresh()

    def set_idle_lock_seconds(self, seconds: int):
        self.record_activity()
        self.idle_lock_seconds = int(seconds)
        if self.on_preferences_change:
            self.on_preferences_change(idle_lock_seconds=self.idle_lock_seconds)
        self.reset_idle_lock_timer()
        self.refresh()

    def set_clipboard_clear_seconds(self, seconds: int):
        self.record_activity()
        self.clipboard_clear_seconds = int(seconds)
        if self.on_preferences_change:
            self.on_preferences_change(clipboard_clear_seconds=self.clipboard_clear_seconds)
        self.refresh()

    def open_vault_with_filter(self, filter_mode: str):
        self.record_activity()
        self.show_settings = False
        self.show_generator = False
        self.edit_mode = False
        self.filter_mode = filter_mode
        self.capture_entry_snapshot(None)
        self.refresh()

    def show_vault_health_popup(self, filter_mode: str):
        self.record_activity()
        reused = find_reused_passwords(self.vault)
        matched = filter_and_sort_entries(
            self.vault.entries,
            query="",
            filter_mode=filter_mode,
            reused_passwords=reused,
            sort_mode=self.sort_mode,
        )
        open_vault_health_dialog(
            tokens=self.tokens,
            filter_key=filter_mode,
            entries=matched,
            show_dialog=self.show_dialog,
            close_dialog=self.close_dialog,
            on_select_entry=self.select_entry,
            page=self.get_page(),
        )

    def open_generator(self, e=None):
        self.record_activity()
        if self.is_mobile:
            def do_open_gen():
                self.show_generator = True
                self.show_settings = False
                self.capture_entry_snapshot(None)
                self.edit_mode = False
                self.refresh()

            self.guard_dirty(do_open_gen)
            return

        page = self.get_page()
        open_generator_dialog(
            page,
            self.tokens,
            on_copy=self._copy_sync,
            show_dialog=self.show_dialog,
            close_dialog=self.close_dialog,
        )

    def open_generator_for_account(self, account, password_field):
        def apply_password(new_password):
            account.password = new_password
            password_field.value = new_password
            self.mark_dirty()
            if _is_mounted(password_field):
                password_field.update()
            self.show_snack("Password applied. Save changes to persist it.", bgcolor=SUCCESS)

        page = self.get_page()
        open_generator_dialog(
            page,
            self.tokens,
            on_copy=self._copy_sync,
            on_use=apply_password,
            show_dialog=self.show_dialog,
            close_dialog=self.close_dialog,
        )

    def toggle_edit_mode(self):
        self.record_activity()
        self.edit_mode = True
        self.capture_entry_snapshot(self.selected_entry, is_new=self.selected_entry_is_new)
        self.refresh()

    def cancel_entry_edit(self):
        self.record_activity()
        if self.is_dirty:
            self.revert_dirty_entry()
        self.edit_mode = False
        self.refresh()

    def get_offline_favicon(self, title, size=44, url=""):
        return avatar_badge(title, size=size, font_size=18 if size >= 44 else 15, url=url)

    def text_button(self, label, icon, on_click, selected=False):
        return ft.Container(
            height=46,
            border_radius=8,
            bgcolor=PRIMARY_CONTAINER if selected else None,
            padding=padding_symmetric(horizontal=12, vertical=8),
            ink=True,
            animate=smooth_anim(140),
            on_click=on_click,
            content=ft.Row(
                [
                    ft.Icon(icon, size=20, color=ON_PRIMARY if selected else MUTED),
                    ft.Text(label, size=14, weight=ft.FontWeight.W_600, color=ON_PRIMARY if selected else MUTED),
                ],
                spacing=10,
            ),
        )

    def icon_action(self, icon, tooltip, on_click, selected=False):
        return ft.IconButton(
            icon=icon,
            tooltip=tooltip,
            on_click=on_click,
            icon_color=ON_PRIMARY if selected else MUTED,
            bgcolor=PRIMARY_CONTAINER if selected else SURFACE_HIGH,
            width=48,
            height=48,
        )

    def command_button(self, label, icon, on_click, primary=False, expand=False):
        style = (
            primary_button_style(self.tokens, padding=padding_symmetric(horizontal=14, vertical=0))
            if primary
            else outlined_button_style(self.tokens, padding=padding_symmetric(horizontal=14, vertical=0))
        )
        return flet_button(
            label,
            icon=icon,
            on_click=on_click,
            expand=expand,
            height=42,
            style=style,
        )

    def search_field(self):
        self._search_input = ft.TextField(
            hint_text="Search vault...",
            value=self.search_query,
            prefix_icon=ICONS.SEARCH,
            on_change=self.on_search_change,
            border_radius=10,
            bgcolor=SURFACE_LOW,
            border_color=BORDER,
            focused_border_color=PRIMARY,
            color=TEXT,
            hint_style=ft.TextStyle(color=MUTED),
            content_padding=12,
        )
        return self._search_input

    def open_edit_group_dialog(self, group: VaultGroup):
        page = self.get_page()
        if not page:
            return
        open_group_editor_dialog(
            page,
            tokens=self.tokens,
            group=group,
            on_save=lambda name, icon_key, color, gid=group.id: self.update_group(gid, name, icon_key, color),
        )

    def _build_sidebar_groups_section(self):
        counts: dict[str, int] = {}
        ungrouped_count = 0
        for entry in self.vault.entries:
            if entry.group_id:
                counts[entry.group_id] = counts.get(entry.group_id, 0) + 1
            else:
                ungrouped_count += 1

        total_groups = len(self.vault.groups)

        def group_nav_row(gid: str, label: str, count: int, badge: ft.Control, group_obj: VaultGroup | None = None, idx: int = -1):
            active = (
                not self.show_settings
                and not self.show_generator
                and self.selected_group_id == gid
            )
            trailing_controls: list[ft.Control] = [
                ft.Text(
                    str(count),
                    size=11,
                    color=PRIMARY if active else MUTED,
                    font_family=MONO_FONT,
                ),
            ]
            if group_obj is not None:
                menu_items: list[ft.PopupMenuItem] = [
                    ft.PopupMenuItem(
                        content="Edit group",
                        on_click=lambda _e, g=group_obj: self.open_edit_group_dialog(g),
                    ),
                ]
                if idx > 0:
                    menu_items.append(
                        ft.PopupMenuItem(
                            content="Move up",
                            on_click=lambda _e, target=group_obj.id: self.move_group(target, -1),
                        )
                    )
                if idx < total_groups - 1:
                    menu_items.append(
                        ft.PopupMenuItem(
                            content="Move down",
                            on_click=lambda _e, target=group_obj.id: self.move_group(target, 1),
                        )
                    )
                menu_items.append(ft.PopupMenuItem())  # divider
                menu_items.append(
                    ft.PopupMenuItem(
                        content=ft.Text("Delete group", size=13, color=ERROR),
                        on_click=lambda _e, target=group_obj.id: self.delete_group(target),
                    )
                )
                trailing_controls.append(
                    ft.PopupMenuButton(
                        tooltip="Group options",
                        items=menu_items,
                        content=ft.Container(
                            width=22,
                            height=24,
                            border_radius=6,
                            alignment=alignment_center(),
                            content=ft.Icon(
                                icon_or("MORE_VERT", ICONS.SETTINGS),
                                size=14,
                                color=PRIMARY if active else MUTED,
                            ),
                        ),
                    )
                )

            row_container = ft.Container(
                height=36,
                border_radius=8,
                bgcolor=ACCENT_SOFT if active else None,
                border=border_all(1, PRIMARY if active else "transparent"),
                padding=padding_only(left=8, right=4, top=4, bottom=4),
                ink=True,
                animate=smooth_anim(130),
                on_click=lambda _e, target=gid: self._select_sidebar_group(target),
                content=ft.Row(
                    [
                        badge,
                        ft.Text(
                            label,
                            size=13,
                            color=PRIMARY if active else TEXT,
                            weight=ft.FontWeight.W_600 if active else ft.FontWeight.W_500,
                            overflow=ft.TextOverflow.ELLIPSIS,
                            expand=True,
                        ),
                        *trailing_controls,
                    ],
                    spacing=6,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
            if group_obj is not None and hasattr(ft, "GestureDetector"):
                row_widget: ft.Control = ft.GestureDetector(
                    content=row_container,
                    on_secondary_tap=lambda _e, g=group_obj: self.open_edit_group_dialog(g),
                )
            else:
                row_widget = row_container

            if hasattr(ft, "DragTarget"):
                def on_will_accept(_e, box=row_container):
                    box.bgcolor = ACCENT_SOFT
                    box.border = border_all(1.5, PRIMARY)
                    try:
                        if box.page is not None:
                            box.update()
                    except Exception:
                        pass

                def on_leave(_e, box=row_container, is_active=active):
                    box.bgcolor = ACCENT_SOFT if is_active else None
                    box.border = border_all(1, PRIMARY if is_active else "transparent")
                    try:
                        if box.page is not None:
                            box.update()
                    except Exception:
                        pass

                return ft.DragTarget(
                    group="vault_entry",
                    content=row_widget,
                    on_will_accept=on_will_accept,
                    on_leave=on_leave,
                    on_accept=lambda e, target=gid: self.handle_entry_drop_on_group(e, target),
                )
            return row_widget

        rows: list[ft.Control] = []
        for idx, group in enumerate(self.vault.groups):
            rows.append(
                group_nav_row(
                    group.id,
                    group.name,
                    counts.get(group.id, 0),
                    group_glyph_badge(group.icon_key, group.color, size=22),
                    group_obj=group,
                    idx=idx,
                )
            )
        if self.vault.groups and ungrouped_count > 0:
            rows.append(
                group_nav_row(
                    UNGROUPED_FILTER,
                    "Ungrouped",
                    ungrouped_count,
                    ft.Container(
                        width=22,
                        height=22,
                        border_radius=6,
                        bgcolor=SURFACE_LOW,
                        alignment=alignment_center(),
                        content=ft.Icon(icon_or("FOLDER_OUTLINED", ICONS.FOLDER), size=13, color=MUTED),
                    ),
                )
            )
        if not rows:
            rows.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=8, vertical=6),
                    content=ft.Text("No groups yet", size=12, color=MUTED),
                )
            )

        header = ft.Row(
            [
                ft.Text(
                    "Groups",
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=MUTED,
                    expand=True,
                ),
                ft.IconButton(
                    icon=icon_or("ADD_ROUNDED", ICONS.ADD),
                    icon_size=16,
                    icon_color=MUTED,
                    tooltip="New group",
                    width=28,
                    height=28,
                    on_click=self.open_new_group_dialog,
                ),
            ],
            spacing=4,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        footer: list[ft.Control] = []
        if self.vault.groups:
            footer.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=8, vertical=4),
                    border_radius=6,
                    ink=True,
                    on_click=self.open_manage_groups_dialog,
                    content=ft.Text("Manage groups", size=12, color=MUTED, weight=ft.FontWeight.W_500),
                )
            )

        return ft.Column(
            [
                ft.Divider(color=BORDER, height=1),
                header,
                ft.Container(
                    expand=True,
                    clip_behavior=ft.ClipBehavior.HARD_EDGE,
                    content=ft.Column(
                        rows,
                        spacing=3,
                        scroll=ft.ScrollMode.HIDDEN,
                    ),
                ),
                *footer,
            ],
            spacing=6,
            expand=True,
        )

    def _select_sidebar_group(self, group_id: str):
        self.record_activity()
        self.show_settings = False
        self.show_generator = False
        self.selected_group_id = group_id
        self.refresh()

    def build_sidebar(self):
        return ft.Container(
            width=252,
            padding=20,
            bgcolor=SIDEBAR,
            border=border_only(right=ft.BorderSide(1, BORDER)),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Image(
                                src="icons/brand_seal.svg",
                                width=40,
                                height=40,
                                fit=getattr(ft.BoxFit, "CONTAIN", None),
                            ),
                            ft.Column(
                                [
                                    ft.Text("PassGuard", size=19, color=TEXT, weight=ft.FontWeight.BOLD),
                                    ft.Text(f"v{APP_VERSION}", size=11, color=MUTED, font_family=MONO_FONT),
                                ],
                                spacing=0,
                            ),
                        ],
                        spacing=10,
                    ),
                    ft.Container(height=12),
                    self.text_button(
                        "All Items",
                        ICONS.LIST,
                        self.open_all_items,
                        selected=not self.show_settings and not self.show_generator and not self.selected_group_id,
                    ),
                    self.text_button("Add Platform", ICONS.ADD, self.add_new_entry),
                    self.text_button("Generator", ICONS.PASSWORD, self.open_generator),
                    ft.Container(height=6),
                    self._build_sidebar_groups_section(),
                    ft.Divider(color=BORDER, height=1),
                    self.text_button("Wi-Fi Sync", icon_or("WIFI_ROUNDED", ICONS.UPLOAD), self.open_lan_transfer),
                    self.text_button("Settings", ICONS.SETTINGS, self.open_settings, selected=self.show_settings),
                    self.text_button("Lock Vault", ICONS.LOCK, self.request_lock),
                    self.text_button("Shutdown", icon_or("POWER_SETTINGS_NEW", icon_or("POWER", ICONS.CLOSE)), self.request_shutdown),
                ],
                expand=True,
                spacing=4,
            ),
        )

    def build_filter_chips(self):
        def chip(mode, label):
            active = self.filter_mode == mode
            return ft.Container(
                padding=padding_symmetric(horizontal=12, vertical=6),
                border_radius=999,
                bgcolor=PRIMARY if active else SURFACE_LOW,
                ink=True,
                animate=smooth_anim(140),
                on_click=lambda e, m=mode: self.set_filter_mode(m),
                content=ft.Text(
                    label,
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=ON_PRIMARY if active else MUTED,
                ),
            )

        is_custom_sort = self.sort_mode != "title_asc" or self.group_sections
        sort_items = [
            ft.PopupMenuItem(
                content=label,
                checked=(self.sort_mode == mode),
                on_click=lambda _e, m=mode: self.set_sort_mode(m),
            )
            for mode, label in SORT_OPTIONS
        ]
        if self.vault.groups:
            sort_items.append(ft.PopupMenuItem())  # divider
            sort_items.append(
                ft.PopupMenuItem(
                    content="Group sections",
                    checked=bool(self.group_sections),
                    on_click=self.toggle_group_sections,
                )
            )
        sort_menu = ft.PopupMenuButton(
            tooltip=f"Sort: {sort_label(self.sort_mode)}",
            items=sort_items,
            content=ft.Container(
                width=32,
                height=30,
                border_radius=8,
                bgcolor=ACCENT_SOFT if is_custom_sort else None,
                alignment=alignment_center(),
                animate=smooth_anim(140),
                content=ft.Icon(
                    icon_or("SWAP_VERT", ICONS.LIST),
                    size=18,
                    color=PRIMARY if is_custom_sort else MUTED,
                ),
            ),
        )

        filter_controls: list[ft.Control] = [
            chip("all", "All"),
            chip("pinned", "Pinned"),
            chip("weak", "Weak"),
            chip("reused", "Reused"),
        ]

        primary_row = ft.Row(
            [
                ft.Row(
                    filter_controls,
                    spacing=6,
                    tight=True,
                    scroll=ft.ScrollMode.HIDDEN,
                    expand=True,
                ),
                sort_menu,
            ],
            spacing=6,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        if not self.is_mobile:
            self._group_chip_row = None
            return primary_row

        group_controls: list[ft.Control] = []
        for group in self.vault.groups:
            g_active = self.selected_group_id == group.id
            group_controls.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=10, vertical=5),
                    border_radius=999,
                    bgcolor=ACCENT_SOFT if g_active else SURFACE_LOW,
                    border=border_all(1, PRIMARY if g_active else BORDER),
                    ink=True,
                    animate=smooth_anim(140),
                    on_click=lambda _e, gid=group.id, active=g_active: self.set_group_filter("" if active else gid),
                    content=ft.Row(
                        [
                            group_glyph_badge(group.icon_key, group.color, size=16),
                            ft.Text(
                                group.name,
                                size=12,
                                weight=ft.FontWeight.W_600 if g_active else ft.FontWeight.W_500,
                                color=PRIMARY if g_active else TEXT,
                                no_wrap=True,
                            ),
                        ],
                        spacing=5,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        group_controls.append(
            ft.Container(
                padding=padding_symmetric(horizontal=10, vertical=5),
                border_radius=999,
                bgcolor=SURFACE_LOW,
                border=border_all(1, BORDER),
                ink=True,
                tooltip="New or manage groups",
                on_click=self.open_manage_groups_dialog if self.vault.groups else self.open_new_group_dialog,
                content=ft.Row(
                    [
                        ft.Icon(icon_or("ADD_ROUNDED", ICONS.ADD), size=14, color=MUTED),
                        ft.Text(
                            "Manage" if self.vault.groups else "Group",
                            size=12,
                            weight=ft.FontWeight.W_500,
                            color=MUTED,
                            no_wrap=True,
                        ),
                    ],
                    spacing=3,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
        )

        self._group_chip_row = ft.Row(
            group_controls,
            spacing=6,
            tight=True,
            scroll=ft.ScrollMode.HIDDEN,
            scroll_interval=60,
            on_scroll=self._on_group_chip_scroll,
        )
        return ft.Column(
            [primary_row, self._group_chip_row],
            spacing=8,
            tight=True,
        )

    def build_entry_tile(self, entry):
        selected = self.selected_entry == entry and not self.show_settings and not self.show_generator
        entry_group = next((g for g in self.vault.groups if g.id == entry.group_id), None)
        title_row_controls: list[ft.Control] = [
            ft.Text(
                entry.title or "Untitled",
                size=15,
                color=TEXT,
                weight=ft.FontWeight.W_600,
                overflow=ft.TextOverflow.ELLIPSIS,
                expand=True,
            ),
        ]
        if entry.pinned:
            title_row_controls.append(
                ft.Icon(icon_or("PUSH_PIN_ROUNDED", ICONS.PUSH_PIN), size=13, color=PRIMARY)
            )
        acct_count = len(entry.accounts)
        acct_label = f"{acct_count} account" if acct_count == 1 else f"{acct_count} accounts"
        subtitle_text = entry.url or acct_label
        subtitle_controls: list[ft.Control] = []
        if entry_group is not None:
            subtitle_controls.append(
                ft.Container(width=6, height=6, border_radius=999, bgcolor=entry_group.color)
            )
            if not entry.url:
                subtitle_text = f"{entry_group.name} · {acct_label}"
        subtitle_controls.append(
            ft.Text(
                subtitle_text,
                size=12,
                color=MUTED,
                overflow=ft.TextOverflow.ELLIPSIS,
                expand=True,
            )
        )
        tile = ft.Container(
            height=74,
            border_radius=10,
            bgcolor=ACCENT_SOFT if selected else SURFACE,
            border=border_all(1, PRIMARY if selected else BORDER),
            padding=padding_only(left=10, right=6, top=8, bottom=8),
            ink=True,
            animate=smooth_anim(140),
            on_click=lambda e, entry=entry: self.select_entry(entry),
            content=ft.Row(
                [
                    ft.Container(width=3, height=40, border_radius=4, bgcolor=PRIMARY if selected else "transparent"),
                    self.get_offline_favicon(entry.title, size=42, url=entry.url),
                    ft.Column(
                        [
                            ft.Row(title_row_controls, spacing=4, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                            ft.Row(subtitle_controls, spacing=5, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                        ],
                        expand=True,
                        spacing=2,
                        alignment=ft.MainAxisAlignment.CENTER,
                    ),
                    ft.IconButton(
                        icon=ICONS.COPY,
                        icon_color=PRIMARY,
                        icon_size=18,
                        tooltip="Quick Copy Password",
                        on_click=lambda e, entry=entry: self.quick_copy_entry(entry),
                        width=40,
                        height=40,
                    ),
                ],
                spacing=8,
            ),
        )
        if not self.is_mobile and hasattr(ft, "Draggable"):
            feedback = ft.Container(
                padding=padding_symmetric(horizontal=10, vertical=8),
                border_radius=10,
                bgcolor=SURFACE,
                border=border_all(1.5, PRIMARY),
                content=ft.Row(
                    [
                        self.get_offline_favicon(entry.title, size=24, url=entry.url),
                        ft.Text(
                            entry.title or "Untitled",
                            size=13,
                            weight=ft.FontWeight.W_600,
                            color=TEXT,
                        ),
                    ],
                    spacing=8,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )
            return ft.Draggable(
                group="vault_entry",
                data=entry.id,
                content=tile,
                content_when_dragging=ft.Container(
                    height=74,
                    border_radius=10,
                    bgcolor=SURFACE_LOW,
                    border=border_all(1, BORDER),
                    opacity=0.45,
                ),
                content_feedback=feedback,
            )
        return tile

    def _section_header(self, label: str, count: int, badge: ft.Control | None = None):
        items: list[ft.Control] = []
        if badge is not None:
            items.append(badge)
        items.append(
            ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=MUTED, expand=True)
        )
        items.append(ft.Text(str(count), size=11, color=MUTED, font_family=MONO_FONT))
        return ft.Container(
            padding=padding_only(left=4, right=4, top=6, bottom=2),
            content=ft.Row(items, spacing=6, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        )

    def _entry_list_controls(self):
        entries = self.filtered_entries()
        if self.group_sections and self.vault.groups and not self.selected_group_id and entries:
            list_controls: list[ft.Control] = []
            pinned_items = [e for e in entries if e.pinned]
            rest = [e for e in entries if not e.pinned]
            if pinned_items:
                list_controls.append(self._section_header("Pinned", len(pinned_items)))
                list_controls.extend(self.build_entry_tile(e) for e in pinned_items)
            for group in self.vault.groups:
                bucket = [e for e in rest if e.group_id == group.id]
                if bucket:
                    list_controls.append(
                        self._section_header(
                            group.name,
                            len(bucket),
                            group_glyph_badge(group.icon_key, group.color, size=16),
                        )
                    )
                    list_controls.extend(self.build_entry_tile(e) for e in bucket)
            known_ids = {g.id for g in self.vault.groups}
            ungrouped = [e for e in rest if e.group_id not in known_ids]
            if ungrouped:
                list_controls.append(self._section_header("Ungrouped", len(ungrouped)))
                list_controls.extend(self.build_entry_tile(e) for e in ungrouped)
        else:
            list_controls = [self.build_entry_tile(entry) for entry in entries]
        if not list_controls:
            has_filter = bool(self.search_query.strip()) or self.filter_mode != "all" or bool(self.selected_group_id)
            icon_src = "icons/search_empty.svg" if has_filter else "icons/empty_vault.svg"
            title = "No matching items" if has_filter else "Your vault is empty"
            subtitle = "Try another keyword or filter." if has_filter else "Add your first platform to get started."
            list_controls = [
                ft.Container(
                    height=260,
                    alignment=alignment_center(),
                    content=ft.Column(
                        [
                            ft.Image(
                                src=icon_src,
                                width=140,
                                height=112,
                                fit=getattr(ft.BoxFit, "CONTAIN", None),
                            ),
                            ft.Text(title, color=TEXT, size=15, weight=ft.FontWeight.W_600),
                            ft.Text(subtitle, color=MUTED, size=13),
                        ],
                        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                        spacing=6,
                    ),
                )
            ]
        return list_controls

    def _update_entry_list_only(self):
        list_view = self._entry_list_view
        if _is_mounted(list_view):
            inner_col = getattr(list_view, "content", None)
            if isinstance(inner_col, ft.Column):
                inner_col.controls = self._entry_list_controls()
                inner_col.update()
                return
            if hasattr(list_view, "controls"):
                list_view.controls = self._entry_list_controls()
                list_view.update()
                return
        self.refresh()

    def build_list_panel(self, mobile=False):
        list_controls = self._entry_list_controls()
        self._entry_list_column = ft.Column(
            list_controls,
            spacing=8,
            scroll=ft.ScrollMode.HIDDEN,
            scroll_interval=60,
            on_scroll=self._on_list_scroll,
        )
        self._entry_list_view = ft.Container(
            expand=True,
            padding=padding_only(top=4, bottom=88 if mobile else 8),
            content=self._entry_list_column,
        )

        header_controls = []
        if not mobile:
            header_controls.append(
                ft.Row(
                    [
                        ft.Column(
                            [
                                ft.Text("Vault", size=26, color=TEXT, weight=ft.FontWeight.BOLD),
                                ft.Text(f"{len(self.vault.entries)} platforms", size=12, color=MUTED, font_family=MONO_FONT),
                            ],
                            expand=True,
                            spacing=0,
                        ),
                        self.icon_action(ICONS.ADD, "Add Platform", self.add_new_entry),
                    ],
                    spacing=8,
                )
            )
        header_controls.extend([self.search_field(), self.build_filter_chips()])

        return ft.Container(
            expand=True,
            padding=padding_only(left=16, right=16, top=12, bottom=0) if mobile else 20,
            bgcolor=BG if mobile else SHELL,
            border=border_only(right=ft.BorderSide(1, BORDER)) if not mobile else None,
            content=ft.Column(
                [
                    ft.Column(header_controls, spacing=10),
                    ft.Container(
                        expand=True,
                        content=self._entry_list_view,
                    ),
                ],
                expand=True,
                spacing=12,
            ),
        )

    def build_desktop_shell(self):
        return ft.Row(
            [
                self.build_sidebar(),
                ft.Container(width=350, content=self.build_list_panel(mobile=False)),
                ft.Container(expand=True, bgcolor=BG, padding=24, content=self.build_detail_panel()),
            ],
            expand=True,
            spacing=0,
        )

    def build_mobile_shell(self):
        def bottom_tab(label, icon, active, on_click):
            return ft.Container(
                expand=True,
                on_click=on_click,
                padding=padding_symmetric(horizontal=8, vertical=6),
                content=ft.Column(
                    [
                        ft.Icon(icon, color=PRIMARY if active else MUTED, size=22),
                        ft.Text(label, size=11, color=PRIMARY if active else MUTED, weight=ft.FontWeight.W_600 if active else ft.FontWeight.NORMAL),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                    tight=True,
                ),
            )

        if self.selected_entry:
            title = self.selected_entry.title or "Entry Details"
            shell = ft.Column(
                [
                    ft.Container(
                        height=56,
                        padding=padding_symmetric(horizontal=8, vertical=4),
                        bgcolor=SHELL,
                        border=border_only(bottom=ft.BorderSide(1, BORDER)),
                        content=ft.Row(
                            [
                                ft.IconButton(icon=ICONS.ARROW_BACK, icon_color=MUTED, tooltip="Back", on_click=self.go_back, width=48, height=48),
                                ft.Text(title, color=TEXT, size=18, weight=ft.FontWeight.W_600, expand=True, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                                ft.IconButton(icon=ICONS.LOCK, icon_color=MUTED, tooltip="Lock Vault", on_click=self.request_lock, width=48, height=48),
                            ],
                            spacing=4,
                        ),
                    ),
                    ft.Container(expand=True, padding=0, bgcolor=BG, content=self.build_detail_panel()),
                ],
                expand=True,
                spacing=0,
            )
            return ft.SafeArea(content=shell, expand=True)

        bottom_nav = ft.Container(
            height=62,
            bgcolor=SHELL,
            border=border_only(top=ft.BorderSide(1, BORDER)),
            content=ft.Row(
                [
                    bottom_tab("Vault", ICONS.LIST, not self.show_settings and not self.show_generator, lambda e: self.select_entry(None)),
                    bottom_tab("Generator", ICONS.PASSWORD, self.show_generator, self.open_generator),
                    bottom_tab("Settings", ICONS.SETTINGS, self.show_settings, self.open_settings),
                ],
                alignment=ft.MainAxisAlignment.SPACE_AROUND,
            ),
        )

        if self.show_settings or self.show_generator:
            top_title = "Settings" if self.show_settings else "Password Generator"
            active_body = (
                self.build_settings_view()
                if self.show_settings
                else build_generator_content(self.tokens, on_copy=self._copy_sync)
            )
            shell = ft.Column(
                [
                    ft.Container(
                        height=56,
                        padding=padding_symmetric(horizontal=16, vertical=4),
                        bgcolor=SHELL,
                        border=border_only(bottom=ft.BorderSide(1, BORDER)),
                        content=ft.Row(
                            [
                                ft.Text(top_title, color=TEXT, size=19, weight=ft.FontWeight.BOLD, expand=True),
                                ft.IconButton(icon=ICONS.LOCK, icon_color=MUTED, tooltip="Lock Vault", on_click=self.request_lock, width=48, height=48),
                            ],
                        ),
                    ),
                    ft.Container(expand=True, padding=14, bgcolor=BG, content=active_body),
                    bottom_nav,
                ],
                expand=True,
                spacing=0,
            )
            return ft.SafeArea(content=shell, expand=True)

        # Mobile Vault list: single clean top bar, thumb-zone FAB, 3-tab bottom bar.
        fab = ft.Container(
            right=18,
            bottom=18,
            content=ft.FloatingActionButton(
                icon=ICONS.ADD,
                bgcolor=PRIMARY,
                foreground_color=ON_PRIMARY,
                tooltip="Add Platform",
                on_click=self.add_new_entry,
            ),
        )
        list_with_fab = ft.Stack(
            [
                self.build_list_panel(mobile=True),
                fab,
            ],
            expand=True,
        )
        shell = ft.Column(
            [
                ft.Container(
                    height=56,
                    padding=padding_symmetric(horizontal=16, vertical=4),
                    bgcolor=SHELL,
                    border=border_only(bottom=ft.BorderSide(1, BORDER)),
                    content=ft.Row(
                        [
                            ft.Image(
                                src="icons/brand_seal.svg",
                                width=30,
                                height=30,
                                fit=getattr(ft.BoxFit, "CONTAIN", None),
                            ),
                            ft.Text(
                                "PassGuard",
                                color=TEXT,
                                size=19,
                                weight=ft.FontWeight.BOLD,
                                expand=True,
                                max_lines=1,
                                overflow=ft.TextOverflow.ELLIPSIS,
                            ),
                            ft.Container(
                                padding=padding_symmetric(horizontal=8, vertical=4),
                                border_radius=999,
                                bgcolor=ACCENT_SOFT,
                                content=ft.Text(
                                    f"{len(self.vault.entries)} items",
                                    size=11,
                                    color=PRIMARY,
                                    font_family=MONO_FONT,
                                    weight=ft.FontWeight.W_600,
                                ),
                            ),
                            ft.IconButton(
                                icon=icon_or("WIFI_ROUNDED", ICONS.UPLOAD),
                                icon_color=MUTED,
                                tooltip="Wi-Fi Sync",
                                on_click=self.open_lan_transfer,
                                width=40,
                                height=40,
                            ),
                            ft.IconButton(icon=ICONS.LOCK, icon_color=MUTED, tooltip="Lock Vault", on_click=self.request_lock, width=44, height=44),
                        ],
                        spacing=8,
                    ),
                ),
                ft.Container(expand=True, content=list_with_fab),
                bottom_nav,
            ],
            expand=True,
            spacing=0,
        )
        return ft.SafeArea(content=shell, expand=True)

    def build_detail_panel(self):
        if self.show_settings:
            return self.build_settings_view()
        if not self.selected_entry:
            return ft.Container(
                expand=True,
                border_radius=12,
                bgcolor=SURFACE,
                border=border_all(1, BORDER),
                alignment=alignment_center(),
                content=ft.Column(
                    [
                        ft.Image(
                            src="icons/empty_vault.svg",
                            width=180,
                            height=144,
                            fit=getattr(ft.BoxFit, "CONTAIN", None),
                        ),
                        ft.Text("Select a platform", color=TEXT, size=20, weight=ft.FontWeight.W_600),
                        ft.Text("Choose an item from the list to view and copy credentials.", color=MUTED, size=14),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=8,
                ),
            )

        reused = find_reused_passwords(self.vault)
        current_entry = self.selected_entry
        return build_entry_detail_view(
            current_entry,
            self.tokens,
            edit_mode=self.edit_mode,
            is_dirty=self.is_dirty,
            is_mobile=self.is_mobile,
            reused_passwords=reused,
            on_toggle_edit=self.toggle_edit_mode,
            on_cancel_edit=self.cancel_entry_edit,
            on_save=self.save_current_entry,
            on_delete=lambda _e=None, entry=current_entry: self.delete_entry(entry),
            on_add_account=lambda _e=None, entry=current_entry: self.add_account(entry),
            on_remove_account=lambda acc, entry=current_entry: self.remove_account(entry, acc),
            on_update_entry=lambda field, value, entry=current_entry: self.update_entry_field(entry, field, value),
            on_update_account=self.update_account_field,
            on_copy=self._copy_sync,
            on_open_url=self._open_url_sync,
            on_open_generator=self.open_generator_for_account,
            register_dirty_badge=lambda ctrl: setattr(self, "_dirty_badge_control", ctrl),
            groups=self.vault.groups,
            on_toggle_pin=lambda _e=None, entry=current_entry: self.toggle_entry_pin(entry),
            on_assign_group=lambda gid, entry=current_entry: self.assign_entry_group(entry, gid),
        )

    def build_entry_detail(self, entry):
        title_field = self.styled_text_field("Platform / Title", entry.title, lambda e: self.update_entry_field(entry, "title", e.control.value), expand=True)
        url_field = self.styled_text_field("URL", entry.url, lambda e: self.update_entry_field(entry, "url", e.control.value), expand=True)
        notes_field = self.styled_text_field("Notes", entry.notes, lambda e: self.update_entry_field(entry, "notes", e.control.value), multiline=True, min_lines=3)

        account_controls = [self.build_account_card(entry, account, index) for index, account in enumerate(entry.accounts)]
        if not account_controls:
            account_controls = [ft.Text("No accounts yet. Add one to store credentials.", color=MUTED)]

        header = ft.Row(
            [
                self.get_offline_favicon(entry.title, size=62),
                ft.Column(
                    [
                        ft.Text(entry.title or "Untitled", size=26, color=TEXT, weight=ft.FontWeight.BOLD, overflow=ft.TextOverflow.ELLIPSIS),
                        ft.Text(entry.url or "No URL saved", size=14, color=PRIMARY if entry.url else MUTED, overflow=ft.TextOverflow.ELLIPSIS),
                    ],
                    expand=True,
                    spacing=3,
                ),
                ft.IconButton(icon=ICONS.DELETE, icon_color=ERROR, tooltip="Delete Platform", on_click=lambda e: self.delete_entry(entry)),
            ],
            spacing=14,
        )
        dirty_indicator = ft.Container(
            visible=self.is_dirty,
            padding=padding_symmetric(horizontal=10, vertical=6),
            border_radius=999,
            bgcolor=WARNING_BG,
            border=border_all(1, WARNING_BORDER),
            content=ft.Text("Unsaved changes", color=ERROR, size=12, weight=ft.FontWeight.W_600),
        )
        self._dirty_badge_control = dirty_indicator

        return ft.Container(
            expand=True,
            border_radius=8,
            bgcolor=SURFACE,
            border=border_all(1, BORDER),
            padding=20,
            content=ft.Column(
                [
                    header,
                    dirty_indicator,
                    ft.Divider(color=BORDER),
                    ft.Column([title_field, url_field], spacing=12) if self.is_mobile else ft.Row([title_field, url_field], spacing=12),
                    ft.Container(height=4),
                    self.section_title("Linked Accounts"),
                    ft.Column(account_controls, spacing=10),
                    self.command_button("Add Another Account", ICONS.ADD, lambda e: self.add_account(entry)),
                    ft.Divider(color=BORDER),
                    notes_field,
                    ft.Row(
                        [
                            ft.Container(expand=True),
                            self.command_button("Save Changes", ICONS.SAVE, self.save_current_entry, primary=True),
                        ],
                    ),
                ],
                expand=True,
                scroll=ft.ScrollMode.AUTO,
                spacing=12,
            ),
        )

    def build_account_card(self, entry, account, index):
        username_field = self.styled_text_field("Username / Email", account.username, lambda e: self.update_account_field(account, "username", e.control.value), expand=True, monospace=True)
        password_field = self.styled_text_field(
            "Password",
            account.password,
            lambda e: self.update_account_field(account, "password", e.control.value),
            password=True,
            can_reveal_password=True,
            expand=True,
            monospace=True,
        )

        async def copy_username(e):
            await self.copy_to_clipboard(username_field.value)

        async def copy_password(e):
            await self.copy_to_clipboard(password_field.value)

        def generate_for_account(e):
            password = generate_password()
            account.password = password
            password_field.value = password
            self.mark_dirty()
            if _is_mounted(password_field):
                password_field.update()
            self.show_snack("Password generated. Save changes to persist it.", bgcolor=SUCCESS)

        username_row = ft.Row(
            [
                username_field,
                ft.IconButton(icon=ICONS.COPY, icon_color=PRIMARY, tooltip="Copy Username", on_click=copy_username, width=48, height=48),
            ],
            spacing=8,
        )
        password_row = ft.Row(
            [
                password_field,
                ft.IconButton(icon=ICONS.PASSWORD, icon_color=PRIMARY, tooltip="Generate Password", on_click=generate_for_account, width=48, height=48),
                ft.IconButton(icon=ICONS.COPY, icon_color=PRIMARY, tooltip="Copy Password", on_click=copy_password, width=48, height=48),
            ],
            spacing=8,
        )

        return ft.Container(
            padding=16,
            border_radius=8,
            bgcolor=SURFACE_LOW,
            border=border_all(1, BORDER),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Row([ft.Icon(ICONS.PERSON, color=PRIMARY, size=18), ft.Text(f"Account {index + 1}", color=TEXT, weight=ft.FontWeight.W_600)], spacing=8),
                            ft.Container(expand=True),
                            ft.IconButton(icon=ICONS.REMOVE_CIRCLE, icon_color=ERROR, tooltip="Remove Account", on_click=lambda e: self.remove_account(entry, account), width=48, height=48),
                        ],
                    ),
                    username_row,
                    password_row,
                ],
                spacing=10,
            ),
        )

    def build_settings_view(self):
        native_android = self.is_android()
        self.export_path_field = self.styled_text_field("Export Folder Path", self.export_dir, self.on_export_dir_change, expand=True)

        choose_export_path_btn = ft.IconButton(
            icon=ICONS.FOLDER_OPEN,
            icon_color=PRIMARY,
            bgcolor=SURFACE_HIGH,
            tooltip="Choose Export Folder",
            on_click=self.choose_export_folder,
        )
        export_to_folder_btn = self.command_button("Export to Folder", ICONS.DOWNLOAD, self.export_to_path)
        save_as_btn = self.command_button("Export Vault", ICONS.SAVE, self.save_as_export, primary=True)
        import_btn = self.command_button("Import Vault", ICONS.UPLOAD, self.pick_import_vault)
        verify_backups_btn = ft.OutlinedButton(
            content="Verify backups",
            icon=ICONS.CHECK_CIRCLE,
            on_click=self.run_backup_diagnostics,
            style=outlined_button_style(self.tokens),
        )
        check_updates_btn = ft.OutlinedButton(
            content="Check updates",
            icon=icon_or("UPDATE", icon_or("REFRESH", ICONS.SETTINGS)),
            on_click=self.check_updates,
            style=outlined_button_style(self.tokens, accent=True),
        )

        def submit_password_change(current_val: str, new_val: str, confirm_val: str) -> bool:
            self.record_activity()
            if not current_val or not new_val or not confirm_val:
                self.show_snack("Please fill all password fields.", bgcolor=ERROR)
                return False
            if new_val != confirm_val:
                self.show_snack("New password confirmation does not match.", bgcolor=ERROR)
                return False
            if len(new_val) < 8:
                self.show_snack("New password must be at least 8 characters.", bgcolor=ERROR)
                return False
            try:
                self.on_change_password(current_val, new_val, self.vault)
                self.is_dirty = False
                self.selected_entry_snapshot = self.selected_entry.model_dump_json() if self.selected_entry else None
                self.selected_entry_is_new = False
                self.show_snack("Password Changed Successfully!", bgcolor=SUCCESS)
                self.refresh()
                return True
            except Exception as ex:
                self.show_snack(f"Password change failed: {ex}", bgcolor=ERROR)
                return False

        def handle_open_change_password(_e=None):
            open_change_password_dialog(
                tokens=self.tokens,
                show_dialog=self.show_dialog,
                close_dialog=self.close_dialog,
                on_submit=submit_password_change,
                page=self.get_page(),
            )

        pin_enabled = bool(self.pin_store and self.pin_store.exists())

        def handle_save_pin(pin: str) -> bool:
            try:
                self.on_save_pin(pin)
                self.show_snack("Quick PIN saved.", bgcolor=SUCCESS)
                self.refresh()
                return True
            except Exception as ex:
                self.show_snack(f"Could not save PIN: {ex}", bgcolor=ERROR)
                return False

        def handle_open_pin_setup(_e=None):
            open_pin_setup_dialog(
                tokens=self.tokens,
                pin_enabled=pin_enabled,
                show_dialog=self.show_dialog,
                close_dialog=self.close_dialog,
                on_save_pin=handle_save_pin,
                is_mobile=self.is_mobile,
                page=self.get_page(),
            )

        def handle_remove_pin(_e=None):
            def confirm_remove(_ce=None):
                self.close_dialog(dialog)
                try:
                    self.on_remove_pin()
                    self.show_snack("Quick PIN removed.", bgcolor=SUCCESS)
                    self.refresh()
                except Exception as ex:
                    self.show_snack(f"Could not remove PIN: {ex}", bgcolor=ERROR)

            dialog = build_confirm_dialog(
                title="Remove Quick PIN?",
                message="You will need your master password to unlock this vault next time.",
                confirm_label="Remove PIN",
                on_confirm=confirm_remove,
                on_cancel=lambda _ce=None: self.close_dialog(dialog),
                tokens=self.tokens,
                destructive=True,
            )
            self.show_dialog(dialog)

        weak_count, reused_count = count_vault_health(self.vault)
        return render_settings_view(
            tokens=self.tokens,
            app_version=APP_VERSION,
            ui_theme=self.ui_theme,
            theme_mode=self.ui_theme_mode,
            accent=self.ui_accent,
            is_mobile=self.is_mobile,
            native_android=native_android,
            pin_enabled=pin_enabled,
            idle_lock_seconds=self.idle_lock_seconds,
            clipboard_clear_seconds=self.clipboard_clear_seconds,
            default_sort_mode=self.sort_mode,
            weak_count=weak_count,
            reused_count=reused_count,
            trash_count=len(self.vault.trash),
            vault_summary=self.vault_summary_text(),
            export_path_field=self.export_path_field,
            choose_export_path_btn=choose_export_path_btn,
            export_to_folder_btn=export_to_folder_btn,
            save_as_btn=save_as_btn,
            import_btn=import_btn,
            verify_backups_btn=verify_backups_btn,
            check_updates_btn=check_updates_btn,
            on_toggle_theme=self.toggle_theme,
            on_set_theme_mode=self.set_theme_mode,
            on_set_accent=self.set_accent,
            on_set_idle_lock=self.set_idle_lock_seconds,
            on_set_clipboard_clear=self.set_clipboard_clear_seconds,
            on_set_sort_mode=self.set_sort_mode,
            on_open_filter=self.show_vault_health_popup,
            on_open_trash=self.open_trash_popup,
            on_open_lan_transfer=self.open_lan_transfer,
            on_open_change_password=handle_open_change_password,
            on_open_pin_setup=handle_open_pin_setup if self.on_save_pin is not None else None,
            on_remove_pin=handle_remove_pin if self.on_remove_pin is not None else None,
        )

    def vault_summary_text(self):
        backup_count = sum(1 for i in range(1, 4) if os.path.exists(f"{self.vault_filepath}.bak{i}"))
        vault_exists = os.path.exists(self.vault_filepath)
        try:
            size = os.path.getsize(self.vault_filepath) if vault_exists else 0
        except OSError:
            size = 0
        return f"Vault: {self.vault_filepath}\nEntries: {len(self.vault.entries)}\nBackups: {backup_count}/3\nSize: {size} bytes"

    def run_backup_diagnostics(self, e=None):
        self.record_activity()
        if not self.on_verify_backups:
            self.show_snack("Backup verifier is not configured.", bgcolor=ERROR)
            return

        try:
            results = self.on_verify_backups()
        except Exception as ex:
            self.show_snack(f"Backup verification failed: {ex}", bgcolor=ERROR)
            return

        lines = []
        for result in results:
            name = os.path.basename(result["path"])
            if not result["exists"]:
                lines.append(f"{name}: missing")
            elif result["valid"]:
                lines.append(f"{name}: OK ({result.get('entries', 0)} entries)")
            else:
                lines.append(f"{name}: INVALID")

        dialog = ft.AlertDialog(
            modal=False,
            title=ft.Text("Backup Diagnostics"),
            content=ft.Text("\n".join(lines) or "No backup slots found.", selectable=True),
            actions=[ft.TextButton("Close", on_click=lambda e: self.close_dialog(dialog))],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        self.show_dialog(dialog)

    async def _resolve_android_update_dir(self) -> Path:
        storage_paths_cls = getattr(ft, "StoragePaths", None)
        if storage_paths_cls is not None:
            try:
                temp_dir = await self.maybe_await(storage_paths_cls().get_temporary_directory())
                if temp_dir:
                    return Path(temp_dir) / "updates"
            except Exception:
                pass
        app_data_dir = os.environ.get("FLET_APP_STORAGE_DATA")
        if app_data_dir:
            return Path(app_data_dir) / "updates"
        return Path(tempfile.gettempdir()) / "passguard_updates"

    async def _install_android_apk(self, apk_path: Path, asset_name: str) -> str:
        try:
            from passguard_apk_installer import ApkInstaller

            status = await self.maybe_await(ApkInstaller().install_apk(str(apk_path)))
            if status in {"launched", "needs_permission"}:
                return status
        except Exception:
            pass

        share_cls = getattr(ft, "Share", None)
        share_file_cls = getattr(ft, "ShareFile", None)
        if share_cls is not None and share_file_cls is not None:
            await self.maybe_await(
                share_cls().share_files(
                    [
                        share_file_cls(
                            path=str(apk_path),
                            mime_type="application/vnd.android.package-archive",
                            name=asset_name,
                        )
                    ],
                    title=f"Install {asset_name}",
                )
            )
            return "shared"
        return "saved"

    async def check_updates(self, e=None):
        self.record_activity()
        self.set_busy("Checking for updates...")
        try:
            result = await asyncio.to_thread(check_for_update_auto)
        except Exception as ex:
            self.show_snack(f"Update check failed: {ex}", bgcolor=ERROR)
            return
        finally:
            self.set_busy(None)

        release = result.latest_release
        is_android = self.is_android()
        platform_name = "android" if is_android else ("windows" if sys.platform == "win32" else sys.platform)
        asset = (
            select_release_asset(release, platform_name)
            if result.update_available and result.source == "github-api"
            else None
        )
        frozen_windows = is_frozen_windows_exe()

        if result.source == "git-head":
            if result.update_available:
                message = (
                    "Remote repository has newer code.\n"
                    f"Local HEAD: {result.local_commit[:12] if result.local_commit else 'unknown'}\n"
                    f"Remote HEAD: {result.remote_commit[:12] if result.remote_commit else 'unknown'}"
                )
            else:
                message = (
                    "No newer remote commit detected.\n"
                    f"Current version: {APP_VERSION}\n"
                    f"Remote HEAD: {result.remote_commit[:12] if result.remote_commit else 'unknown'}"
                )
        elif result.update_available:
            lines = [
                f"Update available: v{APP_VERSION} → v{release.version.normalized}",
            ]
            if asset is not None:
                size_text = f" ({asset.size / (1024 * 1024):.1f} MB)" if asset.size else ""
                lines.append(f"Package: {asset.name}{size_text}")
                if platform_name == "windows" and not frozen_windows:
                    lines.append("Running from source; self-restart is available in PassGuardPrototype.exe.")
            else:
                if getattr(result, "fallback_reason", None):
                    lines.append(f"Direct download unavailable (GitHub API: {result.fallback_reason}).")
                elif result.source == "git-tags":
                    lines.append("Release assets may still be building. Check again in a few minutes or open Release.")
                else:
                    lines.append("No direct installer asset was found for this platform.")
            message = "\n".join(lines)
        else:
            message = f"PassGuard Prototype is up to date.\nCurrent: {APP_VERSION}\nLatest: {release.version.normalized}"

        progress_bar = ft.ProgressBar(value=0, visible=False)
        status_text = ft.Text("", size=12, color=MUTED, visible=False)
        cancel_event = threading.Event()
        is_updating = [False]
        dialog_holder = [None]
        action_buttons = []

        def format_bytes(count: int) -> str:
            return f"{count / (1024 * 1024):.1f} MB"

        def update_ui(progress_value=None, status=None, show_progress=True):
            progress_bar.visible = show_progress
            if progress_value is not None:
                progress_bar.value = progress_value
            if status is not None:
                status_text.value = status
                status_text.visible = True
            page = self.get_page()
            if page is not None:
                page.update()

        def close_or_cancel(e=None):
            if is_updating[0]:
                cancel_event.set()
                update_ui(status="Cancelling download...")
                return
            if dialog_holder[0] is not None:
                self.close_dialog(dialog_holder[0])

        async def open_releases(e=None):
            page = self.get_page()
            url = release.html_url or github_releases_url()
            try:
                launcher = getattr(ft, "UrlLauncher", None)
                if launcher:
                    await self.maybe_await(launcher().launch_url(url))
                elif page and hasattr(page, "launch_url"):
                    await self.maybe_await(page.launch_url(url))
            except Exception as ex:
                self.show_snack(f"Could not open release page: {ex}", bgcolor=ERROR)
            if dialog_holder[0] is not None and not is_updating[0]:
                self.close_dialog(dialog_holder[0])

        async def run_download_and_apply():
            if asset is None or is_updating[0]:
                return
            is_updating[0] = True
            close_btn.content = "Cancel"
            for btn in action_buttons:
                btn.disabled = True
            update_ui(progress_value=None, status="Preparing update...", show_progress=True)

            loop = asyncio.get_running_loop()
            last_report = [0.0]

            def on_stage(stage_message: str):
                loop.call_soon_threadsafe(update_ui, None, stage_message, True)

            def on_progress(downloaded: int, total: int | None):
                now = loop.time()
                if total and downloaded < total and (now - last_report[0]) < 0.12:
                    return
                last_report[0] = now
                if total and total > 0:
                    ratio = min(1.0, downloaded / total)
                    pct = int(ratio * 100)
                    text = f"Downloading... {pct}% ({format_bytes(downloaded)} / {format_bytes(total)})"
                    loop.call_soon_threadsafe(update_ui, ratio, text, True)
                else:
                    text = f"Downloading... {format_bytes(downloaded)}"
                    loop.call_soon_threadsafe(update_ui, None, text, True)

            try:
                if frozen_windows:
                    current_exe = Path(sys.executable)
                    dest_dir = current_exe.parent
                    dest_name = f"{current_exe.name}.new"
                elif is_android:
                    dest_dir = await self._resolve_android_update_dir()
                    dest_name = asset.name
                else:
                    dest_dir = Path(tempfile.gettempdir()) / "passguard_updates"
                    dest_name = asset.name

                verified_path = await asyncio.to_thread(
                    download_and_verify_asset,
                    release,
                    asset,
                    dest_dir,
                    dest_name,
                    on_progress,
                    on_stage,
                    cancel_event,
                )

                if frozen_windows:
                    update_ui(progress_value=1.0, status="Integrity verified. Restarting...", show_progress=True)
                    self.clear_clipboard_now()
                    launch_windows_self_update(verified_path)
                    await asyncio.sleep(0.35)
                    self.shutdown_now()
                    return

                if is_android:
                    update_ui(
                        progress_value=1.0,
                        status="Verified! Opening Android Package Installer...",
                        show_progress=True,
                    )
                    install_state = await self._install_android_apk(verified_path, asset.name)
                    if install_state == "launched":
                        update_ui(
                            progress_value=1.0,
                            status="Android Package Installer opened. Tap Update to finish.",
                            show_progress=True,
                        )
                    elif install_state == "needs_permission":
                        update_ui(
                            progress_value=1.0,
                            status="Please enable 'Allow from this source' in Android Settings, then tap Download & Install again.",
                            show_progress=True,
                        )
                    elif install_state == "shared":
                        update_ui(
                            progress_value=1.0,
                            status=f"Downloaded & verified: {asset.name}\nChoose Package Installer to update.",
                            show_progress=True,
                        )
                    else:
                        update_ui(
                            progress_value=1.0,
                            status=f"Downloaded & verified at:\n{verified_path}",
                            show_progress=True,
                        )
                else:
                    update_ui(
                        progress_value=1.0,
                        status=f"Downloaded & verified at:\n{verified_path}",
                        show_progress=True,
                    )
            except UpdateCancelledError:
                update_ui(progress_value=0, status="Update cancelled.", show_progress=False)
            except Exception as ex:
                update_ui(progress_value=0, status=f"Update failed: {ex}", show_progress=False)
                self.show_snack(f"Update failed: {ex}", bgcolor=ERROR)
            finally:
                is_updating[0] = False
                close_btn.content = "Close"
                for btn in action_buttons:
                    btn.disabled = False
                page = self.get_page()
                if page is not None:
                    page.update()

        def start_update(e=None):
            if frozen_windows:
                def proceed():
                    page = self.get_page()
                    if page is not None and hasattr(page, "run_task"):
                        page.run_task(run_download_and_apply)
                    else:
                        asyncio.create_task(run_download_and_apply())

                self.guard_dirty(proceed, title="Save Before Updating")
                return

            page = self.get_page()
            if page is not None and hasattr(page, "run_task"):
                page.run_task(run_download_and_apply)
            else:
                asyncio.create_task(run_download_and_apply())

        close_btn = ft.TextButton("Close", on_click=close_or_cancel)
        open_btn = flet_button(
            "Open Release",
            icon=icon_or("OPEN_IN_NEW", icon_or("LINK", ICONS.SETTINGS)),
            on_click=open_releases,
        )
        dialog_actions = [close_btn, open_btn]
        action_buttons.append(open_btn)

        if asset is not None and (frozen_windows or is_android):
            primary_label = "Update & Restart" if frozen_windows else "Download & Install"
            primary_icon = icon_or("SYSTEM_UPDATE", icon_or("DOWNLOAD", ICONS.UPDATE))
            primary_btn = flet_button(
                primary_label,
                icon=primary_icon,
                on_click=start_update,
                bgcolor=PRIMARY_CONTAINER,
                color=ON_PRIMARY,
            )
            dialog_actions.append(primary_btn)
            action_buttons.append(primary_btn)

        dialog = ft.AlertDialog(
            modal=False,
            inset_padding=padding_symmetric(horizontal=16, vertical=16),
            title=ft.Text("Update Check"),
            content=ft.Container(
                width=_responsive_dialog_width(self.get_page(), 420),
                content=ft.Column(
                    [
                        ft.Text(message, selectable=True),
                        progress_bar,
                        status_text,
                    ],
                    tight=True,
                    spacing=10,
                ),
            ),
            actions=dialog_actions,
            actions_alignment=ft.MainAxisAlignment.END,
        )
        dialog_holder[0] = dialog
        self.show_dialog(dialog)

    def styled_text_field(self, label, value, on_change, expand=False, multiline=False, min_lines=None, password=False, can_reveal_password=False, monospace=False):
        return ft.TextField(
            label=label,
            value=value,
            on_change=on_change,
            expand=expand,
            multiline=multiline,
            min_lines=min_lines,
            password=password,
            can_reveal_password=can_reveal_password,
            border_radius=8,
            bgcolor=SURFACE_LOW,
            border_color=OUTLINE,
            focused_border_color=PRIMARY,
            color=TEXT,
            text_style=ft.TextStyle(color=TEXT, font_family=MONO_FONT, size=15) if monospace else None,
        )

    def section_title(self, text):
        return ft.Text(text, color=MUTED, size=13, weight=ft.FontWeight.W_600)

    def on_search_change(self, e):
        self.search_query = e.control.value
        self.record_activity()
        if self.search_timer:
            self.search_timer.cancel()

        def refresh_search():
            page = self.get_page()
            if not page or self.search_timer is not timer:
                return
            if hasattr(page, "run_task"):
                page.run_task(self.refresh_after_search, timer)
            else:
                self._update_entry_list_only()

        timer = threading.Timer(0.2, refresh_search)
        timer.daemon = True
        self.search_timer = timer
        timer.start()

    async def refresh_after_search(self, timer):
        if self.search_timer is timer:
            self.search_timer = None
            self._update_entry_list_only()

    def on_export_dir_change(self, e):
        self.export_dir = e.control.value
        self.record_activity()

    async def choose_export_folder(self, e):
        picker = self.export_folder_picker if self.uses_legacy_file_picker() else ft.FilePicker()
        kwargs = {"dialog_title": "Choose Export Folder"}
        candidate = (self.export_dir or default_export_dir() or "").strip()
        if candidate:
            normalized = os.path.normpath(candidate)
            if os.path.isdir(normalized):
                kwargs["initial_directory"] = normalized
        try:
            result = await self.maybe_await(picker.get_directory_path(**kwargs))
        except Exception:
            if "initial_directory" not in kwargs:
                raise
            kwargs.pop("initial_directory", None)
            result = await self.maybe_await(picker.get_directory_path(**kwargs))
        if result is not None:
            self.export_folder_result(result)

    async def save_as_export(self, e):
        picker_type = file_type_custom()
        kwargs = {
            "dialog_title": "Export Vault",
            "file_name": "vault_backup.passguard",
            "allowed_extensions": ["passguard"],
        }
        if picker_type:
            kwargs["file_type"] = picker_type

        page = self.get_page()
        try:
            with open(self.vault_filepath, "rb") as f:
                vault_payload = f.read()
        except Exception as ex:
            self.show_snack(f"Export Error: {ex}", bgcolor=ERROR)
            return

        if self.is_android():
            kwargs["src_bytes"] = vault_payload
        else:
            candidate = (self.export_dir or "").strip()
            if candidate:
                normalized = os.path.normpath(candidate)
                if os.path.isdir(normalized):
                    kwargs["initial_directory"] = normalized

        picker = self.export_picker if self.uses_legacy_file_picker() else ft.FilePicker()
        try:
            result = await self.maybe_await(picker.save_file(**kwargs))
        except TypeError:
            kwargs.pop("src_bytes", None)
            kwargs.pop("file_type", None)
            try:
                result = await self.maybe_await(picker.save_file(**kwargs))
            except Exception:
                if "initial_directory" not in kwargs:
                    raise
                kwargs.pop("initial_directory", None)
                result = await self.maybe_await(picker.save_file(**kwargs))
        except Exception:
            if "initial_directory" not in kwargs:
                raise
            kwargs.pop("initial_directory", None)
            result = await self.maybe_await(picker.save_file(**kwargs))

        if self.is_android() and result is not None:
            self.show_snack("Vault exported successfully.", bgcolor=SUCCESS)
        elif result is not None:
            self.export_result(result)

    async def pick_import_vault(self, e):
        if self.is_dirty:
            def continue_import():
                page = self.get_page()
                if page and hasattr(page, "run_task"):
                    page.run_task(self.pick_import_vault, e)

            self.guard_dirty(continue_import, title="Import Vault")
            return

        picker_type = file_type_custom()
        kwargs = {
            "allowed_extensions": ["passguard"],
            "allow_multiple": False,
        }
        if picker_type:
            kwargs["file_type"] = picker_type

        if self.is_android():
            kwargs["with_data"] = True

        picker = self.import_picker if self.uses_legacy_file_picker() else ft.FilePicker()
        try:
            result = await self.maybe_await(picker.pick_files(**kwargs))
        except TypeError:
            kwargs.pop("with_data", None)
            kwargs.pop("file_type", None)
            result = await self.maybe_await(picker.pick_files(**kwargs))
        if result is not None:
            self.import_result(result)

    def export_to_path(self, e):
        dest_dir = self.export_dir.strip()
        if not dest_dir:
            self.show_snack("Please enter an export folder path.", bgcolor=ERROR)
            return
        if not os.path.exists(dest_dir):
            self.show_snack(f"Directory not found: {dest_dir}", bgcolor=ERROR)
            return

        dest_file = os.path.join(dest_dir, "vault_backup.passguard")
        try:
            shutil.copy(self.vault_filepath, dest_file)
            self.show_snack(f"Exported to {dest_file}", bgcolor=SUCCESS)
        except Exception as ex:
            self.show_snack(f"Export Error: {ex}", bgcolor=ERROR)

    def export_result(self, e):
        path = e if isinstance(e, str) else getattr(e, "path", None)
        if path:
            try:
                shutil.copy(self.vault_filepath, path)
                self.show_snack("Vault Exported Successfully!", bgcolor=SUCCESS)
            except Exception as ex:
                self.show_snack(f"Export Error: {ex}", bgcolor=ERROR)

    def export_folder_result(self, e):
        path = e if isinstance(e, str) else getattr(e, "path", None)
        if path:
            self.export_dir = path
            if self.export_path_field:
                self.export_path_field.value = path
                if _is_mounted(self.export_path_field):
                    self.export_path_field.update()

    def import_result(self, e):
        files = e if isinstance(e, list) else getattr(e, "files", None)
        if files and len(files) > 0:
            selected = files[0]
            self.pending_import_path = getattr(selected, "path", None)
            self.pending_import_payload = getattr(selected, "bytes", None)
            if not self.pending_import_path and not self.pending_import_payload:
                self.show_snack("Selected vault has no readable path/data in this mode.", bgcolor=ERROR)
                return
            self.open_import_password_dialog()

    def open_lan_transfer(self, e=None, *, initial_uri=None):
        self.record_activity()
        page = self.get_page()
        if not page:
            return

        def _open():
            def handle_received_payload(payload: bytes) -> None:
                self.pending_import_path = None
                self.pending_import_payload = payload
                self.open_import_password_dialog()

            def _remember_host(addr: str, name: str = "") -> None:
                clean_addr = (addr or "").strip()
                if not clean_addr:
                    return
                clean_name = (name or "").strip()
                if clean_addr == self.last_lan_host and not clean_name:
                    clean_name = self.last_lan_name
                self.last_lan_host = clean_addr
                self.last_lan_name = clean_name
                if self.on_remember_lan_host is not None:
                    try:
                        self.on_remember_lan_host(self.last_lan_host, self.last_lan_name)
                    except Exception:
                        pass

            open_lan_transfer_dialog(
                page,
                vault_filepath=self.vault_filepath,
                tokens=self.tokens,
                initial_mode="receive" if self.is_mobile else "send",
                initial_uri=initial_uri,
                last_host=self.last_lan_host,
                last_name=self.last_lan_name,
                on_host_used=_remember_host,
                on_payload_received=handle_received_payload,
                show_dialog=self.show_dialog,
                close_dialog=self.close_dialog,
                on_notify=lambda msg, ok: self.show_snack(msg, bgcolor=SUCCESS if ok else ERROR),
            )

        self.guard_dirty(_open, title="Wi-Fi Sync")

    def open_import_password_dialog(self):
        auto_match = None
        if self.on_try_auto_decrypt_import is not None:
            try:
                auto_match = self.on_try_auto_decrypt_import(self.pending_import_path, self.pending_import_payload)
            except Exception:
                auto_match = None

        use_auto_password = {"enabled": False}
        preview_stats = None
        if isinstance(auto_match, tuple) and len(auto_match) == 2:
            _preview_vault, preview_stats = auto_match
            use_auto_password["enabled"] = True

        import_mode = {"merge": True}
        mode_hint = ft.Text(
            "Keeps the newest copy of each entry and adds new entries/groups.",
            size=12,
            color=MUTED,
        )
        auto_stats_text = ft.Text(
            preview_stats.summary() if preview_stats is not None else "",
            size=12,
            color=TEXT,
        )
        auto_banner = ft.Container(
            visible=use_auto_password["enabled"],
            padding=padding_symmetric(horizontal=12, vertical=8),
            border_radius=10,
            bgcolor=ACCENT_SOFT,
            border=border_all(1, PRIMARY),
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Icon(icon_or("CHECK_CIRCLE_ROUNDED", ICONS.CHECK_CIRCLE), size=16, color=PRIMARY),
                            ft.Text(
                                "Same Master Password detected",
                                size=12,
                                weight=ft.FontWeight.W_600,
                                color=PRIMARY,
                            ),
                        ],
                        spacing=6,
                    ),
                    auto_stats_text,
                ],
                spacing=2,
                tight=True,
            ),
        )
        merge_pill = ft.Container(
            expand=True,
            padding=padding_symmetric(horizontal=10, vertical=7),
            border_radius=10,
            alignment=alignment_center(),
            ink=True,
        )
        replace_pill = ft.Container(
            expand=True,
            padding=padding_symmetric(horizontal=10, vertical=7),
            border_radius=10,
            alignment=alignment_center(),
            ink=True,
        )
        action_btn = flet_button("Merge", icon=ICONS.UPLOAD, elevation=0, style=primary_button_style(self.tokens))

        password_field = ft.TextField(
            label="Import Vault Password",
            password=True,
            can_reveal_password=True,
            visible=not use_auto_password["enabled"],
            bgcolor=SURFACE_LOW,
            border_color=OUTLINE,
            focused_border_color=PRIMARY,
            color=TEXT,
            dense=True,
        )

        def refresh_mode_pills():
            is_merge = import_mode["merge"]
            merge_pill.bgcolor = PRIMARY if is_merge else SURFACE_LOW
            merge_pill.border = border_all(1, PRIMARY if is_merge else BORDER)
            merge_pill.content = ft.Text(
                "Merge",
                size=13,
                weight=ft.FontWeight.W_600,
                color=ON_PRIMARY if is_merge else TEXT,
            )
            replace_pill.bgcolor = PRIMARY if not is_merge else SURFACE_LOW
            replace_pill.border = border_all(1, PRIMARY if not is_merge else BORDER)
            replace_pill.content = ft.Text(
                "Replace",
                size=13,
                weight=ft.FontWeight.W_600,
                color=ON_PRIMARY if not is_merge else TEXT,
            )
            mode_hint.value = (
                "Keeps the newest copy of each entry and adds new entries/groups."
                if is_merge
                else "Replaces your entire local vault (keeps 3 auto backups)."
            )
            auto_banner.visible = use_auto_password["enabled"]
            auto_stats_text.visible = use_auto_password["enabled"] and bool(auto_stats_text.value) and is_merge
            password_field.visible = not use_auto_password["enabled"]
            label_txt = "Merge" if is_merge else "Replace"
            if hasattr(action_btn, "content"):
                action_btn.content = label_txt
            elif hasattr(action_btn, "text"):
                action_btn.text = label_txt
            try:
                if _is_mounted(dialog):
                    dialog.update()
            except Exception:
                pass

        def set_merge(value: bool):
            import_mode["merge"] = value
            refresh_mode_pills()

        merge_pill.on_click = lambda _e: set_merge(True)
        replace_pill.on_click = lambda _e: set_merge(False)

        def close_dialog(e=None):
            self.pending_import_path = None
            self.pending_import_payload = None
            self.close_dialog(dialog)

        def confirm_import(e=None):
            if not use_auto_password["enabled"] and not password_field.value:
                self.show_snack("Please enter the import vault password.", bgcolor=ERROR)
                return
            try:
                is_merge = import_mode["merge"]
                if use_auto_password["enabled"]:
                    if self.pending_import_payload is not None:
                        if not self.on_import_vault_payload:
                            raise ValueError("Import payload handler is not configured.")
                        result = self.on_import_vault_payload(
                            self.pending_import_payload,
                            "",
                            merge=is_merge,
                            use_current_password=True,
                        )
                    else:
                        result = self.on_import_vault(
                            self.pending_import_path,
                            "",
                            merge=is_merge,
                            use_current_password=True,
                        )
                elif self.pending_import_payload is not None:
                    if not self.on_import_vault_payload:
                        raise ValueError("Import payload handler is not configured.")
                    try:
                        result = self.on_import_vault_payload(self.pending_import_payload, password_field.value, merge=is_merge)
                    except TypeError:
                        result = self.on_import_vault_payload(self.pending_import_payload, password_field.value)
                else:
                    try:
                        result = self.on_import_vault(self.pending_import_path, password_field.value, merge=is_merge)
                    except TypeError:
                        result = self.on_import_vault(self.pending_import_path, password_field.value)

                stats = None
                imported_vault = result
                if isinstance(result, tuple) and len(result) == 2:
                    imported_vault, stats = result

                password_field.value = ""
                self.pending_import_path = None
                self.pending_import_payload = None
                self.close_dialog(dialog)
                if imported_vault is not None:
                    self.vault = imported_vault
                    if not is_merge:
                        self.selected_group_id = ""
                    elif (
                        self.selected_group_id
                        and self.selected_group_id != UNGROUPED_FILTER
                        and self.selected_group_id not in {g.id for g in self.vault.groups}
                    ):
                        self.selected_group_id = ""
                self.capture_entry_snapshot(None)
                self.is_dirty = False
                self.show_settings = False
                self.refresh()
                if stats is not None:
                    self.show_snack(f"Vault merged: {stats.summary()}", bgcolor=SUCCESS)
                else:
                    self.show_snack("Vault imported successfully.", bgcolor=SUCCESS)
            except Exception as ex:
                if use_auto_password["enabled"]:
                    use_auto_password["enabled"] = False
                    password_field.visible = True
                    auto_banner.visible = False
                    try:
                        if _is_mounted(dialog):
                            dialog.update()
                        password_field.focus()
                    except Exception:
                        pass
                password_field.value = ""
                self.show_snack(f"Import Error: {ex}", bgcolor=ERROR)

        password_field.on_submit = confirm_import
        action_btn.on_click = confirm_import
        dialog = ft.AlertDialog(
            modal=True,
            scrollable=True,
            bgcolor=self.tokens.surface,
            inset_padding=padding_symmetric(horizontal=16, vertical=16),
            shape=ft.RoundedRectangleBorder(radius=14),
            title=ft.Text("Import Vault", weight=ft.FontWeight.BOLD, color=TEXT),
            content=ft.Container(
                width=_responsive_dialog_width(self.get_page(), 300 if self.is_mobile else 340),
                content=ft.Column(
                    [
                        ft.Row([merge_pill, replace_pill], spacing=8),
                        mode_hint,
                        auto_banner,
                        password_field,
                    ],
                    spacing=10,
                    tight=True,
                ),
            ),
            actions=[
                ft.TextButton("Cancel", on_click=close_dialog),
                action_btn,
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
        refresh_mode_pills()
        self.show_dialog(dialog)
        if not use_auto_password["enabled"]:
            try:
                password_field.focus()
            except Exception:
                pass

    def select_entry(self, entry):
        self.record_activity()

        def do_select():
            self.show_settings = False
            self.show_generator = False
            self.edit_mode = False
            self.capture_entry_snapshot(entry)
            self.refresh()

        self.guard_dirty(do_select)

    def open_settings(self, e):
        self.record_activity()

        def do_open_settings():
            self.show_settings = True
            self.show_generator = False
            self.edit_mode = False
            self.capture_entry_snapshot(None)
            self.refresh()

        self.guard_dirty(do_open_settings)

    def go_back(self, e):
        self.record_activity()

        def do_back():
            self.show_settings = False
            self.show_generator = False
            self.edit_mode = False
            self.capture_entry_snapshot(None)
            self.refresh()

        self.guard_dirty(do_back)

    def add_new_entry(self, e):
        self.record_activity()

        def do_add():
            new_entry = Entry(title="New Platform", accounts=[Account(username="", password="")])
            self.vault.entries.append(new_entry)
            self.show_settings = False
            self.show_generator = False
            self.edit_mode = True
            self.capture_entry_snapshot(new_entry, is_new=True)
            self.is_dirty = True
            self.refresh()

        self.guard_dirty(do_add)

    def delete_entry(self, entry):
        self.record_activity()
        title = entry.title or "Untitled"

        def cancel_delete(e=None):
            self.close_dialog(dialog)

        def confirm_delete(e=None):
            self.close_dialog(dialog)
            if entry in self.vault.entries:
                self.vault.entries.remove(entry)
                entry.deleted_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
                self.vault.trash.insert(0, entry)
            self.capture_entry_snapshot(None)
            self.is_dirty = False
            self.on_save(self.vault)
            self.refresh()
            self.show_snack(f"Moved '{title}' to Trash.", bgcolor=SUCCESS)

        dialog = build_confirm_dialog(
            title="Move to Trash?",
            message=f"'{title}' will be moved to Trash. You can restore it anytime from Settings.",
            confirm_label="Move to Trash",
            on_confirm=confirm_delete,
            on_cancel=cancel_delete,
            tokens=self.tokens,
            destructive=True,
        )
        self.show_dialog(dialog)

    def restore_from_trash(self, entry: Entry):
        self.record_activity()
        if entry in self.vault.trash:
            self.vault.trash.remove(entry)
        entry.deleted_at = ""
        entry.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.vault.entries.append(entry)
        self.on_save(self.vault)
        self.refresh()
        self.show_snack(f"Restored '{entry.title or 'Untitled'}'.", bgcolor=SUCCESS)

    def delete_permanently(self, entry: Entry):
        self.record_activity()
        title = entry.title or "Untitled"

        def confirm_perm(_e=None):
            self.close_dialog(dialog)
            if entry in self.vault.trash:
                self.vault.trash.remove(entry)
                self.on_save(self.vault)
            self.refresh()
            self.show_snack(f"Permanently deleted '{title}'.", bgcolor=SUCCESS)

        dialog = build_confirm_dialog(
            title="Delete permanently?",
            message=f"'{title}' cannot be recovered after permanent deletion.",
            confirm_label="Delete forever",
            on_confirm=confirm_perm,
            on_cancel=lambda _e=None: self.close_dialog(dialog),
            tokens=self.tokens,
            destructive=True,
        )
        self.show_dialog(dialog)

    def empty_trash(self):
        self.record_activity()
        if not self.vault.trash:
            return
        count = len(self.vault.trash)

        def confirm_empty(_e=None):
            self.close_dialog(dialog)
            self.vault.trash.clear()
            self.on_save(self.vault)
            self.refresh()
            self.show_snack(f"Emptied {count} item(s) from Trash.", bgcolor=SUCCESS)

        dialog = build_confirm_dialog(
            title="Empty Trash?",
            message=f"This permanently removes {count} item(s) from Trash.",
            confirm_label="Empty Trash",
            on_confirm=confirm_empty,
            on_cancel=lambda _e=None: self.close_dialog(dialog),
            tokens=self.tokens,
            destructive=True,
        )
        self.show_dialog(dialog)

    def open_trash_popup(self):
        self.record_activity()
        open_trash_dialog(
            tokens=self.tokens,
            entries=list(self.vault.trash),
            show_dialog=self.show_dialog,
            close_dialog=self.close_dialog,
            on_restore=self.restore_from_trash,
            on_delete_forever=self.delete_permanently,
            on_empty_trash=self.empty_trash,
            page=self.get_page(),
        )

    def add_account(self, entry):
        self.record_activity()
        entry.accounts.append(Account(username="", password=""))
        self.mark_dirty()
        self.refresh()

    def remove_account(self, entry, account):
        self.record_activity()
        if account in entry.accounts:
            entry.accounts.remove(account)
            self.mark_dirty()
            self.refresh()

    def update_entry_field(self, entry, field, value):
        self.record_activity()
        setattr(entry, field, value)
        self.mark_dirty()

    def update_account_field(self, account, field, value):
        self.record_activity()
        setattr(account, field, value)
        self.mark_dirty()

    def save_current_entry(self, e=None):
        self.record_activity()
        self.save_dirty_changes(show_message=False)
        self.edit_mode = False
        self.refresh()
        self.show_snack("Platform saved.", bgcolor=SUCCESS)

    async def set_clipboard_text(self, val):
        text = "" if val is None else str(val)
        errors = []

        clipboard_service = getattr(ft, "Clipboard", None)
        if clipboard_service:
            try:
                await self.maybe_await(clipboard_service().set(text))
                return
            except Exception as ex:
                errors.append(ex)

        page = self.get_page()
        if page and hasattr(page, "set_clipboard"):
            try:
                await self.maybe_await(page.set_clipboard(text))
                return
            except Exception as ex:
                errors.append(ex)

        if page and hasattr(page, "set_clipboard_async"):
            try:
                await self.maybe_await(page.set_clipboard_async(text))
                return
            except Exception as ex:
                errors.append(ex)

        if errors:
            raise errors[-1]
        raise RuntimeError("Clipboard API is not available.")

    async def clear_clipboard_if_current(self, timer):
        if self.clipboard_clear_timer is not timer:
            return

        try:
            await self.set_clipboard_text("")
        except Exception:
            pass
        finally:
            if self.clipboard_clear_timer is timer:
                self.clipboard_clear_timer = None

    def clear_clipboard_now(self):
        page = self.get_page()
        if not page:
            return
        if hasattr(page, "run_task"):
            try:
                page.run_task(self.set_clipboard_text, "")
                return
            except Exception:
                pass
        if hasattr(page, "set_clipboard"):
            try:
                page.set_clipboard("")
            except Exception:
                pass

    def schedule_clipboard_clear(self):
        if self.clipboard_clear_timer:
            self.clipboard_clear_timer.cancel()

        def clear_clipboard():
            page = self.get_page()
            if not page or self.clipboard_clear_timer is not timer:
                return
            if hasattr(page, "run_task"):
                page.run_task(self.clear_clipboard_if_current, timer)
                return
            try:
                page.set_clipboard("")
            finally:
                if self.clipboard_clear_timer is timer:
                    self.clipboard_clear_timer = None

        timer = threading.Timer(float(self.clipboard_clear_seconds), clear_clipboard)
        timer.daemon = True
        self.clipboard_clear_timer = timer
        timer.start()

    async def copy_to_clipboard(self, val):
        try:
            await self.set_clipboard_text(val)
        except Exception:
            self.show_snack("Clipboard is unavailable on this device.", bgcolor=ERROR)
            return

        message = f"Copied to clipboard! (Auto-clears in {self.clipboard_clear_seconds}s)"
        self.show_snack(message)
        self.schedule_clipboard_clear()

    def _apply_active_theme(self):
        page = self.get_page()
        brightness = getattr(page, "platform_brightness", None) if page else None
        self.ui_theme = resolve_effective_mode(self.ui_theme_mode, brightness)
        self.tokens = get_tokens(self.ui_theme, self.ui_accent)
        apply_palette(self.ui_theme, self.ui_accent)
        self.bgcolor = BG
        if page:
            page.bgcolor = BG
            page.theme = build_flet_theme(get_tokens("light", self.ui_accent))
            page.dark_theme = build_flet_theme(get_tokens("dark", self.ui_accent))
            if self.ui_theme_mode == "system":
                page.theme_mode = ft.ThemeMode.SYSTEM
            else:
                page.theme_mode = ft.ThemeMode.DARK if self.ui_theme == "dark" else ft.ThemeMode.LIGHT
        self.refresh()

    def set_theme_mode(self, mode: str):
        self.record_activity()
        self.ui_theme_mode = normalize_theme_mode(mode)
        if self.on_preferences_change:
            self.on_preferences_change(theme_mode=self.ui_theme_mode)
        elif self.on_theme_change:
            self.on_theme_change(self.ui_theme_mode)
        self._apply_active_theme()

    def set_accent(self, accent: str):
        self.record_activity()
        self.ui_accent = normalize_accent(accent)
        if self.on_preferences_change:
            self.on_preferences_change(accent=self.ui_accent)
        self._apply_active_theme()

    def toggle_theme(self, e):
        next_mode = "light" if self.ui_theme == "dark" else "dark"
        self.set_theme_mode(next_mode)
