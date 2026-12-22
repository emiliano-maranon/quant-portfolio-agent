"""
Vista de Mercado (`ui/views/market.py`) — Cotizaciones en vivo, cinta bursátil y catálogo curado (v0.2).

Responsabilidades:
    - Mostrar cinta horizontal continua (ticker marquee) con referencias + catálogo deduplicado.
    - Presentar las 4 referencias principales (`^GSPC`, `^NDX`, `^MXX`, `MXN=X`), instrumentos
      populares, guía educativa rápida y catálogo filtrable con ETFs, Acciones, FIBRAs y Divisas.
    - Permitir despachar cualquier activo del catálogo o ticker libre directamente a `Trading`.
"""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from data.market_data import MarketDataError, normalize_ticker
from data.market_overview import (
    CatalogAssetQuote,
    MarketOverviewSnapshot,
    build_marquee_items,
    format_catalog_price,
    format_reference_price,
    format_signed_pct,
    get_market_overview,
)
from ui.styles import format_delta_pill_html, render_themed_table, render_view_header

_CATEGORY_OPTIONS: list[str] = ["Todos", "ETFs", "Acciones", "FIBRAs", "Divisas"]

_CATEGORY_LABELS: dict[str, str] = {
    "Todos": ":material/apps: Todos",
    "ETFs": ":material/pie_chart: ETFs",
    "Acciones": ":material/show_chart: Acciones",
    "FIBRAs": ":material/apartment: FIBRAs",
    "Divisas": ":material/currency_exchange: Divisas",
}

_ALL_POPULAR_LEADERS: tuple[str, ...] = ("VOO", "NVDA", "FUNO11.MX", "MXN=X")


def _dispatch_to_trading(ticker: str) -> None:
    """Normaliza el símbolo, actualiza `selected_ticker` y navega a la vista `Trading`."""
    clean = normalize_ticker(ticker)
    st.session_state["selected_ticker"] = clean
    st.switch_page("ui/views/analyzer.py")


def _render_ticker_marquee(snapshot: MarketOverviewSnapshot) -> None:
    """Renderiza la cinta estilo bolsa continua con pausa en hover y sin duplicar `MXN=X`."""
    marquee_items = build_marquee_items(snapshot)
    if not marquee_items:
        return

    primary_seq: list[str] = []
    clone_seq: list[str] = []
    for item in marquee_items:
        safe_label = html.escape(item.display_label)
        safe_price = html.escape(item.price_text)
        pill_html = format_delta_pill_html(format_signed_pct(item.change_1d_pct))
        inner = (
            f'<span class="qpa-marquee-symbol">{safe_label}</span>'
            f'<span class="qpa-marquee-price">{safe_price}</span>'
            f"{pill_html}"
        )
        primary_seq.append(f'<div class="qpa-marquee-item">{inner}</div>')
        clone_seq.append(f'<div class="qpa-marquee-item" aria-hidden="true">{inner}</div>')

    marquee_html = (
        '<div class="qpa-marquee-viewport" role="region" aria-label="Cinta de cotizaciones">'
        '<div class="qpa-marquee-track">'
        f"{''.join(primary_seq)}{''.join(clone_seq)}"
        "</div>"
        "</div>"
    )
    st.markdown(marquee_html, unsafe_allow_html=True)


def _render_quick_beginner_guide() -> None:
    """Renderiza la guía educativa colapsable en lenguaje claro para quien empieza."""
    with st.expander(
        "Guía rápida: ETFs, acciones, FIBRAs y divisas",
        expanded=False,
        icon=":material/school:",
    ):
        g1, g2, g3, g4 = st.columns(4)
        with g1:
            st.markdown("**ETFs (Canastas)**")
            st.caption(
                "Un solo título reparte tu dinero en decenas o miles de empresas a la vez "
                "(por ejemplo `VOO` o `VT`). Suelen ser el punto de partida más sencillo para diversificar."
            )
        with g2:
            st.markdown("**Acciones**")
            st.caption(
                "Compras una pequeña parte de una compañía específica (`NVDA`, `MSFT`, `NU`). "
                "Tienen mayor potencial individual, pero también se mueven con más fuerza día a día."
            )
        with g3:
            st.markdown("**FIBRAs / Renta MX**")
            st.caption(
                "Fideicomisos en la Bolsa Mexicana dueños de bodegas industriales, oficinas o plazas "
                "(`FUNO11.MX`, `FMTY14.MX`) que cobran rentas y las distribuyen periódicamente en pesos."
            )
        with g4:
            st.markdown("**Divisas (Tipo de cambio)**")
            st.caption(
                "Miden cuánto vale una moneda frente a otra (`MXN=X`, `EURUSD=X`). "
                "Te ayudan a evaluar el efecto cambiario cuando inviertes desde Latinoamérica en activos en dólares."
            )


