"""Immutable color tokens and Flet theme builders for PassGuard Prototype.

Light mode ("Crisp Mineral Light") is the default for maximum legibility
on both Windows desktop monitors and Android mobile displays.
"""

from __future__ import annotations

from dataclasses import dataclass
import flet as ft


COLORS = getattr(ft, "Colors", None) or getattr(ft, "colors")
ICONS = getattr(ft, "Icons", None) or getattr(ft, "icons")


@dataclass(frozen=True)
class ThemeTokens:
    name: str
    bg: str
    shell: str
    sidebar: str
    surface: str
    surface_raised: str
    text: str
    muted: str
    outline: str
    divider: str
    accent: str
    accent_soft: str
    on_accent: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    warning_border: str
    danger: str
    danger_soft: str
    danger_border: str


LIGHT_TOKENS = ThemeTokens(
    name="light",
    bg="#F3F5F7",
    shell="#FFFFFF",
    sidebar="#EDF0F3",
    surface="#FFFFFF",
    surface_raised="#E8ECEF",
    text="#111827",
    muted="#4B5563",
    outline="#CBD5E1",
    divider="#DDE3EA",
    accent="#0F766E",
    accent_soft="#E6F4F2",
    on_accent="#FFFFFF",
    success="#15803D",
    success_soft="#DCFCE7",
    warning="#B45309",
    warning_soft="#FEF3C7",
    warning_border="#FCD34D",
    danger="#B91C1C",
    danger_soft="#FEE2E2",
    danger_border="#FCA5A5",
)

DARK_TOKENS = ThemeTokens(
    name="dark",
    bg="#0E1014",
    shell="#13161C",
    sidebar="#0B0D11",
    surface="#161A22",
    surface_raised="#1E232E",
    text="#ECEFF4",
    muted="#9CA3AF",
    outline="#374151",
    divider="#262C38",
    accent="#2DD4BF",
    accent_soft="#132E2C",
    on_accent="#062220",
    success="#4ADE80",
    success_soft="#122B1E",
    warning="#FBBF24",
    warning_soft="#2E2311",
    warning_border="#78350F",
    danger="#F87171",
    danger_soft="#311618",
    danger_border="#7F1D1D",
)

MONO_FONT = "monospace"


def get_tokens(mode: str = "light") -> ThemeTokens:
    return DARK_TOKENS if mode == "dark" else LIGHT_TOKENS


def tokens_to_legacy_palette(tokens: ThemeTokens) -> dict[str, str]:
    """Map semantic ThemeTokens to legacy dashboard module color constants."""
    return {
        "BG": tokens.bg,
        "SHELL": tokens.shell,
        "SIDEBAR": tokens.sidebar,
        "SURFACE": tokens.surface,
        "SURFACE_LOW": tokens.surface_raised,
        "SURFACE_HIGH": tokens.surface_raised,
        "SURFACE_HIGHEST": tokens.divider,
        "TEXT": tokens.text,
        "MUTED": tokens.muted,
        "OUTLINE": tokens.outline,
        "BORDER": tokens.divider,
        "PRIMARY": tokens.accent,
        "PRIMARY_CONTAINER": tokens.accent,
        "ON_PRIMARY": tokens.on_accent,
        "ACCENT_SOFT": tokens.accent_soft,
        "SUCCESS": tokens.success,
        "ERROR": tokens.danger,
        "WARNING_BG": tokens.danger_soft,
        "WARNING_BORDER": tokens.danger_border,
    }


def build_flet_theme(tokens: ThemeTokens) -> ft.Theme:
    """Build a Material 3 Flet Theme aligned with our semantic color tokens."""
    return ft.Theme(
        color_scheme_seed=tokens.accent,
        use_material3=True,
    )


def padding_symmetric(horizontal: float = 0, vertical: float = 0):
    return ft.Padding(horizontal, vertical, horizontal, vertical)


def padding_only(**kwargs):
    return ft.Padding(
        kwargs.get("left", 0),
        kwargs.get("top", 0),
        kwargs.get("right", 0),
        kwargs.get("bottom", 0),
    )


def margin_only(**kwargs):
    return ft.Margin(
        kwargs.get("left", 0),
        kwargs.get("top", 0),
        kwargs.get("right", 0),
        kwargs.get("bottom", 0),
    )


def border_all(width: float = 1, color: str = "#CBD5E1"):
    if hasattr(ft, "Border") and hasattr(ft, "BorderSide"):
        side = ft.BorderSide(width, color)
        return ft.Border(top=side, right=side, bottom=side, left=side)
    return ft.border.all(width, color)


def border_only(**kwargs):
    if hasattr(ft, "Border"):
        return ft.Border(
            top=kwargs.get("top"),
            right=kwargs.get("right"),
            bottom=kwargs.get("bottom"),
            left=kwargs.get("left"),
        )
    return ft.border.only(**kwargs)


def alignment_center():
    if hasattr(ft, "Alignment") and hasattr(ft.Alignment, "CENTER"):
        return ft.Alignment.CENTER
    return ft.alignment.center


def flet_button(content, **kwargs):
    if hasattr(ft, "Button"):
        return ft.Button(content=content, **kwargs)
    return ft.ElevatedButton(content, **kwargs)


def icon_or(name: str, fallback):
    return getattr(ICONS, name, fallback)
