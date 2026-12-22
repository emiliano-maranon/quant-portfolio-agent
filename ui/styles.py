"""
Sistema visual centralizado — Estética sobria tipo terminal financiera (`ui/styles.py`).

Reglas de diseño:
    - Paleta oscura mate: fondo primario `#0E1117`, tarjetas `#161B22`,
      borde sutil `1px solid rgba(255, 255, 255, 0.08)`, sin gradientes neón ni sombras pesadas.
    - Verde y rojo reservados estrictamente para variaciones numéricas y semáforo de riesgo.
    - Alineación numérica estricta mediante `font-variant-numeric: tabular-nums`.
    - Cero cálculos financieros o lógica de negocio.
"""

from __future__ import annotations

import html
import streamlit as st

from engine.verdict import TrafficLight

PALETTE: dict[str, str] = {
    "bg_primary": "#0E1117",
    "bg_card": "#161B22",
    "bg_inset": "#0D1117",
    "border_subtle": "rgba(255, 255, 255, 0.08)",
    "grid_subtle": "rgba(255, 255, 255, 0.06)",
    "text_primary": "#E6EDF3",
    "text_secondary": "#C9D1D9",
    "text_muted": "#8B949E",
    "accent_neutral": "#58A6FF",
    "accent_band_outer": "rgba(88, 166, 255, 0.14)",
    "accent_band_inner": "rgba(88, 166, 255, 0.26)",
    "positive": "#2EA043",
    "positive_text": "#3FB950",
    "warning": "#D29922",
    "warning_text": "#E3B341",
    "negative": "#F85149",
    "negative_text": "#FF7B72",
}

TRAFFIC_LIGHT_STYLES: dict[TrafficLight, dict[str, str]] = {
    "GREEN": {
        "badge_bg": "rgba(46, 160, 67, 0.14)",
        "badge_text": "#3FB950",
        "border": "#2EA043",
        "dot": "#3FB950",
    },
    "YELLOW": {
        "badge_bg": "rgba(210, 153, 34, 0.14)",
        "badge_text": "#E3B341",
        "border": "#D29922",
        "dot": "#E3B341",
    },
    "RED": {
        "badge_bg": "rgba(248, 81, 73, 0.14)",
        "badge_text": "#FF7B72",
        "border": "#F85149",
        "dot": "#FF7B72",
    },
}

_TERMINAL_CSS = """
<style>
:root {
    --qpa-bg: #0E1117;
    --qpa-card: #161B22;
    --qpa-inset: #0D1117;
    --qpa-border: rgba(255, 255, 255, 0.08);
    --qpa-text: #E6EDF3;
    --qpa-text-secondary: #C9D1D9;
    --qpa-muted: #8B949E;
    --qpa-accent: #58A6FF;
    --qpa-green: #3FB950;
    --qpa-amber: #E3B341;
    --qpa-red: #FF7B72;
}

/* Base y barra lateral mate sin sombras ni degradados */
.stApp {
    background-color: var(--qpa-bg);
    color: var(--qpa-text);
}

section[data-testid="stSidebar"] {
    background-color: var(--qpa-card);
    border-right: 1px solid var(--qpa-border);
}

/* Alineación numérica tabular estricta en métricas, tablas e inputs */
.tabular-nums,
[data-testid="stMetricValue"],
[data-testid="stMetricDelta"],
[data-testid="stDataFrame"],
[data-testid="stTable"],
table, th, td,
input[type="number"] {
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}

/* Tarjetas de métricas nativas */
[data-testid="stMetric"] {
    background-color: var(--qpa-card);
    border: 1px solid var(--qpa-border);
    border-radius: 6px;
    padding: 0.85rem 1rem;
    box-shadow: none;
}

[data-testid="stMetricLabel"] {
    color: var(--qpa-muted);
    font-size: 0.80rem;
    font-weight: 500;
}

[data-testid="stMetricValue"] {
    color: var(--qpa-text);
    font-size: 1.45rem;
    font-weight: 600;
    letter-spacing: -0.01em;
}

/* Acordeones Modo Pro y contenedores con borde */
[data-testid="stExpander"] {
    background-color: var(--qpa-card);
    border: 1px solid var(--qpa-border);
    border-radius: 6px;
    box-shadow: none;
}

/* Separadores discretos */
hr {
    border-color: var(--qpa-border) !important;
    margin: 1.25rem 0 !important;
}

/* Componentes estructurales reutilizables */
.qpa-header-wrap {
    padding: 0.15rem 0 0.85rem 0;
    border-bottom: 1px solid var(--qpa-border);
    margin-bottom: 1.1rem;
}

.qpa-kicker {
    font-size: 0.74rem;
    color: var(--qpa-muted);
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
}

.qpa-title {
    margin: 0.2rem 0 0.25rem 0;
    font-size: 1.65rem;
    font-weight: 600;
    color: var(--qpa-text);
    letter-spacing: -0.01em;
}

.qpa-subtitle {
    font-size: 0.88rem;
    color: var(--qpa-muted);
    margin: 0;
}

.qpa-card {
    background-color: var(--qpa-card);
    border: 1px solid var(--qpa-border);
    border-radius: 6px;
    padding: 1.1rem 1.25rem;
    box-shadow: none;
    margin-bottom: 0.85rem;
}

.qpa-card-compact {
    background-color: var(--qpa-card);
    border: 1px solid var(--qpa-border);
    border-radius: 6px;
    padding: 0.85rem 1rem;
    box-shadow: none;
}

.qpa-card-label {
    font-size: 0.76rem;
    color: var(--qpa-muted);
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    margin-bottom: 0.35rem;
}

.qpa-card-value {
    font-size: 1.3rem;
    font-weight: 600;
    color: var(--qpa-text);
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}

.qpa-card-meta {
    font-size: 0.78rem;
    color: var(--qpa-muted);
    margin-top: 0.25rem;
    font-variant-numeric: tabular-nums;
    font-feature-settings: "tnum" 1;
}

.qpa-badge {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.22rem 0.65rem;
    border-radius: 4px;
    font-size: 0.78rem;
    font-weight: 600;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    margin-bottom: 0.65rem;
}

.qpa-status-dot {
    display: inline-block;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex-shrink: 0;
}

.qpa-inset-box {
    margin-top: 0.85rem;
    padding: 0.75rem 0.95rem;
    background-color: var(--qpa-inset);
    border-radius: 4px;
    border: 1px solid var(--qpa-border);
}

.qpa-section-label {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--qpa-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin: 0.5rem 0 0.65rem 0;
}
</style>
"""


def inject_terminal_styles() -> None:
    """Inyecta la hoja de estilos global tipo terminal financiera en la vista activa."""
    st.markdown(_TERMINAL_CSS, unsafe_allow_html=True)


def render_view_header(kicker: str, title: str, subtitle: str) -> None:
    """Renderiza un encabezado técnico uniforme y sobrio para las vistas de la aplicación."""
    safe_kicker = html.escape(kicker)
    safe_title = html.escape(title)
    safe_subtitle = html.escape(subtitle)
    st.markdown(
        f"""
        <div class="qpa-header-wrap">
            <div class="qpa-kicker">{safe_kicker}</div>
            <h1 class="qpa-title">{safe_title}</h1>
            <p class="qpa-subtitle">{safe_subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
