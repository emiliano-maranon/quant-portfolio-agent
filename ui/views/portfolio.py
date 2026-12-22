"""
Vista de Mi Portafolio (`ui/views/portfolio.py`) — Estructura base v0.2 (Bloque 1).

Nota arquitectónica:
    Define la estructura limpia de métricas consolidadas, tabla de tenencias e
    importación/exportación sin lógica de cálculo multi-activo todavía (reservada al Bloque 3).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.styles import render_view_header

_EMPTY_HOLDINGS_COLUMNS: list[str] = [
    "Ticker",
    "Unidades",
    "Costo Promedio",
    "Precio Mercado",
    "Valor Actual",
    "Peso (%)",
    "P&L No Realizado",
]


def render_portfolio_view() -> None:
    """Renderiza la estructura base de la vista Mi Portafolio."""
    active_ticker = str(st.session_state.get("selected_ticker", "VOO"))

    with st.sidebar:
        st.markdown("#### Inspección Individual")
        target_ticker = st.text_input(
            "Enviar ticker al Analizador",
            value=active_ticker,
            placeholder="Ej. VOO, BRK-B, MSFT",
            key="portfolio_quick_ticker",
        )
        if st.button(
            "Analizar Activo",
            icon=":material/query_stats:",
            use_container_width=True,
            key="portfolio_to_analyzer_btn",
        ):
            clean = target_ticker.strip().upper()
            if clean:
                st.session_state["selected_ticker"] = clean
                st.switch_page("ui/views/analyzer.py")
        st.divider()
        st.caption("Módulo Mi Portafolio: registro persistente e importación programados para el Bloque 3.")

    render_view_header(
        kicker="TERMINAL CUANTITATIVA • v0.2",
        title="Mi Portafolio",
        subtitle="Registro de posiciones, valuación consolidada e importación/exportación de cartera.",
    )

    # 1. Métricas consolidadas en estado base
    st.markdown('<div class="qpa-section-label">Resumen Consolidado</div>', unsafe_allow_html=True)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Valor de Cartera", "$0.00 USD")
    m2.metric("Costo Base", "$0.00 USD")
    m3.metric("P&L No Realizado", "$0.00 USD", delta="0.00%", delta_color="off")
    m4.metric("Posiciones Activas", "0")

    st.divider()

    # 2. Estructura de tabla de posiciones y registro
    st.markdown('<div class="qpa-section-label">Posiciones Registradas</div>', unsafe_allow_html=True)
    empty_df = pd.DataFrame(columns=_EMPTY_HOLDINGS_COLUMNS)
    st.dataframe(empty_df, use_container_width=True, hide_index=True)
    st.caption(":material/info: Sin posiciones cargadas. El alta, edición y valuación en vivo se conectarán en el Bloque 3.")

    st.divider()

    # 3. Estructura de registro e importación / exportación
    st.markdown('<div class="qpa-section-label">Gestión de Datos de Cartera</div>', unsafe_allow_html=True)
    col_reg, col_io = st.columns(2)
    with col_reg:
        st.markdown(
            """
            <div class="qpa-card">
                <div class="qpa-card-label">Registro Manual de Posiciones</div>
                <div style="font-size: 0.9rem; color: var(--qpa-text-secondary); line-height: 1.5;">
                    Estructura preparada para captura de símbolo, número de títulos, costo unitario y divisa base.
                </div>
                <div class="qpa-card-meta" style="margin-top: 0.65rem;">Estado: Pendiente de conexión — Bloque 3</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with col_io:
        st.markdown(
            """
            <div class="qpa-card">
                <div class="qpa-card-label">Importación y Exportación (CSV / XLSX)</div>
                <div style="font-size: 0.9rem; color: var(--qpa-text-secondary); line-height: 1.5;">
                    Estructura preparada para carga masiva de posiciones desde archivo local y descarga de respaldo estandarizado.
                </div>
                <div class="qpa-card-meta" style="margin-top: 0.65rem;">Estado: Pendiente de conexión — Bloque 3</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


render_portfolio_view()
