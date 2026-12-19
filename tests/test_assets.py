"""Unit tests for PassGuard brand SVG and PNG assets."""

from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"
ICONS_DIR = ASSETS_DIR / "icons"

REQUIRED_SVGS = {
    "brand_seal.svg": "0 0 256 256",
    "empty_vault.svg": "0 0 200 160",
    "search_empty.svg": "0 0 200 160",
    "key_gen.svg": "0 0 24 24",
    "shield_check.svg": "0 0 24 24",
    "update_sync.svg": "0 0 24 24",
    "lock_pin.svg": "0 0 24 24",
}

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("filename,expected_viewbox", REQUIRED_SVGS.items())
def test_svg_asset_is_valid(filename: str, expected_viewbox: str) -> None:
    svg_path = ICONS_DIR / filename
    assert svg_path.is_file(), f"Missing SVG asset: {svg_path}"

    tree = ET.parse(svg_path)
    root = tree.getroot()
    assert root.tag.endswith("svg"), f"Unexpected root tag in {filename}: {root.tag}"
    assert "viewBox" in root.attrib, f"Missing viewBox attribute in {filename}"
    assert root.attrib["viewBox"] == expected_viewbox, (
        f"Unexpected viewBox in {filename}: {root.attrib['viewBox']!r}"
    )


def test_app_icon_png_is_valid_512x512() -> None:
    icon_path = ASSETS_DIR / "icon.png"
    assert icon_path.is_file(), f"Missing app icon: {icon_path}"

    data = icon_path.read_bytes()
    assert len(data) > 1024, f"icon.png is unexpectedly small: {len(data)} bytes"
    assert data[:8] == PNG_SIGNATURE, "icon.png is missing a valid PNG magic header"
    assert data[12:16] == b"IHDR", "icon.png is missing the IHDR chunk"

    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (512, 512), f"Expected 512x512 icon.png, got {width}x{height}"
