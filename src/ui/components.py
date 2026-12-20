"""Reusable, token-aware UI components for PassGuard Prototype."""

from __future__ import annotations

from functools import lru_cache
import hashlib

import flet as ft

from src.platform_icons import brand_icon_src, group_glyph_src, resolve_brand_icon, smart_monogram
from src.ui.theme import (
    LIGHT_TOKENS,
    MONO_FONT,
    ThemeTokens,
    alignment_center,
    flet_button,
    padding_symmetric,
)


_AVATAR_PALETTE = (
    "#0F766E",  # Mineral Teal
    "#1D4ED8",  # Cobalt
    "#4338CA",  # Indigo Ink
    "#15803D",  # Forest Green
    "#B45309",  # Amber Ochre
    "#334155",  # Slate Steel
)


@lru_cache(maxsize=256)
def avatar_color_for(title: str) -> str:
    """Return a deterministic, accessible badge color for a platform title."""
    normalized = (title or "").strip().lower()
    digest = hashlib.md5(normalized.encode("utf-8")).hexdigest()
    return _AVATAR_PALETTE[int(digest, 16) % len(_AVATAR_PALETTE)]


def avatar_badge(
    title: str,
    size: int = 44,
    font_size: int = 17,
    url: str = "",
) -> ft.Container:
    brand_key = resolve_brand_icon(title, url)
    if brand_key:
        return ft.Container(
            width=size,
            height=size,
            border_radius=max(8, size // 4),
            clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
            alignment=alignment_center(),
            content=ft.Image(
                src=brand_icon_src(brand_key),
                width=size,
                height=size,
                fit=getattr(ft.BoxFit, "CONTAIN", None),
            ),
        )

    monogram = smart_monogram(title)
    adjusted_size = font_size if len(monogram) == 1 else max(11, font_size - 2)
    return ft.Container(
        width=size,
        height=size,
        border_radius=max(8, size // 4),
        bgcolor=avatar_color_for(title),
        alignment=alignment_center(),
        content=ft.Text(
            monogram,
            color="#FFFFFF",
            size=adjusted_size,
            weight=ft.FontWeight.BOLD,
        ),
    )


def group_glyph_badge(
    icon_key: str,
    color: str = "#0F766E",
    size: int = 28,
) -> ft.Container:
    """Render a Codex-style minimalist SVG glyph on a muted color swatch."""
    glyph_size = max(14, int(size * 0.56))
    return ft.Container(
        width=size,
        height=size,
        border_radius=max(6, size // 4),
        bgcolor=color or "#0F766E",
        alignment=alignment_center(),
        content=ft.Image(
            src=group_glyph_src(icon_key),
            width=glyph_size,
            height=glyph_size,
            fit=getattr(ft.BoxFit, "CONTAIN", None),
        ),
    )


def password_strength(password: str) -> tuple[float, str, str]:
    """Return (ratio 0..1, label, level) for quick visual feedback.

    level is one of: 'empty', 'weak', 'fair', 'strong'.
    """
    if not password:
        return 0.0, "Empty", "empty"

    length = len(password)
    classes = sum(
        (
            any(ch.islower() for ch in password),
            any(ch.isupper() for ch in password),
            any(ch.isdigit() for ch in password),
            any(not ch.isalnum() for ch in password),
        )
    )

    score = 0.0
    if length >= 8:
        score += 0.25
    if length >= 12:
        score += 0.20
    if length >= 16:
        score += 0.15
    score += classes * 0.10
    score = min(1.0, round(score, 2))

    if length < 8 or score < 0.45:
        return max(score, 0.2), f"Weak ({length} chars)", "weak"
    if score < 0.8:
        return score, f"Fair ({length} chars)", "fair"
    return score, f"Strong ({length} chars)", "strong"


def strength_meter(password: str, tokens: ThemeTokens = LIGHT_TOKENS) -> ft.Column:
    ratio, label, level = password_strength(password)
    color_map = {
        "empty": tokens.outline,
        "weak": tokens.danger,
        "fair": tokens.warning,
        "strong": tokens.success,
    }
    bar_color = color_map[level]
    return ft.Column(
        [
            ft.ProgressBar(
                value=ratio,
                color=bar_color,
                bgcolor=tokens.surface_raised,
                height=5,
                border_radius=4,
            ),
            ft.Text(
                label,
                size=11,
                color=bar_color if level != "empty" else tokens.muted,
                font_family=MONO_FONT,
            ),
        ],
        spacing=4,
        tight=True,
    )


def build_confirm_dialog(
    title: str,
    message: str,
    confirm_label: str,
    on_confirm,
    on_cancel,
    tokens: ThemeTokens = LIGHT_TOKENS,
    destructive: bool = False,
) -> ft.AlertDialog:
    """Create a clear confirmation dialog for destructive or important actions."""
    confirm_bg = tokens.danger if destructive else tokens.accent
    confirm_fg = "#FFFFFF" if destructive else tokens.on_accent
    return ft.AlertDialog(
        modal=True,
        bgcolor=tokens.surface,
        title=ft.Text(title, color=tokens.text, size=18, weight=ft.FontWeight.W_600),
        content=ft.Text(message, color=tokens.muted, size=14),
        actions=[
            ft.TextButton(
                "Cancel",
                on_click=on_cancel,
                style=ft.ButtonStyle(color=tokens.muted),
            ),
            flet_button(
                confirm_label,
                on_click=on_confirm,
                bgcolor=confirm_bg,
                color=confirm_fg,
                elevation=0,
                style=ft.ButtonStyle(
                    shape=ft.RoundedRectangleBorder(radius=8),
                    padding=padding_symmetric(horizontal=16, vertical=0),
                ),
            ),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
