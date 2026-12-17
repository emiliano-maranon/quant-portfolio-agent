"""
Capa 1 de Revelación Progresiva: Tarjeta ejecutiva inmediata (`ui/summary_card.py`).

Regla arquitectónica:
    Este módulo es 100% presentacional. No ejecuta fórmulas estadísticas ni financieras;
    únicamente formatea y presenta `VerdictReport` y metadatos del activo en español claro.
"""

from __future__ import annotations

import html
import streamlit as st

from data.market_data import AssetMarketData
from engine.verdict import TrafficLight, VerdictReport

_PALETTE: dict[TrafficLight, dict[str, str]] = {
    "GREEN": {
        "badge_bg": "rgba(16, 185, 129, 0.16)",
        "badge_text": "#6EE7B7",
        "border": "#10B981",
        "dot": "🟢",
    },
    "YELLOW": {
        "badge_bg": "rgba(245, 158, 11, 0.16)",
        "badge_text": "#FCD34D",
        "border": "#F59E0B",
        "dot": "🟡",
    },
    "RED": {
        "badge_bg": "rgba(239, 68, 68, 0.16)",
        "badge_text": "#FCA5A5",
        "border": "#EF4444",
        "dot": "🔴",
    },
}


def format_money(amount: float, currency: str = "USD") -> str:
    """Formatea importes monetarios con separador de miles y código de divisa."""
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f} {currency}"


def render_asset_header(asset: AssetMarketData, investment_amount: float) -> None:
    """Renderiza el encabezado limpio y minimalista del instrumento seleccionado."""
    safe_name = html.escape(asset.short_name)
    safe_ticker = html.escape(asset.ticker)
    safe_curr = html.escape(asset.currency)
    date_span = f"{asset.start_date.strftime('%Y-%m-%d')} → {asset.end_date.strftime('%Y-%m-%d')}"

    st.markdown(
        f"""
        <div style="padding: 0.25rem 0 0.75rem 0;">
            <div style="font-size: 0.82rem; color: #94A3B8; font-weight: 600; letter-spacing: 0.04em;">
                ANÁLISIS CUANTITATIVO DE RIESGO Y PROYECCIÓN • v0.1 ALPHA
            </div>
            <h1 style="margin: 0.15rem 0 0.35rem 0; font-size: 1.85rem; font-weight: 700; color: var(--text-color, #F8FAFC);">
                {safe_name} <span style="color: #94A3B8; font-weight: 500;">({safe_ticker})</span>
            </h1>
            <div style="font-size: 0.92rem; color: #CBD5E1;">
                Último cierre ajustado: <strong style="color: var(--text-color, #F8FAFC);">${asset.last_price:,.2f} {safe_curr}</strong>
                &nbsp;•&nbsp; Monto simulado: <strong style="color: var(--text-color, #F8FAFC);">{format_money(investment_amount, asset.currency)}</strong>
                &nbsp;•&nbsp; Historial analizado: <strong style="color: var(--text-color, #F8FAFC);">{asset.n_observations:,} días hábiles</strong> ({date_span})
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
    Renderiza la Capa 1 (Vista inmediata libre de jerga estadística) con el semáforo
    y la traducción directa del riesgo diario a dinero real.
    """
    style = _PALETTE[verdict.status]
    safe_label = html.escape(verdict.status_label_es)
    safe_headline = html.escape(verdict.headline_es)
    safe_explanation = html.escape(verdict.plain_explanation_es)
    safe_disclaimer = html.escape(verdict.scope_disclaimer_es)

    # Traducimos el nivel de confianza a frecuencia intuitiva ("1 de cada 20 días" para 95%)
    one_in_days = max(1, round(1.0 / max(1e-6, 1.0 - confidence_level)))

    alerts_html = ""
    if verdict.risk_alerts_es:
        items = "".join(
            f"<li style='margin-bottom: 0.3rem;'>{html.escape(a)}</li>"
            for a in verdict.risk_alerts_es
        )
        alerts_html = f"""
        <div style="margin-top: 0.95rem; padding: 0.75rem 1rem; background: rgba(15, 23, 42, 0.55); border-radius: 8px; border: 1px solid rgba(148, 163, 184, 0.22);">
            <div style="font-size: 0.84rem; font-weight: 600; color: #E2E8F0; margin-bottom: 0.35rem;">
                Puntos clave a tener en cuenta:
            </div>
            <ul style="margin: 0; padding-left: 1.2rem; font-size: 0.9rem; color: #CBD5E1;">
                {items}
            </ul>
        </div>
        """

    st.markdown(
        f"""
        <div style="
            background: rgba(30, 41, 59, 0.52);
            border: 1px solid rgba(148, 163, 184, 0.22);
            border-left: 6px solid {style['border']};
            border-radius: 12px;
            padding: 1.35rem 1.5rem;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.25);
            margin-bottom: 0.85rem;
        ">
            <div style="display: inline-block; padding: 0.3rem 0.75rem; border-radius: 999px;
                        background: {style['badge_bg']}; color: {style['badge_text']};
                        font-size: 0.84rem; font-weight: 700; margin-bottom: 0.7rem;">
                {style['dot']} &nbsp;{safe_label}
            </div>
            <div style="font-size: 1.2rem; font-weight: 700; color: var(--text-color, #F8FAFC); margin-bottom: 0.45rem;">
                {safe_headline}
            </div>
            <div style="font-size: 0.96rem; line-height: 1.55; color: #CBD5E1;">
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
            label=f"Pérdida estimada en un mal día (aprox. 1 de cada {one_in_days} días)",
            value=f"-${verdict.bad_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.bad_day_loss_pct * 100:.2f}% en un día",
            delta_color="normal",
            help=(
                "Cuánto podría bajar tu inversión al cierre de una jornada difícil habitual, "
                "expresado en dinero real sobre el monto ingresado."
            ),
        )
    with col_ext:
        st.metric(
            label="Pérdida promedio en un día extremo de mercado",
            value=f"-${verdict.extreme_day_loss_money:,.2f} {currency}",
            delta=f"-{verdict.extreme_day_loss_pct * 100:.2f}% promedio extremo",
            delta_color="normal",
            help=(
                "Si ocurre uno de esos días verdaderamente turbulentos que superan el umbral anterior, "
                "esta ha sido la caída diaria promedio."
            ),
        )

    st.caption(f"ℹ️ {safe_disclaimer}")
