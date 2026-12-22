"""
Vista de Mi Portafolio (`ui/views/portfolio.py`) — Diseño fintech con jerarquía clara (v0.2).

Nota arquitectónica:
    Presenta una tarjeta protagonista arriba con el Total invertido y datos secundarios
    más ligeros debajo, sin lógica de cálculo multi-activo todavía (reservada al Bloque 3).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.styles import render_themed_table, render_view_header

_EMPTY_HOLDINGS_COLUMNS: list[str] = [
    "Activo",
    "Títulos",
    "Precio promedio",
    "Precio actual",
    "Valor hoy",
    "Peso (%)",
    "Ganancia o pérdida",
]


def render_portfolio_view() -> None:
    """Renderiza la vista Mi Portafolio con jerarquía visual clara y lenguaje sencillo."""
    active_ticker = str(st.session_state.get("selected_ticker", "VOO"))

    with st.sidebar:
        st.markdown("#### Ir a Trading")
        target_ticker = st.text_input(
            "Buscar símbolo",
            value=active_ticker,
            placeholder="Ej. VOO, BRK-B, MSFT",
            key="portfolio_quick_ticker",
        )
        if st.button(
            "Abrir en Trading",
            icon=":material/query_stats:",
            type="primary",
            use_container_width=True,
            key="portfolio_to_analyzer_btn",
        ):
            clean = target_ticker.strip().upper()
            if clean:
                st.session_state["selected_ticker"] = clean
                st.switch_page("ui/views/analyzer.py")
        st.divider()
        st.caption("El registro persistente y la importación de cartera llegarán en el Bloque 3.")

    render_view_header(
        title="Mi Portafolio",
        subtitle="Consulta cuánto tienes invertido, tus aportes y el desempeño general de tu cartera.",
    )

    # 1. Tarjeta protagonista (Hero) arriba + datos secundarios ligeros debajo
    with st.container():
        st.markdown('<div class="qpa-hero-anchor"></div>', unsafe_allow_html=True)
        st.metric(
            label="Total invertido",
            value="$0.00 USD",
            help="Valor actual estimado de todos los activos que tienes en tu cartera.",
        )

    with st.container():
        st.markdown('<div class="qpa-secondary-anchor"></div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        c1.metric(
            label="Lo que aportaste",
            value="$0.00 USD",
            help="Suma total del dinero que destinaste al comprar tus activos.",
        )
        c2.metric(
            label="Ganancia o pérdida",
            value="$0.00 USD",
            delta="0.00%",
            delta_color="off",
            help="Diferencia entre el valor actual de tu cartera y lo que aportaste.",
        )
        c3.metric(
            label="Activos en tu cartera",
            value="0",
            help="Cantidad de instrumentos distintos registrados actualmente.",
        )

    st.divider()

    # 2. Tabla de activos en tu cartera
    st.markdown('<div class="qpa-section-label">Detalle de tus activos</div>', unsafe_allow_html=True)
    empty_df = pd.DataFrame(columns=_EMPTY_HOLDINGS_COLUMNS)
    render_themed_table(
        empty_df,
        empty_message="Todavía no tienes activos registrados en tu cartera.",
    )
    st.caption(
        ":material/info: Todavía no tienes activos registrados. Podrás darlos de alta y ver su valor actualizado en el Bloque 3."
    )

    st.divider()

    # 3. Tarjetas amigables de gestión de cartera
    st.markdown('<div class="qpa-section-label">Administrar tu cartera</div>', unsafe_allow_html=True)
    col_reg, col_io = st.columns(2)
    with col_reg:
        reg_html = (
            '<div class="qpa-card">'
            '<span class="qpa-pill-tag">Próximamente • Bloque 3</span>'
            '<div style="font-size: 1.02rem; font-weight: 700; color: var(--qpa-text); margin-bottom: 0.35rem;">'
            "Registrar compras manualmente"
            "</div>"
            '<div style="font-size: 0.9rem; color: var(--qpa-text-secondary); line-height: 1.55;">'
            "Agrega cada ETF, acción o FIBRA indicando cuántos títulos compraste y a qué precio promedio."
            "</div>"
            "</div>"
        )
        st.markdown(reg_html, unsafe_allow_html=True)
    with col_io:
        io_html = (
            '<div class="qpa-card">'
            '<span class="qpa-pill-tag">Próximamente • Bloque 3</span>'
            '<div style="font-size: 1.02rem; font-weight: 700; color: var(--qpa-text); margin-bottom: 0.35rem;">'
            "Importar o descargar respaldo (CSV / Excel)"
            "</div>"
            '<div style="font-size: 0.9rem; color: var(--qpa-text-secondary); line-height: 1.55;">'
            "Sube tu lista de inversiones desde una hoja de cálculo o descarga una copia limpia de tu cartera."
            "</div>"
            "</div>"
        )
        st.markdown(io_html, unsafe_allow_html=True)


render_portfolio_view()
