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


def _entry_effective_timestamp(entry: Entry) -> datetime | None:
    return _parse_iso_timestamp(entry.deleted_at or entry.updated_at)


def _is_timestamp_strictly_newer(candidate: datetime | None, baseline: datetime | None) -> bool:
    if candidate is not None and baseline is not None:
        return candidate > baseline
    return candidate is not None and baseline is None


def _is_incoming_newer(current_entry: Entry, incoming_entry: Entry) -> bool:
    cur_dt = _parse_iso_timestamp(current_entry.updated_at)
    inc_dt = _parse_iso_timestamp(incoming_entry.updated_at)
    return _is_timestamp_strictly_newer(inc_dt, cur_dt)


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
    entry_outcome: dict[str, str] = {entry.id: "kept" for entry in current.entries}

    for inc_entry in incoming.entries:
        mapped_group_id = group_id_map.get(inc_entry.group_id, inc_entry.group_id) if inc_entry.group_id else ""
        if inc_entry.id not in merged_entries_by_id:
            copied = inc_entry.model_copy(deep=True)
            copied.group_id = mapped_group_id
            merged_entries_by_id[copied.id] = copied
            entry_order.append(copied.id)
            entry_outcome[copied.id] = "added"
            continue

        cur_entry = merged_entries_by_id[inc_entry.id]
        if _is_incoming_newer(cur_entry, inc_entry):
            copied = inc_entry.model_copy(deep=True)
            copied.group_id = mapped_group_id
            merged_entries_by_id[inc_entry.id] = copied
            entry_outcome[inc_entry.id] = "updated"

    # Merge all trash candidates from both vaults, keeping the newest copy on duplicate id.
    merged_trash_by_id: dict[str, Entry] = {}
    for item in current.trash:
        copied = item.model_copy(deep=True)
        existing = merged_trash_by_id.get(copied.id)
        if existing is None or _is_timestamp_strictly_newer(
            _entry_effective_timestamp(copied),
            _entry_effective_timestamp(existing),
        ):
            merged_trash_by_id[copied.id] = copied
    for item in incoming.trash:
        existing = merged_trash_by_id.get(item.id)
        if existing is None or _is_timestamp_strictly_newer(
            _entry_effective_timestamp(item),
            _entry_effective_timestamp(existing),
        ):
            copied = item.model_copy(deep=True)
            if copied.group_id:
                copied.group_id = group_id_map.get(copied.group_id, copied.group_id)
            merged_trash_by_id[copied.id] = copied

    # Resolve ids present in both active entries and trash: newer deletion wins over older active copy.
    for eid in list(merged_entries_by_id):
        if eid not in merged_trash_by_id:
            continue
        active_dt = _parse_iso_timestamp(merged_entries_by_id[eid].updated_at)
        trash_dt = _entry_effective_timestamp(merged_trash_by_id[eid])
        if _is_timestamp_strictly_newer(trash_dt, active_dt):
            del merged_entries_by_id[eid]
        else:
            del merged_trash_by_id[eid]

    final_entry_order = [eid for eid in entry_order if eid in merged_entries_by_id]
    merged_entries = [merged_entries_by_id[eid] for eid in final_entry_order]
    added = sum(1 for eid in final_entry_order if entry_outcome[eid] == "added")
    updated = sum(1 for eid in final_entry_order if entry_outcome[eid] == "updated")
    kept = sum(1 for eid in final_entry_order if entry_outcome[eid] == "kept")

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
