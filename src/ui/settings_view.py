"""Flat, high-contrast Settings view for PassGuard Prototype.

Design principles (vault ledger aesthetic):
- Single left alignment axis with sentence-case section headings and hairline dividers.
- No nested SaaS card boxes, ALL-CAPS eyebrows, or redundant subtitles.
- One visual focal point: Mode (`Light / Dark / System`) and tailored Accent swatches.
"""

from __future__ import annotations

from typing import Callable

import flet as ft

from src.models import Entry
from src.pin_store import PIN_LENGTH, is_valid_pin
from src.ui.components import avatar_badge
from src.ui.entry_view import SORT_OPTIONS
from src.ui.theme import (
    ACCENT_PRESETS,
    ICONS,
    LIGHT_TOKENS,
    MONO_FONT,
    THEME_MODES,
    ThemeTokens,
    alignment_center,
    border_all,
    flet_button,
    get_accent_swatch,
    ghost_button_style,
    icon_or,
    outlined_button_style,
    padding_only,
    padding_symmetric,
    primary_button_style,
    smooth_anim,
)


IDLE_LOCK_OPTIONS: tuple[tuple[int, str], ...] = (
    (60, "1m"),
    (300, "5m"),
    (900, "15m"),
    (0, "Never"),
)

CLIPBOARD_CLEAR_OPTIONS: tuple[tuple[int, str], ...] = (
    (15, "15s"),
    (30, "30s"),
    (60, "60s"),
)

_THEME_MODE_LABELS = {
    "light": "Light",
    "dark": "Dark",
    "system": "System",
}


def _safe_update(*controls: ft.Control) -> None:
    for control in controls:
        try:
            if getattr(control, "page", None) is not None:
                control.update()
        except Exception:
            pass


def _section_header(title: str, tokens: ThemeTokens) -> ft.Column:
    return ft.Column(
        [
            ft.Text(title, size=14, weight=ft.FontWeight.W_700, color=tokens.text),
            ft.Divider(color=tokens.divider, height=1),
        ],
        spacing=6,
        tight=True,
    )


def _row_item(
    label: str,
    control: ft.Control,
    tokens: ThemeTokens,
    is_mobile: bool,
    *,
    stack_on_mobile: bool = False,
) -> ft.Control:
    text_label = ft.Text(label, size=13, color=tokens.text, weight=ft.FontWeight.W_500)
    if is_mobile and stack_on_mobile:
        return ft.Column([text_label, control], spacing=8, tight=True)
    return ft.Row(
        [ft.Container(content=text_label, expand=True), control],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=12,
    )


def _segmented_control(
    options: tuple[tuple[object, str], ...],
    selected_value: object,
    tokens: ThemeTokens,
    on_select: Callable,
) -> ft.Container:
    anim = smooth_anim(140)
    segments: list[ft.Control] = []
    for value, label in options:
        active = value == selected_value
        segments.append(
            ft.Container(
                padding=padding_symmetric(horizontal=11, vertical=6),
                border_radius=7,
                bgcolor=tokens.accent if active else "transparent",
                animate=anim,
                ink=True,
                on_click=lambda _e, v=value: on_select(v),
                content=ft.Text(
                    label,
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=tokens.on_accent if active else tokens.muted,
                ),
            )
        )
    return ft.Container(
        padding=3,
        border_radius=9,
        bgcolor=tokens.surface_raised,
        content=ft.Row(segments, spacing=2, tight=True),
    )


def _accent_swatches(
    selected_accent: str,
    effective_mode: str,
    tokens: ThemeTokens,
    on_select_accent: Callable[[str], None],
) -> ft.Row:
    anim = smooth_anim(140)
    swatches: list[ft.Control] = []
    for key, meta in ACCENT_PRESETS.items():
        active = key == selected_accent
        color = get_accent_swatch(key, effective_mode)
        swatches.append(
            ft.Container(
                width=30,
                height=30,
                border_radius=999,
                padding=2,
                border=border_all(2, color if active else "transparent"),
                tooltip=meta["label"],
                animate=anim,
                on_click=lambda _e, k=key: on_select_accent(k),
                content=ft.Container(
                    border_radius=999,
                    bgcolor=color,
                    alignment=alignment_center(),
                    content=ft.Icon(
                        ICONS.CHECK,
                        size=13,
                        color=tokens.on_accent,
                    )
                    if active
                    else None,
                ),
            )
        )
    return ft.Row(swatches, spacing=8, tight=True)


