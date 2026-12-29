"""
Sistema visual centralizado — Estética fintech moderna con modo Claro y Oscuro (`ui/styles.py`).

Reglas de diseño:
    - Tema Claro por defecto (`#F5F6F8` fondo, `#FFFFFF` tarjetas, `#111827` texto, `#2F36D8` acento índigo).
    - Alternancia instantánea a tema Oscuro mediante variables CSS (`--qpa-*`).
    - Tarjetas redondeadas (`16px`), sombras sutiles en modo claro y botones estilo píldora (`999px`).
    - Alineación numérica estricta mediante `font-variant-numeric: tabular-nums`.
    - Cero cálculos financieros o lógica de negocio.
"""

from __future__ import annotations

from collections.abc import Sequence
import html
from typing import Any, Literal

import pandas as pd
import streamlit as st

from engine.verdict import TrafficLight

ThemeMode = Literal["light", "dark"]

LIGHT_PALETTE: dict[str, str] = {
    "bg": "#F5F6F8",
    "surface": "#FFFFFF",
    "surface_alt": "#F9FAFB",
    "border": "#E5E7EB",
    "grid": "rgba(17, 24, 39, 0.08)",
    "shadow": "0 2px 12px rgba(17, 24, 39, 0.04)",
    "text": "#111827",
    "text_secondary": "#374151",
    "muted": "#6B7280",
    "accent": "#2F36D8",
    "accent_hover": "#252BB8",
    "accent_soft": "rgba(47, 54, 216, 0.10)",
    "accent_band_outer": "rgba(47, 54, 216, 0.10)",
    "accent_band_inner": "rgba(47, 54, 216, 0.20)",
    "accent_line_outer": "rgba(47, 54, 216, 0.35)",
    "accent_line_p90": "rgba(47, 54, 216, 0.55)",
    "positive": "#16A34A",
    "positive_text": "#15803D",
    "warning": "#D97706",
    "warning_text": "#B45309",
    "negative": "#DC2626",
    "negative_text": "#B91C1C",
    "hist_fill": "rgba(107, 114, 128, 0.22)",
    "hist_line": "rgba(107, 114, 128, 0.45)",
    "zero_line": "rgba(17, 24, 39, 0.16)",
    "init_line": "rgba(107, 114, 128, 0.65)",
}

DARK_PALETTE: dict[str, str] = {
    "bg": "#0E1117",
    "surface": "#161B22",
    "surface_alt": "#1C2128",
    "border": "rgba(255, 255, 255, 0.10)",
    "grid": "rgba(255, 255, 255, 0.07)",
    "shadow": "0 4px 16px rgba(0, 0, 0, 0.28)",
    "text": "#E6EDF3",
    "text_secondary": "#C9D1D9",
    "muted": "#8B949E",
    "accent": "#6366F1",
    "accent_hover": "#4F46E5",
    "accent_soft": "rgba(99, 102, 241, 0.18)",
    "accent_band_outer": "rgba(99, 102, 241, 0.14)",
    "accent_band_inner": "rgba(99, 102, 241, 0.26)",
    "accent_line_outer": "rgba(129, 140, 248, 0.42)",
    "accent_line_p90": "rgba(129, 140, 248, 0.62)",
    "positive": "#2EA043",
    "positive_text": "#3FB950",
    "warning": "#D29922",
    "warning_text": "#E3B341",
    "negative": "#F85149",
    "negative_text": "#FF7B72",
    "hist_fill": "rgba(139, 148, 158, 0.28)",
    "hist_line": "rgba(139, 148, 158, 0.48)",
    "zero_line": "rgba(255, 255, 255, 0.16)",
    "init_line": "rgba(139, 148, 158, 0.65)",
}

# Alias retrocompatible (apunta a la paleta clara por defecto)
PALETTE: dict[str, str] = {
    "bg_primary": LIGHT_PALETTE["bg"],
    "bg_card": LIGHT_PALETTE["surface"],
    "bg_inset": LIGHT_PALETTE["surface_alt"],
    "border_subtle": LIGHT_PALETTE["border"],
    "grid_subtle": LIGHT_PALETTE["grid"],
    "text_primary": LIGHT_PALETTE["text"],
    "text_secondary": LIGHT_PALETTE["text_secondary"],
    "text_muted": LIGHT_PALETTE["muted"],
    "accent_neutral": LIGHT_PALETTE["accent"],
    "accent_band_outer": LIGHT_PALETTE["accent_band_outer"],
    "accent_band_inner": LIGHT_PALETTE["accent_band_inner"],
    "positive": LIGHT_PALETTE["positive"],
    "positive_text": LIGHT_PALETTE["positive_text"],
    "warning": LIGHT_PALETTE["warning"],
    "warning_text": LIGHT_PALETTE["warning_text"],
    "negative": LIGHT_PALETTE["negative"],
    "negative_text": LIGHT_PALETTE["negative_text"],
}

_TRAFFIC_LIGHT_BY_THEME: dict[ThemeMode, dict[TrafficLight, dict[str, str]]] = {
    "light": {
        "GREEN": {
            "badge_bg": "rgba(22, 163, 74, 0.12)",
            "badge_text": "#15803D",
            "border": "#16A34A",
            "dot": "#16A34A",
        },
        "YELLOW": {
            "badge_bg": "rgba(217, 119, 6, 0.12)",
            "badge_text": "#B45309",
            "border": "#D97706",
            "dot": "#D97706",
        },
        "RED": {
            "badge_bg": "rgba(220, 38, 38, 0.12)",
            "badge_text": "#B91C1C",
            "border": "#DC2626",
            "dot": "#DC2626",
        },
    },
    "dark": {
        "GREEN": {
            "badge_bg": "rgba(46, 160, 67, 0.16)",
            "badge_text": "#3FB950",
            "border": "#2EA043",
            "dot": "#3FB950",
        },
        "YELLOW": {
            "badge_bg": "rgba(210, 153, 34, 0.16)",
            "badge_text": "#E3B341",
            "border": "#D29922",
            "dot": "#E3B341",
        },
        "RED": {
            "badge_bg": "rgba(248, 81, 73, 0.16)",
            "badge_text": "#FF7B72",
            "border": "#F85149",
            "dot": "#FF7B72",
        },
    },
}

TRAFFIC_LIGHT_STYLES: dict[TrafficLight, dict[str, str]] = _TRAFFIC_LIGHT_BY_THEME["light"]


def normalize_theme_mode(theme_mode: str | None) -> ThemeMode:
    """Normaliza el modo de tema recibido a `'light'` o `'dark'`."""
    return "dark" if str(theme_mode).strip().lower() == "dark" else "light"


def get_active_theme_mode() -> ThemeMode:
    """Devuelve el tema activo desde `st.session_state` (`light` por defecto)."""
    return normalize_theme_mode(st.session_state.get("theme_mode", "light"))


