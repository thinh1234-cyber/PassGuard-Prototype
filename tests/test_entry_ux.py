"""Unit tests for password generator and entry view/filtering helpers."""

from __future__ import annotations

import flet as ft

from src.models import Account, Entry, Vault
from src.ui.entry_view import (
    build_entry_detail_view,
    filter_and_sort_entries,
    find_reused_passwords,
)
from src.ui.generator_dialog import build_generator_content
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
