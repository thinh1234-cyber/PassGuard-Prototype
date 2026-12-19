"""Reusable Password Generator UI and modal dialog for PassGuard Prototype."""

from __future__ import annotations

from typing import Callable

import flet as ft

from src.passwords import generate_password
from src.ui.components import strength_meter
from src.ui.theme import (
    ICONS,
    LIGHT_TOKENS,
    MONO_FONT,
    ThemeTokens,
    border_all,
    flet_button,
    icon_or,
    padding_symmetric,
)


def _safe_update(*controls: ft.Control) -> None:
    """Update Flet controls only when attached to a live page."""
    for control in controls:
        try:
            if getattr(control, "page", None) is not None:
                control.update()
        except Exception:
            pass


def _open_modal(page, dialog: ft.AlertDialog, show_dialog=None) -> None:
    if show_dialog is not None:
        show_dialog(dialog)
        return
    if hasattr(page, "show_dialog"):
        page.show_dialog(dialog)
    elif hasattr(page, "open"):
        page.open(dialog)
    else:
        page.dialog = dialog
        dialog.open = True
        page.update()


def _close_modal(page, dialog: ft.AlertDialog, close_dialog=None) -> None:
    if close_dialog is not None:
        close_dialog()
        return
    if hasattr(page, "pop_dialog"):
        page.pop_dialog()
    elif hasattr(page, "close"):
        page.close(dialog)
    else:
        dialog.open = False
        page.update()