def get_palette(theme_mode: str | None = None) -> dict[str, str]:
    """Devuelve el diccionario de colores correspondiente al tema solicitado."""
    mode = normalize_theme_mode(theme_mode if theme_mode is not None else get_active_theme_mode())
    return DARK_PALETTE if mode == "dark" else LIGHT_PALETTE


def get_traffic_light_styles(theme_mode: str | None = None) -> dict[TrafficLight, dict[str, str]]:
    """Devuelve estilos de alto contraste para el semáforo según el tema activo."""
    mode = normalize_theme_mode(theme_mode if theme_mode is not None else get_active_theme_mode())
    return _TRAFFIC_LIGHT_BY_THEME[mode]


def get_plotly_theme(theme_mode: str | None = None) -> dict[str, Any]:
    """
    Devuelve la configuración visual de Plotly adaptada automáticamente al tema Claro u Oscuro.
    """
    mode = normalize_theme_mode(theme_mode if theme_mode is not None else get_active_theme_mode())
    p = get_palette(mode)
    axis_tick = "#CBD5E1" if mode == "dark" else "#4B5563"
    axis_title = "#E6EDF3" if mode == "dark" else "#111827"
    return {
        "mode": mode,
        "template": "plotly_dark" if mode == "dark" else "plotly_white",
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "text": p["text"],
        "text_secondary": p["text_secondary"],
        "muted": p["muted"],
        "axis_tick": axis_tick,
        "axis_title": axis_title,
        "grid": p["grid"],
        "zero_line": p["zero_line"],
        "init_line": p["init_line"],
        "accent": p["accent"],
        "accent_band_outer": p["accent_band_outer"],
        "accent_band_inner": p["accent_band_inner"],
        "accent_line_outer": p["accent_line_outer"],
        "accent_line_p90": p["accent_line_p90"],
        "positive": p["positive"],
        "positive_text": p["positive_text"],
        "warning": p["warning"],
        "warning_text": p["warning_text"],
        "negative": p["negative"],
        "negative_text": p["negative_text"],
        "hist_fill": p["hist_fill"],
        "hist_line": p["hist_line"],
        "hover_bg": p["surface"],
        "hover_border": p["border"],
    }


