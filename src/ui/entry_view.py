"""Entry filtering helpers and View/Edit detail panel for PassGuard Prototype."""

from __future__ import annotations

from collections import Counter
from typing import Callable

import flet as ft

from src.models import Account, Entry, Vault, VaultGroup
from src.ui.components import avatar_badge, group_glyph_badge, password_strength, strength_meter
from src.ui.theme import (
    ICONS,
    LIGHT_TOKENS,
    MONO_FONT,
    ThemeTokens,
    border_all,
    flet_button,
    ghost_button_style,
    icon_or,
    outlined_button_style,
    padding_only,
    padding_symmetric,
    primary_button_style,
)


def _safe_update(*controls: ft.Control) -> None:
    """Update Flet controls only when attached to a live page."""
    for control in controls:
        try:
            if getattr(control, "page", None) is not None:
                control.update()
        except Exception:
            pass


def find_reused_passwords(vault: Vault) -> set[str]:
    """Return non-empty passwords used in 2 or more accounts across the vault."""
    counts: Counter[str] = Counter()
    for entry in vault.entries:
        for account in entry.accounts:
            if account.password:
                counts[account.password] += 1
    return {pwd for pwd, count in counts.items() if count >= 2}


SORT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("title_asc", "Name A → Z"),
    ("title_desc", "Name Z → A"),
    ("accounts_desc", "Most accounts"),
    ("weakest_first", "Weakest first"),
    ("updated_desc", "Recently updated"),
)

_SORT_LABEL_BY_MODE = dict(SORT_OPTIONS)


def sort_label(sort_mode: str) -> str:
    return _SORT_LABEL_BY_MODE.get(sort_mode, "Name A → Z")


def count_vault_health(vault: Vault) -> tuple[int, int]:
    """Return (weak_entries_count, reused_entries_count) for vault health overview."""
    reused = find_reused_passwords(vault)
    weak_count = 0
    reused_count = 0
    for entry in vault.entries:
        if any(password_strength(acc.password)[2] in {"weak", "empty"} for acc in entry.accounts):
            weak_count += 1
        if any(bool(acc.password) and acc.password in reused for acc in entry.accounts):
            reused_count += 1
    return weak_count, reused_count


def _entry_weakest_ratio(entry: Entry) -> float:
    if not entry.accounts:
        return 0.0
    return min(password_strength(acc.password)[0] for acc in entry.accounts)


UNGROUPED_FILTER = "__ungrouped__"


def filter_and_sort_entries(
    entries: list[Entry],
    query: str = "",
    filter_mode: str = "all",
    reused_passwords: set[str] | None = None,
    sort_mode: str = "title_asc",
    group_id: str = "",
    group_names: dict[str, str] | None = None,
) -> list[Entry]:
    """Filter entries by search query, group, and security mode, then apply sort_mode.

    Pinned entries always float to the top while preserving sort_mode order inside each tier.
    """
    normalized_query = (query or "").strip().lower()
    reused = reused_passwords or set()
    mode = (filter_mode or "all").strip().lower()
    sort_key = (sort_mode or "title_asc").strip().lower()
    selected_group = (group_id or "").strip()
    gnames = group_names or {}

    matched: list[Entry] = []
    for entry in entries:
        if selected_group == UNGROUPED_FILTER:
            if entry.group_id:
                continue
        elif selected_group:
            if entry.group_id != selected_group:
                continue

        if normalized_query:
            haystacks = [
                (entry.title or "").lower(),
                (entry.url or "").lower(),
                (entry.notes or "").lower(),
                (gnames.get(entry.group_id, "") or "").lower(),
                *((acc.username or "").lower() for acc in entry.accounts),
            ]
            if not any(normalized_query in text for text in haystacks):
                continue

        if mode == "pinned":
            if not entry.pinned:
                continue
        elif mode == "weak":
            has_weak = any(
                password_strength(acc.password)[2] in {"weak", "empty"}
                for acc in entry.accounts
            )
            if not has_weak:
                continue
        elif mode == "reused":
            has_reused = any(
                bool(acc.password) and acc.password in reused
                for acc in entry.accounts
            )
            if not has_reused:
                continue

        matched.append(entry)

    if sort_key == "title_desc":
        matched.sort(key=lambda item: (item.title or "").lower(), reverse=True)
    elif sort_key == "accounts_desc":
        matched.sort(key=lambda item: (-len(item.accounts), (item.title or "").lower()))
    elif sort_key == "weakest_first":
        matched.sort(key=lambda item: (_entry_weakest_ratio(item), (item.title or "").lower()))
    elif sort_key == "updated_desc":
        # Entries with empty updated_at naturally sort after ISO-8601 timestamps.
        matched.sort(key=lambda item: (item.updated_at or "", (item.title or "").lower()), reverse=True)
    else:
        matched.sort(key=lambda item: (item.title or "").lower())

    # Stable sort keeps the active sort order inside pinned and unpinned sections.
    matched.sort(key=lambda item: 0 if item.pinned else 1)
    return matched


