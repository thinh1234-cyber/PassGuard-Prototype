"""Codex-style Group creation, icon picker, and management dialogs."""

from __future__ import annotations

from typing import Callable

import flet as ft

from src.models import Vault, VaultGroup
from src.platform_icons import (
    GROUP_COLOR_SWATCHES,
    GROUP_GLYPH_KEYS,
    group_glyph_src,
)
from src.ui.components import group_glyph_badge
from src.ui.theme import (
    ICONS,
    LIGHT_TOKENS,
    ThemeTokens,
    alignment_center,
    border_all,
    flet_button,
    ghost_button_style,
    icon_or,
    outlined_button_style,
    padding_only,
    padding_symmetric,
    primary_button_style,
)


def _safe_update(control: ft.Control) -> None:
    """Update a Flet control only when already mounted on a page."""
    try:
        if control.page is not None:
            control.update()
    except Exception:
        pass


def _close_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    if hasattr(page, "pop_dialog"):
        try:
            page.pop_dialog()
            return
        except Exception:
            pass
    dialog.open = False
    if dialog in getattr(page, "overlay", []):
        page.update()


def _open_dialog(page: ft.Page, dialog: ft.AlertDialog) -> None:
    if hasattr(page, "show_dialog"):
        page.show_dialog(dialog)
        return
    page.overlay.append(dialog)
    dialog.open = True
    page.update()


def _dialog_content_width(page: ft.Page, *, desktop_width: int, min_width: int = 232) -> tuple[int, bool]:
    """Compute a responsive AlertDialog content width for phone and desktop viewports."""
    raw_width = getattr(page, "width", None)
    if isinstance(raw_width, (int, float)) and raw_width > 0:
        is_compact = raw_width < 520
        available = int(raw_width) - 64
        return max(min_width, min(desktop_width, available)), is_compact
    return min(desktop_width, 300), False