def _build_theme_css(mode: ThemeMode) -> str:
    p = get_palette(mode)
    color_scheme = "dark" if mode == "dark" else "light"
    primary_btn_bg = "#2F36D8" if mode == "light" else "#4F46E5"
    primary_btn_hover = "#252BB8" if mode == "light" else "#4338CA"
    input_bg = p["surface_alt"] if mode == "dark" else p["surface"]
    tooltip_color = "#94A3B8" if mode == "dark" else "#6B7280"
    dock_bg = "#1F2633" if mode == "dark" else "#E6EAF2"
    dock_border = "rgba(255, 255, 255, 0.14)" if mode == "dark" else "#CBD5E1"
    switch_track_bg = "#E2E8F0" if mode == "dark" else "#111827"
    switch_thumb_bg = "#0E1117" if mode == "dark" else "#FFFFFF"
    sun_color = "#64748B" if mode == "dark" else "#111827"
    sun_opacity = "0.45" if mode == "dark" else "1"
    moon_color = "#F8FAFC" if mode == "dark" else "#64748B"
    moon_opacity = "1" if mode == "dark" else "0.45"
    green_soft = "rgba(46, 160, 67, 0.18)" if mode == "dark" else "rgba(22, 163, 74, 0.12)"
    red_soft = "rgba(248, 81, 73, 0.18)" if mode == "dark" else "rgba(220, 38, 38, 0.12)"
    seg_inactive_bg = "#1C2128" if mode == "dark" else p["surface"]
    seg_sidebar_inactive_bg = "#21262D" if mode == "dark" else "#F3F4F6"
    seg_inactive_border = "rgba(255, 255, 255, 0.18)" if mode == "dark" else p["border"]
    seg_active_bg = "#4F46E5" if mode == "dark" else "#2F36D8"
    seg_active_border = "#818CF8" if mode == "dark" else "#2F36D8"
    sec_btn_bg = "#1F2633" if mode == "dark" else p["surface"]
    sec_btn_border = "rgba(255, 255, 255, 0.16)" if mode == "dark" else p["border"]
    sec_btn_text = "#F8FAFC" if mode == "dark" else p["text"]
    sec_btn_hover_bg = "#2A3446" if mode == "dark" else p["accent_soft"]
    sec_btn_hover_border = "rgba(129, 140, 248, 0.45)" if mode == "dark" else p["accent"]
    sec_btn_hover_text = "#FFFFFF" if mode == "dark" else p["accent"]
    hero_overlay = (
        "linear-gradient(125deg, rgba(14, 17, 23, 0.88) 0%, rgba(22, 27, 34, 0.78) 55%, rgba(49, 46, 129, 0.62) 100%)"
        if mode == "dark"
        else "linear-gradient(125deg, rgba(255, 255, 255, 0.90) 0%, rgba(245, 247, 255, 0.82) 55%, rgba(224, 231, 255, 0.76) 100%)"
    )
    hero_photo_overlay = (
        "linear-gradient(115deg, rgba(14, 17, 23, 0.92) 0%, rgba(18, 23, 32, 0.82) 54%, rgba(30, 41, 75, 0.56) 100%)"
        if mode == "dark"
        else "linear-gradient(115deg, rgba(255, 255, 255, 0.94) 0%, rgba(245, 247, 255, 0.88) 54%, rgba(228, 235, 255, 0.72) 100%)"
    )
    hero_border = "rgba(255, 255, 255, 0.12)" if mode == "dark" else "rgba(47, 54, 216, 0.14)"
    hero_badge_bg = "rgba(255, 255, 255, 0.08)" if mode == "dark" else "rgba(255, 255, 255, 0.82)"
    hero_badge_border = "rgba(255, 255, 255, 0.16)" if mode == "dark" else "rgba(47, 54, 216, 0.16)"
    alert_info_bg = "#172033" if mode == "dark" else "#EEF2FF"
    alert_info_border = "rgba(129, 140, 248, 0.42)" if mode == "dark" else "rgba(47, 54, 216, 0.28)"
    alert_info_accent = "#818CF8" if mode == "dark" else "#2F36D8"
    alert_info_text = "#E6EDF3" if mode == "dark" else "#1E293B"
    alert_success_bg = "#12261E" if mode == "dark" else "#ECFDF5"
    alert_success_border = "rgba(63, 185, 80, 0.42)" if mode == "dark" else "rgba(22, 163, 74, 0.30)"
    alert_success_accent = "#3FB950" if mode == "dark" else "#16A34A"
    alert_success_text = "#E6EDF3" if mode == "dark" else "#14532D"
    alert_warning_bg = "#292012" if mode == "dark" else "#FFFBEB"
    alert_warning_border = "rgba(227, 179, 65, 0.45)" if mode == "dark" else "rgba(217, 119, 6, 0.36)"
    alert_warning_accent = "#E3B341" if mode == "dark" else "#D97706"
    alert_warning_text = "#F5E6C8" if mode == "dark" else "#78350F"
    alert_error_bg = "#2C1619" if mode == "dark" else "#FEF2F2"
    alert_error_border = "rgba(255, 123, 114, 0.45)" if mode == "dark" else "rgba(220, 38, 38, 0.34)"
    alert_error_accent = "#FF7B72" if mode == "dark" else "#DC2626"
    alert_error_text = "#FDE8E8" if mode == "dark" else "#7F1D1D"
    toast_bg = "#1C2128" if mode == "dark" else "#FFFFFF"
    toast_border = "rgba(255, 255, 255, 0.16)" if mode == "dark" else "#D1D5DB"
    dark_delta_css = (
        """
/* Pastillas de variación en modo Oscuro sin fondo blanco heredado */
[data-testid="stMetricDelta"] {
    background-color: var(--qpa-surface-alt) !important;
    border: 1px solid var(--qpa-border) !important;
    border-radius: 999px !important;
    padding: 0.14rem 0.55rem !important;
    width: fit-content !important;
    color: var(--qpa-text) !important;
}

[data-testid="stMetricDelta"] > div,
[data-testid="stMetricDelta"] span {
    background-color: transparent !important;
    color: inherit !important;
}

[data-testid="stMetricDelta"] svg {
    fill: currentColor !important;
    color: inherit !important;
}

[data-testid="stMetricDelta"]:has(svg[data-testid="stMetricDeltaIcon-Up"]),
[data-testid="stMetricDelta"][style*="9, 171, 59"],
[data-testid="stMetricDelta"][style*="21, 130, 55"],
[data-testid="stMetricDelta"][style*="46, 160, 67"] {
    background-color: rgba(46, 160, 67, 0.18) !important;
    border-color: rgba(63, 185, 80, 0.35) !important;
    color: #3FB950 !important;
}

[data-testid="stMetricDelta"]:has(svg[data-testid="stMetricDeltaIcon-Down"]),
[data-testid="stMetricDelta"][style*="255, 43, 43"],
[data-testid="stMetricDelta"][style*="189, 64, 67"],
[data-testid="stMetricDelta"][style*="248, 81, 73"] {
    background-color: rgba(248, 81, 73, 0.18) !important;
    border-color: rgba(255, 123, 114, 0.35) !important;
    color: #FF7B72 !important;
}
"""
        if mode == "dark"
        else ""
    )

    return f"""
<style>
:root {{
    color-scheme: {color_scheme};
    --qpa-bg: {p["bg"]};
    --qpa-surface: {p["surface"]};
    --qpa-surface-alt: {p["surface_alt"]};
    --qpa-input-bg: {input_bg};
    --qpa-card: {p["surface"]};
    --qpa-inset: {p["surface_alt"]};
    --qpa-border: {p["border"]};
    --qpa-shadow: {p["shadow"]};
    --qpa-text: {p["text"]};
    --qpa-text-secondary: {p["text_secondary"]};
    --qpa-muted: {p["muted"]};
    --qpa-accent: {p["accent"]};
    --qpa-accent-hover: {p["accent_hover"]};
    --qpa-accent-soft: {p["accent_soft"]};
    --qpa-green: {p["positive_text"]};
    --qpa-green-soft: {green_soft};
    --qpa-amber: {p["warning_text"]};
    --qpa-red: {p["negative_text"]};
    --qpa-red-soft: {red_soft};
}}

/* Fondo general y cabecera superior */
.stApp,
[data-testid="stAppViewContainer"] {{
    background-color: var(--qpa-bg) !important;
    color: var(--qpa-text) !important;
}}

[data-testid="stHeader"] {{
    background-color: var(--qpa-surface) !important;
    border-bottom: 1px solid var(--qpa-border) !important;
    color: var(--qpa-text) !important;
}}

[data-testid="stHeader"] a,
[data-testid="stHeader"] button,
[data-testid="stHeader"] span {{
    color: var(--qpa-text) !important;
}}

.block-container {{
    padding-top: 2rem;
    padding-bottom: 3rem;
}}

/* Tipografía base legible en ambos modos */
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5, .stApp h6 {{
    color: var(--qpa-text) !important;
    letter-spacing: -0.015em;
}}

.stApp p, .stApp li, .stApp label,
[data-testid="stMarkdownContainer"] {{
    color: var(--qpa-text);
}}

[data-testid="stCaptionContainer"],
[data-testid="stCaptionContainer"] p {{
    color: var(--qpa-muted) !important;
}}

/* Barra lateral limpia con pie fijado abajo */
section[data-testid="stSidebar"] {{
    background-color: var(--qpa-surface) !important;
    border-right: 1px solid var(--qpa-border) !important;
}}

section[data-testid="stSidebar"] [data-testid="stSidebarUserContent"] {{
    padding-bottom: 4.5rem !important;
}}

section[data-testid="stSidebar"] * {{
    color: var(--qpa-text);
}}

section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {{
    color: var(--qpa-muted) !important;
}}

/* Chips inline `code` (ej. ticker en barra lateral) */
.stApp code,
section[data-testid="stSidebar"] code,
section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] code {{
    background-color: var(--qpa-surface-alt) !important;
    color: var(--qpa-text) !important;
    border: 1px solid var(--qpa-border) !important;
    border-radius: 6px !important;
    padding: 0.12rem 0.42rem !important;
    font-weight: 600;
}}

section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"] {{
    border-radius: 12px;
    margin-bottom: 0.2rem;
    transition: background-color 0.15s ease;
}}

section[data-testid="stSidebar"] [data-testid="stSidebarNavLink"]:hover {{
    background-color: var(--qpa-accent-soft);
}}

/* Alineación numérica tabular estricta */
.tabular-nums,
[data-testid="stMetricValue"],
[data-testid="stMetricDelta"],
[data-testid="stDataFrame"],
[data-testid="stTable"],
table, th, td,
input[type="number"] {{
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

/* Tarjetas de métricas nativas */
[data-testid="stMetric"] {{
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-radius: 16px;
    padding: 1.05rem 1.25rem;
    box-shadow: var(--qpa-shadow);
}}

[data-testid="stMetricLabel"] {{
    color: var(--qpa-muted) !important;
    font-size: 0.84rem;
    font-weight: 500;
}}

[data-testid="stMetricValue"] {{
    color: var(--qpa-text) !important;
    font-size: 1.5rem;
    font-weight: 700;
    letter-spacing: -0.02em;
}}

/* Tarjeta protagonista (Hero) en Mi Portafolio */
div[data-testid="stVerticalBlock"]:has(> div.element-container .qpa-hero-anchor) [data-testid="stMetric"] {{
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-left: 4px solid var(--qpa-accent);
    border-radius: 18px;
    padding: 1.55rem 1.85rem;
    box-shadow: var(--qpa-shadow);
}}

div[data-testid="stVerticalBlock"]:has(> div.element-container .qpa-hero-anchor) [data-testid="stMetricLabel"] {{
    font-size: 0.92rem;
    font-weight: 600;
    color: var(--qpa-muted) !important;
}}

div[data-testid="stVerticalBlock"]:has(> div.element-container .qpa-hero-anchor) [data-testid="stMetricValue"] {{
    font-size: 2.4rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    color: var(--qpa-text) !important;
}}

/* Fila secundaria ligera en Mi Portafolio */
div[data-testid="stVerticalBlock"]:has(> div.element-container .qpa-secondary-anchor) [data-testid="stMetric"] {{
    background-color: var(--qpa-surface-alt);
    border: 1px solid var(--qpa-border);
    border-radius: 14px;
    padding: 0.9rem 1.1rem;
    box-shadow: none;
}}

div[data-testid="stVerticalBlock"]:has(> div.element-container .qpa-secondary-anchor) [data-testid="stMetricValue"] {{
    font-size: 1.22rem;
    font-weight: 600;
}}

/* Botones estilo píldora */
.stButton button,
.stDownloadButton button,
[data-testid="stButton"] button,
[data-testid="stDownloadButton"] button {{
    border-radius: 999px !important;
    font-weight: 600 !important;
    padding: 0.45rem 1.15rem !important;
    transition: all 0.15s ease !important;
}}

button[kind="primary"],
button[data-testid="stBaseButton-primary"],
[data-testid="stButton"] button[kind="primary"],
[data-testid="stButton"] button[data-testid="stBaseButton-primary"] {{
    background-color: {primary_btn_bg} !important;
    border-color: {primary_btn_bg} !important;
    color: #FFFFFF !important;
}}

button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover,
[data-testid="stButton"] button[kind="primary"]:hover,
[data-testid="stButton"] button[data-testid="stBaseButton-primary"]:hover {{
    background-color: {primary_btn_hover} !important;
    border-color: {primary_btn_hover} !important;
    color: #FFFFFF !important;
}}

button[kind="primary"] *,
button[data-testid="stBaseButton-primary"] *,
[data-testid="stButton"] button[kind="primary"] *,
[data-testid="stButton"] button[data-testid="stBaseButton-primary"] * {{
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
    fill: #FFFFFF !important;
}}

button[kind="secondary"],
button[data-testid="stBaseButton-secondary"],
[data-testid="stButton"] button[kind="secondary"],
[data-testid="stButton"] button[data-testid="stBaseButton-secondary"],
[data-testid="stDownloadButton"] button,
.stDownloadButton button {{
    background-color: {sec_btn_bg} !important;
    border: 1px solid {sec_btn_border} !important;
    color: {sec_btn_text} !important;
    -webkit-text-fill-color: {sec_btn_text} !important;
}}

button[kind="secondary"] *,
button[data-testid="stBaseButton-secondary"] *,
[data-testid="stButton"] button[kind="secondary"] *,
[data-testid="stButton"] button[data-testid="stBaseButton-secondary"] *,
[data-testid="stDownloadButton"] button *,
.stDownloadButton button * {{
    color: {sec_btn_text} !important;
    -webkit-text-fill-color: {sec_btn_text} !important;
    fill: {sec_btn_text} !important;
}}

button[kind="secondary"]:hover,
button[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stButton"] button[kind="secondary"]:hover,
[data-testid="stButton"] button[data-testid="stBaseButton-secondary"]:hover,
[data-testid="stDownloadButton"] button:hover,
.stDownloadButton button:hover {{
    background-color: {sec_btn_hover_bg} !important;
    border-color: {sec_btn_hover_border} !important;
    color: {sec_btn_hover_text} !important;
    -webkit-text-fill-color: {sec_btn_hover_text} !important;
}}

button[kind="secondary"]:hover *,
button[data-testid="stBaseButton-secondary"]:hover *,
[data-testid="stButton"] button[kind="secondary"]:hover *,
[data-testid="stButton"] button[data-testid="stBaseButton-secondary"]:hover *,
[data-testid="stDownloadButton"] button:hover *,
.stDownloadButton button:hover * {{
    color: {sec_btn_hover_text} !important;
    -webkit-text-fill-color: {sec_btn_hover_text} !important;
    fill: {sec_btn_hover_text} !important;
}}

/* Controles segmentados (categorías y plazos en sidebar) con alto contraste en Claro y Oscuro */
[data-testid="stSegmentedControl"],
[data-testid="stButtonGroup"],
[data-testid="stButtonGroup"] > div,
[data-baseweb="button-group"] {{
    background-color: transparent !important;
    border-radius: 999px;
}}

[data-testid="stButtonGroup"] button,
[data-testid="stSegmentedControl"] button,
button[kind="segmented_control"],
button[data-testid="stBaseButton-segmented_control"],
[data-testid="stButtonGroup"] button[aria-pressed="false"],
[data-testid="stButtonGroup"] button[aria-checked="false"] {{
    background-color: {seg_inactive_bg} !important;
    border: 1px solid {seg_inactive_border} !important;
    color: var(--qpa-text) !important;
    -webkit-text-fill-color: var(--qpa-text) !important;
    font-weight: 600 !important;
    transition: all 0.15s ease !important;
}}

section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button,
section[data-testid="stSidebar"] [data-testid="stSegmentedControl"] button,
section[data-testid="stSidebar"] button[kind="segmented_control"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-segmented_control"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-pressed="false"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-checked="false"] {{
    background-color: {seg_sidebar_inactive_bg} !important;
    border: 1px solid {seg_inactive_border} !important;
    color: var(--qpa-text) !important;
    -webkit-text-fill-color: var(--qpa-text) !important;
}}

[data-testid="stButtonGroup"] button *,
[data-testid="stSegmentedControl"] button *,
button[kind="segmented_control"] *,
button[data-testid="stBaseButton-segmented_control"] *,
[data-testid="stButtonGroup"] button[aria-pressed="false"] *,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button *,
section[data-testid="stSidebar"] [data-testid="stSegmentedControl"] button * {{
    color: var(--qpa-text) !important;
    -webkit-text-fill-color: var(--qpa-text) !important;
    fill: var(--qpa-text) !important;
}}

[data-testid="stButtonGroup"] button:hover,
button[kind="segmented_control"]:hover,
button[data-testid="stBaseButton-segmented_control"]:hover,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button:hover {{
    background-color: var(--qpa-accent-soft) !important;
    border-color: var(--qpa-accent) !important;
    color: var(--qpa-text) !important;
    -webkit-text-fill-color: var(--qpa-text) !important;
}}

[data-testid="stButtonGroup"] button[kind="segmented_controlActive"],
[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"],
[data-testid="stButtonGroup"] button[aria-pressed="true"],
[data-testid="stButtonGroup"] button[aria-checked="true"],
button[kind="segmented_controlActive"],
button[data-testid="stBaseButton-segmented_controlActive"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[kind="segmented_controlActive"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-pressed="true"],
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-checked="true"],
section[data-testid="stSidebar"] button[kind="segmented_controlActive"],
section[data-testid="stSidebar"] button[data-testid="stBaseButton-segmented_controlActive"] {{
    background-color: {seg_active_bg} !important;
    border: 1px solid {seg_active_border} !important;
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
}}

[data-testid="stButtonGroup"] button[kind="segmented_controlActive"] *,
[data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"] *,
[data-testid="stButtonGroup"] button[aria-pressed="true"] *,
[data-testid="stButtonGroup"] button[aria-checked="true"] *,
button[kind="segmented_controlActive"] *,
button[data-testid="stBaseButton-segmented_controlActive"] *,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[kind="segmented_controlActive"] *,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[data-testid="stBaseButton-segmented_controlActive"] *,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-pressed="true"] *,
section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button[aria-checked="true"] *,
section[data-testid="stSidebar"] button[kind="segmented_controlActive"] *,
section[data-testid="stSidebar"] button[data-testid="stBaseButton-segmented_controlActive"] * {{
    color: #FFFFFF !important;
    -webkit-text-fill-color: #FFFFFF !important;
    fill: #FFFFFF !important;
}}

/* Cápsula compacta sol/luna anclada a la esquina inferior izquierda del sidebar */
[data-testid="stSidebar"][aria-expanded="false"] .st-key-theme_dock {{
    display: none !important;
}}

section[data-testid="stSidebar"]:not([aria-expanded="false"]) .st-key-theme_dock,
[data-testid="stSidebar"][aria-expanded="true"] .st-key-theme_dock {{
    position: fixed !important;
    bottom: 16px !important;
    left: 16px !important;
    z-index: 999 !important;
    width: fit-content !important;
    background-color: {dock_bg} !important;
    border: 1px solid {dock_border} !important;
    border-radius: 999px !important;
    padding: 6px 14px !important;
    box-shadow: var(--qpa-shadow) !important;
}}

.st-key-theme_dock [data-testid="stHorizontalBlock"] {{
    display: flex !important;
    flex-direction: row !important;
    align-items: center !important;
    justify-content: center !important;
    gap: 10px !important;
    width: auto !important;
    flex-wrap: nowrap !important;
    margin: 0 !important;
    padding: 0 !important;
}}

.st-key-theme_dock [data-testid="stColumn"] {{
    width: auto !important;
    min-width: 0 !important;
    flex: 0 0 auto !important;
    margin: 0 !important;
    padding: 0 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
}}

.st-key-theme_dock [data-testid="stVerticalBlock"],
.st-key-theme_dock [data-testid="stElementContainer"],
.st-key-theme_dock .element-container,
.st-key-theme_dock [data-testid="stMarkdownContainer"],
.st-key-theme_dock p,
.st-key-theme_dock [data-testid="stCheckbox"],
.st-key-theme_dock label {{
    margin: 0 !important;
    padding: 0 !important;
    line-height: 1 !important;
    min-height: 0 !important;
    gap: 0 !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
}}

.st-key-theme_dock [data-testid="stColumn"]:nth-child(1) p,
.st-key-theme_dock [data-testid="stColumn"]:nth-child(1) span {{
    color: {sun_color} !important;
    opacity: {sun_opacity} !important;
    font-size: 1.15rem !important;
    transition: opacity 0.2s ease, color 0.2s ease !important;
}}

.st-key-theme_dock [data-testid="stColumn"]:nth-child(3) p,
.st-key-theme_dock [data-testid="stColumn"]:nth-child(3) span {{
    color: {moon_color} !important;
    opacity: {moon_opacity} !important;
    font-size: 1.15rem !important;
    transition: opacity 0.2s ease, color 0.2s ease !important;
}}

/* Colores invertidos aislados SOLO al switch de tema (.st-key-theme_dark_toggle) */
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:first-child,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:first-of-type,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:has(> div),
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] input:checked + div,
.st-key-theme_dark_toggle [data-baseweb="checkbox"] > div {{
    background-color: {switch_track_bg} !important;
    border: 1px solid transparent !important;
    transition: background-color 0.2s ease !important;
}}

.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div > div,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:first-child > div,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:first-of-type > div,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] > div:has(> div) > div,
.st-key-theme_dark_toggle label[data-baseweb="checkbox"] input:checked + div > div,
.st-key-theme_dark_toggle [data-baseweb="checkbox"] > div > div {{
    background-color: {switch_thumb_bg} !important;
    transition: transform 0.2s ease, background-color 0.2s ease !important;
}}

/* Inputs, number inputs, selectboxes, menús desplegables y radios adaptados al tema */
[data-testid="stTextInputRootElement"],
[data-testid="stNumberInputContainer"],
[data-baseweb="input"],
[data-baseweb="input"] > div,
[data-baseweb="base-input"],
[data-baseweb="select"] > div,
[data-baseweb="select"] > div > div,
[data-testid="stTextInput"] [data-baseweb="input"] > div,
[data-testid="stNumberInput"] [data-baseweb="input"] > div,
[data-testid="stSelectbox"] [data-baseweb="select"] > div {{
    background-color: var(--qpa-input-bg) !important;
    border-color: var(--qpa-border) !important;
    border-radius: 12px !important;
    color: var(--qpa-text) !important;
}}

[data-baseweb="input"] input,
[data-baseweb="base-input"] input,
[data-baseweb="select"] span,
[data-baseweb="select"] div,
[data-baseweb="select"] input,
[data-testid="stTextInput"] input,
[data-testid="stNumberInput"] input {{
    background-color: transparent !important;
    color: var(--qpa-text) !important;
    -webkit-text-fill-color: var(--qpa-text) !important;
    caret-color: var(--qpa-text) !important;
}}

[data-testid="stTextInput"] input::placeholder,
[data-testid="stNumberInput"] input::placeholder,
[data-baseweb="input"] input::placeholder {{
    color: var(--qpa-muted) !important;
    -webkit-text-fill-color: var(--qpa-muted) !important;
    opacity: 1 !important;
}}

[data-testid="stNumberInput"] button {{
    background-color: var(--qpa-surface) !important;
    border-color: var(--qpa-border) !important;
    color: var(--qpa-text) !important;
}}

[data-testid="stNumberInput"] button svg,
[data-baseweb="select"] svg {{
    fill: var(--qpa-muted) !important;
    color: var(--qpa-muted) !important;
}}

/* Menú desplegable de stSelectbox */
[data-baseweb="popover"],
[data-baseweb="popover"] > div,
[data-baseweb="menu"],
ul[role="listbox"] {{
    background-color: var(--qpa-surface) !important;
    border: 1px solid var(--qpa-border) !important;
    border-radius: 12px !important;
    color: var(--qpa-text) !important;
}}

ul[role="listbox"] li[role="option"],
[data-baseweb="menu"] li[role="option"] {{
    background-color: var(--qpa-surface) !important;
    color: var(--qpa-text) !important;
}}

ul[role="listbox"] li[role="option"]:hover,
ul[role="listbox"] li[role="option"][aria-selected="true"],
[data-baseweb="menu"] li[role="option"]:hover,
[data-baseweb="menu"] li[role="option"][aria-selected="true"] {{
    background-color: var(--qpa-accent-soft) !important;
    color: var(--qpa-text) !important;
}}

/* Íconos de ayuda (?) */
[data-testid="stTooltipIcon"] svg,
[data-testid="stTooltipHoverTarget"] svg {{
    color: {tooltip_color} !important;
    fill: {tooltip_color} !important;
    stroke: {tooltip_color} !important;
}}

{dark_delta_css}

/* Tablas HTML temáticas (100% adaptadas a Claro y Oscuro) */
.qpa-table-wrap {{
    width: 100%;
    overflow-x: auto;
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-radius: 16px;
    box-shadow: var(--qpa-shadow);
    margin-bottom: 0.75rem;
}}

.qpa-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.88rem;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-table thead th {{
    background-color: var(--qpa-surface-alt);
    color: var(--qpa-muted);
    font-weight: 600;
    text-align: left;
    padding: 0.75rem 1rem;
    border-bottom: 1px solid var(--qpa-border);
    white-space: nowrap;
}}

.qpa-table tbody td {{
    color: var(--qpa-text);
    padding: 0.72rem 1rem;
    border-bottom: 1px solid var(--qpa-border);
    white-space: nowrap;
}}

.qpa-table tbody tr:last-child td {{
    border-bottom: none;
}}

.qpa-table tbody tr:hover td {{
    background-color: var(--qpa-accent-soft);
}}

.qpa-table-empty {{
    text-align: center;
    color: var(--qpa-muted);
    padding: 1.35rem 1rem;
    font-size: 0.88rem;
}}

.qpa-table tbody td.qpa-table-cell-wrap {{
    white-space: normal;
    min-width: 215px;
    line-height: 1.45;
    color: var(--qpa-text-secondary);
}}

/* Radio buttons */
[data-testid="stRadio"] label,
[data-testid="stRadio"] p,
[data-testid="stRadio"] span {{
    color: var(--qpa-text) !important;
}}

/* Acordeones Modo Pro y gestión de cartera */
[data-testid="stExpander"],
[data-testid="stExpander"] details,
[data-testid="stExpanderDetails"] {{
    background-color: var(--qpa-surface) !important;
    border-color: var(--qpa-border) !important;
    color: var(--qpa-text) !important;
}}

/* Formularios, cargador de archivos y pestañas adaptados a Claro y Oscuro */
[data-testid="stForm"] {{
    background-color: var(--qpa-surface) !important;
    border: 1px solid var(--qpa-border) !important;
    border-radius: 16px !important;
    padding: 1.1rem 1.25rem !important;
}}

[data-testid="stFileUploader"] section,
[data-testid="stFileUploaderDropzone"] {{
    background-color: var(--qpa-surface-alt) !important;
    border: 1px dashed var(--qpa-border) !important;
    border-radius: 14px !important;
    color: var(--qpa-text) !important;
}}

[data-testid="stFileUploaderDropzone"] span,
[data-testid="stFileUploaderDropzone"] small,
[data-testid="stFileUploaderDropzone"] div,
[data-testid="stFileUploader"] label,
[data-testid="stFileUploaderFileName"] {{
    color: var(--qpa-text) !important;
}}

[data-testid="stFileUploaderDropzone"] small {{
    color: var(--qpa-muted) !important;
}}

[data-testid="stFileUploaderDropzone"] svg,
[data-testid="stFileUploader"] svg {{
    fill: var(--qpa-muted) !important;
    color: var(--qpa-muted) !important;
}}

[data-testid="stFileUploaderDropzone"] button {{
    background-color: {sec_btn_bg} !important;
    border: 1px solid {sec_btn_border} !important;
    border-radius: 999px !important;
    color: {sec_btn_text} !important;
    -webkit-text-fill-color: {sec_btn_text} !important;
    font-weight: 600 !important;
}}

[data-testid="stTabs"] [data-baseweb="tab-list"] {{
    gap: 0.45rem;
    border-bottom: 1px solid var(--qpa-border) !important;
    background-color: transparent !important;
}}

[data-testid="stTabs"] button[role="tab"] {{
    background-color: transparent !important;
    color: var(--qpa-muted) !important;
    font-weight: 600 !important;
}}

[data-testid="stTabs"] button[role="tab"][aria-selected="true"] {{
    color: var(--qpa-accent) !important;
}}

[data-testid="stTabs"] button[role="tab"] p {{
    color: inherit !important;
}}

[data-testid="stExpander"] {{
    border: 1px solid var(--qpa-border) !important;
    border-radius: 16px !important;
    box-shadow: var(--qpa-shadow);
    overflow: hidden;
}}

[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary span,
[data-testid="stExpander"] summary p {{
    background-color: var(--qpa-surface) !important;
    color: var(--qpa-text) !important;
    font-weight: 600;
}}

[data-testid="stExpander"] summary svg {{
    fill: var(--qpa-text) !important;
    color: var(--qpa-text) !important;
}}

/* Alertas nativas de Streamlit (st.info, st.success, st.warning, st.error) con alto contraste en Claro y Oscuro */
[data-testid="stAlert"] [data-testid="stAlertContainer"],
[data-testid="stAlert"] [data-testid="stNotification"],
[data-testid="stAlert"] > div[role="alert"] {{
    background-color: {alert_info_bg} !important;
    border: 1px solid {alert_info_border} !important;
    border-left: 4px solid {alert_info_accent} !important;
    border-radius: 14px !important;
    color: {alert_info_text} !important;
    box-shadow: var(--qpa-shadow) !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"] p,
[data-testid="stAlert"] [data-testid="stAlertContainer"] li,
[data-testid="stAlert"] [data-testid="stAlertContainer"] span,
[data-testid="stAlert"] [data-testid="stAlertContainer"] div,
[data-testid="stAlert"] [data-testid="stNotification"] p,
[data-testid="stAlert"] [data-testid="stNotification"] span {{
    color: inherit !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"] svg,
[data-testid="stAlert"] [data-testid="stNotification"] svg {{
    fill: currentColor !important;
    color: inherit !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]),
[data-testid="stAlert"] [data-testid="stAlertContainer"].stAlertContentInfo,
[data-testid="stAlert"] [data-testid="stAlertContentInfo"] {{
    background-color: {alert_info_bg} !important;
    border-color: {alert_info_border} !important;
    border-left-color: {alert_info_accent} !important;
    color: {alert_info_text} !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContentSuccess"]),
[data-testid="stAlert"] [data-testid="stAlertContainer"].stAlertContentSuccess,
[data-testid="stAlert"] [data-testid="stAlertContentSuccess"] {{
    background-color: {alert_success_bg} !important;
    border-color: {alert_success_border} !important;
    border-left-color: {alert_success_accent} !important;
    color: {alert_success_text} !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContentWarning"]),
[data-testid="stAlert"] [data-testid="stAlertContainer"].stAlertContentWarning,
[data-testid="stAlert"] [data-testid="stAlertContentWarning"] {{
    background-color: {alert_warning_bg} !important;
    border-color: {alert_warning_border} !important;
    border-left-color: {alert_warning_accent} !important;
    color: {alert_warning_text} !important;
}}

[data-testid="stAlert"] [data-testid="stAlertContainer"]:has([data-testid="stAlertContentError"]),
[data-testid="stAlert"] [data-testid="stAlertContainer"].stAlertContentError,
[data-testid="stAlert"] [data-testid="stAlertContentError"] {{
    background-color: {alert_error_bg} !important;
    border-color: {alert_error_border} !important;
    border-left-color: {alert_error_accent} !important;
    color: {alert_error_text} !important;
}}

/* Avisos transitorios st.toast adaptados a Claro y Oscuro */
[data-testid="stToast"] {{
    background-color: {toast_bg} !important;
    border: 1px solid {toast_border} !important;
    border-radius: 14px !important;
    color: var(--qpa-text) !important;
    box-shadow: var(--qpa-shadow) !important;
}}

[data-testid="stToast"] p,
[data-testid="stToast"] span,
[data-testid="stToast"] div {{
    color: var(--qpa-text) !important;
}}

[data-testid="stToast"] svg {{
    fill: var(--qpa-accent) !important;
    color: var(--qpa-accent) !important;
}}

/* Tablas / DataFrames */
[data-testid="stDataFrame"] {{
    border-radius: 16px;
    border: 1px solid var(--qpa-border);
    overflow: hidden;
    background-color: var(--qpa-surface);
}}

/* Separadores sutiles */
hr {{
    border-color: var(--qpa-border) !important;
    margin: 1.6rem 0 !important;
}}

/* Componentes estructurales reutilizables */
.qpa-header-wrap {{
    padding: 0.25rem 0 1rem 0;
    margin-bottom: 1.25rem;
}}

.qpa-kicker {{
    font-size: 0.78rem;
    color: var(--qpa-accent);
    font-weight: 600;
    letter-spacing: 0.02em;
    margin-bottom: 0.2rem;
}}

.qpa-title {{
    margin: 0 0 0.35rem 0;
    font-size: 1.85rem;
    font-weight: 700;
    color: var(--qpa-text);
    letter-spacing: -0.025em;
}}

.qpa-subtitle {{
    font-size: 0.95rem;
    color: var(--qpa-muted);
    margin: 0;
    line-height: 1.5;
}}

.qpa-card {{
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-radius: 16px;
    padding: 1.3rem 1.45rem;
    box-shadow: var(--qpa-shadow);
    margin-bottom: 1rem;
}}

.qpa-card-compact {{
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-radius: 16px;
    padding: 1.05rem 1.2rem;
    box-shadow: var(--qpa-shadow);
    margin-bottom: 0.5rem;
}}

.qpa-card-label {{
    font-size: 0.82rem;
    color: var(--qpa-muted);
    font-weight: 600;
    margin-bottom: 0.3rem;
}}

.qpa-card-value {{
    font-size: 1.35rem;
    font-weight: 700;
    color: var(--qpa-text);
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-card-meta {{
    font-size: 0.82rem;
    color: var(--qpa-muted);
    margin-top: 0.3rem;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-pill-tag {{
    display: inline-block;
    padding: 0.18rem 0.65rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    background-color: var(--qpa-accent-soft);
    color: var(--qpa-accent);
    margin-bottom: 0.45rem;
}}

.qpa-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.28rem 0.8rem;
    border-radius: 999px;
    font-size: 0.80rem;
    font-weight: 600;
    margin-bottom: 0.75rem;
}}

.qpa-status-dot {{
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
}}

.qpa-inset-box {{
    margin-top: 1rem;
    padding: 0.9rem 1.05rem;
    background-color: var(--qpa-surface-alt);
    border-radius: 12px;
    border: 1px solid var(--qpa-border);
}}

.qpa-section-label {{
    font-size: 1.02rem;
    font-weight: 700;
    color: var(--qpa-text);
    letter-spacing: -0.01em;
    margin: 0.35rem 0 0.85rem 0;
}}

/* Hero banner editorial de Mercado con fondo bursátil abstracto desenfocado */
.qpa-market-hero {{
    position: relative;
    overflow: hidden;
    border-radius: 20px;
    min-height: 186px;
    padding: 1.75rem 2rem;
    margin-bottom: 0.95rem;
    border: 1px solid {hero_border};
    box-shadow: var(--qpa-shadow);
    display: flex;
    flex-direction: column;
    justify-content: center;
    background-color: var(--qpa-surface);
}}

.qpa-market-hero-bg {{
    position: absolute;
    inset: -12px;
    z-index: 0;
    pointer-events: none;
    filter: blur(2.6px);
    opacity: 0.85;
}}

.qpa-market-hero-bg svg {{
    width: 100%;
    height: 100%;
    display: block;
}}

.qpa-market-hero-bg-photo {{
    background-size: cover;
    background-position: center 42%;
    background-repeat: no-repeat;
    filter: blur(3.5px) saturate(1.06);
    transform: scale(1.04);
    opacity: 0.94;
}}

.qpa-market-hero-overlay {{
    position: absolute;
    inset: 0;
    z-index: 1;
    pointer-events: none;
    background: {hero_overlay};
    backdrop-filter: blur(2px);
    -webkit-backdrop-filter: blur(2px);
}}

.qpa-market-hero-overlay-photo {{
    background: {hero_photo_overlay};
    backdrop-filter: blur(2.5px);
    -webkit-backdrop-filter: blur(2.5px);
}}

.qpa-market-hero-credit {{
    position: absolute;
    right: 14px;
    bottom: 10px;
    z-index: 3;
    font-size: 0.71rem;
    font-weight: 500;
    color: var(--qpa-muted) !important;
    background-color: {hero_badge_bg};
    border: 1px solid {hero_badge_border};
    border-radius: 999px;
    padding: 0.14rem 0.58rem;
    text-decoration: none !important;
    transition: color 0.15s ease, border-color 0.15s ease;
}}

.qpa-market-hero-credit:hover {{
    color: var(--qpa-text) !important;
    border-color: var(--qpa-accent);
}}

.qpa-market-hero-content {{
    position: relative;
    z-index: 2;
    max-width: 780px;
}}

.qpa-market-hero-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.24rem 0.72rem;
    border-radius: 999px;
    background-color: {hero_badge_bg};
    border: 1px solid {hero_badge_border};
    color: var(--qpa-text-secondary);
    font-size: 0.78rem;
    font-weight: 600;
    margin-bottom: 0.75rem;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-market-hero-title {{
    margin: 0 0 0.4rem 0;
    font-size: 2.1rem;
    font-weight: 800;
    line-height: 1.12;
    letter-spacing: -0.03em;
    color: var(--qpa-text);
}}

.qpa-market-hero-subtitle {{
    margin: 0;
    font-size: 0.98rem;
    line-height: 1.5;
    color: var(--qpa-text-secondary);
}}

/* Doble cinta estilo bolsa de valores (Ticker Marquee) en sentidos opuestos */
@keyframes qpa-marquee-scroll {{
    0% {{
        transform: translate3d(0, 0, 0);
    }}
    100% {{
        transform: translate3d(-50%, 0, 0);
    }}
}}

@keyframes qpa-marquee-scroll-reverse {{
    0% {{
        transform: translate3d(-50%, 0, 0);
    }}
    100% {{
        transform: translate3d(0, 0, 0);
    }}
}}

.qpa-marquee-viewport {{
    width: 100%;
    max-width: 100%;
    overflow: hidden;
    position: relative;
    background-color: var(--qpa-surface);
    border: 1px solid var(--qpa-border);
    border-radius: 16px;
    box-shadow: var(--qpa-shadow);
    padding: 0.56rem 0;
    margin: 0.25rem 0 1.2rem 0;
    -webkit-mask-image: linear-gradient(to right, transparent 0%, black 2.5%, black 97.5%, transparent 100%);
    mask-image: linear-gradient(to right, transparent 0%, black 2.5%, black 97.5%, transparent 100%);
}}

.qpa-marquee-row {{
    width: 100%;
    overflow: hidden;
}}

.qpa-marquee-row + .qpa-marquee-row {{
    border-top: 1px solid var(--qpa-border);
    margin-top: 0.44rem;
    padding-top: 0.44rem;
}}

.qpa-marquee-track {{
    display: flex;
    flex-direction: row;
    align-items: center;
    width: max-content;
    will-change: transform;
    animation: qpa-marquee-scroll 68s linear infinite;
}}

.qpa-marquee-track-reverse {{
    display: flex;
    flex-direction: row;
    align-items: center;
    width: max-content;
    will-change: transform;
    animation: qpa-marquee-scroll-reverse 72s linear infinite;
}}

.qpa-marquee-viewport:hover .qpa-marquee-track,
.qpa-marquee-viewport:hover .qpa-marquee-track-reverse,
.qpa-marquee-viewport:focus-within .qpa-marquee-track,
.qpa-marquee-viewport:focus-within .qpa-marquee-track-reverse {{
    animation-play-state: paused;
}}

.qpa-marquee-item {{
    display: inline-flex;
    align-items: center;
    gap: 0.48rem;
    padding: 0.14rem 1.05rem;
    border-right: 1px solid var(--qpa-border);
    white-space: nowrap;
    font-size: 0.84rem;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-marquee-symbol {{
    font-weight: 700;
    color: var(--qpa-text);
    letter-spacing: -0.01em;
}}

.qpa-marquee-price {{
    font-weight: 500;
    color: var(--qpa-text-secondary);
}}

.qpa-delta-pill {{
    display: inline-flex;
    align-items: center;
    padding: 0.12rem 0.48rem;
    border-radius: 999px;
    font-size: 0.77rem;
    font-weight: 600;
    line-height: 1.25;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}}

.qpa-delta-up {{
    background-color: var(--qpa-green-soft);
    color: var(--qpa-green);
}}

.qpa-delta-down {{
    background-color: var(--qpa-red-soft);
    color: var(--qpa-red);
}}

.qpa-delta-flat {{
    background-color: var(--qpa-surface-alt);
    color: var(--qpa-muted);
}}
</style>
"""


