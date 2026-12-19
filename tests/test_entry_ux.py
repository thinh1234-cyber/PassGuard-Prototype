"""Unit tests for password generator and entry view/filtering helpers."""

from __future__ import annotations

import flet as ft

from src.models import Account, Entry, Vault
from src.ui.entry_view import (
    build_entry_detail_view,
    count_vault_health,
    filter_and_sort_entries,
    find_reused_passwords,
)
from src.ui.generator_dialog import build_generator_content
from src.ui.settings_view import (
    build_settings_view,
    open_change_password_dialog,
    open_pin_setup_dialog,
    open_trash_dialog,
    open_vault_health_dialog,
)
from src.ui.theme import LIGHT_TOKENS


def _noop(*_args, **_kwargs) -> None:
    pass


def test_find_reused_passwords_empty_and_unique():
    assert find_reused_passwords(Vault(entries=[])) == set()

    vault = Vault(
        entries=[
            Entry(
                title="GitHub",
                accounts=[
                    Account(username="alice", password="UniquePassword!1"),
                    Account(username="bob", password="AnotherPassword@2"),
                ],
            ),
            Entry(
                title="GitLab",
                accounts=[Account(username="alice", password="ThirdPassword#3")],
            ),
        ]
    )
    assert find_reused_passwords(vault) == set()


def test_find_reused_passwords_detects_duplicates_and_ignores_empty():
    shared_cross = "SharedCross!2026"
    shared_same = "SharedSame#2026"
    vault = Vault(
        entries=[
            Entry(
                title="Alpha",
                accounts=[
                    Account(username="a1", password=shared_cross),
                    Account(username="a2", password=""),
                    Account(username="a3", password=shared_same),
                    Account(username="a4", password=shared_same),
                ],
            ),
            Entry(
                title="Beta",
                accounts=[
                    Account(username="b1", password=shared_cross),
                    Account(username="b2", password=""),
                ],
            ),
        ]
    )
    assert find_reused_passwords(vault) == {shared_cross, shared_same}


def test_filter_and_sort_entries_modes_and_sorting():
    reused_pwd = "ReusedStrong!9999"
    entries = [
        Entry(
            title="zeta",
            url="https://zeta.example.com",
            accounts=[Account(username="z_user", password="StrongUnique!12345")],
        ),
        Entry(
            title="Alpha",
            url="https://alpha.example.org",
            accounts=[Account(username="alice@mail.com", password="123")],
        ),
        Entry(
            title="middle",
            url="https://mid.dev",
            accounts=[Account(username="mid_admin", password=reused_pwd)],
        ),
        Entry(
            title="EmptyPass",
            url="https://empty.test",
            accounts=[Account(username="empty_user", password="")],
        ),
    ]
    reused = {reused_pwd}

    # Mode: all (sorted case-insensitively A-Z)
    all_sorted = filter_and_sort_entries(entries, query="", filter_mode="all", reused_passwords=reused)
    assert [e.title for e in all_sorted] == ["Alpha", "EmptyPass", "middle", "zeta"]

    # Mode: weak (includes weak and empty passwords)
    weak_entries = filter_and_sort_entries(entries, filter_mode="weak", reused_passwords=reused)
    assert [e.title for e in weak_entries] == ["Alpha", "EmptyPass"]

    # Mode: reused
    reused_entries = filter_and_sort_entries(entries, filter_mode="reused", reused_passwords=reused)
    assert [e.title for e in reused_entries] == ["middle"]


def test_filter_and_sort_entries_search_query():
    entries = [
        Entry(
            title="GitHub",
            url="https://github.com",
            accounts=[Account(username="octocat", password="StrongPassword!123")],
        ),
        Entry(
            title="Bank Portal",
            url="https://secure.mybank.example",
            accounts=[Account(username="kyle.nguyen", password="StrongPassword!456")],
        ),
    ]

    # Match title
    assert [e.title for e in filter_and_sort_entries(entries, query="github")] == ["GitHub"]
    # Match url
    assert [e.title for e in filter_and_sort_entries(entries, query="MYBANK")] == ["Bank Portal"]
    # Match username
    assert [e.title for e in filter_and_sort_entries(entries, query="octo")] == ["GitHub"]
    # No match
    assert filter_and_sort_entries(entries, query="nonexistent") == []


