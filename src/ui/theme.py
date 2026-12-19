"""Immutable color tokens and Flet theme builders for PassGuard Prototype.

Light mode ("Crisp Mineral Light") is the default for maximum legibility
on both Windows desktop monitors and Android mobile displays.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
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

# Curated accent presets tuned separately for Light and Dark legibility.
ACCENT_PRESETS: dict[str, dict[str, dict[str, str]]] = {
    "teal": {
        "label": "Mineral Teal",
        "light": {"accent": "#0F766E", "accent_soft": "#E6F4F2", "on_accent": "#FFFFFF", "hover": "#0B5F58", "press": "#094D47"},
        "dark": {"accent": "#2DD4BF", "accent_soft": "#132E2C", "on_accent": "#062220", "hover": "#5EEAD4", "press": "#14B8A6"},
    },
    "cobalt": {
        "label": "Cobalt",
        "light": {"accent": "#1D4ED8", "accent_soft": "#EFF6FF", "on_accent": "#FFFFFF", "hover": "#1E40AF", "press": "#1E3A8A"},
        "dark": {"accent": "#60A5FA", "accent_soft": "#172554", "on_accent": "#0A192F", "hover": "#93C5FD", "press": "#3B82F6"},
    },
    "sage": {
        "label": "Forest Sage",
        "light": {"accent": "#15803D", "accent_soft": "#ECFDF3", "on_accent": "#FFFFFF", "hover": "#166534", "press": "#14532D"},
        "dark": {"accent": "#4ADE80", "accent_soft": "#122B1E", "on_accent": "#062111", "hover": "#86EFAC", "press": "#22C55E"},
    },
    "indigo": {
        "label": "Slate Indigo",
        "light": {"accent": "#4338CA", "accent_soft": "#EEF2FF", "on_accent": "#FFFFFF", "hover": "#3730A3", "press": "#312E81"},
        "dark": {"accent": "#A5B4FC", "accent_soft": "#1E1B4B", "on_accent": "#111033", "hover": "#C7D2FE", "press": "#818CF8"},
    },
}

DEFAULT_ACCENT = "teal"
THEME_MODES: tuple[str, ...] = ("light", "dark", "system")


def normalize_accent(accent: str | None) -> str:
    key = (accent or DEFAULT_ACCENT).strip().lower()
    return key if key in ACCENT_PRESETS else DEFAULT_ACCENT


def normalize_theme_mode(theme_mode: str | None) -> str:
    key = (theme_mode or "light").strip().lower()
    return key if key in THEME_MODES else "light"


def resolve_effective_mode(theme_mode: str, platform_brightness: str | None = None) -> str:
    """Resolve 'light' | 'dark' | 'system' into 'light' or 'dark'."""
    mode = normalize_theme_mode(theme_mode)
    if mode in ("light", "dark"):
        return mode
    if platform_brightness and "dark" in str(platform_brightness).lower():
        return "dark"
    return "light"


def get_tokens(mode: str = "light", accent: str = DEFAULT_ACCENT) -> ThemeTokens:
    base = DARK_TOKENS if mode == "dark" else LIGHT_TOKENS
    preset = ACCENT_PRESETS[normalize_accent(accent)]
    palette = preset["dark" if mode == "dark" else "light"]
    return replace(
        base,
        accent=palette["accent"],
        accent_soft=palette["accent_soft"],
        on_accent=palette["on_accent"],
    )


def get_accent_swatch(accent: str, mode: str) -> str:
    preset = ACCENT_PRESETS[normalize_accent(accent)]
    return preset["dark" if mode == "dark" else "light"]["accent"]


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


def smooth_anim(duration_ms: int = 150):
    """Return a crisp ease-out Animation compatible with Flet 1.0."""
    anim_cls = getattr(ft, "Animation", None)
    curve_cls = getattr(ft, "AnimationCurve", None)
    if anim_cls is None:
        return None
    curve = getattr(curve_cls, "EASE_OUT", None) if curve_cls is not None else None
    try:
        return anim_cls(duration_ms, curve) if curve is not None else anim_cls(duration_ms)
    except Exception:
        return None


def _control_state():
    return getattr(ft, "ControlState", None) or getattr(ft, "MaterialState", None)


def primary_button_style(tokens: ThemeTokens, radius: int = 8, padding=None) -> ft.ButtonStyle:
    """Primary CTA ButtonStyle with smooth hover/press feedback matching the active accent."""
    cs = _control_state()
    hover_bg = tokens.accent
    press_bg = tokens.accent
    for preset in ACCENT_PRESETS.values():
        palette = preset["dark" if tokens.name == "dark" else "light"]
        if palette["accent"].lower() == tokens.accent.lower():
            hover_bg = palette["hover"]
            press_bg = palette["press"]
            break
    if cs is not None:
        bgcolor = {
            cs.HOVERED: hover_bg,
            cs.PRESSED: press_bg,
            cs.DEFAULT: tokens.accent,
        }
        elevation = {
            cs.HOVERED: 2,
            cs.PRESSED: 0,
            cs.DEFAULT: 0,
        }
        overlay = {
            cs.HOVERED: "#18FFFFFF" if tokens.name == "light" else "#20000000",
            cs.PRESSED: "#28FFFFFF" if tokens.name == "light" else "#30000000",
        }
    else:
        bgcolor = tokens.accent
        elevation = 0
        overlay = None
    return ft.ButtonStyle(
        bgcolor=bgcolor,
        color=tokens.on_accent,
        elevation=elevation,
        overlay_color=overlay,
        animation_duration=140,
        shape=ft.RoundedRectangleBorder(radius=radius),
        padding=padding or padding_symmetric(horizontal=16, vertical=0),
    )


def outlined_button_style(
    tokens: ThemeTokens,
    *,
    accent: bool = False,
    radius: int = 8,
    padding=None,
) -> ft.ButtonStyle:
    """Outlined ButtonStyle with subtle hover background tint."""
    cs = _control_state()
    base_color = tokens.accent if accent else tokens.text
    base_border = tokens.accent if accent else tokens.divider
    hover_bg = tokens.accent_soft if accent else tokens.surface_raised
    if cs is not None:
        bgcolor = {
            cs.HOVERED: hover_bg,
            cs.PRESSED: tokens.divider,
            cs.DEFAULT: "transparent",
        }
        side = {
            cs.HOVERED: ft.BorderSide(1, tokens.accent if accent else tokens.outline),
            cs.DEFAULT: ft.BorderSide(1, base_border),
        }
    else:
        bgcolor = None
        side = ft.BorderSide(1, base_border)
    return ft.ButtonStyle(
        bgcolor=bgcolor,
        color=base_color,
        side=side,
        animation_duration=140,
        shape=ft.RoundedRectangleBorder(radius=radius),
        padding=padding,
    )


def ghost_button_style(tokens: ThemeTokens, color: str | None = None, radius: int = 8) -> ft.ButtonStyle:
    """Subtle TextButton style with visible hover feedback on desktop."""
    cs = _control_state()
    fg = color or tokens.muted
    overlay = tokens.surface_raised if cs is None else {cs.HOVERED: tokens.surface_raised, cs.PRESSED: tokens.divider}
    return ft.ButtonStyle(
        color=fg,
        overlay_color=overlay,
        animation_duration=140,
        shape=ft.RoundedRectangleBorder(radius=radius),
    )