def inject_app_styles(theme_mode: str | None = None) -> None:
    """Inyecta la hoja de estilos fintech global adaptada al tema Claro u Oscuro."""
    mode = normalize_theme_mode(theme_mode if theme_mode is not None else get_active_theme_mode())
    st.markdown(_build_theme_css(mode), unsafe_allow_html=True)


def inject_terminal_styles(theme_mode: str | None = None) -> None:
    """Alias retrocompatible de `inject_app_styles`."""
    inject_app_styles(theme_mode)


def render_view_header(
    title: str,
    subtitle: str,
    kicker: str | None = None,
) -> None:
    """Renderiza un encabezado limpio y amigable para las vistas principales."""
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    kicker_html = (
        f'<div class="qpa-kicker">{html.escape(kicker)}</div>'
        if kicker and kicker.strip()
        else ""
    )
    markup = (
        '<div class="qpa-header-wrap">'
        f"{kicker_html}"
        f'<h1 class="qpa-title">{safe_title}</h1>'
        f'<p class="qpa-subtitle">{safe_subtitle}</p>'
        "</div>"
    )
    st.markdown(markup, unsafe_allow_html=True)


def format_delta_pill_html(delta_text: str) -> str:
    """Envuelve un texto de variación (ej. `'+1.24%'`, `'-0.58%'`, `'—'`) en pastilla semántica."""
    cleaned = delta_text.strip()
    safe_txt = html.escape(cleaned if cleaned else "—")
    if cleaned.startswith("+") and cleaned not in {"+0.00%", "+0.0%"}:
        cls = "qpa-delta-up"
    elif cleaned.startswith("-") and cleaned not in {"-0.00%", "-0.0%"}:
        cls = "qpa-delta-down"
    else:
        cls = "qpa-delta-flat"
    return f'<span class="qpa-delta-pill {cls}">{safe_txt}</span>'


