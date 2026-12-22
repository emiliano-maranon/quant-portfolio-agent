"""
Vista de Mercado (`ui/views/market.py`) — Entrada visual amigable y catálogo base (v0.2).

Nota arquitectónica:
    Presenta accesos rápidos por categoría, instrumentos populares, índices principales
    y catálogo filtrable conectado a `st.session_state["selected_ticker"]`.
    La conexión de cotizaciones en vivo corresponde al Bloque 2.
"""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from ui.styles import render_themed_table, render_view_header

_CATEGORY_OPTIONS: list[str] = ["Todos", "ETFs", "Acciones", "FIBRAs"]

_CATEGORY_LABELS: dict[str, str] = {
    "Todos": ":material/apps: Todos",
    "ETFs": ":material/pie_chart: ETFs",
    "Acciones": ":material/show_chart: Acciones",
    "FIBRAs": ":material/apartment: FIBRAs",
}

_REFERENCE_INDICES: list[tuple[str, str, str]] = [
    ("S&P 500", "^GSPC", "500 empresas líderes de EE.UU."),
    ("NASDAQ 100", "^NDX", "Tecnología e innovación"),
    ("Dow Jones", "^DJI", "30 compañías industriales"),
    ("S&P/BMV IPC", "^MXX", "Bolsa Mexicana de Valores"),
]

_BASE_CATALOG: list[dict[str, str]] = [
    {
        "Ticker": "VOO",
        "Instrumento": "Vanguard S&P 500 ETF",
        "Categoría": "ETFs",
        "Resumen": "Invierte en las 500 empresas más grandes de EE.UU.",
        "Divisa": "USD",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "QQQ",
        "Instrumento": "Invesco QQQ Trust",
        "Categoría": "ETFs",
        "Resumen": "Sigue a las 100 tecnológicas principales del Nasdaq.",
        "Divisa": "USD",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "MSFT",
        "Instrumento": "Microsoft Corporation",
        "Categoría": "Acciones",
        "Resumen": "Nube, software empresarial e inteligencia artificial.",
        "Divisa": "USD",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "NVDA",
        "Instrumento": "NVIDIA Corporation",
        "Categoría": "Acciones",
        "Resumen": "Semiconductores y aceleradores para cómputo e IA.",
        "Divisa": "USD",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "BRK-B",
        "Instrumento": "Berkshire Hathaway Class B",
        "Categoría": "Acciones",
        "Resumen": "Conglomerado diversificado liderado por inversión en valor.",
        "Divisa": "USD",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "FMTY14.MX",
        "Instrumento": "Fibra Monterrey",
        "Categoría": "FIBRAs",
        "Resumen": "Bienes raíces industriales y oficinas con rentas periódicas.",
        "Divisa": "MXN",
        "Último precio": "—",
        "Cambio del día": "—",
    },
    {
        "Ticker": "FUNO11.MX",
        "Instrumento": "Fibra Uno",
        "Categoría": "FIBRAs",
        "Resumen": "Portafolio inmobiliario diversificado en México.",
        "Divisa": "MXN",
        "Último precio": "—",
        "Cambio del día": "—",
    },
]


def _dispatch_to_trading(ticker: str) -> None:
    """Actualiza el ticker compartido y redirige a la vista de Trading."""
    clean = ticker.strip().upper()
    if clean:
        st.session_state["selected_ticker"] = clean
        st.switch_page("ui/views/analyzer.py")


