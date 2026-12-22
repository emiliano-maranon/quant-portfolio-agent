"""
Capa 1 de Revelación Progresiva: Tarjeta ejecutiva de riesgo (`ui/summary_card.py`).

Regla arquitectónica:
    Módulo 100% presentacional. No ejecuta fórmulas estadísticas ni financieras;
    únicamente formatea y presenta `VerdictReport` y metadatos del activo con estética sobria.
"""

from __future__ import annotations

import html
import streamlit as st

from data.market_data import AssetMarketData
from engine.verdict import VerdictReport
from ui.styles import TRAFFIC_LIGHT_STYLES


def format_money(amount: float, currency: str = "USD") -> str:
    """Formatea importes monetarios con separador de miles y código de divisa."""
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f} {currency}"


def render_asset_header(asset: AssetMarketData, investment_amount: float) -> None:
    """Renderiza el encabezado técnico del instrumento seleccionado con números tabulares."""
    safe_name = html.escape(asset.short_name)
    safe_ticker = html.escape(asset.ticker)
    safe_curr = html.escape(asset.currency)
    date_span = f"{asset.start_date.strftime('%Y-%m-%d')} – {asset.end_date.strftime('%Y-%m-%d')}"

    st.markdown(
        f"""
        <div class="qpa-header-wrap">
            <div class="qpa-kicker">ANALIZADOR CUANTITATIVO DE RIESGO • v0.2</div>
            <h1 class="qpa-title">
                {safe_name} <span style="color: var(--qpa-muted); font-weight: 500;">({safe_ticker})</span>
            </h1>
            <div class="qpa-subtitle tabular-nums">
                Último cierre ajustado: <strong style="color: var(--qpa-text);">${asset.last_price:,.2f} {safe_curr}</strong>
                &nbsp;•&nbsp; Capital simulado: <strong style="color: var(--qpa-text);">{format_money(investment_amount, asset.currency)}</strong>
                &nbsp;•&nbsp; Muestra histórica: <strong style="color: var(--qpa-text);">{asset.n_observations:,} sesiones</strong> ({date_span})
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_summary_card(
    verdict: VerdictReport,
    currency: str,
    confidence_level: float,
) -> None:
    """
    Renderiza la Capa 1 con el semáforo de riesgo sobrio (sin emojis) y la traducción
    directa del riesgo de cola diario a unidades monetarias.
    """
    style = TRAFFIC_LIGHT_STYLES[verdict.status]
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
        alerts_html = f"""
        <div class="qpa-inset-box">
            <div style="font-size: 0.78rem; font-weight: 600; color: var(--qpa-muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 0.35rem;">
                Observaciones de riesgo
            </div>
            <ul class="tabular-nums" style="margin: 0; padding-left: 1.15rem; font-size: 0.88rem; color: var(--qpa-text-secondary); line-height: 1.5;">
                {items}
            </ul>
        </div>
        """

    st.markdown(
        f"""
        <div class="qpa-card" style="border-left: 4px solid {style['border']};">
            <div class="qpa-badge" style="background: {style['badge_bg']}; color: {style['badge_text']};">
                <span class="qpa-status-dot" style="background-color: {style['dot']};"></span>
                <span>{safe_label}</span>
            </div>
            <div class="tabular-nums" style="font-size: 1.12rem; font-weight: 600; color: var(--qpa-text); margin-bottom: 0.4rem;">
                {safe_headline}
            </div>
            <div class="tabular-nums" style="font-size: 0.92rem; line-height: 1.55; color: var(--qpa-text-secondary);">
                {safe_explanation}
            </div>
            {alerts_html}
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_bad, col_ext = st.columns(2)
    with col_bad:
        st.metric(
            label=f"Pérdida estimada en mal día (1 de cada {one_in_days} sesiones)",
            value=f"-${verdict.bad_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.bad_day_loss_pct * 100:.2f}% diario",
            delta_color="normal",
            help=(
                "Pérdida potencial al cierre de una sesión adversa según el cuantil de cola izquierda, "
                "expresada en moneda sobre el capital simulado."
            ),
        )
    with col_ext:
        st.metric(
            label="Pérdida media en cola extrema (CVaR)",
            value=f"-${verdict.extreme_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.extreme_day_loss_pct * 100:.2f}% media extrema",
            delta_color="normal",
            help=(
                "Pérdida diaria promedio condicional cuando el rendimiento cae más allá del umbral VaR."
            ),
        )

    st.caption(f":material/info: {safe_disclaimer}")