def _reused_badge(tokens: ThemeTokens) -> ft.Container:
    return ft.Container(
        bgcolor=tokens.warning_soft,
        border=border_all(1, tokens.warning_border),
        border_radius=999,
        padding=padding_symmetric(horizontal=8, vertical=2),
        content=ft.Row(
            [
                ft.Icon(
                    icon_or("WARNING_AMBER_ROUNDED", ICONS.WARNING_AMBER),
                    size=12,
                    color=tokens.warning,
                ),
                ft.Text(
                    "Reused",
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=tokens.warning,
                ),
            ],
            spacing=4,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )


def _masked_value(password: str) -> str:
    if not password:
        return "Not set"
    return "•" * max(8, min(len(password), 20))


def _build_readonly_account_card(
    index: int,
    account: Account,
    tokens: ThemeTokens,
    *,
    is_reused: bool,
    on_copy: Callable[[str], None],
) -> ft.Container:
    state = {"revealed": False}

    password_display = ft.Text(
        _masked_value(account.password),
        font_family=MONO_FONT,
        size=14,
        color=tokens.text if account.password else tokens.muted,
        selectable=True,
    )

    toggle_btn = ft.IconButton(
        icon=icon_or("VISIBILITY", ICONS.VISIBILITY),
        icon_color=tokens.muted,
        icon_size=18,
        tooltip="Reveal password",
        disabled=not account.password,
    )

    def _toggle_reveal(_e) -> None:
        state["revealed"] = not state["revealed"]
        if state["revealed"]:
            password_display.value = account.password
            toggle_btn.icon = icon_or("VISIBILITY_OFF", ICONS.VISIBILITY_OFF)
            toggle_btn.tooltip = "Hide password"
        else:
            password_display.value = _masked_value(account.password)
            toggle_btn.icon = icon_or("VISIBILITY", ICONS.VISIBILITY)
            toggle_btn.tooltip = "Reveal password"
        _safe_update(password_display, toggle_btn)

    toggle_btn.on_click = _toggle_reveal

    header_row = ft.Row(
        [
            ft.Text(
                f"Account {index + 1}",
                size=12,
                weight=ft.FontWeight.W_600,
                color=tokens.muted,
            ),
            *([_reused_badge(tokens)] if is_reused else []),
        ],
        spacing=8,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    username_row = ft.Container(
        bgcolor=tokens.surface_raised,
        border=border_all(1, tokens.divider),
        border_radius=8,
        padding=padding_only(left=12, right=4, top=4, bottom=4),
        content=ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Username", size=11, color=tokens.muted),
                        ft.Text(
                            account.username or "Not set",
                            font_family=MONO_FONT,
                            size=14,
                            color=tokens.text if account.username else tokens.muted,
                            selectable=True,
                        ),
                    ],
                    spacing=1,
                    tight=True,
                    expand=True,
                ),
                ft.IconButton(
                    icon=icon_or("CONTENT_COPY", ICONS.COPY),
                    icon_color=tokens.accent,
                    icon_size=18,
                    tooltip="Copy username",
                    disabled=not account.username,
                    on_click=lambda _e, val=account.username: on_copy(val),
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    password_row = ft.Container(
        bgcolor=tokens.surface_raised,
        border=border_all(1, tokens.divider),
        border_radius=8,
        padding=padding_only(left=12, right=4, top=4, bottom=4),
        content=ft.Row(
            [
                ft.Column(
                    [
                        ft.Text("Password", size=11, color=tokens.muted),
                        password_display,
                    ],
                    spacing=1,
                    tight=True,
                    expand=True,
                ),
                ft.Row(
                    [
                        toggle_btn,
                        ft.IconButton(
                            icon=icon_or("CONTENT_COPY", ICONS.COPY),
                            icon_color=tokens.accent,
                            icon_size=18,
                            tooltip="Copy password",
                            disabled=not account.password,
                            on_click=lambda _e, val=account.password: on_copy(val),
                        ),
                    ],
                    spacing=0,
                    tight=True,
                ),
            ],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
    )

    return ft.Container(
        bgcolor=tokens.surface,
        border=border_all(1, tokens.warning_border if is_reused else tokens.outline),
        border_radius=12,
        padding=padding_symmetric(horizontal=16, vertical=14),
        content=ft.Column(
            [
                header_row,
                username_row,
                password_row,
                strength_meter(account.password, tokens),
            ],
            spacing=10,
            tight=True,
        ),
    )


def _build_editable_account_card(
    index: int,
    account: Account,
    tokens: ThemeTokens,
    *,
    is_mobile: bool,
    is_reused: bool,
    on_update_account: Callable,
    on_remove_account: Callable,
    on_open_generator: Callable,
) -> ft.Container:
    meter_holder = ft.Container(content=strength_meter(account.password, tokens))

    def _on_username_change(e) -> None:
        on_update_account(account, "username", e.control.value)

    def _on_password_change(e) -> None:
        new_pwd = e.control.value
        on_update_account(account, "password", new_pwd)
        meter_holder.content = strength_meter(new_pwd, tokens)
        _safe_update(meter_holder)

    username_field = ft.TextField(
        label="Username / Email",
        value=account.username,
        text_style=ft.TextStyle(font_family=MONO_FONT, size=14, color=tokens.text),
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        on_change=_on_username_change,
    )

    password_field = ft.TextField(
        label="Password",
        value=account.password,
        password=True,
        can_reveal_password=True,
        text_style=ft.TextStyle(font_family=MONO_FONT, size=14, color=tokens.text),
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        on_change=_on_password_change,
        expand=True,
    )

    remove_control: ft.Control = (
        ft.IconButton(
            icon=icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE),
            icon_color=tokens.danger,
            icon_size=20,
            tooltip="Remove account",
            on_click=lambda _e, acc=account: on_remove_account(acc),
            width=36,
            height=36,
        )
        if is_mobile
        else ft.TextButton(
            content="Remove Account",
            icon=icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE),
            style=ft.ButtonStyle(color=tokens.danger),
            on_click=lambda _e, acc=account: on_remove_account(acc),
        )
    )

    header = ft.Row(
        [
            ft.Row(
                [
                    ft.Text(
                        f"Account {index + 1}",
                        size=12,
                        weight=ft.FontWeight.W_600,
                        color=tokens.muted,
                    ),
                    *([_reused_badge(tokens)] if is_reused else []),
                ],
                spacing=8,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            remove_control,
        ],
        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    if is_mobile:
        # Give password input full horizontal width on narrow phones.
        password_section: ft.Control = ft.Column(
            [
                password_field,
                ft.Row(
                    [
                        ft.Container(content=meter_holder, expand=True),
                        ft.TextButton(
                            content="Generate",
                            icon=icon_or("AUTO_FIX_HIGH", ICONS.REFRESH),
                            on_click=lambda _e, acc=account, fld=password_field: on_open_generator(acc, fld),
                            style=ft.ButtonStyle(
                                color=tokens.accent,
                                padding=padding_symmetric(horizontal=8, vertical=0),
                            ),
                        ),
                    ],
                    spacing=8,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            ],
            spacing=6,
            tight=True,
        )
        card_body = [header, username_field, password_section]
    else:
        password_row = ft.Row(
            [
                password_field,
                ft.OutlinedButton(
                    content="Generate",
                    icon=icon_or("AUTO_FIX_HIGH", ICONS.REFRESH),
                    on_click=lambda _e, acc=account, fld=password_field: on_open_generator(acc, fld),
                    style=outlined_button_style(tokens, accent=True),
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        card_body = [header, username_field, password_row, meter_holder]

    return ft.Container(
        bgcolor=tokens.surface,
        border=border_all(1, tokens.warning_border if is_reused else tokens.divider),
        border_radius=12,
        padding=padding_symmetric(horizontal=12 if is_mobile else 14, vertical=10 if is_mobile else 10),
        content=ft.Column(
            card_body,
            spacing=8,
            tight=True,
        ),
    )


def build_entry_detail_view(
    entry: Entry,
    tokens: ThemeTokens = LIGHT_TOKENS,
    *,
    edit_mode: bool,
    is_dirty: bool,
    is_mobile: bool,
    reused_passwords: set[str],
    on_toggle_edit: Callable,
    on_cancel_edit: Callable,
    on_save: Callable,
    on_delete: Callable,
    on_add_account: Callable,
    on_remove_account: Callable,
    on_update_entry: Callable,
    on_update_account: Callable,
    on_copy: Callable[[str], None],
    on_open_url: Callable[[str], None],
    on_open_generator: Callable,
    register_dirty_badge: Callable[[ft.Control], None] | None = None,
    groups: list[VaultGroup] | None = None,
    on_toggle_pin: Callable | None = None,
    on_assign_group: Callable[[str], None] | None = None,
) -> ft.Container:
    """Build the Entry Detail panel in either View Mode or Edit Mode."""
    outer_pad = padding_symmetric(horizontal=12 if is_mobile else 20, vertical=12 if is_mobile else 14)
    title_text = (entry.title or "").strip() or "Untitled entry"
    group_list = groups or []
    active_group = next((g for g in group_list if g.id == entry.group_id), None)

    if not edit_mode:
        # ---- VIEW MODE ----
        url_controls: list[ft.Control] = []
        if entry.url and entry.url.strip():
            clean_url = entry.url.strip()
            url_controls.append(
                ft.TextButton(
                    content=clean_url,
                    icon=icon_or("OPEN_IN_NEW", ICONS.OPEN_IN_NEW),
                    style=ft.ButtonStyle(
                        color=tokens.accent,
                        padding=padding_symmetric(horizontal=0, vertical=0),
                    ),
                    on_click=lambda _e, u=clean_url: on_open_url(u),
                )
            )

        header_action_items: list[ft.Control] = []
        if on_assign_group is not None and group_list:
            move_items: list[ft.PopupMenuItem] = [
                ft.PopupMenuItem(
                    content="No group",
                    checked=(not entry.group_id),
                    on_click=lambda _e: on_assign_group(""),
                ),
            ]
            for grp in group_list:
                move_items.append(
                    ft.PopupMenuItem(
                        checked=(entry.group_id == grp.id),
                        on_click=lambda _e, gid=grp.id: on_assign_group(gid),
                        content=ft.Row(
                            [
                                group_glyph_badge(grp.icon_key, grp.color, size=18),
                                ft.Text(grp.name, size=13, color=tokens.text),
                            ],
                            spacing=8,
                            tight=True,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )
            header_action_items.append(
                ft.PopupMenuButton(
                    tooltip="Move to group",
                    items=move_items,
                    content=ft.Container(
                        width=36,
                        height=36,
                        border_radius=8,
                        alignment=ft.Alignment.CENTER if hasattr(ft, "Alignment") else ft.alignment.center,
                        content=ft.Icon(
                            icon_or("DRIVE_FILE_MOVE_OUTLINED", icon_or("FOLDER_OUTLINED", ICONS.FOLDER)),
                            size=19,
                            color=tokens.accent if active_group is not None else tokens.muted,
                        ),
                    ),
                )
            )
        if on_toggle_pin is not None:
            header_action_items.append(
                ft.IconButton(
                    icon=icon_or("PUSH_PIN_ROUNDED", ICONS.PUSH_PIN)
                    if entry.pinned
                    else icon_or("PUSH_PIN_OUTLINED", ICONS.PUSH_PIN),
                    icon_color=tokens.accent if entry.pinned else tokens.muted,
                    tooltip="Unpin entry" if entry.pinned else "Pin to top",
                    on_click=on_toggle_pin,
                )
            )
        header_action_items.extend(
            [
                ft.OutlinedButton(
                    content="Edit",
                    icon=icon_or("EDIT", ICONS.EDIT),
                    on_click=on_toggle_edit,
                    style=outlined_button_style(tokens),
                ),
                ft.IconButton(
                    icon=icon_or("DELETE_OUTLINE", ICONS.DELETE_OUTLINE),
                    icon_color=tokens.danger,
                    tooltip="Delete entry",
                    on_click=on_delete,
                ),
            ]
        )

        header_actions = ft.Row(
            header_action_items,
            spacing=4,
            tight=True,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

        meta_chips: list[ft.Control] = []
        if active_group is not None:
            meta_chips.append(
                ft.Container(
                    bgcolor=tokens.surface_raised,
                    border=border_all(1, tokens.divider),
                    border_radius=999,
                    padding=padding_symmetric(horizontal=8, vertical=2),
                    content=ft.Row(
                        [
                            group_glyph_badge(active_group.icon_key, active_group.color, size=16),
                            ft.Text(active_group.name, size=11, color=tokens.text, weight=ft.FontWeight.W_500),
                        ],
                        spacing=5,
                        tight=True,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )
        if entry.pinned:
            meta_chips.append(
                ft.Container(
                    bgcolor=tokens.accent_soft,
                    border_radius=999,
                    padding=padding_symmetric(horizontal=8, vertical=2),
                    content=ft.Text("Pinned", size=11, color=tokens.accent, weight=ft.FontWeight.W_600),
                )
            )

        header_identity = ft.Row(
            [
                avatar_badge(title_text, size=48 if not is_mobile else 42, font_size=19, url=entry.url),
                ft.Column(
                    [
                        ft.Text(
                            title_text,
                            size=22 if not is_mobile else 19,
                            weight=ft.FontWeight.W_700,
                            color=tokens.text,
                        ),
                        *([ft.Row(meta_chips, spacing=6, tight=True)] if meta_chips else []),
                        *url_controls,
                    ],
                    spacing=3,
                    tight=True,
                    expand=True,
                ),
            ],
            spacing=14,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            expand=True,
        )

        header: ft.Control = (
            ft.Column([header_identity, header_actions], spacing=10)
            if is_mobile
            else ft.Row(
                [header_identity, header_actions],
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        )

        account_cards: list[ft.Control] = [
            _build_readonly_account_card(
                idx,
                acc,
                tokens,
                is_reused=bool(acc.password) and acc.password in reused_passwords,
                on_copy=on_copy,
            )
            for idx, acc in enumerate(entry.accounts)
        ]

        if not account_cards:
            account_cards.append(
                ft.Container(
                    bgcolor=tokens.surface,
                    border=border_all(1, tokens.divider),
                    border_radius=12,
                    padding=padding_symmetric(horizontal=16, vertical=20),
                    content=ft.Text(
                        "No accounts saved for this entry yet.",
                        color=tokens.muted,
                        size=13,
                    ),
                )
            )

        body_controls: list[ft.Control] = [
            header,
            ft.Divider(color=tokens.divider, height=1),
            ft.Text(
                f"Accounts ({len(entry.accounts)})",
                size=13,
                weight=ft.FontWeight.W_600,
                color=tokens.muted,
            ),
            *account_cards,
        ]

        if entry.notes and entry.notes.strip():
            body_controls.extend(
                [
                    ft.Text(
                        "Notes",
                        size=13,
                        weight=ft.FontWeight.W_600,
                        color=tokens.muted,
                    ),
                    ft.Container(
                        bgcolor=tokens.surface,
                        border=border_all(1, tokens.outline),
                        border_radius=12,
                        padding=padding_symmetric(horizontal=16, vertical=14),
                        content=ft.Text(
                            entry.notes,
                            size=14,
                            color=tokens.text,
                            selectable=True,
                        ),
                    ),
                ]
            )

        return ft.Container(
            bgcolor=tokens.bg,
            padding=outer_pad,
            expand=True,
            content=ft.Column(
                body_controls,
                spacing=10 if not is_mobile else 12,
                scroll=ft.ScrollMode.HIDDEN,
            ),
        )

    # ---- EDIT MODE ----
    dirty_badge = ft.Container(
        visible=bool(is_dirty),
        bgcolor=tokens.warning_soft,
        border=border_all(1, tokens.warning_border),
        border_radius=999,
        padding=padding_symmetric(horizontal=10, vertical=3),
        content=ft.Text(
            "Unsaved changes",
            size=11,
            weight=ft.FontWeight.W_600,
            color=tokens.warning,
        ),
    )
    if register_dirty_badge is not None:
        register_dirty_badge(dirty_badge)

    edit_header_identity = ft.Row(
        [
            avatar_badge(title_text, size=48 if not is_mobile else 42, font_size=19, url=entry.url),
            ft.Column(
                [
                    ft.Text(
                        title_text,
                        size=20 if not is_mobile else 18,
                        weight=ft.FontWeight.W_700,
                        color=tokens.text,
                    ),
                    dirty_badge,
                ],
                spacing=4,
                tight=True,
                expand=True,
            ),
        ],
        spacing=14,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        expand=True,
    )

    edit_actions = ft.Row(
        [
            ft.TextButton(
                content="Cancel",
                on_click=on_cancel_edit,
                style=ghost_button_style(tokens),
            ),
            flet_button(
                "Save changes",
                icon=icon_or("SAVE", ICONS.SAVE),
                on_click=on_save,
                height=40,
                style=primary_button_style(tokens),
            ),
        ],
        spacing=8,
        tight=True,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    edit_header: ft.Control = (
        ft.Column([edit_header_identity, edit_actions], spacing=10)
        if is_mobile
        else ft.Row(
            [edit_header_identity, edit_actions],
            alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
    )

    title_field = ft.TextField(
        label="Platform / Title",
        value=entry.title,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        dense=True,
        on_change=lambda e: on_update_entry("title", e.control.value),
        expand=not is_mobile,
    )
    url_field = ft.TextField(
        label="URL",
        value=entry.url,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        dense=True,
        on_change=lambda e: on_update_entry("url", e.control.value),
        expand=not is_mobile,
    )
    notes_field = ft.TextField(
        label="Notes",
        value=entry.notes,
        multiline=True,
        min_lines=2 if not is_mobile else 3,
        max_lines=4 if not is_mobile else 6,
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        dense=True,
        on_change=lambda e: on_update_entry("notes", e.control.value),
    )

    editable_cards = [
        _build_editable_account_card(
            idx,
            acc,
            tokens,
            is_mobile=is_mobile,
            is_reused=bool(acc.password) and acc.password in reused_passwords,
            on_update_account=on_update_account,
            on_remove_account=on_remove_account,
            on_open_generator=on_open_generator,
        )
        for idx, acc in enumerate(entry.accounts)
    ]

    add_account_btn = ft.OutlinedButton(
        content="Add account",
        icon=icon_or("ADD", ICONS.ADD),
        on_click=on_add_account,
        style=outlined_button_style(tokens, accent=True),
    )

    group_dropdown = ft.Dropdown(
        label="Group",
        value=entry.group_id if any(g.id == entry.group_id for g in group_list) else "",
        border_color=tokens.divider,
        focused_border_color=tokens.accent,
        bgcolor=tokens.surface,
        border_radius=8,
        dense=True,
        text_size=13,
        options=[
            ft.dropdown.Option(key="", text="No group"),
            *(ft.dropdown.Option(key=g.id, text=g.name) for g in group_list),
        ],
        on_select=lambda e: on_update_entry("group_id", e.control.value or ""),
        expand=True,
    )
    pin_checkbox = ft.Checkbox(
        label="Pin to top",
        value=bool(entry.pinned),
        active_color=tokens.accent,
        label_style=ft.TextStyle(color=tokens.text, size=13),
        on_change=lambda e: on_update_entry("pinned", bool(e.control.value)),
    )
    org_row = ft.Row(
        [group_dropdown, pin_checkbox] if group_list else [pin_checkbox],
        spacing=10,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )

    meta_fields: list[ft.Control] = (
        [title_field, url_field, org_row, notes_field]
        if is_mobile
        else [ft.Row([title_field, url_field], spacing=10), org_row, notes_field]
    )
    meta_card = ft.Container(
        bgcolor=tokens.surface,
        border=border_all(1, tokens.divider),
        border_radius=12,
        padding=padding_symmetric(horizontal=12 if is_mobile else 14, vertical=10 if is_mobile else 12),
        content=ft.Column(
            meta_fields,
            spacing=10,
            tight=True,
        ),
    )

    if is_mobile:
        # Mobile Edit Mode: avoid duplicating the top bar title/avatar and pin Save/Cancel at the bottom.
        scroll_body = ft.Container(
            bgcolor=tokens.bg,
            padding=padding_only(left=12, right=12, top=10, bottom=14),
            expand=True,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            ft.Text(
                                "Edit details",
                                size=13,
                                weight=ft.FontWeight.W_600,
                                color=tokens.muted,
                            ),
                            dirty_badge,
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    meta_card,
                    ft.Text(
                        f"Accounts ({len(entry.accounts)})",
                        size=13,
                        weight=ft.FontWeight.W_600,
                        color=tokens.muted,
                    ),
                    *editable_cards,
                    ft.Row([add_account_btn], alignment=ft.MainAxisAlignment.START),
                ],
                spacing=12,
                scroll=ft.ScrollMode.HIDDEN,
            ),
        )
        sticky_bar = ft.Container(
            bgcolor=tokens.surface,
            border=ft.Border(top=ft.BorderSide(1, tokens.divider)),
            padding=padding_symmetric(horizontal=12, vertical=10),
            content=ft.Row(
                [
                    ft.OutlinedButton(
                        content="Cancel",
                        on_click=on_cancel_edit,
                        expand=True,
                        style=outlined_button_style(tokens),
                        height=44,
                    ),
                    flet_button(
                        "Save changes",
                        icon=icon_or("SAVE", ICONS.SAVE),
                        on_click=on_save,
                        expand=True,
                        height=44,
                        style=primary_button_style(tokens),
                    ),
                ],
                spacing=10,
            ),
        )
        return ft.Container(
            bgcolor=tokens.bg,
            expand=True,
            content=ft.Column([scroll_body, sticky_bar], spacing=0, expand=True),
        )

    return ft.Container(
        bgcolor=tokens.bg,
        padding=outer_pad,
        expand=True,
        content=ft.Column(
            [
                edit_header,
                ft.Divider(color=tokens.divider, height=1),
                meta_card,
                ft.Text(
                    f"Accounts ({len(entry.accounts)})",
                    size=12,
                    weight=ft.FontWeight.W_600,
                    color=tokens.muted,
                ),
                *editable_cards,
                ft.Row([add_account_btn], alignment=ft.MainAxisAlignment.START),
            ],
            spacing=10,
            scroll=ft.ScrollMode.HIDDEN,
        ),
    )