def _select_popular_items(
    catalog: tuple[CatalogAssetQuote, ...],
    active_category: str,
) -> list[CatalogAssetQuote]:
    """Selecciona hasta 4 tarjetas destacadas equilibrando las 4 categorías en vista general."""
    if active_category == "Todos":
        by_ticker = {item.ticker: item for item in catalog}
        featured = [by_ticker[t] for t in _ALL_POPULAR_LEADERS if t in by_ticker]
        if len(featured) == 4:
            return featured
    return [item for item in catalog if active_category == "Todos" or item.category == active_category][:4]


def render_market_view() -> None:
    """Renderiza la vista `Mercado` conectada a `data/market_overview.py`."""
    active_ticker = str(st.session_state.get("selected_ticker", "VOO")).strip().upper() or "VOO"

    with st.spinner("Consultando cotizaciones de mercado..."):
        snapshot = get_market_overview()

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
        st.caption(
            f"Caché automática de 5 min • Última consulta: `{snapshot.fetched_at_hms}`."
        )

    # 1. Cinta estilo bolsa de valores en la parte superior
    _render_ticker_marquee(snapshot)

    # 2. Encabezado + botón discreto de actualización de caché
    hdr_col, refresh_col = st.columns([4.3, 1.2], vertical_alignment="center")
    with hdr_col:
        render_view_header(
            title="Mercado",
            subtitle="Explora ETFs, acciones, FIBRAs y divisas con precios reales, o envía cualquier símbolo a Trading.",
        )
    with refresh_col:
        if st.button(
            "Actualizar precios",
            icon=":material/refresh:",
            use_container_width=True,
            key="market_refresh_btn",
            help=f"Limpia el caché de 5 minutos y consulta precios recientes (última lectura: {snapshot.fetched_at_hms}).",
        ):
            get_market_overview.clear()
            st.rerun()

    if not snapshot.any_live_data:
        st.caption(
            ":material/cloud_off: Sin conexión temporal con el proveedor de cotizaciones; "
            "el catálogo permanece disponible para explorar y enviar símbolos a Trading."
        )

    # 3. Guía educativa rápida colapsable + buscador directo de ticker libre
    _render_quick_beginner_guide()

    st.markdown('<div class="qpa-section-label">Simular cualquier ticker en Trading</div>', unsafe_allow_html=True)
    custom_c1, custom_c2 = st.columns([3.2, 1.2], vertical_alignment="bottom")
    with custom_c1:
        custom_raw = st.text_input(
            "Ticker personalizado",
            value="",
            placeholder="Escribe cualquier símbolo de Yahoo Finance (ej. SPY, WALMEX.MX, TSLA, COST)",
            key="market_custom_ticker_input",
            label_visibility="collapsed",
        )
    with custom_c2:
        if st.button(
            "Simular en Trading",
            icon=":material/arrow_forward:",
            use_container_width=True,
            key="market_custom_ticker_btn",
        ):
            try:
                _dispatch_to_trading(custom_raw)
            except MarketDataError as err:
                st.warning(str(err), icon=":material/warning:")

    st.divider()

    # 4. Referencias principales (S&P 500, NASDAQ 100, IPC México y USD/MXN)
    st.markdown('<div class="qpa-section-label">Referencias principales</div>', unsafe_allow_html=True)
    idx_cols = st.columns(len(snapshot.indices))
    for col, ref_q in zip(idx_cols, snapshot.indices):
        with col:
            safe_name = html.escape(ref_q.name)
            safe_sym = html.escape(ref_q.symbol)
            safe_val = html.escape(format_reference_price(ref_q))
            safe_desc = html.escape(ref_q.description_es)
            delta_pill = format_delta_pill_html(format_signed_pct(ref_q.change_1d_pct))
            idx_html = (
                '<div class="qpa-card-compact">'
                f'<div class="qpa-card-label">{safe_name} <span style="opacity:0.72;">({safe_sym})</span></div>'
                '<div style="display:flex; align-items:baseline; justify-content:space-between; gap:0.5rem; flex-wrap:wrap;">'
                f'<div class="qpa-card-value">{safe_val}</div>'
                f"{delta_pill}"
                "</div>"
                f'<div class="qpa-card-meta">{safe_desc}</div>'
                "</div>"
            )
            st.markdown(idx_html, unsafe_allow_html=True)

    st.divider()

    # 5. Explorar por categoría + Instrumentos populares en tarjetas visuales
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

    st.markdown('<div class="qpa-section-label">Instrumentos populares</div>', unsafe_allow_html=True)
    popular_items = _select_popular_items(snapshot.catalog, active_category)

    if popular_items:
        pop_cols = st.columns(len(popular_items))
        for col, item in zip(pop_cols, popular_items):
            with col:
                safe_ticker = html.escape(item.ticker)
                safe_name = html.escape(item.name)
                safe_cat = html.escape(item.category)
                safe_desc = html.escape(item.description_es)
                safe_price = html.escape(format_catalog_price(item, include_currency=True))
                pill_1d = format_delta_pill_html(format_signed_pct(item.change_1d_pct))
                pill_30d = format_delta_pill_html(format_signed_pct(item.change_30d_pct))
                card_html = (
                    '<div class="qpa-card-compact">'
                    '<div style="display:flex; align-items:center; justify-content:space-between; gap:0.4rem;">'
                    f'<span class="qpa-pill-tag" style="margin-bottom:0;">{safe_cat}</span>'
                    f"{pill_1d}"
                    "</div>"
                    f'<div class="qpa-card-value" style="margin-top:0.45rem;">{safe_ticker}</div>'
                    f'<div style="font-size:0.86rem; font-weight:600; color:var(--qpa-text); margin-top:0.1rem;">{safe_name}</div>'
                    f'<div class="tabular-nums" style="font-size:0.96rem; font-weight:700; color:var(--qpa-text); margin-top:0.42rem;">{safe_price}</div>'
                    f'<div class="qpa-card-meta">30D: {pill_30d}</div>'
                    f'<div class="qpa-card-meta" style="min-height:2.6rem; line-height:1.4;">{safe_desc}</div>'
                    "</div>"
                )
                st.markdown(card_html, unsafe_allow_html=True)
                if st.button(
                    f"Ver {item.ticker} en Trading",
                    icon=":material/arrow_forward:",
                    use_container_width=True,
                    key=f"market_popular_btn_{item.ticker}",
                ):
                    _dispatch_to_trading(item.ticker)

    st.divider()

    # 6. Catálogo completo filtrable + selector hacia Trading
    st.markdown('<div class="qpa-section-label">Catálogo completo</div>', unsafe_allow_html=True)

    filter_col, action_col = st.columns([2.4, 1.6])
    with filter_col:
        query = st.text_input(
            "Buscar en el catálogo",
            value="",
            placeholder="Filtra por símbolo, nombre o descripción (ej. VOO, Microsoft, Fibra, Peso)",
            key="market_catalog_query",
        )
    with action_col:
        catalog_tickers = [item.ticker for item in snapshot.catalog]
        default_idx = catalog_tickers.index(active_ticker) if active_ticker in catalog_tickers else 0
        chosen_ticker = st.selectbox(
            "Elegir activo para Trading",
            options=catalog_tickers,
            index=default_idx,
            key="market_dispatch_select",
        )

    q_norm = query.strip().lower()
    filtered_rows = [
        {
            "Ticker": item.ticker,
            "Instrumento": item.name,
            "Categoría": item.category,
            "Divisa": item.currency,
            "Precio actual": format_catalog_price(item, include_currency=False),
            "Cambio 1D": format_signed_pct(item.change_1d_pct),
            "Cambio 30D": format_signed_pct(item.change_30d_pct),
            "Descripción": item.description_es,
        }
        for item in snapshot.catalog
        if (active_category == "Todos" or item.category == active_category)
        and (
            not q_norm
            or q_norm in item.ticker.lower()
            or q_norm in item.name.lower()
            or q_norm in item.category.lower()
            or q_norm in item.currency.lower()
            or q_norm in item.description_es.lower()
        )
    ]

    table_columns = [
        "Ticker",
        "Instrumento",
        "Categoría",
        "Divisa",
        "Precio actual",
        "Cambio 1D",
        "Cambio 30D",
        "Descripción",
    ]
    catalog_df = (
        pd.DataFrame(filtered_rows, columns=table_columns)
        if filtered_rows
        else pd.DataFrame(columns=table_columns)
    )
    render_themed_table(
        catalog_df,
        empty_message="No encontramos instrumentos en esta categoría para tu búsqueda.",
        delta_columns=("Cambio 1D", "Cambio 30D"),
        wrap_columns=("Descripción",),
    )

    dispatch_c1, dispatch_c2 = st.columns([3, 1], vertical_alignment="center")
    with dispatch_c1:
        st.caption(
            f":material/schedule: Cotizaciones con caché de 5 minutos (última actualización: {snapshot.fetched_at_hms}). "
            "Fines estrictamente educativos."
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