def open_group_editor_dialog(
    page: ft.Page,
    *,
    tokens: ThemeTokens = LIGHT_TOKENS,
    group: VaultGroup | None = None,
    on_save: Callable[[str, str, str], None],
) -> None:
    """Open a Codex-style New/Edit Group dialog with SVG glyph + color picker."""
    is_edit = group is not None
    content_width, is_compact = _dialog_content_width(page, desktop_width=310, min_width=240)
    chunk_size = 7
    glyph_gap = 4 if is_compact else 6
    tile_size = max(28, min(36, (content_width - (chunk_size - 1) * glyph_gap) // chunk_size))
    icon_size = max(16, min(18, tile_size - 14))
    swatch_count = len(GROUP_COLOR_SWATCHES)
    swatch_gap = 4 if is_compact else 6
    swatch_size = max(22, min(26, (content_width - max(1, swatch_count - 1) * swatch_gap) // max(1, swatch_count)))

    selected = {
        "icon_key": group.icon_key if group and group.icon_key in GROUP_GLYPH_KEYS else "folder",
        "color": group.color if group and group.color else GROUP_COLOR_SWATCHES[0],
    }

    name_field = ft.TextField(
        label="Group name",
        value=group.name if group else "",
        hint_text="e.g. Banking, Public Services, Work",
        autofocus=not is_compact,
        bgcolor=tokens.surface,
        border_color=tokens.outline,
        focused_border_color=tokens.accent,
        border_radius=10,
        color=tokens.text,
        label_style=ft.TextStyle(color=tokens.muted),
        text_style=ft.TextStyle(color=tokens.text, size=14),
        dense=True,
        content_padding=padding_symmetric(horizontal=12, vertical=12),
    )

    error_text = ft.Text("", size=12, color=tokens.danger, visible=False)
    preview_holder = ft.Container()
    glyph_tiles: dict[str, ft.Container] = {}
    swatch_tiles: dict[str, ft.Container] = {}

    def refresh_preview_and_selection() -> None:
        preview_holder.content = group_glyph_badge(
            selected["icon_key"],
            selected["color"],
            size=40,
        )
        for key, tile in glyph_tiles.items():
            active = key == selected["icon_key"]
            tile.bgcolor = selected["color"] if active else tokens.surface_raised
            tile.border = border_all(1.5 if active else 1, selected["color"] if active else tokens.divider)
            img = tile.content
            if isinstance(img, ft.Image):
                img.color = "#FFFFFF" if active else tokens.text
        for color, tile in swatch_tiles.items():
            active = color == selected["color"]
            tile.border = border_all(2.5 if active else 1, tokens.text if active else tokens.divider)
        _safe_update(dialog)

    def pick_glyph(key: str) -> None:
        selected["icon_key"] = key
        refresh_preview_and_selection()

    def pick_color(color: str) -> None:
        selected["color"] = color
        refresh_preview_and_selection()

    glyph_rows: list[ft.Row] = []
    for idx in range(0, len(GROUP_GLYPH_KEYS), chunk_size):
        row_items: list[ft.Control] = []
        for key in GROUP_GLYPH_KEYS[idx : idx + chunk_size]:
            tile = ft.Container(
                width=tile_size,
                height=tile_size,
                border_radius=8,
                alignment=alignment_center(),
                ink=True,
                tooltip=key.replace("_", " ").title(),
                on_click=lambda _e, k=key: pick_glyph(k),
                content=ft.Image(
                    src=group_glyph_src(key),
                    width=icon_size,
                    height=icon_size,
                    color=tokens.text,
                    fit=getattr(ft.BoxFit, "CONTAIN", None),
                ),
            )
            glyph_tiles[key] = tile
            row_items.append(tile)
        glyph_rows.append(
            ft.Row(
                row_items,
                spacing=glyph_gap,
                alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
            )
        )

    swatch_controls: list[ft.Control] = []
    for color in GROUP_COLOR_SWATCHES:
        tile = ft.Container(
            width=swatch_size,
            height=swatch_size,
            border_radius=999,
            bgcolor=color,
            ink=True,
            on_click=lambda _e, c=color: pick_color(c),
        )
        swatch_tiles[color] = tile
        swatch_controls.append(tile)

    def handle_save(_e=None) -> None:
        clean_name = (name_field.value or "").strip()
        if not clean_name:
            error_text.value = "Please enter a group name."
            error_text.visible = True
            _safe_update(dialog)
            return
        _close_dialog(page, dialog)
        on_save(clean_name, selected["icon_key"], selected["color"])

    name_field.on_submit = handle_save

    dialog = ft.AlertDialog(
        modal=False,
        scrollable=True,
        bgcolor=tokens.surface,
        shape=ft.RoundedRectangleBorder(radius=14),
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title_padding=padding_only(left=16, right=16, top=16, bottom=6),
        content_padding=padding_only(left=16, right=16, top=8, bottom=8),
        actions_padding=padding_only(left=16, right=16, top=4, bottom=12),
        title=ft.Text(
            "Edit group" if is_edit else "New group",
            size=17,
            weight=ft.FontWeight.BOLD,
            color=tokens.text,
        ),
        content=ft.Container(
            width=content_width,
            content=ft.Column(
                [
                    ft.Row(
                        [
                            preview_holder,
                            ft.Container(expand=True, content=name_field),
                        ],
                        spacing=10,
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    error_text,
                    ft.Text("Icon", size=12, weight=ft.FontWeight.W_600, color=tokens.muted),
                    ft.Column(glyph_rows, spacing=glyph_gap, tight=True),
                    ft.Text("Color", size=12, weight=ft.FontWeight.W_600, color=tokens.muted),
                    ft.Row(
                        swatch_controls,
                        spacing=swatch_gap,
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                    ),
                ],
                spacing=10,
                tight=True,
            ),
        ),
        actions=[
            ft.TextButton(
                "Cancel",
                style=ghost_button_style(tokens, color=tokens.muted),
                on_click=lambda _e: _close_dialog(page, dialog),
            ),
            flet_button(
                "Save" if is_edit else "Create",
                elevation=0,
                style=primary_button_style(tokens),
                on_click=handle_save,
            ),
        ],
    )
    refresh_preview_and_selection()
    _open_dialog(page, dialog)


def open_manage_groups_dialog(
    page: ft.Page,
    vault: Vault,
    *,
    tokens: ThemeTokens = LIGHT_TOKENS,
    on_create_group: Callable[[str, str, str], None],
    on_update_group: Callable[[str, str, str, str], None],
    on_move_group: Callable[[str, int], None],
    on_delete_group: Callable[[str], None],
) -> None:
    """Open a dialog to create, edit, reorder, or delete Vault groups."""
    content_width, is_compact = _dialog_content_width(page, desktop_width=420, min_width=240)
    body = ft.Column(spacing=6, tight=True, scroll=ft.ScrollMode.HIDDEN)

    def _invoke_with_rebuild(cb: Callable, *args) -> None:
        try:
            cb(*args, on_done=rebuild)
        except TypeError:
            cb(*args)
            rebuild()

    def count_entries_in(group_id: str) -> int:
        return sum(1 for entry in vault.entries if entry.group_id == group_id)

    def rebuild() -> None:
        rows: list[ft.Control] = []
        groups = list(vault.groups)
        if not groups:
            rows.append(
                ft.Container(
                    padding=padding_symmetric(horizontal=8, vertical=18),
                    alignment=alignment_center(),
                    content=ft.Text(
                        "No groups yet. Create one to organize your vault.",
                        size=13,
                        color=tokens.muted,
                        text_align=ft.TextAlign.CENTER,
                    ),
                )
            )
        else:
            for idx, group in enumerate(groups):
                entry_count = count_entries_in(group.id)
                count_label = f"{entry_count} item" if entry_count == 1 else f"{entry_count} items"
                is_first = idx == 0
                is_last = idx == len(groups) - 1

                def _compact_icon_btn(icon_name, tooltip_text, color, on_click, *, disabled=False):
                    return ft.Container(
                        width=30,
                        height=30,
                        border_radius=8,
                        alignment=alignment_center(),
                        ink=not disabled,
                        tooltip=tooltip_text,
                        on_click=None if disabled else on_click,
                        content=ft.Icon(
                            icon_name,
                            size=16,
                            color=tokens.divider if disabled else color,
                        ),
                    )

                move_up_btn = _compact_icon_btn(
                    icon_or("ARROW_UPWARD_ROUNDED", ICONS.ARROW_UPWARD),
                    "Move up",
                    tokens.text,
                    lambda _e, gid=group.id: _invoke_with_rebuild(on_move_group, gid, -1),
                    disabled=is_first,
                )
                move_down_btn = _compact_icon_btn(
                    icon_or("ARROW_DOWNWARD_ROUNDED", ICONS.ARROW_DOWNWARD),
                    "Move down",
                    tokens.text,
                    lambda _e, gid=group.id: _invoke_with_rebuild(on_move_group, gid, 1),
                    disabled=is_last,
                )

                if is_compact:
                    action_controls: list[ft.Control] = [
                        move_up_btn,
                        move_down_btn,
                        ft.PopupMenuButton(
                            tooltip="Group actions",
                            items=[
                                ft.PopupMenuItem(
                                    content="Edit group",
                                    on_click=lambda _e, g=group: open_group_editor_dialog(
                                        page,
                                        tokens=tokens,
                                        group=g,
                                        on_save=lambda name, icon_key, color, gid=g.id: _invoke_with_rebuild(
                                            on_update_group, gid, name, icon_key, color
                                        ),
                                    ),
                                ),
                                ft.PopupMenuItem(
                                    content="Delete group",
                                    on_click=lambda _e, gid=group.id: _invoke_with_rebuild(on_delete_group, gid),
                                ),
                            ],
                            content=ft.Container(
                                width=30,
                                height=30,
                                border_radius=8,
                                alignment=alignment_center(),
                                content=ft.Icon(
                                    icon_or("MORE_VERT_ROUNDED", ICONS.SETTINGS),
                                    size=16,
                                    color=tokens.muted,
                                ),
                            ),
                        ),
                    ]
                else:
                    action_controls = [
                        move_up_btn,
                        move_down_btn,
                        _compact_icon_btn(
                            icon_or("EDIT_ROUNDED", ICONS.EDIT),
                            "Edit group",
                            tokens.text,
                            lambda _e, g=group: open_group_editor_dialog(
                                page,
                                tokens=tokens,
                                group=g,
                                on_save=lambda name, icon_key, color, gid=g.id: _invoke_with_rebuild(
                                    on_update_group, gid, name, icon_key, color
                                ),
                            ),
                        ),
                        _compact_icon_btn(
                            icon_or("DELETE_OUTLINE_ROUNDED", ICONS.DELETE),
                            "Delete group (keeps entries)",
                            tokens.danger,
                            lambda _e, gid=group.id: _invoke_with_rebuild(on_delete_group, gid),
                        ),
                    ]

                rows.append(
                    ft.Container(
                        bgcolor=tokens.surface_raised,
                        border=border_all(1, tokens.divider),
                        border_radius=10,
                        padding=padding_symmetric(horizontal=10, vertical=10),
                        content=ft.Row(
                            [
                                group_glyph_badge(group.icon_key, group.color, size=32),
                                ft.Column(
                                    [
                                        ft.Text(
                                            group.name,
                                            size=14,
                                            weight=ft.FontWeight.W_600,
                                            color=tokens.text,
                                            max_lines=1,
                                            no_wrap=True,
                                            overflow=ft.TextOverflow.ELLIPSIS,
                                        ),
                                        ft.Text(
                                            count_label,
                                            size=12,
                                            color=tokens.muted,
                                            max_lines=1,
                                            no_wrap=True,
                                        ),
                                    ],
                                    spacing=1,
                                    tight=True,
                                    expand=True,
                                ),
                                ft.Row(action_controls, spacing=2, tight=True),
                            ],
                            spacing=10,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                    )
                )
        body.controls = rows
        _safe_update(dialog)

    dialog = ft.AlertDialog(
        modal=False,
        scrollable=False,
        bgcolor=tokens.surface,
        shape=ft.RoundedRectangleBorder(radius=14),
        inset_padding=padding_symmetric(horizontal=16, vertical=16),
        title_padding=padding_only(left=16, right=16, top=16, bottom=6),
        content_padding=padding_only(left=16, right=16, top=8, bottom=8),
        actions_padding=padding_only(left=16, right=16, top=4, bottom=12),
        title=ft.Row(
            [
                ft.Text(
                    "Manage groups",
                    size=17,
                    weight=ft.FontWeight.BOLD,
                    color=tokens.text,
                    expand=True,
                ),
                flet_button(
                    "New" if is_compact else "New group",
                    icon=icon_or("ADD_ROUNDED", ICONS.ADD),
                    style=outlined_button_style(tokens, accent=True),
                    on_click=lambda _e: open_group_editor_dialog(
                        page,
                        tokens=tokens,
                        on_save=lambda name, icon_key, color: _invoke_with_rebuild(
                            on_create_group, name, icon_key, color
                        ),
                    ),
                ),
            ],
            spacing=8,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        content=ft.Container(
            width=content_width,
            height=280 if is_compact else 300,
            content=body,
        ),
        actions=[
            ft.TextButton(
                "Close",
                style=ghost_button_style(tokens, color=tokens.muted),
                on_click=lambda _e: _close_dialog(page, dialog),
            ),
        ],
    )
    rebuild()
    _open_dialog(page, dialog)
