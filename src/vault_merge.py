"""Non-destructive vault merge logic for Import and LAN Wi-Fi transfer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from src.models import Entry, Vault, VaultGroup


@dataclass(frozen=True)
class MergeStats:
    added: int = 0
    updated: int = 0
    kept: int = 0
    groups_added: int = 0

    def summary(self) -> str:
        parts = [
            f"+{self.added} added",
            f"{self.updated} updated",
            f"{self.kept} kept",
        ]
        if self.groups_added:
            parts.append(f"+{self.groups_added} groups")
        return " · ".join(parts)


def _parse_iso_timestamp(value: str) -> datetime | None:
    text = (value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _is_incoming_newer(current_entry: Entry, incoming_entry: Entry) -> bool:
    cur_dt = _parse_iso_timestamp(current_entry.updated_at)
    inc_dt = _parse_iso_timestamp(incoming_entry.updated_at)
    if cur_dt is not None and inc_dt is not None:
        return inc_dt > cur_dt
    if inc_dt is not None and cur_dt is None:
        return True
    if cur_dt is None and inc_dt is None:
        return False
    return False


def _merge_groups(
    current_groups: list[VaultGroup],
    incoming_groups: list[VaultGroup],
) -> tuple[list[VaultGroup], dict[str, str], int]:
    merged: list[VaultGroup] = [g.model_copy(deep=True) for g in current_groups]
    by_id = {g.id: g for g in merged}
    by_name = {g.name.strip().lower(): g for g in merged if g.name.strip()}
    id_map: dict[str, str] = {}
    groups_added = 0

    for inc_group in incoming_groups:
        if inc_group.id in by_id:
            id_map[inc_group.id] = inc_group.id
            continue
        norm_name = inc_group.name.strip().lower()
        if norm_name and norm_name in by_name:
            # Avoid duplicate groups with the same name across devices.
            id_map[inc_group.id] = by_name[norm_name].id
            continue
        copied = inc_group.model_copy(deep=True)
        merged.append(copied)
        by_id[copied.id] = copied
        if norm_name:
            by_name[norm_name] = copied
        id_map[inc_group.id] = copied.id
        groups_added += 1

    return merged, id_map, groups_added


def merge_vaults(current: Vault, incoming: Vault) -> tuple[Vault, MergeStats]:
    """Merge `incoming` into `current`, keeping the newest copy of each entry by `updated_at`."""
    merged_groups, group_id_map, groups_added = _merge_groups(current.groups, incoming.groups)

    merged_entries_by_id: dict[str, Entry] = {
        entry.id: entry.model_copy(deep=True) for entry in current.entries
    }
    entry_order: list[str] = [entry.id for entry in current.entries]

    added = 0
    updated = 0
    kept = 0
    matched_ids: set[str] = set()

    for inc_entry in incoming.entries:
        mapped_group_id = group_id_map.get(inc_entry.group_id, inc_entry.group_id) if inc_entry.group_id else ""
        if inc_entry.id not in merged_entries_by_id:
            copied = inc_entry.model_copy(deep=True)
            copied.group_id = mapped_group_id
            merged_entries_by_id[copied.id] = copied
            entry_order.append(copied.id)
            added += 1
            continue

        matched_ids.add(inc_entry.id)
        cur_entry = merged_entries_by_id[inc_entry.id]
        if _is_incoming_newer(cur_entry, inc_entry):
            copied = inc_entry.model_copy(deep=True)
            copied.group_id = mapped_group_id
            merged_entries_by_id[inc_entry.id] = copied
            updated += 1
        else:
            kept += 1

    kept += sum(1 for eid in entry_order if eid not in matched_ids and eid in {e.id for e in current.entries})
    merged_entries = [merged_entries_by_id[eid] for eid in entry_order]
    active_ids = set(entry_order)

    # Keep trash union for entries not currently active.
    merged_trash_by_id: dict[str, Entry] = {}
    for item in current.trash:
        if item.id not in active_ids:
            merged_trash_by_id[item.id] = item.model_copy(deep=True)
    for item in incoming.trash:
        if item.id in active_ids:
            continue
        existing = merged_trash_by_id.get(item.id)
        if existing is None or _is_incoming_newer(existing, item):
            copied = item.model_copy(deep=True)
            if copied.group_id:
                copied.group_id = group_id_map.get(copied.group_id, copied.group_id)
            merged_trash_by_id[copied.id] = copied

    merged_vault = Vault(
        entries=merged_entries,
        trash=list(merged_trash_by_id.values()),
        groups=merged_groups,
    )
    return merged_vault, MergeStats(
        added=added,
        updated=updated,
        kept=kept,
        groups_added=groups_added,
    )
