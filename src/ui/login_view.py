"""Minimalist Mineral Light Login & 6-digit Quick PIN UI for PassGuard Prototype.

Supports Mode A1 security:
- First run (new vault): Create master password -> Create & confirm 6-digit PIN.
- Returning run with PIN: 6-dot PIN pad (auto-unlocks on 6th digit).
- Returning run without PIN: Master password unlock -> offer quick 6-digit PIN setup.
- Fallback: Switch to master password anytime; 5 wrong PIN attempts removes `pin.passguard`.
"""

from __future__ import annotations

import asyncio
import os
import traceback

import flet as ft

from src.pin_store import PIN_LENGTH, PinLockedOutError, PinStore
from src.ui.theme import (
    ICONS,
    LIGHT_TOKENS,
    MONO_FONT,
    ThemeTokens,
    alignment_center,
    border_all,
    flet_button,
    icon_or,
    padding_symmetric,
)


def vault_exists_on_disk(storage) -> bool:
    """Return True if a main vault file or any backup slot exists."""
    if os.path.exists(storage.filepath):
        return True
    try:
        return any(os.path.exists(path) for path in storage.backup_paths())
    except Exception:
        return False


def _is_mobile_page(page: ft.Page) -> bool:
    platform = str(getattr(page, "platform", "")).lower()
    if "android" in platform or "ios" in platform:
        return True
    width = getattr(page, "width", None)
    return bool(width and width < 640)