def render_themed_table(
    df: pd.DataFrame,
    empty_message: str = "Sin registros disponibles.",
    delta_columns: Sequence[str] = (),
    wrap_columns: Sequence[str] = (),
) -> None:
    """Renderiza una tabla HTML limpia y responsiva 100% adaptada al tema Claro y Oscuro."""
    col_names = [str(col) for col in df.columns]
    delta_set = set(delta_columns)
    wrap_set = set(wrap_columns)
    headers_html = "".join(f"<th>{html.escape(col)}</th>" for col in col_names)
    if df.empty:
        colspan = max(1, len(col_names))
        body_html = (
            f'<tr><td colspan="{colspan}" class="qpa-table-empty">'
            f"{html.escape(empty_message)}"
            "</td></tr>"
        )
    else:
        rows_html: list[str] = []
        for row in df.itertuples(index=False, name=None):
            row_cells: list[str] = []
            for col_name, val in zip(col_names, row):
                raw_txt = "—" if pd.isna(val) else str(val)
                if col_name in delta_set:
                    row_cells.append(f"<td>{format_delta_pill_html(raw_txt)}</td>")
                elif col_name in wrap_set:
                    row_cells.append(f'<td class="qpa-table-cell-wrap">{html.escape(raw_txt)}</td>')
                else:
                    row_cells.append(f"<td>{html.escape(raw_txt)}</td>")
            rows_html.append(f"<tr>{''.join(row_cells)}</tr>")
        body_html = "".join(rows_html)

    table_html = (
        '<div class="qpa-table-wrap">'
        '<table class="qpa-table">'
        f"<thead><tr>{headers_html}</tr></thead>"
        f"<tbody>{body_html}</tbody>"
        "</table>"
        "</div>"
    )
    st.markdown(table_html, unsafe_allow_html=True)
