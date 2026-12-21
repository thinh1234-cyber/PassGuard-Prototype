"""Unit tests for non-destructive vault merge logic."""

from src.models import Account, Entry, Vault, VaultGroup
from src.vault_merge import merge_vaults


def test_merge_adds_new_entries_and_keeps_existing():
    current = Vault(
        entries=[
            Entry(id="a", title="GitHub", updated_at="2026-12-20T10:00:00+00:00"),
        ]
    )
    incoming = Vault(
        entries=[
            Entry(id="b", title="Discord", updated_at="2026-12-20T11:00:00+00:00"),
        ]
    )
    merged, stats = merge_vaults(current, incoming)
    assert [e.id for e in merged.entries] == ["a", "b"]
    assert stats.added == 1
    assert stats.updated == 0
    assert stats.kept == 1


def test_merge_prefers_newer_updated_at():
    current = Vault(
        entries=[
            Entry(
                id="shared",
                title="Google",
                updated_at="2026-12-20T09:00:00+00:00",
                accounts=[Account(username="old@gmail.com", password="old")],
            ),
            Entry(
                id="local-newer",
                title="Steam",
                updated_at="2026-12-20T12:00:00+00:00",
                notes="new local",
            ),
        ]
    )
    incoming = Vault(
        entries=[
            Entry(
                id="shared",
                title="Google",
                updated_at="2026-12-20T10:30:00+00:00",
                accounts=[Account(username="new@gmail.com", password="new")],
            ),
            Entry(
                id="local-newer",
                title="Steam",
                updated_at="2026-12-20T08:00:00+00:00",
                notes="stale remote",
            ),
        ]
    )
    merged, stats = merge_vaults(current, incoming)
    by_id = {e.id: e for e in merged.entries}
    assert by_id["shared"].accounts[0].username == "new@gmail.com"
    assert by_id["local-newer"].notes == "new local"
    assert stats.updated == 1
    assert stats.kept == 1
    assert stats.added == 0


def test_merge_deduplicates_groups_by_name_and_remaps_entries():
    current = Vault(
        groups=[VaultGroup(id="g-local", name="Social", icon_key="globe", color="#16A34A")],
    )
    incoming = Vault(
        groups=[
            VaultGroup(id="g-remote-dup", name="social", icon_key="globe", color="#16A34A"),
            VaultGroup(id="g-remote-new", name="Banking", icon_key="landmark", color="#2563EB"),
        ],
        entries=[
            Entry(id="e1", title="Facebook", group_id="g-remote-dup"),
            Entry(id="e2", title="VCB", group_id="g-remote-new"),
        ],
    )
    merged, stats = merge_vaults(current, incoming)
    assert len(merged.groups) == 2
    assert stats.groups_added == 1
    by_id = {e.id: e for e in merged.entries}
    assert by_id["e1"].group_id == "g-local"
    assert by_id["e2"].group_id == "g-remote-new"


def test_merge_trash_excludes_active_entries():
    current = Vault(
        entries=[Entry(id="restored", title="Notion", updated_at="2026-12-20T12:00:00+00:00")],
        trash=[Entry(id="deleted-local", title="Old")],
    )
    incoming = Vault(
        trash=[
            Entry(id="restored", title="Notion"),
            Entry(id="deleted-remote", title="VeryOld"),
        ],
    )
    merged, _stats = merge_vaults(current, incoming)
    trash_ids = {t.id for t in merged.trash}
    assert trash_ids == {"deleted-local", "deleted-remote"}


def test_merge_remote_deletion_newer_than_local_active_wins():
    current = Vault(
        entries=[
            Entry(id="del-me", title="OldAccount", updated_at="2026-12-20T09:00:00+00:00"),
            Entry(id="stay", title="KeepMe", updated_at="2026-12-20T09:00:00+00:00"),
        ]
    )
    incoming = Vault(
        trash=[
            Entry(
                id="del-me",
                title="OldAccount",
                updated_at="2026-12-20T09:00:00+00:00",
                deleted_at="2026-12-20T12:00:00+00:00",
            ),
        ]
    )
    merged, stats = merge_vaults(current, incoming)
    assert [e.id for e in merged.entries] == ["stay"]
    assert [t.id for t in merged.trash] == ["del-me"]
    assert stats.kept == 1
    assert stats.added == 0
    assert stats.updated == 0
    # Input vaults must remain untouched.
    assert {e.id for e in current.entries} == {"del-me", "stay"}
    assert current.trash == []


def test_merge_local_deletion_newer_than_remote_active_wins():
    current = Vault(
        trash=[
            Entry(
                id="del-local",
                title="DeletedHere",
                updated_at="2026-12-20T09:00:00+00:00",
                deleted_at="2026-12-20T13:00:00+00:00",
            ),
        ]
    )
    incoming = Vault(
        entries=[
            Entry(id="del-local", title="DeletedHere", updated_at="2026-12-20T10:00:00+00:00"),
            Entry(id="new-remote", title="NewItem", updated_at="2026-12-20T10:00:00+00:00"),
        ]
    )
    merged, stats = merge_vaults(current, incoming)
    assert [e.id for e in merged.entries] == ["new-remote"]
    assert [t.id for t in merged.trash] == ["del-local"]
    assert stats.added == 1
    assert stats.updated == 0
    assert stats.kept == 0
    # Input vaults must remain untouched.
    assert {e.id for e in incoming.entries} == {"del-local", "new-remote"}


def test_merge_newer_active_restore_beats_older_trash_entry():
    current = Vault(
        trash=[
            Entry(
                id="restored-item",
                title="BackAgain",
                updated_at="2026-12-20T08:00:00+00:00",
                deleted_at="2026-12-20T09:00:00+00:00",
            ),
        ]
    )
    incoming = Vault(
        entries=[
            Entry(id="restored-item", title="BackAgain", updated_at="2026-12-20T14:00:00+00:00"),
        ]
    )
    merged, stats = merge_vaults(current, incoming)
    assert [e.id for e in merged.entries] == ["restored-item"]
    assert merged.trash == []
    assert stats.added == 1
    assert stats.updated == 0
    assert stats.kept == 0