def build_login_view(
    page: ft.Page,
    storage,
    on_unlocked,
    tokens: ThemeTokens = LIGHT_TOKENS,
    pin_store: PinStore | None = None,
):
    """Build and mount the sleek PIN / Master Password login screen on `page`."""
    if pin_store is None:
        pin_store = PinStore(storage.filepath)

    is_existing = vault_exists_on_disk(storage)
    initial_mode = (
        "pin_unlock"
        if (is_existing and pin_store.exists())
        else ("password_unlock" if is_existing else "password_create")
    )

    state = {
        "mode": initial_mode,
        "pin": "",
        "pending_pin": "",
        "pending_vault": None,
        "pending_master": None,
        "busy": False,
        "error": "",
    }

    show_numpad = _is_mobile_page(page)

    page.controls.clear()
    page.bgcolor = tokens.bg
    page.vertical_alignment = ft.MainAxisAlignment.CENTER
    page.horizontal_alignment = ft.CrossAxisAlignment.CENTER

    # Reusable controls updated in place for crisp 60fps interaction.
    seal = ft.Image(
        src="icons/brand_seal.svg",
        width=56,
        height=56,
        fit=getattr(ft.BoxFit, "CONTAIN", None),
    )
    brand_title = ft.Text(
        "PassGuard",
        size=22,
        weight=ft.FontWeight.BOLD,
        color=tokens.text,
        text_align=ft.TextAlign.CENTER,
    )
    subtitle_label = ft.Text(
        "",
        size=14,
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
        )
        for _ in range(PIN_LENGTH)
    ]
    dots_row = ft.Row(
        dots,
        alignment=ft.MainAxisAlignment.CENTER,
        spacing=14,
    )
    spinner = ft.ProgressRing(width=20, height=20, stroke_width=2.5, color=tokens.accent)
    pin_indicator_slot = ft.Container(
        height=30,
        alignment=alignment_center(),
        content=dots_row,
    )

    password_field = ft.TextField(
        label="Master password",
        password=True,
        can_reveal_password=True,
        bgcolor=tokens.surface,
        border_color=tokens.outline,
        focused_border_color=tokens.accent,
        border_radius=10,
        color=tokens.text,
        label_style=ft.TextStyle(color=tokens.muted),
        text_style=ft.TextStyle(color=tokens.text, font_family=MONO_FONT, size=15),
        content_padding=padding_symmetric(horizontal=14, vertical=16),
    )

    primary_btn = flet_button(
        "Unlock",
        height=48,
        elevation=0,
        bgcolor=tokens.accent,
        color=tokens.on_accent,
        style=ft.ButtonStyle(shape=ft.RoundedRectangleBorder(radius=10)),
    )
    secondary_link = ft.TextButton(
        "",
        style=ft.ButtonStyle(color=tokens.accent),
    )

    def cleanup_keyboard():
        try:
            page.on_keyboard_event = None
        except Exception:
            pass

    def finish_unlock(vault, master_password: str):
        cleanup_keyboard()
        on_unlocked(vault, master_password)

    def update_dots(error_flash: bool = False):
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

    def set_status(message: str, is_error: bool = True):
        state["error"] = message
        status_label.value = message
        status_label.color = tokens.danger if is_error else tokens.muted
        status_label.visible = bool(message)

    def set_busy(active: bool):
        state["busy"] = active
        pin_indicator_slot.content = spinner if active else dots_row
        password_field.disabled = active
        primary_btn.disabled = active
        page.update()

    def run_async(coro_fn):
        if hasattr(page, "run_task"):
            page.run_task(coro_fn)
        else:
            asyncio.create_task(coro_fn())

    async def handle_pin_unlock():
        pin = state["pin"]
        set_busy(True)
        try:
            master_password = await asyncio.to_thread(pin_store.unlock_with_pin, pin)
            vault = await asyncio.to_thread(storage.load, master_password)
            finish_unlock(vault, master_password)
        except PinLockedOutError as locked_ex:
            state["pin"] = ""
            state["mode"] = "password_unlock"
            set_status(str(locked_ex), is_error=True)
            set_busy(False)
            render()
        except ValueError as ve:
            state["pin"] = ""
            set_status(str(ve), is_error=True)
            update_dots(error_flash=True)
            set_busy(False)
            page.update()
        except Exception as ex:
            set_busy(False)
            page.controls.clear()
            page.add(
                ft.Container(
                    expand=True,
                    padding=24,
                    bgcolor=tokens.bg,
                    content=ft.Text(
                        f"Unexpected error: {ex}\n\n{traceback.format_exc()}",
                        color=tokens.danger,
                        font_family=MONO_FONT,
                        selectable=True,
                    ),
                )
            )
            page.update()

    async def handle_pin_save():
        pin = state["pin"]
        vault = state["pending_vault"]
        master_password = state["pending_master"]
        set_busy(True)
        try:
            await asyncio.to_thread(pin_store.save_pin, pin, master_password)
            finish_unlock(vault, master_password)
        except Exception as ex:
            state["pin"] = ""
            state["pending_pin"] = ""
            state["mode"] = "pin_create"
            set_status(f"Could not save PIN: {ex}", is_error=True)
            set_busy(False)
            render()

    def handle_pin_complete():
        mode = state["mode"]
        pin = state["pin"]
        if mode == "pin_unlock":
            run_async(handle_pin_unlock)
        elif mode == "pin_create":
            state["pending_pin"] = pin
            state["pin"] = ""
            state["mode"] = "pin_confirm"
            set_status("")
            render()
        elif mode == "pin_confirm":
            if pin == state["pending_pin"]:
                run_async(handle_pin_save)
            else:
                state["pin"] = ""
                state["pending_pin"] = ""
                state["mode"] = "pin_create"
                set_status("PINs do not match. Try again.", is_error=True)
                render()

    def append_digit(digit: str):
        if state["busy"] or state["mode"] not in ("pin_unlock", "pin_create", "pin_confirm"):
            return
        if len(state["pin"]) >= PIN_LENGTH:
            return
        if state["error"]:
            set_status("")
        state["pin"] += digit
        update_dots(error_flash=False)
        page.update()
        if len(state["pin"]) == PIN_LENGTH:
            handle_pin_complete()

    def backspace_digit(e=None):
        if state["busy"] or state["mode"] not in ("pin_unlock", "pin_create", "pin_confirm"):
            return
        if state["pin"]:
            state["pin"] = state["pin"][:-1]
            update_dots(error_flash=False)
            page.update()

    async def handle_password_submit():
        if state["busy"]:
            return
        password = password_field.value or ""
        if not password:
            set_status("Enter your master password.", is_error=True)
            page.update()
            return
        if state["mode"] == "password_create" and len(password) < 8:
            set_status("Use at least 8 characters.", is_error=True)
            page.update()
            return

        set_status("")
        set_busy(True)
        try:
            vault = await asyncio.to_thread(storage.load, password)
            if not pin_store.exists():
                state["pending_vault"] = vault
                state["pending_master"] = password
                state["pin"] = ""
                state["pending_pin"] = ""
                state["mode"] = "pin_create"
                password_field.value = ""
                set_busy(False)
                render()
                return
            finish_unlock(vault, password)
        except ValueError as ve:
            set_busy(False)
            password_field.value = ""
            set_status(str(ve), is_error=True)
            page.update()
            try:
                password_field.focus()
            except Exception:
                pass
        except Exception as ex:
            set_busy(False)
            page.controls.clear()
            page.add(
                ft.Container(
                    expand=True,
                    padding=24,
                    bgcolor=tokens.bg,
                    content=ft.Text(
                        f"Unexpected error: {ex}\n\n{traceback.format_exc()}",
                        color=tokens.danger,
                        font_family=MONO_FONT,
                        selectable=True,
                    ),
                )
            )
            page.update()

    def on_password_submit(e=None):
        run_async(handle_password_submit)

    def switch_to_password(e=None):
        if state["busy"]:
            return
        state["pin"] = ""
        state["mode"] = "password_unlock"
        set_status("")
        render()

    def switch_to_pin(e=None):
        if state["busy"] or not pin_store.exists():
            return
        state["pin"] = ""
        state["mode"] = "pin_unlock"
        set_status("")
        render()

    def skip_pin_setup(e=None):
        if state["busy"]:
            return
        vault = state["pending_vault"]
        master_password = state["pending_master"]
        if vault is not None and master_password:
            finish_unlock(vault, master_password)

    def build_key_button(digit: str) -> ft.Container:
        return ft.Container(
            width=70,
            height=58,
            border_radius=14,
            bgcolor=tokens.surface,
            border=border_all(1, tokens.divider),
            alignment=alignment_center(),
            ink=True,
            on_click=lambda e, d=digit: append_digit(d),
            content=ft.Text(
                digit,
                size=22,
                weight=ft.FontWeight.W_600,
                color=tokens.text,
            ),
        )

    def build_numpad() -> ft.Column:
        mode = state["mode"]
        if mode == "pin_unlock":
            left_btn = ft.Container(
                width=70,
                height=58,
                border_radius=14,
                alignment=alignment_center(),
                ink=True,
                on_click=switch_to_password,
                content=ft.Text("PW", size=14, weight=ft.FontWeight.W_600, color=tokens.accent),
            )
        else:
            left_btn = ft.Container(width=70, height=58)

        backspace_btn = ft.Container(
            width=70,
            height=58,
            border_radius=14,
            alignment=alignment_center(),
            ink=True,
            on_click=backspace_digit,
            content=ft.Icon(
                icon_or("BACKSPACE_OUTLINED", icon_or("BACKSPACE", ICONS.ARROW_BACK)),
                size=22,
                color=tokens.muted,
            ),
        )

        rows = [
            [build_key_button("1"), build_key_button("2"), build_key_button("3")],
            [build_key_button("4"), build_key_button("5"), build_key_button("6")],
            [build_key_button("7"), build_key_button("8"), build_key_button("9")],
            [left_btn, build_key_button("0"), backspace_btn],
        ]
        return ft.Column(
            [ft.Row(row, alignment=ft.MainAxisAlignment.CENTER, spacing=12) for row in rows],
            spacing=10,
            tight=True,
        )

    def on_keyboard(e):
        if state["busy"] or state["mode"] not in ("pin_unlock", "pin_create", "pin_confirm"):
            return
        key = str(getattr(e, "key", "") or "")
        if len(key) == 1 and key.isdigit():
            append_digit(key)
        elif key.lower().startswith("numpad ") and key[-1].isdigit():
            append_digit(key[-1])
        elif key.lower() == "backspace":
            backspace_digit()

    try:
        page.on_keyboard_event = on_keyboard
    except Exception:
        pass

    password_field.on_submit = on_password_submit
    primary_btn.on_click = on_password_submit

    def render():
        mode = state["mode"]
        is_pin_mode = mode in ("pin_unlock", "pin_create", "pin_confirm")
        body_controls: list = [
            ft.Column(
                [seal, brand_title, subtitle_label],
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=6,
            ),
        ]

        if is_pin_mode:
            if mode == "pin_unlock":
                subtitle_label.value = "Enter your PIN"
                secondary_link.content = "Use master password"
                secondary_link.on_click = switch_to_password
                secondary_link.visible = not show_numpad
            elif mode == "pin_create":
                subtitle_label.value = f"Create a {PIN_LENGTH}-digit PIN"
                secondary_link.content = "Skip for now"
                secondary_link.on_click = skip_pin_setup
                secondary_link.visible = True
            else:
                subtitle_label.value = "Confirm your PIN"
                secondary_link.content = "Start over"
                secondary_link.on_click = lambda e: (
                    state.__setitem__("pin", ""),
                    state.__setitem__("pending_pin", ""),
                    state.__setitem__("mode", "pin_create"),
                    set_status(""),
                    render(),
                )
                secondary_link.visible = True

            update_dots(error_flash=False)
            pin_indicator_slot.content = spinner if state["busy"] else dots_row
            body_controls.extend(
                [
                    ft.Container(height=6),
                    pin_indicator_slot,
                    status_label,
                ]
            )
            if show_numpad:
                body_controls.extend([ft.Container(height=6), build_numpad()])
            if secondary_link.visible:
                body_controls.append(
                    ft.Row([secondary_link], alignment=ft.MainAxisAlignment.CENTER)
                )
        else:
            if mode == "password_create":
                subtitle_label.value = "Create master password"
                primary_btn.content = "Continue"
                secondary_link.visible = False
            else:
                subtitle_label.value = "Enter master password"
                primary_btn.content = "Unlock"
                secondary_link.content = "Use Quick PIN"
                secondary_link.on_click = switch_to_pin
                secondary_link.visible = pin_store.exists()

            body_controls.extend(
                [
                    ft.Container(height=6),
                    password_field,
                    status_label,
                    primary_btn,
                ]
            )
            if state["busy"]:
                body_controls.append(
                    ft.Row([spinner], alignment=ft.MainAxisAlignment.CENTER)
                )
            if secondary_link.visible:
                body_controls.append(
                    ft.Row([secondary_link], alignment=ft.MainAxisAlignment.CENTER)
                )

        def _card_width(target: int) -> int:
            page_width = getattr(page, "width", None)
            if isinstance(page_width, (int, float)) and page_width > 0:
                return min(target, max(260, int(page_width) - 40))
            return target

        if show_numpad and is_pin_mode:
            container = ft.Container(
                width=_card_width(340),
                padding=padding_symmetric(horizontal=16, vertical=20),
                content=ft.Column(
                    body_controls,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=10,
                ),
            )
        else:
            container = ft.Container(
                width=_card_width(380),
                padding=32,
                border_radius=18,
                bgcolor=tokens.surface,
                border=border_all(1, tokens.divider),
                content=ft.Column(
                    body_controls,
                    tight=True,
                    horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
                    spacing=12,
                ),
            )

        page.controls.clear()
        page.add(
            ft.SafeArea(
                expand=True,
                content=ft.Container(
                    expand=True,
                    padding=20,
                    bgcolor=tokens.bg,
                    alignment=alignment_center(),
                    content=container,
                ),
            )
        )
        page.update()

        if not is_pin_mode:
            try:
                password_field.focus()
            except Exception:
                pass

    render()