def test_build_generator_content_instantiates():
    copied: list[str] = []
    used: list[str] = []

    without_use = build_generator_content(LIGHT_TOKENS, on_copy=copied.append)
    assert isinstance(without_use, ft.Container)

    with_use = build_generator_content(
        LIGHT_TOKENS,
        on_copy=copied.append,
        on_use=used.append,
        initial_length=24,
    )
    assert isinstance(with_use, ft.Container)


def test_build_entry_detail_view_view_and_edit_modes():
    entry = Entry(
        title="Proton Mail",
        url="https://mail.proton.me",
        notes="Recovery key stored offline.",
        accounts=[
            Account(username="kyle@proton.me", password="ReusedStrong!1234"),
            Account(username="backup@proton.me", password=""),
        ],
    )
    reused = {"ReusedStrong!1234"}
    registered_badges: list[ft.Control] = []

    view_container = build_entry_detail_view(
        entry,
        LIGHT_TOKENS,
        edit_mode=False,
        is_dirty=False,
        is_mobile=False,
        reused_passwords=reused,
        on_toggle_edit=_noop,
        on_cancel_edit=_noop,
        on_save=_noop,
        on_delete=_noop,
        on_add_account=_noop,
        on_remove_account=_noop,
        on_update_entry=_noop,
        on_update_account=_noop,
        on_copy=_noop,
        on_open_url=_noop,
        on_open_generator=_noop,
    )
    assert isinstance(view_container, ft.Container)

    edit_container = build_entry_detail_view(
        entry,
        LIGHT_TOKENS,
        edit_mode=True,
        is_dirty=True,
        is_mobile=True,
        reused_passwords=reused,
        on_toggle_edit=_noop,
        on_cancel_edit=_noop,
        on_save=_noop,
        on_delete=_noop,
        on_add_account=_noop,
        on_remove_account=_noop,
        on_update_entry=_noop,
        on_update_account=_noop,
        on_copy=_noop,
        on_open_url=_noop,
        on_open_generator=_noop,
        register_dirty_badge=registered_badges.append,
    )
    assert isinstance(edit_container, ft.Container)
    assert len(registered_badges) == 1
    assert registered_badges[0].visible is True
    # Mobile edit mode uses a Column(scroll_body, sticky_bar) for edge-to-edge Save/Cancel actions.
    assert isinstance(edit_container.content, ft.Column)
    assert len(edit_container.content.controls) == 2


def test_filter_and_sort_entries_all_sort_modes():
    entries = [
        Entry(
            title="Beta",
            updated_at="2026-12-10T10:00:00+00:00",
            accounts=[
                Account(username="u1", password="StrongUnique!123456"),
                Account(username="u2", password="StrongUnique!654321"),
            ],
        ),
        Entry(
            title="Alpha",
            updated_at="2026-12-18T12:00:00+00:00",
            accounts=[Account(username="u3", password="123")],
        ),
        Entry(
            title="Gamma",
            # No updated_at simulates a legacy vault entry.
            accounts=[
                Account(username="u4", password="StrongUnique!789012"),
                Account(username="u5", password="StrongUnique!345678"),
                Account(username="u6", password="StrongUnique!901234"),
            ],
        ),
    ]

    assert [e.title for e in filter_and_sort_entries(entries, sort_mode="title_asc")] == ["Alpha", "Beta", "Gamma"]
    assert [e.title for e in filter_and_sort_entries(entries, sort_mode="title_desc")] == ["Gamma", "Beta", "Alpha"]
    assert [e.title for e in filter_and_sort_entries(entries, sort_mode="accounts_desc")] == ["Gamma", "Beta", "Alpha"]
    assert [e.title for e in filter_and_sort_entries(entries, sort_mode="weakest_first")][0] == "Alpha"
    assert [e.title for e in filter_and_sort_entries(entries, sort_mode="updated_desc")] == ["Alpha", "Beta", "Gamma"]