def _dialog_width(page: ft.Page | None, desktop_width: int) -> int:
    raw_width = getattr(page, "width", None) if page is not None else None
    if isinstance(raw_width, (int, float)) and raw_width > 0:
        return min(desktop_width, max(248, int(raw_width) - 80))
    return desktop_width


def _dialog_title(
    text: str,
    tokens: ThemeTokens,
    on_close: Callable,
    icon: ft.IconData | str | None = None,
) -> ft.Row:
    left_controls: list[ft.Control] = []
    if icon is not None:
        left_controls.append(ft.Icon(icon, color=tokens.accent, size=20))
    left_controls.append(
        ft.Text(text, color=tokens.text, size=18, weight=ft.FontWeight.W_600)
    )
    return ft.Row(
        [
            ft.Row(left_controls, spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER, tight=True),
            ft.IconButton(
                icon=icon_or("CLOSE", ICONS.CLOSE),
                icon_color=tokens.muted,
                icon_size=18,
                tooltip="Close",
                on_click=on_close,
            ),
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def open_change_password_dialog(
    *,
    tokens: ThemeTokens,
    show_dialog: Callable[[ft.AlertDialog], None],
    close_dialog: Callable[[ft.AlertDialog], None],
    on_submit: Callable[[str, str, str], bool],
    page: ft.Page | None = None,
) -> None:
    """Open modal dialog to change the vault master password (Cancel / X only)."""
    current_field = ft.TextField(
        label="Current Password",
        password=True,
        can_reveal_password=True,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
    )
    new_field = ft.TextField(
        label="New Password",
        password=True,
        can_reveal_password=True,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
    )
    confirm_field = ft.TextField(
        label="Confirm New Password",
        password=True,
        can_reveal_password=True,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
    )

    def _close(_e=None) -> None:
        close_dialog(dialog)

    def _handle_save(_e=None) -> None:
        if on_submit(current_field.value or "", new_field.value or "", confirm_field.value or ""):
            current_field.value = ""
            new_field.value = ""
            confirm_field.value = ""
            close_dialog(dialog)

    dialog = ft.AlertDialog(
        modal=True,
        bgcolor=tokens.surface,
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title=_dialog_title("Change Master Password", tokens, _close, icon=ICONS.PASSWORD),
        content=ft.Container(
            width=_dialog_width(page, 320),
            content=ft.Column(
                [
                    ft.Text(
                        "Changing the master password clears your Quick PIN so you can set a new one.",
                        size=12,
                        color=tokens.muted,
                    ),
                    current_field,
                    new_field,
                    confirm_field,
                ],
                spacing=10,
                tight=True,
            ),
        ),
        actions=[
            ft.TextButton("Cancel", on_click=_close, style=ghost_button_style(tokens)),
            flet_button(
                "Update Password",
                icon=ICONS.SAVE,
                on_click=_handle_save,
                style=primary_button_style(tokens),
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    show_dialog(dialog)


def open_pin_setup_dialog(
    *,
    tokens: ThemeTokens,
    pin_enabled: bool,
    show_dialog: Callable[[ft.AlertDialog], None],
    close_dialog: Callable[[ft.AlertDialog], None],
    on_save_pin: Callable[[str], bool],
    is_mobile: bool = False,
    page: ft.Page | None = None,
) -> None:
    """Open modal 6-dot PIN dialog adapted to platform (matches login_view.py)."""
    anim = smooth_anim(130)
    state = {
        "step": "create",
        "pin": "",
        "first_pin": "",
    }

    subtitle = ft.Text(
        f"Enter a new {PIN_LENGTH}-digit Quick PIN",
        size=13,
        color=tokens.muted,
        text_align=ft.TextAlign.CENTER,
    )
    status_label = ft.Text(
        "",
        size=12,
        color=tokens.danger,
        text_align=ft.TextAlign.CENTER,
        visible=False,
    )
    dots = [
        ft.Container(
            width=14,
            height=14,
            border_radius=999,
            bgcolor=tokens.surface,
            border=border_all(1.5, tokens.outline),
            animate=anim,
        )
        for _ in range(PIN_LENGTH)
    ]
    dots_row = ft.Row(dots, alignment=ft.MainAxisAlignment.CENTER, spacing=14)

    def _update_dots(error_flash: bool = False) -> None:
        pin_len = len(state["pin"])
        for idx, dot in enumerate(dots):
            if error_flash:
                dot.bgcolor = tokens.danger_soft
                dot.border = border_all(1.5, tokens.danger)
            elif idx < pin_len:
                dot.bgcolor = tokens.accent
                dot.border = border_all(1.5, tokens.accent)
            else:
                dot.bgcolor = tokens.surface
                dot.border = border_all(1.5, tokens.outline)
        _safe_update(dots_row)

    def _set_error(message: str) -> None:
        status_label.value = message
        status_label.visible = bool(message)
        _safe_update(status_label)

    def _close(_e=None) -> None:
        close_dialog(dialog)

    desktop_pin_input: ft.TextField | None = None

    def _sync_desktop_field() -> None:
        if desktop_pin_input is not None:
            desktop_pin_input.value = state["pin"]
            _safe_update(desktop_pin_input)

    def _reset_to_create() -> None:
        state["step"] = "create"
        state["pin"] = ""
        state["first_pin"] = ""
        subtitle.value = f"Enter a new {PIN_LENGTH}-digit Quick PIN"
        _set_error("")
        _update_dots()
        _sync_desktop_field()
        _safe_update(subtitle)

    def _submit_pin_if_complete() -> None:
        if len(state["pin"]) != PIN_LENGTH:
            return
        if state["step"] == "create":
            state["first_pin"] = state["pin"]
            state["pin"] = ""
            state["step"] = "confirm"
            subtitle.value = f"Confirm your {PIN_LENGTH}-digit Quick PIN"
            _update_dots()
            _sync_desktop_field()
            _safe_update(subtitle)
        else:
            if state["pin"] != state["first_pin"]:
                state["pin"] = ""
                state["first_pin"] = ""
                state["step"] = "create"
                subtitle.value = f"Enter a new {PIN_LENGTH}-digit Quick PIN"
                _set_error("PINs did not match. Try again.")
                _update_dots(error_flash=True)
                _sync_desktop_field()
                _safe_update(subtitle)
                return
            if not is_valid_pin(state["pin"]):
                _set_error(f"PIN must be exactly {PIN_LENGTH} digits.")
                return
            if on_save_pin(state["pin"]):
                close_dialog(dialog)

    if is_mobile:
        def _press_digit(digit: str) -> None:
            if len(state["pin"]) >= PIN_LENGTH:
                return
            _set_error("")
            state["pin"] += digit
            _update_dots()
            _submit_pin_if_complete()

        def _press_backspace(_e=None) -> None:
            if state["pin"]:
                state["pin"] = state["pin"][:-1]
                _set_error("")
                _update_dots()

        def _digit_key(digit: str) -> ft.Container:
            return ft.Container(
                width=64,
                height=52,
                border_radius=12,
                bgcolor=tokens.surface_raised,
                border=border_all(1, tokens.divider),
                alignment=alignment_center(),
                ink=True,
                animate=anim,
                on_click=lambda _e, d=digit: _press_digit(d),
                content=ft.Text(
                    digit,
                    size=20,
                    weight=ft.FontWeight.W_600,
                    color=tokens.text,
                    font_family=MONO_FONT,
                ),
            )

        def _action_key(label: str, on_click, icon=None) -> ft.Container:
            content: ft.Control = (
                ft.Icon(icon, size=20, color=tokens.muted)
                if icon is not None
                else ft.Text(label, size=12, weight=ft.FontWeight.W_600, color=tokens.muted)
            )
            return ft.Container(
                width=64,
                height=52,
                border_radius=12,
                bgcolor=tokens.surface,
                alignment=alignment_center(),
                ink=True,
                on_click=on_click,
                content=content,
            )

        input_body: ft.Control = ft.Column(
            [
                ft.Row([_digit_key("1"), _digit_key("2"), _digit_key("3")], alignment=ft.MainAxisAlignment.CENTER, spacing=10),
                ft.Row([_digit_key("4"), _digit_key("5"), _digit_key("6")], alignment=ft.MainAxisAlignment.CENTER, spacing=10),
                ft.Row([_digit_key("7"), _digit_key("8"), _digit_key("9")], alignment=ft.MainAxisAlignment.CENTER, spacing=10),
                ft.Row(
                    [
                        _action_key("Reset", lambda _e: _reset_to_create()),
                        _digit_key("0"),
                        _action_key("", _press_backspace, icon=icon_or("BACKSPACE_OUTLINED", ICONS.CLOSE)),
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                    spacing=10,
                ),
            ],
            spacing=10,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        dialog_width = _dialog_width(page, 310)
        extra_actions: list[ft.Control] = [
            ft.TextButton("Cancel", on_click=_close, style=ghost_button_style(tokens)),
        ]
    else:
        def _on_desktop_pin_change(e) -> None:
            raw = "".join(ch for ch in (e.control.value or "") if ch.isdigit())[:PIN_LENGTH]
            if raw != e.control.value:
                e.control.value = raw
                _safe_update(e.control)
            state["pin"] = raw
            _set_error("")
            _update_dots()
            _submit_pin_if_complete()

        desktop_pin_input = ft.TextField(
            hint_text="Type 6 digits",
            password=True,
            can_reveal_password=False,
            max_length=PIN_LENGTH,
            autofocus=True,
            text_align=ft.TextAlign.CENTER,
            keyboard_type=getattr(ft.KeyboardType, "NUMBER", None),
            text_style=ft.TextStyle(font_family=MONO_FONT, size=18, color=tokens.text, letter_spacing=6),
            border_color=tokens.divider,
            focused_border_color=tokens.accent,
            bgcolor=tokens.surface_raised,
            border_radius=10,
            width=220,
            on_change=_on_desktop_pin_change,
            on_submit=lambda _e: _submit_pin_if_complete(),
        )
        input_body = ft.Column(
            [
                desktop_pin_input,
                ft.Text("Auto-advances on the 6th digit", size=11, color=tokens.muted),
            ],
            spacing=6,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        )
        dialog_width = _dialog_width(page, 310)
        extra_actions = [
            ft.TextButton("Reset", on_click=lambda _e: _reset_to_create(), style=ghost_button_style(tokens, color=tokens.accent)),
            ft.TextButton("Cancel", on_click=_close, style=ghost_button_style(tokens)),
        ]

    dialog = ft.AlertDialog(
        modal=True,
        bgcolor=tokens.surface,
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title=_dialog_title(
            "Change Quick PIN" if pin_enabled else "Set Quick PIN",
            tokens,
            _close,
            icon=icon_or("PIN", ICONS.LOCK),
        ),
        content=ft.Container(
            width=dialog_width,
            content=ft.Column(
                [
                    subtitle,
                    ft.Container(height=28, alignment=alignment_center(), content=dots_row),
                    status_label,
                    input_body,
                    ft.Text(
                        "Stored separately in pin.passguard (5-attempt lockout).",
                        size=11,
                        color=tokens.muted,
                        text_align=ft.TextAlign.CENTER,
                    ),
                ],
                spacing=10,
                tight=True,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        ),
        actions=extra_actions,
        actions_alignment=ft.MainAxisAlignment.END,
    )
    show_dialog(dialog)


def open_vault_health_dialog(
    *,
    tokens: ThemeTokens,
    filter_key: str,
    entries: list[Entry],
    show_dialog: Callable[[ft.AlertDialog], None],
    close_dialog: Callable[[ft.AlertDialog], None],
    on_select_entry: Callable[[Entry], None] | None = None,
    page: ft.Page | None = None,
) -> ft.AlertDialog:
    """Open dismissible popup listing weak/empty or reused-password entries."""
    is_weak = filter_key == "weak"
    title_text = "Weak / Empty Passwords" if is_weak else "Reused Passwords"
    empty_text = (
        "No weak or empty passwords found."
        if is_weak
        else "No reused passwords found across your vault."
    )

    def _close(_e=None) -> None:
        close_dialog(dialog)

    if not entries:
        body: ft.Control = ft.Container(
            padding=padding_symmetric(horizontal=8, vertical=20),
            alignment=alignment_center(),
            content=ft.Column(
                [
                    ft.Icon(ICONS.CHECK_CIRCLE, color=tokens.success, size=36),
                    ft.Text(empty_text, color=tokens.text, size=14, weight=ft.FontWeight.W_600),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                tight=True,
            ),
        )
    else:
        rows: list[ft.Control] = []
        for entry in entries:
            def _open_item(_e, item=entry) -> None:
                _close()
                if on_select_entry is not None:
                    on_select_entry(item)

            rows.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=10, vertical=8),
                    border_radius=10,
                    bgcolor=tokens.surface_raised,
                    border=border_all(1, tokens.divider),
                    ink=True,
                    animate=smooth_anim(130),
                    on_click=_open_item if on_select_entry is not None else None,
                    content=ft.Row(
                        [
                            avatar_badge(entry.title or "?", size=34, font_size=14),
                            ft.Column(
                                [
                                    ft.Text(
                                        entry.title or "Untitled",
                                        size=14,
                                        weight=ft.FontWeight.W_600,
                                        color=tokens.text,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(
                                        entry.url or f"{len(entry.accounts)} account(s)",
                                        size=12,
                                        color=tokens.muted,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                ],
                                spacing=1,
                                expand=True,
                                tight=True,
                            ),
                            ft.Icon(
                                ICONS.CHEVRON_RIGHT if hasattr(ICONS, "CHEVRON_RIGHT") else ICONS.OPEN_IN_NEW,
                                size=18,
                                color=tokens.muted,
                            ),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        body = ft.Column(rows, spacing=8, tight=True, scroll=ft.ScrollMode.AUTO)

    dialog = ft.AlertDialog(
        modal=False,
        bgcolor=tokens.surface,
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title=_dialog_title(
            title_text,
            tokens,
            _close,
            icon=icon_or("WARNING_AMBER_ROUNDED", ICONS.WARNING),
        ),
        content=ft.Container(
            width=_dialog_width(page, 360),
            height=min(360, max(120, len(entries) * 64 + 16)),
            content=body,
        ),
        actions=[
            ft.TextButton("Close", on_click=_close, style=ghost_button_style(tokens)),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    show_dialog(dialog)
    return dialog


def open_trash_dialog(
    *,
    tokens: ThemeTokens,
    entries: list[Entry],
    show_dialog: Callable[[ft.AlertDialog], None],
    close_dialog: Callable[[ft.AlertDialog], None],
    on_restore: Callable[[Entry], None],
    on_delete_forever: Callable[[Entry], None],
    on_empty_trash: Callable[[], None],
    page: ft.Page | None = None,
) -> ft.AlertDialog:
    """Open dismissible Trash popup to restore or permanently delete entries."""

    def _close(_e=None) -> None:
        close_dialog(dialog)

    if not entries:
        body: ft.Control = ft.Container(
            padding=padding_symmetric(horizontal=8, vertical=24),
            alignment=alignment_center(),
            content=ft.Column(
                [
                    ft.Icon(icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE), color=tokens.muted, size=34),
                    ft.Text("Trash is empty", color=tokens.text, size=14, weight=ft.FontWeight.W_600),
                ],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=8,
                tight=True,
            ),
        )
    else:
        rows: list[ft.Control] = []
        for entry in entries:
            def _handle_restore(_e, item=entry) -> None:
                _close()
                on_restore(item)

            def _handle_delete(_e, item=entry) -> None:
                _close()
                on_delete_forever(item)

            date_label = (entry.deleted_at or "")[:10]
            subtitle_text = f"Deleted {date_label}" if date_label else f"{len(entry.accounts)} account(s)"
            rows.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=10, vertical=8),
                    border_radius=10,
                    bgcolor=tokens.surface_raised,
                    border=border_all(1, tokens.divider),
                    content=ft.Row(
                        [
                            avatar_badge(entry.title or "?", size=34, font_size=14),
                            ft.Column(
                                [
                                    ft.Text(
                                        entry.title or "Untitled",
                                        size=14,
                                        weight=ft.FontWeight.W_600,
                                        color=tokens.text,
                                        overflow=ft.TextOverflow.ELLIPSIS,
                                    ),
                                    ft.Text(subtitle_text, size=11, color=tokens.muted),
                                ],
                                spacing=1,
                                expand=True,
                                tight=True,
                            ),
                            ft.IconButton(
                                icon=icon_or("RESTORE_FROM_TRASH", icon_or("RESTORE", ICONS.REFRESH)),
                                icon_color=tokens.accent,
                                icon_size=19,
                                tooltip="Restore",
                                on_click=_handle_restore,
                                width=36,
                                height=36,
                            ),
                            ft.IconButton(
                                icon=icon_or("DELETE_FOREVER", ICONS.DELETE_OUTLINE),
                                icon_color=tokens.danger,
                                icon_size=19,
                                tooltip="Delete permanently",
                                on_click=_handle_delete,
                                width=36,
                                height=36,
                            ),
                        ],
                        spacing=6,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        body = ft.Column(rows, spacing=8, tight=True, scroll=ft.ScrollMode.HIDDEN)

    actions: list[ft.Control] = []
    if entries:
        actions.append(
            ft.TextButton(
                "Empty trash",
                on_click=lambda _e: (_close(), on_empty_trash()),
                style=ghost_button_style(tokens, color=tokens.danger),
            )
        )
    actions.append(ft.TextButton("Close", on_click=_close, style=ghost_button_style(tokens)))

    dialog = ft.AlertDialog(
        modal=False,
        bgcolor=tokens.surface,
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title=_dialog_title(
            f"Trash ({len(entries)})",
            tokens,
            _close,
            icon=icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE),
        ),
        content=ft.Container(
            width=_dialog_width(page, 380),
            height=min(360, max(120, len(entries) * 64 + 16)),
            content=body,
        ),
        actions=actions,
        actions_alignment=ft.MainAxisAlignment.SPACE_BETWEEN if entries else ft.MainAxisAlignment.END,
    )
    show_dialog(dialog)
    return dialog


def _compact_summary_text(raw: str) -> str:
    """Turn multi-line vault summary into concise readable copy without middle dots."""
    values: dict[str, str] = {}
    for line in raw.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            values[k.strip().lower()] = v.strip()
    entries = values.get("entries", "0")
    backups = values.get("backups", "0/3")
    size = values.get("size", "0 bytes")
    return f"{entries} entries, {backups} backups, {size}"


def build_settings_view(
    *,
    tokens: ThemeTokens = LIGHT_TOKENS,
    app_version: str,
    ui_theme: str,
    theme_mode: str = "light",
    accent: str = "teal",
    is_mobile: bool,
    native_android: bool,
    pin_enabled: bool,
    idle_lock_seconds: int,
    clipboard_clear_seconds: int,
    default_sort_mode: str,
    weak_count: int,
    reused_count: int,
    trash_count: int = 0,
    vault_summary: str,
    export_path_field: ft.TextField,
    choose_export_path_btn: ft.Control,
    export_to_folder_btn: ft.Control,
    save_as_btn: ft.Control,
    import_btn: ft.Control,
    verify_backups_btn: ft.Control,
    check_updates_btn: ft.Control,
    on_toggle_theme: Callable | None = None,
    on_set_theme_mode: Callable[[str], None] | None = None,
    on_set_accent: Callable[[str], None] | None = None,
    on_set_idle_lock: Callable[[int], None],
    on_set_clipboard_clear: Callable[[int], None],
    on_set_sort_mode: Callable[[str], None],
    on_open_filter: Callable[[str], None],
    on_open_trash: Callable[[], None] | None = None,
    on_open_lan_transfer: Callable[[], None] | None = None,
    on_open_change_password: Callable,
    on_open_pin_setup: Callable | None = None,
    on_remove_pin: Callable | None = None,
) -> ft.Container:
    """Build the flat, single-axis Settings view (no nested card kit)."""
    sections: list[ft.Control] = []
    if not is_mobile:
        sections.append(
            ft.Text("Settings", color=tokens.text, size=22, weight=ft.FontWeight.BOLD)
        )

    # 1. Security
    security_rows: list[ft.Control] = []
    if on_open_pin_setup is not None:
        pin_controls: list[ft.Control] = [
            ft.Container(
                padding=padding_symmetric(horizontal=8, vertical=2),
                border_radius=999,
                bgcolor=tokens.accent_soft if pin_enabled else tokens.surface_raised,
                content=ft.Text(
                    "On" if pin_enabled else "Off",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=tokens.accent if pin_enabled else tokens.muted,
                ),
            ),
            ft.OutlinedButton(
                content="Change" if pin_enabled else "Set PIN",
                on_click=on_open_pin_setup,
                style=outlined_button_style(tokens, accent=True),
            ),
        ]
        if pin_enabled and on_remove_pin is not None:
            pin_controls.append(
                ft.IconButton(
                    icon=icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE),
                    icon_color=tokens.danger,
                    icon_size=18,
                    tooltip="Remove Quick PIN",
                    on_click=on_remove_pin,
                    width=34,
                    height=34,
                )
            )
        security_rows.append(
            _row_item(
                "Quick PIN",
                ft.Row(pin_controls, spacing=6, tight=True, vertical_alignment=ft.CrossAxisAlignment.CENTER),
                tokens,
                is_mobile,
            )
        )

    security_rows.extend(
        [
            _row_item(
                "Master password",
                ft.OutlinedButton(
                    content="Change",
                    on_click=on_open_change_password,
                    style=outlined_button_style(tokens),
                ),
                tokens,
                is_mobile,
            ),
            _row_item(
                "Auto-lock",
                _segmented_control(IDLE_LOCK_OPTIONS, idle_lock_seconds, tokens, on_set_idle_lock),
                tokens,
                is_mobile,
                stack_on_mobile=True,
            ),
            _row_item(
                "Clipboard clear",
                _segmented_control(CLIPBOARD_CLEAR_OPTIONS, clipboard_clear_seconds, tokens, on_set_clipboard_clear),
                tokens,
                is_mobile,
                stack_on_mobile=True,
            ),
        ]
    )
    sections.append(
        ft.Column([_section_header("Security", tokens), *security_rows], spacing=10, tight=True)
    )

    # 2. Appearance (focal point: Mode segmented control + Accent swatches)
    def _handle_mode_select(new_mode: str) -> None:
        if on_set_theme_mode is not None:
            on_set_theme_mode(new_mode)
        elif on_toggle_theme is not None:
            on_toggle_theme(None)

    mode_control = _segmented_control(
        tuple((m, _THEME_MODE_LABELS[m]) for m in THEME_MODES),
        theme_mode if theme_mode in THEME_MODES else ui_theme,
        tokens,
        _handle_mode_select,
    )
    sort_dropdown = ft.Dropdown(
        value=default_sort_mode,
        options=[ft.dropdown.Option(key=mode, text=label) for mode, label in SORT_OPTIONS],
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        text_size=13,
        dense=True,
        width=184 if not is_mobile else None,
        content_padding=padding_symmetric(horizontal=10, vertical=6),
        on_select=lambda e: on_set_sort_mode(e.control.value or "title_asc"),
    )
    try:
        sort_dropdown.on_change = lambda e: on_set_sort_mode(e.control.value or "title_asc")
    except Exception:
        pass

    appearance_rows: list[ft.Control] = [
        _row_item("Theme", mode_control, tokens, is_mobile, stack_on_mobile=True),
    ]
    if on_set_accent is not None:
        appearance_rows.append(
            _row_item(
                "Accent",
                _accent_swatches(accent, ui_theme, tokens, on_set_accent),
                tokens,
                is_mobile,
            )
        )
    appearance_rows.append(
        _row_item("Default sort", sort_dropdown, tokens, is_mobile, stack_on_mobile=True)
    )
    sections.append(
        ft.Column([_section_header("Appearance", tokens), *appearance_rows], spacing=10, tight=True)
    )

    # 3. Vault & Backup (merged cleanly without redundant bordered sub-cards)
    def _health_link(count: int, label: str, filter_key: str) -> ft.Container:
        is_warn = count > 0
        fg = tokens.danger if is_warn else tokens.accent
        return ft.Container(
            padding=padding_symmetric(horizontal=10, vertical=6),
            border_radius=8,
            bgcolor=tokens.warning_soft if is_warn else tokens.surface_raised,
            ink=True,
            animate=smooth_anim(130),
            on_click=lambda _e, fk=filter_key: on_open_filter(fk),
            content=ft.Row(
                [
                    ft.Text(str(count), size=14, weight=ft.FontWeight.BOLD, color=fg, font_family=MONO_FONT),
                    ft.Text(label, size=12, color=tokens.text),
                ],
                spacing=6,
                tight=True,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

    health_chips_row = ft.Row(
        [
            _health_link(weak_count, "weak", "weak"),
            _health_link(reused_count, "reused", "reused"),
        ],
        spacing=8,
        tight=True,
    )
    vault_health_row: ft.Control = (
        ft.Column(
            [health_chips_row, verify_backups_btn],
            spacing=8,
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        if is_mobile
        else ft.Row(
            [
                health_chips_row,
                ft.Container(expand=True),
                verify_backups_btn,
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
    )
    vault_rows: list[ft.Control] = [
        vault_health_row,
        ft.Text(
            _compact_summary_text(vault_summary),
            size=12,
            color=tokens.muted,
            font_family=MONO_FONT,
        ),
    ]
    if on_open_trash is not None:
        vault_rows.append(
            _row_item(
                "Trash",
                ft.Row(
                    [
                        ft.Container(
                            padding=padding_symmetric(horizontal=8, vertical=2),
                            border_radius=999,
                            bgcolor=tokens.surface_raised,
                            content=ft.Text(
                                str(trash_count),
                                size=11,
                                font_family=MONO_FONT,
                                weight=ft.FontWeight.W_600,
                                color=tokens.text if trash_count > 0 else tokens.muted,
                            ),
                        ),
                        ft.OutlinedButton(
                            content="Open",
                            on_click=lambda _e: on_open_trash(),
                            style=outlined_button_style(tokens),
                        ),
                    ],
                    spacing=8,
                    tight=True,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                tokens,
                is_mobile,
            )
        )
    if on_open_lan_transfer is not None:
        vault_rows.append(
            _row_item(
                "Wi-Fi transfer (LAN)",
                ft.OutlinedButton(
                    content="Transfer",
                    icon=icon_or("WIFI_ROUNDED", ICONS.UPLOAD),
                    on_click=lambda _e: on_open_lan_transfer(),
                    style=outlined_button_style(tokens, accent=True),
                ),
                tokens,
                is_mobile,
            )
        )
    if native_android:
        vault_rows.append(ft.Row([save_as_btn, import_btn], spacing=8, tight=True))
    else:
        vault_rows.append(ft.Row([export_path_field, choose_export_path_btn], spacing=8))
        vault_rows.append(
            ft.Column([export_to_folder_btn, save_as_btn, import_btn], spacing=8, tight=True)
            if is_mobile
            else ft.Row([export_to_folder_btn, save_as_btn, import_btn], spacing=8, tight=True)
        )
    sections.append(
        ft.Column([_section_header("Vault & backup", tokens), *vault_rows], spacing=10, tight=True)
    )

    # 4. About & Updates
    sections.append(
        ft.Column(
            [
                _section_header("About", tokens),
                _row_item(
                    f"PassGuard v{app_version}",
                    check_updates_btn,
                    tokens,
                    is_mobile,
                ),
            ],
            spacing=10,
            tight=True,
        )
    )

    body = ft.Container(
        padding=padding_only(bottom=20, right=4),
        content=ft.Column(
            [
                ft.Container(
                    width=620 if not is_mobile else None,
                    content=ft.Column(sections, spacing=22, tight=True),
                )
            ],
            spacing=0,
            tight=True,
        ),
    )

    return ft.Container(
        expand=True,
        padding=padding_only(top=4 if not is_mobile else 0, bottom=16),
        content=ft.Column(
            [body],
            expand=True,
            spacing=0,
            scroll=ft.ScrollMode.HIDDEN,
        ),
    )
