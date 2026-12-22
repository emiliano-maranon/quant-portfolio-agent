"""
Capa 1 de Revelación Progresiva: Tarjeta ejecutiva de riesgo (`ui/summary_card.py`).

Regla arquitectónica:
    Módulo 100% presentacional. No ejecuta fórmulas estadísticas ni financieras;
    únicamente formatea y presenta `VerdictReport` y metadatos del activo en lenguaje cercano.
"""

from __future__ import annotations

import html
import streamlit as st

from data.market_data import AssetMarketData
from engine.verdict import VerdictReport
from ui.styles import get_active_theme_mode, get_traffic_light_styles


def format_money(amount: float, currency: str = "USD") -> str:
    """Formatea importes monetarios con separador de miles y código de divisa."""
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f} {currency}"


def render_asset_header(asset: AssetMarketData, investment_amount: float) -> None:
    """Renderiza el encabezado limpio y amigable del instrumento seleccionado."""
    safe_name = html.escape(asset.short_name)
    safe_ticker = html.escape(asset.ticker)
    safe_curr = html.escape(asset.currency)
    date_span = f"{asset.start_date.strftime('%Y-%m-%d')} – {asset.end_date.strftime('%Y-%m-%d')}"

    markup = (
        '<div class="qpa-header-wrap">'
        f'<h1 class="qpa-title">{safe_name} '
        f'<span style="color: var(--qpa-muted); font-weight: 500;">({safe_ticker})</span>'
        "</h1>"
        '<div class="qpa-subtitle tabular-nums">'
        f'Último precio: <strong style="color: var(--qpa-text);">${asset.last_price:,.2f} {safe_curr}</strong>'
        f' &nbsp;•&nbsp; Monto simulado: <strong style="color: var(--qpa-text);">{format_money(investment_amount, asset.currency)}</strong>'
        f' &nbsp;•&nbsp; Historial analizado: <strong style="color: var(--qpa-text);">{asset.n_observations:,} días</strong> ({date_span})'
        "</div>"
        "</div>"
    )
    st.markdown(markup, unsafe_allow_html=True)


def render_summary_card(
    verdict: VerdictReport,
    currency: str,
    confidence_level: float,
) -> None:
    """
    Renderiza la Capa 1 con el semáforo de riesgo (sin emojis) y la traducción
    clara del riesgo diario a montos en dinero fáciles de entender.
    """
    traffic_styles = get_traffic_light_styles(get_active_theme_mode())
    style = traffic_styles[verdict.status]
    safe_label = html.escape(verdict.status_label_es)
    safe_headline = html.escape(verdict.headline_es)
    safe_explanation = html.escape(verdict.plain_explanation_es)
    safe_disclaimer = html.escape(verdict.scope_disclaimer_es)

    one_in_days = max(1, round(1.0 / max(1e-6, 1.0 - confidence_level)))

    alerts_html = ""
    if verdict.risk_alerts_es:
        items = "".join(
            f"<li style='margin-bottom: 0.25rem;'>{html.escape(a)}</li>"
            for a in verdict.risk_alerts_es
        )
        alerts_html = (
            '<div class="qpa-inset-box">'
            '<div style="font-size: 0.80rem; font-weight: 700; color: var(--qpa-muted); margin-bottom: 0.35rem;">'
            "Qué debes tomar en cuenta"
            "</div>"
            '<ul class="tabular-nums" style="margin: 0; padding-left: 1.15rem; font-size: 0.90rem; color: var(--qpa-text-secondary); line-height: 1.55;">'
            f"{items}"
            "</ul>"
            "</div>"
        )

    card_html = (
        f'<div class="qpa-card" style="border-left: 4px solid {style["border"]};">'
        f'<div class="qpa-badge" style="background: {style["badge_bg"]}; color: {style["badge_text"]};">'
        f'<span class="qpa-status-dot" style="background-color: {style["dot"]};"></span>'
        f"<span>{safe_label}</span>"
        "</div>"
        f'<div class="tabular-nums" style="font-size: 1.15rem; font-weight: 700; color: var(--qpa-text); margin-bottom: 0.45rem;">{safe_headline}</div>'
        f'<div class="tabular-nums" style="font-size: 0.94rem; line-height: 1.6; color: var(--qpa-text-secondary);">{safe_explanation}</div>'
        f"{alerts_html}"
        "</div>"
    )
    st.markdown(card_html, unsafe_allow_html=True)

    col_bad, col_ext = st.columns(2)
    with col_bad:
        st.metric(
            label="Pérdida estimada en un mal día",
            value=f"-${verdict.bad_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.bad_day_loss_pct * 100:.2f}% (aprox. 1 de cada {one_in_days} días)",
            delta_color="normal",
            help=(
                f"Caída estimada en una mala jornada (ocurre aproximadamente 1 de cada {one_in_days} días hábiles), "
                "calculada sobre el monto que elegiste invertir."
            ),
        )
    with col_ext:
        st.metric(
            label="En un escenario muy malo",
            value=f"-${verdict.extreme_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.extreme_day_loss_pct * 100:.2f}% promedio en caídas fuertes",
            delta_color="normal",
            help=(
                "Pérdida diaria promedio cuando ocurre una caída todavía más fuerte que la de un mal día habitual."
            ),
        )

    st.caption(f":material/info: {safe_disclaimer}")
