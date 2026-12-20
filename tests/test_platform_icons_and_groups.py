"""Tests for Group glyphs, Brand SVG packs, VaultGroup model, and Pinned/Group filtering."""

from pathlib import Path
import xml.etree.ElementTree as ET

import flet as ft
import pytest

from src.models import Account, Entry, Vault, VaultGroup
from src.platform_icons import (
    GROUP_COLOR_SWATCHES,
    GROUP_GLYPH_KEYS,
    resolve_brand_icon,
    smart_monogram,
)
from src.ui.components import avatar_badge, group_glyph_badge
from src.ui.entry_view import UNGROUPED_FILTER, filter_and_sort_entries

ROOT_DIR = Path(__file__).resolve().parent.parent
GLYPHS_DIR = ROOT_DIR / "assets" / "glyphs"
BRANDS_DIR = ROOT_DIR / "assets" / "brand_icons"


def test_all_group_glyph_svgs_exist_and_valid() -> None:
    assert len(GROUP_GLYPH_KEYS) >= 24
    for key in GROUP_GLYPH_KEYS:
        path = GLYPHS_DIR / f"{key}.svg"
        assert path.is_file(), f"Missing group glyph SVG: {path}"
        root = ET.parse(path).getroot()
        assert root.tag.endswith("svg")
        assert root.attrib.get("viewBox") == "0 0 24 24"


def test_all_brand_icon_svgs_are_valid() -> None:
    svg_files = sorted(BRANDS_DIR.glob("*.svg"))
    assert len(svg_files) >= 120
    for svg_path in svg_files:
        root = ET.parse(svg_path).getroot()
        assert root.tag.endswith("svg"), f"Invalid root in {svg_path.name}"
        assert root.attrib.get("viewBox") == "0 0 24 24", f"Bad viewBox in {svg_path.name}"


@pytest.mark.parametrize(
    "title,url,expected",
    [
        ("Google", "", "google"),
        ("Work Mail", "https://mail.google.com", "gmail"),
        ("Discord", "", "discord"),
        ("GitHub", "https://github.com/thinh1234-cyber", "github"),
        ("fb", "", "facebook"),
        ("ChatGPT", "https://chatgpt.com", "openai"),
        ("VNeID", "", "vneid"),
        ("Cổng Dịch vụ công Quốc gia", "https://dichvucong.gov.vn", "dichvucong"),
        ("VssID BHXH", "", "vssid"),
        ("eTax Mobile", "", "etax"),
        ("Điện lực EVN", "", "evn"),
        ("Cổng thông tin bộ", "https://example.gov.vn", "vietnam_gov"),
        ("TopCV", "", "topcv"),
        ("HOMECREDIT", "", "homecredit"),
        ("Viettel", "", "viettel"),
        ("VCB", "", "vietcombank"),
        ("MoMo", "", "momo"),
        ("Shopee", "", "shopee"),
        ("Completely Unknown App", "", None),
    ],
)
def test_resolve_brand_icon(title: str, url: str, expected: str | None) -> None:
    assert resolve_brand_icon(title, url) == expected


def test_smart_monogram_fallback() -> None:
    assert smart_monogram("My Portal") == "MP"
    assert smart_monogram("UniApp") == "UA"
    assert smart_monogram("Custom") == "C"
    assert smart_monogram("") == "?"


def test_avatar_and_group_badges() -> None:
    brand_avatar = avatar_badge("VNeID", size=40)
    assert isinstance(brand_avatar.content, ft.Image)
    assert brand_avatar.content.src == "brand_icons/vneid.svg"

    fallback_avatar = avatar_badge("My Internal App", size=40)
    assert isinstance(fallback_avatar.content, ft.Text)
    assert fallback_avatar.content.value == "MI"

    g_badge = group_glyph_badge("bank", GROUP_COLOR_SWATCHES[0], size=28)
    assert isinstance(g_badge.content, ft.Image)
    assert g_badge.content.src == "glyphs/bank.svg"


def test_vault_group_defaults_and_backward_compat() -> None:
    empty = Vault()
    assert empty.groups == []

    legacy = Vault.model_validate({"entries": [{"title": "GitHub", "accounts": []}]})
    assert legacy.groups == []
    assert legacy.entries[0].group_id == ""
    assert legacy.entries[0].pinned is False


def test_filter_and_sort_pinned_groups_and_notes() -> None:
    g_gov = VaultGroup(id="g-gov", name="Public Services", icon_key="landmark", color="#B91C1C")
    g_work = VaultGroup(id="g-work", name="Work", icon_key="briefcase", color="#1D4ED8")
    group_names = {g_gov.id: g_gov.name, g_work.id: g_work.name}

    entries = [
        Entry(title="Zalo", group_id="", notes="personal chat", accounts=[Account(username="u1", password="StrongPassword!1")]),
        Entry(title="VNeID", group_id=g_gov.id, pinned=True, notes="citizen id", accounts=[Account(username="u2", password="StrongPassword!2")]),
        Entry(title="GitHub", group_id=g_work.id, notes="repos", accounts=[Account(username="u3", password="StrongPassword!3")]),
    ]

    # Pinned floats to top even when title sort puts GitHub first.
    ordered = filter_and_sort_entries(entries, sort_mode="title_asc", group_names=group_names)
    assert [e.title for e in ordered] == ["VNeID", "GitHub", "Zalo"]

    # Pinned filter
    pinned_only = filter_and_sort_entries(entries, filter_mode="pinned", group_names=group_names)
    assert [e.title for e in pinned_only] == ["VNeID"]

    # Group filter
    gov_only = filter_and_sort_entries(entries, group_id=g_gov.id, group_names=group_names)
    assert [e.title for e in gov_only] == ["VNeID"]

    # Ungrouped filter
    ungrouped = filter_and_sort_entries(entries, group_id=UNGROUPED_FILTER, group_names=group_names)
    assert [e.title for e in ungrouped] == ["Zalo"]

    # Search matches notes and group name
    by_note = filter_and_sort_entries(entries, query="citizen", group_names=group_names)
    assert [e.title for e in by_note] == ["VNeID"]
    by_group = filter_and_sort_entries(entries, query="public services", group_names=group_names)
    assert [e.title for e in by_group] == ["VNeID"]
