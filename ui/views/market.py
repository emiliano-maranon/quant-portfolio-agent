"""
Vista de Mercado (`ui/views/market.py`) — Estructura base v0.2 (Bloque 1).

Nota arquitectónica:
    Contiene únicamente la maqueta estructural sobria para índices de referencia y catálogo,
    conectada al estado compartido `st.session_state["selected_ticker"]` hacia el Analizador.
    La conexión de cotizaciones en vivo corresponde al Bloque 2.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from ui.styles import render_view_header

_REFERENCE_INDICES: list[tuple[str, str, str]] = [
    ("S&P 500", "^GSPC", "EE.UU. • Large Cap"),
    ("NASDAQ 100", "^NDX", "EE.UU. • Tecnología"),
    ("Dow Jones", "^DJI", "EE.UU. • Industrial"),
    ("S&P/BMV IPC", "^MXX", "México • Renta Variable"),
]

_BASE_CATALOG: list[dict[str, str]] = [
    {"Ticker": "VOO", "Instrumento": "Vanguard S&P 500 ETF", "Categoría": "ETF Índice", "Divisa": "USD", "Último Cierre": "—", "Var. Diaria": "—"},
    {"Ticker": "QQQ", "Instrumento": "Invesco QQQ Trust", "Categoría": "ETF Índice", "Divisa": "USD", "Último Cierre": "—", "Var. Diaria": "—"},
    {"Ticker": "BRK-B", "Instrumento": "Berkshire Hathaway Inc. Class B", "Categoría": "Renta Variable", "Divisa": "USD", "Último Cierre": "—", "Var. Diaria": "—"},
    {"Ticker": "MSFT", "Instrumento": "Microsoft Corporation", "Categoría": "Renta Variable", "Divisa": "USD", "Último Cierre": "—", "Var. Diaria": "—"},
    {"Ticker": "NVDA", "Instrumento": "NVIDIA Corporation", "Categoría": "Renta Variable", "Divisa": "USD", "Último Cierre": "—", "Var. Diaria": "—"},
]


def _dispatch_to_analyzer(ticker: str) -> None:
    """Actualiza el ticker compartido y redirige a la vista del Analizador."""
    clean = ticker.strip().upper()
    if clean:
        st.session_state["selected_ticker"] = clean
        st.switch_page("ui/views/analyzer.py")


def render_market_view() -> None:
    """Renderiza la estructura base de la vista Mercado."""
    active_ticker = str(st.session_state.get("selected_ticker", "VOO"))

    with st.sidebar:
        st.markdown("#### Navegación Rápida")
        st.caption(f"Activo seleccionado: `{active_ticker}`")
        if st.button(
            "Abrir en Analizador",
            icon=":material/query_stats:",
            use_container_width=True,
            key="sidebar_market_to_analyzer",
        ):
            st.switch_page("ui/views/analyzer.py")
        st.divider()
        st.caption("Módulo Mercado: conexión de cotizaciones en tiempo real programada para el Bloque 2.")

    render_view_header(
        kicker="TERMINAL CUANTITATIVA • v0.2",
        title="Mercado",
        subtitle="Índices de referencia y catálogo base de instrumentos cotizados.",
    )

    # 1. Banda estructural de índices de referencia
    st.markdown('<div class="qpa-section-label">Índices de Referencia</div>', unsafe_allow_html=True)
    idx_cols = st.columns(len(_REFERENCE_INDICES))
    for col, (name, symbol, region) in zip(idx_cols, _REFERENCE_INDICES):
        with col:
            st.markdown(
                f"""
                <div class="qpa-card-compact">
                    <div class="qpa-card-label">{name} <span style="opacity:0.7;">({symbol})</span></div>
                    <div class="qpa-card-value">—</div>
                    <div class="qpa-card-meta">{region} • Pendiente Bloque 2</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.divider()

    # 2. Catálogo estructural y despacho directo al Analizador
    st.markdown('<div class="qpa-section-label">Catálogo deReferencia y Envío a Analizador</div>'.replace("deReferencia", "de Referencia"), unsafe_allow_html=True)

    filter_col, category_col, action_col = st.columns([2, 1.4, 1.6])
    with filter_col:
        query = st.text_input(
            "Filtrar catálogo",
            value="",
            placeholder="Símbolo o nombre (ej. VOO, MSFT)",
            key="market_catalog_query",
        )
    with category_col:
        category = st.selectbox(
            "Categoría",
            options=["Todas", "ETF Índice", "Renta Variable"],
            key="market_catalog_category",
        )
    with action_col:
        catalog_tickers = [row["Ticker"] for row in _BASE_CATALOG]
        default_idx = catalog_tickers.index(active_ticker) if active_ticker in catalog_tickers else 0
        chosen_ticker = st.selectbox(
            "Seleccionar para análisis",
            options=catalog_tickers,
            index=default_idx,
            key="market_dispatch_select",
        )

    filtered_rows = [
        row
        for row in _BASE_CATALOG
        if (category == "Todas" or row["Categoría"] == category)
        and (
            not query.strip()
            or query.strip().lower() in row["Ticker"].lower()
            or query.strip().lower() in row["Instrumento"].lower()
        )
    ]

    st.dataframe(
        pd.DataFrame(filtered_rows if filtered_rows else _BASE_CATALOG),
        use_container_width=True,
        hide_index=True,
    )

    dispatch_c1, dispatch_c2 = st.columns([3, 1])
    with dispatch_c1:
        st.caption(
            ":material/info: Las columnas de último cierre y variación diaria se alimentarán en vivo en el Bloque 2."
        )
    with dispatch_c2:
        if st.button(
            f"Analizar {chosen_ticker}",
            icon=":material/arrow_forward:",
            use_container_width=True,
            key="market_dispatch_btn",
        ):
            _dispatch_to_analyzer(chosen_ticker)


render_market_view()