def build_generator_content(
    tokens: ThemeTokens = LIGHT_TOKENS,
    on_copy: Callable[[str], None] | None = None,
    on_use: Callable[[str], None] | None = None,
    initial_length: int = 20,
) -> ft.Container:
    """Build a reusable, token-aware Password Generator panel."""
    clamped_length = max(12, min(48, int(initial_length)))
    state = {
        "length": clamped_length,
        "use_upper": True,
        "use_lower": True,
        "use_digits": True,
        "use_symbols": True,
        "avoid_ambiguous": True,
        "password": "",
    }

    password_text = ft.Text(
        "",
        font_family=MONO_FONT,
        size=17,
        weight=ft.FontWeight.W_600,
        color=tokens.text,
        selectable=True,
    )

    length_badge = ft.Text(
        f"{clamped_length} chars",
        font_family=MONO_FONT,
        size=12,
        weight=ft.FontWeight.W_600,
        color=tokens.accent,
    )

    validation_text = ft.Text(
        "",
        size=12,
        color=tokens.warning,
        visible=False,
    )

    meter_holder = ft.Container()

    def _compute_password() -> str:
        return generate_password(
            length=state["length"],
            use_upper=state["use_upper"],
            use_lower=state["use_lower"],
            use_digits=state["use_digits"],
            use_symbols=state["use_symbols"],
            avoid_ambiguous=state["avoid_ambiguous"],
        )

    def _refresh_preview() -> None:
        pwd = _compute_password()
        state["password"] = pwd
        password_text.value = pwd
        meter_holder.content = strength_meter(pwd, tokens)
        _safe_update(password_text, meter_holder, length_badge, validation_text)

    def _set_validation(message: str) -> None:
        validation_text.value = message
        validation_text.visible = bool(message)
        _safe_update(validation_text)

    def on_slider_change(e) -> None:
        new_length = int(round(e.control.value))
        state["length"] = new_length
        length_badge.value = f"{new_length} chars"
        e.control.label = str(new_length)
        _set_validation("")
        _refresh_preview()

    group_keys = ("use_upper", "use_lower", "use_digits", "use_symbols")

    def _make_group_handler(key: str):
        def _handler(e) -> None:
            new_val = bool(e.control.value)
            if not new_val:
                other_enabled = any(state[k] for k in group_keys if k != key)
                if not other_enabled:
                    # Keep at least one character group enabled.
                    e.control.value = True
                    _safe_update(e.control)
                    _set_validation("Keep at least one character group enabled.")
                    return
            state[key] = new_val
            _set_validation("")
            _refresh_preview()

        return _handler

    def on_ambiguous_change(e) -> None:
        state["avoid_ambiguous"] = bool(e.control.value)
        _set_validation("")
        _refresh_preview()

    cb_upper = ft.Checkbox(
        label="Uppercase (A-Z)",
        value=state["use_upper"],
        active_color=tokens.accent,
        on_change=_make_group_handler("use_upper"),
    )
    cb_lower = ft.Checkbox(
        label="Lowercase (a-z)",
        value=state["use_lower"],
        active_color=tokens.accent,
        on_change=_make_group_handler("use_lower"),
    )
    cb_digits = ft.Checkbox(
        label="Digits (0-9)",
        value=state["use_digits"],
        active_color=tokens.accent,
        on_change=_make_group_handler("use_digits"),
    )
    cb_symbols = ft.Checkbox(
        label="Symbols (!@#)",
        value=state["use_symbols"],
        active_color=tokens.accent,
        on_change=_make_group_handler("use_symbols"),
    )
    cb_ambiguous = ft.Checkbox(
        label="Avoid ambiguous (0O1lI)",
        value=state["avoid_ambiguous"],
        active_color=tokens.accent,
        on_change=on_ambiguous_change,
    )

    length_slider = ft.Slider(
        min=12,
        max=48,
        divisions=36,
        value=clamped_length,
        label=str(clamped_length),
        active_color=tokens.accent,
        inactive_color=tokens.surface_raised,
        on_change=on_slider_change,
    )

    def handle_regenerate(_e) -> None:
        _set_validation("")
        _refresh_preview()

    def handle_copy(_e) -> None:
        if on_copy is not None:
            on_copy(state["password"])

    def handle_use(_e) -> None:
        if on_use is not None:
            on_use(state["password"])

    # Seed initial preview value and strength meter.
    _refresh_preview()

    preview_box = ft.Container(
        bgcolor=tokens.surface_raised,
        border=border_all(1, tokens.outline),
        border_radius=10,
        padding=padding_symmetric(horizontal=14, vertical=14),
        content=ft.Row(
            [
                ft.Container(content=password_text, expand=True),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    action_controls: list[ft.Control] = [
        ft.OutlinedButton(
            content="Regenerate",
            icon=icon_or("REFRESH", ICONS.REFRESH),
            on_click=handle_regenerate,
            style=ft.ButtonStyle(
                color=tokens.text,
                side=ft.BorderSide(1, tokens.outline),
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
        ),
        ft.OutlinedButton(
            content="Copy",
            icon=icon_or("CONTENT_COPY", ICONS.COPY),
            on_click=handle_copy,
            style=ft.ButtonStyle(
                color=tokens.accent,
                side=ft.BorderSide(1, tokens.accent),
                shape=ft.RoundedRectangleBorder(radius=8),
            ),
        ),
    ]
    if on_use is not None:
        action_controls.append(
            flet_button(
                "Use password",
                icon=icon_or("CHECK", ICONS.CHECK),
                on_click=handle_use,
                bgcolor=tokens.accent,
                color=tokens.on_accent,
                elevation=0,
                style=ft.ButtonStyle(
                    shape=ft.RoundedRectangleBorder(radius=8),
                    padding=padding_symmetric(horizontal=16, vertical=0),
                ),
            )
        )

    return ft.Container(
        bgcolor=tokens.surface,
        padding=padding_symmetric(horizontal=4, vertical=4),
        content=ft.Column(
            [
                preview_box,
                meter_holder,
                ft.Container(height=2),
                ft.Row(
                    [
                        ft.Text(
                            "Length",
                            size=13,
                            weight=ft.FontWeight.W_600,
                            color=tokens.text,
                        ),
                        length_badge,
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                length_slider,
                ft.Text(
                    "Character groups",
                    size=13,
                    weight=ft.FontWeight.W_600,
                    color=tokens.text,
                ),
                ft.ResponsiveRow(
                    [
                        ft.Container(col={"xs": 12, "sm": 6}, content=cb_upper),
                        ft.Container(col={"xs": 12, "sm": 6}, content=cb_lower),
                        ft.Container(col={"xs": 12, "sm": 6}, content=cb_digits),
                        ft.Container(col={"xs": 12, "sm": 6}, content=cb_symbols),
                    ],
                    spacing=4,
                    run_spacing=0,
                ),
                cb_ambiguous,
                validation_text,
                ft.Container(height=4),
                ft.Row(
                    action_controls,
                    wrap=True,
                    spacing=8,
                    run_spacing=8,
                    alignment=ft.MainAxisAlignment.END,
                ),
            ],
            spacing=10,
            tight=True,
        ),
    )


def open_generator_dialog(
    page,
    tokens: ThemeTokens = LIGHT_TOKENS,
    on_copy: Callable[[str], None] | None = None,
    on_use: Callable[[str], None] | None = None,
    show_dialog=None,
    close_dialog=None,
    initial_length: int = 20,
) -> ft.AlertDialog:
    """Open the Password Generator inside a modal AlertDialog."""
    dialog_ref: dict[str, ft.AlertDialog | None] = {"dialog": None}

    def _close(_e=None) -> None:
        if dialog_ref["dialog"] is not None:
            _close_modal(page, dialog_ref["dialog"], close_dialog=close_dialog)

    wrapped_on_use = None
    if on_use is not None:

        def _use_and_close(password: str) -> None:
            on_use(password)
            _close()

        wrapped_on_use = _use_and_close

    content = build_generator_content(
        tokens=tokens,
        on_copy=on_copy,
        on_use=wrapped_on_use,
        initial_length=initial_length,
    )

    dialog = ft.AlertDialog(
        modal=False,
        bgcolor=tokens.surface,
        title=ft.Row(
            [
                ft.Row(
                    [
                        ft.Icon(
                            icon_or("PASSWORD", ICONS.KEY),
                            color=tokens.accent,
                            size=20,
                        ),
                        ft.Text(
                            "Password generator",
                            color=tokens.text,
                            size=18,
                            weight=ft.FontWeight.W_600,
                        ),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
                ft.IconButton(
                    icon=icon_or("CLOSE", ICONS.CLOSE),
                    icon_color=tokens.muted,
                    icon_size=18,
                    tooltip="Close",
                    on_click=_close,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            width=460,
            content=content,
        ),
    )
    dialog_ref["dialog"] = dialog
    _open_modal(page, dialog, show_dialog=show_dialog)
    return dialog