def render_market_view() -> None:
    """Renderiza la vista Mercado con accesos rápidos, populares y tabla de detalle."""
    active_ticker = str(st.session_state.get("selected_ticker", "VOO"))

    with st.sidebar:
        st.markdown("#### Acceso rápido")
        st.caption(f"Activo seleccionado: `{active_ticker}`")
        if st.button(
            "Abrir en Trading",
            icon=":material/query_stats:",
            type="primary",
            use_container_width=True,
            key="sidebar_market_to_analyzer",
        ):
            st.switch_page("ui/views/analyzer.py")
        st.divider()
        st.caption("Los precios y cambios diarios en vivo se conectarán en el Bloque 2.")

    render_view_header(
        title="Mercado",
        subtitle="Explora ETFs, acciones y FIBRAs populares, o envía cualquiera a Trading para simular su riesgo.",
    )

    # 1. Accesos rápidos por categoría
    st.markdown('<div class="qpa-section-label">Explorar por categoría</div>', unsafe_allow_html=True)
    selected_cat_raw = st.segmented_control(
        "Categoría",
        options=_CATEGORY_OPTIONS,
        default="Todos",
        format_func=lambda c: _CATEGORY_LABELS[c],
        selection_mode="single",
        key="market_quick_category",
        label_visibility="collapsed",
    )
    active_category = selected_cat_raw if selected_cat_raw in _CATEGORY_OPTIONS else "Todos"

    # 2. Instrumentos populares en tarjetas visuales
    st.markdown('<div class="qpa-section-label">Instrumentos populares</div>', unsafe_allow_html=True)
    popular_items = [
        row
        for row in _BASE_CATALOG
        if active_category == "Todos" or row["Categoría"] == active_category
    ][:4]

    pop_cols = st.columns(len(popular_items))
    for col, item in zip(pop_cols, popular_items):
        with col:
            safe_ticker = html.escape(item["Ticker"])
            safe_name = html.escape(item["Instrumento"])
            safe_cat = html.escape(item["Categoría"])
            safe_desc = html.escape(item["Resumen"])
            safe_curr = html.escape(item["Divisa"])
            card_html = (
                '<div class="qpa-card-compact">'
                f'<span class="qpa-pill-tag">{safe_cat}</span>'
                f'<div class="qpa-card-value">{safe_ticker}</div>'
                f'<div style="font-size: 0.88rem; font-weight: 600; color: var(--qpa-text); margin-top: 0.15rem;">{safe_name}</div>'
                f'<div class="qpa-card-meta" style="min-height: 2.6rem; line-height: 1.4;">{safe_desc}</div>'
                f'<div class="qpa-card-meta">Divisa: {safe_curr}</div>'
                "</div>"
            )
            st.markdown(card_html, unsafe_allow_html=True)
            if st.button(
                f"Ver {item['Ticker']} en Trading",
                icon=":material/arrow_forward:",
                use_container_width=True,
                key=f"market_popular_btn_{item['Ticker']}",
            ):
                _dispatch_to_trading(item["Ticker"])

    st.divider()

    # 3. Índices principales
    st.markdown('<div class="qpa-section-label">Índices principales</div>', unsafe_allow_html=True)
    idx_cols = st.columns(len(_REFERENCE_INDICES))
    for col, (name, symbol, desc) in zip(idx_cols, _REFERENCE_INDICES):
        with col:
            idx_html = (
                '<div class="qpa-card-compact">'
                f'<div class="qpa-card-label">{html.escape(name)} <span style="opacity:0.7;">({html.escape(symbol)})</span></div>'
                '<div class="qpa-card-value">—</div>'
                f'<div class="qpa-card-meta">{html.escape(desc)}</div>'
                "</div>"
            )
            st.markdown(idx_html, unsafe_allow_html=True)

    st.divider()

    # 4. Tabla de detalle y despacho directo a Trading
    st.markdown('<div class="qpa-section-label">Catálogo completo</div>', unsafe_allow_html=True)

    filter_col, action_col = st.columns([2.4, 1.6])
    with filter_col:
        query = st.text_input(
            "Buscar instrumento",
            value="",
            placeholder="Escribe un símbolo o nombre (ej. VOO, Microsoft, Fibra)",
            key="market_catalog_query",
        )
    with action_col:
        catalog_tickers = [row["Ticker"] for row in _BASE_CATALOG]
        default_idx = catalog_tickers.index(active_ticker) if active_ticker in catalog_tickers else 0
        chosen_ticker = st.selectbox(
            "Elegir activo para Trading",
            options=catalog_tickers,
            index=default_idx,
            key="market_dispatch_select",
        )

    filtered_rows = [
        {
            "Ticker": row["Ticker"],
            "Instrumento": row["Instrumento"],
            "Categoría": row["Categoría"],
            "Divisa": row["Divisa"],
            "Último precio": row["Último precio"],
            "Cambio del día": row["Cambio del día"],
        }
        for row in _BASE_CATALOG
        if (active_category == "Todos" or row["Categoría"] == active_category)
        and (
            not query.strip()
            or query.strip().lower() in row["Ticker"].lower()
            or query.strip().lower() in row["Instrumento"].lower()
            or query.strip().lower() in row["Resumen"].lower()
        )
    ]

    fallback_rows = [
        {
            "Ticker": row["Ticker"],
            "Instrumento": row["Instrumento"],
            "Categoría": row["Categoría"],
            "Divisa": row["Divisa"],
            "Último precio": row["Último precio"],
            "Cambio del día": row["Cambio del día"],
        }
        for row in _BASE_CATALOG
    ]

    render_themed_table(
        pd.DataFrame(filtered_rows if filtered_rows else fallback_rows),
        empty_message="No se encontraron instrumentos para tu búsqueda.",
    )

    dispatch_c1, dispatch_c2 = st.columns([3, 1])
    with dispatch_c1:
        st.caption(
            ":material/info: El último precio y el cambio del día se actualizarán automáticamente en el Bloque 2."
        )
    with dispatch_c2:
        if st.button(
            f"Abrir {chosen_ticker} en Trading",
            icon=":material/arrow_forward:",
            type="primary",
            use_container_width=True,
            key="market_dispatch_btn",
        ):
            _dispatch_to_trading(chosen_ticker)


render_market_view()