def test_count_vault_health():
    shared = "SharedPass!2026"
    vault = Vault(
        entries=[
            Entry(title="Weak1", accounts=[Account(username="a", password="123")]),
            Entry(title="Reused1", accounts=[Account(username="b", password=shared)]),
            Entry(title="Reused2", accounts=[Account(username="c", password=shared)]),
            Entry(title="Healthy", accounts=[Account(username="d", password="VeryStrongUnique!999")]),
        ]
    )
    weak_count, reused_count = count_vault_health(vault)
    assert weak_count == 1
    assert reused_count == 2


def test_build_settings_view_and_dialogs():
    opened: list[ft.AlertDialog] = []
    closed: list[ft.AlertDialog] = []

    view = build_settings_view(
        tokens=LIGHT_TOKENS,
        app_version="3.3.1",
        ui_theme="light",
        is_mobile=True,
        native_android=True,
        pin_enabled=True,
        idle_lock_seconds=300,
        clipboard_clear_seconds=15,
        default_sort_mode="title_asc",
        weak_count=1,
        reused_count=2,
        vault_summary="Entries: 3",
        export_path_field=ft.TextField(),
        choose_export_path_btn=ft.IconButton(icon=ft.Icons.FOLDER_OPEN),
        export_to_folder_btn=ft.TextButton("Export to Folder"),
        save_as_btn=ft.TextButton("Export Vault"),
        import_btn=ft.TextButton("Import Vault"),
        verify_backups_btn=ft.TextButton("Verify Backups"),
        check_updates_btn=ft.TextButton("Check Updates"),
        on_toggle_theme=_noop,
        on_set_idle_lock=_noop,
        on_set_clipboard_clear=_noop,
        on_set_sort_mode=_noop,
        on_open_filter=_noop,
        on_open_change_password=_noop,
        on_open_pin_setup=_noop,
        on_remove_pin=_noop,
    )
    assert isinstance(view, ft.Container)
    # Scrollable with hidden scrollbar via Column(scroll=ScrollMode.HIDDEN).
    assert isinstance(view.content, ft.Column)
    assert view.content.scroll == ft.ScrollMode.HIDDEN
    assert len(view.content.controls) == 1

    open_change_password_dialog(
        tokens=LIGHT_TOKENS,
        show_dialog=opened.append,
        close_dialog=closed.append,
        on_submit=lambda _c, _n, _cf: True,
    )
    open_pin_setup_dialog(
        tokens=LIGHT_TOKENS,
        pin_enabled=False,
        show_dialog=opened.append,
        close_dialog=closed.append,
        on_save_pin=lambda _p: True,
    )
    open_vault_health_dialog(
        tokens=LIGHT_TOKENS,
        filter_key="weak",
        entries=[Entry(title="Demo", accounts=[Account(username="u", password="123")])],
        show_dialog=opened.append,
        close_dialog=closed.append,
        on_select_entry=_noop,
    )
    assert len(opened) == 3
    assert all(isinstance(dlg, ft.AlertDialog) for dlg in opened)
    # Change Password and Change PIN stay strict (modal=True); Vault Health allows outside click.
    assert opened[0].modal is True
    assert opened[1].modal is True
    assert opened[2].modal is False

    # Trash popup allows outside click and legacy vaults without `trash` load cleanly.
    legacy_vault = Vault.model_validate({"entries": [{"title": "Legacy"}]})
    assert legacy_vault.trash == []

    trash_dialog = open_trash_dialog(
        tokens=LIGHT_TOKENS,
        entries=[Entry(title="Deleted", deleted_at="2026-12-20T00:00:00+00:00")],
        show_dialog=opened.append,
        close_dialog=closed.append,
        on_restore=_noop,
        on_delete_forever=_noop,
        on_empty_trash=_noop,
    )
    assert isinstance(trash_dialog, ft.AlertDialog)
    assert trash_dialog.modal is False
