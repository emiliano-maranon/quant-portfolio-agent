"""
Vista de Mercado (`ui/views/market.py`) — Portada limpia, buscador inteligente, ficha de activo y Mi lista (v0.3).

Responsabilidades:
    - Mostrar un encabezado estático, compacto y de carga inmediata con hora explícita `CDMX`
      y botón para actualizar precios (sin hero con imagen pesada ni cinta bursátil animada).
    - Presentar un buscador centrado conectado al catálogo local (sin llamadas de red para
      coincidencias por nombre común, alias o símbolo) y con soporte directo para cualquier
      símbolo libre de Yahoo Finance.
    - Mostrar la ficha limpia del activo seleccionado con sus acciones principales:
      `Abrir en Simulador` y `Agregar a Mi lista` / `Quitar de Mi lista`.
    - Habilitar la sección dedicada de `Mi lista` (watchlist) aislada por sesión con estado
      vacío claro, inspección rápida en ficha, eliminación y acceso directo a `Simulador`.
    - Presentar las referencias principales, la exploración por categorías y dos desplegables
      limpios al pie (catálogo comparativo completo y guía rápida educativa).
"""

from __future__ import annotations

import html
import re

import streamlit as st

from services.market_service import (
    MARKET_CATEGORIES,
    MarketAssetSheet,
    MarketDataError,
    MarketOverviewSnapshot,
    build_catalog_table_dataframe,
    build_market_asset_sheet,
    build_watchlist_sheets,
    fetch_market_overview,
    format_catalog_price,
    format_reference_price,
    format_signed_pct,
    resolve_market_query_to_symbol,
    search_market_assets,
    select_popular_catalog_items,
)
from services.portfolio_service import (
    add_watchlist_ticker,
    is_ticker_in_watchlist,
    list_watchlist_tickers,
    remove_watchlist_ticker,
)
from services.storage import SessionStateStore, get_selected_ticker, set_selected_ticker
from ui.styles import (
    clear_dismissible_warning,
    format_delta_pill_html,
    render_dismissible_warning,
    render_themed_table,
    set_dismissible_warning,
)

_CATEGORY_OPTIONS: list[str] = list(MARKET_CATEGORIES)

_CATEGORY_LABELS: dict[str, str] = {
    "Todos": ":material/apps: Todos",
    "ETFs": ":material/pie_chart: ETFs",
    "Acciones": ":material/show_chart: Acciones",
    "FIBRAs": ":material/apartment: FIBRAs",
    "Divisas": ":material/currency_exchange: Divisas",
}

_NON_KEY_CHARS_RE = re.compile(r"[^A-Za-z0-9_]+")


def _safe_key_token(raw_symbol: str) -> str:
    """Convierte un símbolo bursátil (ej. `'FUNO11.MX'`, `'MXN=X'`, `'^GSPC'`) en token CSS/key seguro."""
    token = _NON_KEY_CHARS_RE.sub("_", str(raw_symbol).strip().upper()).strip("_")
    return token if token else "SYM"


@st.cache_data(ttl=300, show_spinner=False)
def _get_cached_market_overview() -> MarketOverviewSnapshot:
    """Adaptador delgado de caché (5 minutos) en la capa UI para `services/market_service.py`."""
    return fetch_market_overview()


def _dispatch_to_simulator(ticker: str) -> None:
    """Normaliza el símbolo, limpia alertas previas y navega a la vista `Simulador`."""
    set_selected_ticker(st.session_state, ticker)
    clear_dismissible_warning("market_search_warning")
    st.switch_page("ui/views/analyzer.py")


def _inspect_asset_in_sheet(ticker: str) -> None:
    """Selecciona `ticker` como activo activo para inspeccionarlo en la ficha de `Mercado`."""
    set_selected_ticker(st.session_state, ticker)
    clear_dismissible_warning("market_search_warning")


def _toggle_watchlist_membership(store: SessionStateStore, ticker: str) -> None:
    """Alterna la presencia de `ticker` en `Mi lista` sin duplicados y programa confirmación."""
    if is_ticker_in_watchlist(store, ticker):
        remove_watchlist_ticker(store, ticker)
        st.session_state["_market_toast_payload"] = (
            f"{ticker} quitado de Mi lista.",
            ":material/bookmark_remove:",
        )
    else:
        saved = add_watchlist_ticker(store, ticker)
        clean_sym = saved[-1] if saved else ticker
        st.session_state["_market_toast_payload"] = (
            f"{clean_sym} agregado a Mi lista.",
            ":material/bookmark_added:",
        )


def _flush_pending_market_toast() -> None:
    """Muestra y limpia cualquier confirmación transitoria pendiente en la vista Mercado."""
    pending = st.session_state.pop("_market_toast_payload", None)
    if isinstance(pending, tuple) and len(pending) == 2:
        msg, icon = pending
        st.toast(str(msg), icon=str(icon))


def _build_market_status_pill_html(snapshot: MarketOverviewSnapshot) -> str:
    """Construye la insignia sobria con el estado de cotización y hora explícita `CDMX`."""
    safe_time = html.escape(snapshot.fetched_at_hms)
    dot_color = "var(--qpa-green)" if snapshot.any_live_data else "var(--qpa-amber)"
    status_label = (
        f"Actualizado {safe_time}"
        if snapshot.any_live_data
        else f"Catálogo local • {safe_time}"
    )
    return (
        '<div class="qpa-market-status-pill">'
        f'<span class="qpa-status-dot" style="background-color:{dot_color};"></span>'
        f"<span>{status_label}</span>"
        "</div>"
    )


def _build_market_header_html(snapshot: MarketOverviewSnapshot) -> str:
    """Construye el bloque tipográfico del encabezado estático de `Mercado`."""
    _ = snapshot
    return (
        '<div class="qpa-market-header">'
        '<div class="qpa-market-header-main">'
        '<h1 class="qpa-market-title">Mercado</h1>'
        '<p class="qpa-market-subtitle">'
        "Busca instrumentos por nombre o símbolo, revisa su ficha con precios de mercado actualizados "
        "y envíalos al Simulador o guárdalos en Mi lista."
        "</p>"
        "</div>"
        "</div>"
    )


def _render_search_result_row(
    sheet: MarketAssetSheet,
    *,
    store: SessionStateStore,
    key_prefix: str,
    badge_override: str | None = None,
) -> None:
    """Renderiza una fila compacta de resultado en el buscador con `Ficha`, `Mi lista` y `Simular`."""
    token = _safe_key_token(sheet.symbol)
    in_watchlist = is_ticker_in_watchlist(store, sheet.symbol)
    safe_sym = html.escape(sheet.symbol)
    safe_name = html.escape(sheet.name)
    safe_cat = html.escape(badge_override or sheet.category)
    safe_ccy = html.escape(sheet.currency)
    safe_price = html.escape(sheet.price_text)
    delta_html = (
        f" {format_delta_pill_html(format_signed_pct(sheet.change_1d_pct))}"
        if sheet.has_live_quote
        else ""
    )

    with st.container(key=f"qpa_search_match_{key_prefix}_{token}"):
        info_col, actions_col = st.columns([1.42, 1.58], vertical_alignment="center")
        with info_col:
            row_html = (
                '<div class="qpa-search-match-info">'
                '<div class="qpa-search-match-top">'
                f'<span class="qpa-search-match-symbol">{safe_sym}</span>'
                f'<span class="qpa-pill-neutral">{safe_cat}</span>'
                f'<span class="qpa-pill-neutral">{safe_ccy}</span>'
                "</div>"
                f'<div class="qpa-search-match-name">{safe_name}</div>'
                f'<div class="qpa-search-match-price tabular-nums">{safe_price}{delta_html}</div>'
                "</div>"
            )
            st.markdown(row_html, unsafe_allow_html=True)
        with actions_col:
            b_sheet, b_fav, b_sim = st.columns([0.88, 1.08, 1.12], gap="small", wrap=False)
            with b_sheet:
                if st.button(
                    "Ficha",
                    icon=":material/visibility:",
                    type="secondary",
                    use_container_width=True,
                    key=f"market_{key_prefix}_inspect_{token}",
                ):
                    _inspect_asset_in_sheet(sheet.symbol)
                    st.rerun()
            with b_fav:
                if st.button(
                    "Guardado" if in_watchlist else "Mi lista",
                    icon=":material/bookmark_added:" if in_watchlist else ":material/bookmark_add:",
                    type="secondary",
                    use_container_width=True,
                    key=f"market_{key_prefix}_fav_{token}",
                ):
                    _toggle_watchlist_membership(store, sheet.symbol)
                    st.rerun()
            with b_sim:
                if st.button(
                    "Simular",
                    icon=":material/arrow_forward:",
                    type="primary",
                    use_container_width=True,
                    key=f"market_{key_prefix}_sim_{token}",
                ):
                    _dispatch_to_simulator(sheet.symbol)


def _render_asset_sheet(
    sheet: MarketAssetSheet,
    *,
    snapshot: MarketOverviewSnapshot,
    store: SessionStateStore,
) -> None:
    """Renderiza la ficha del activo en una sola superficie limpia, sin cajas anidadas."""
    _ = snapshot
    in_watchlist = is_ticker_in_watchlist(store, sheet.symbol)
    safe_sym = html.escape(sheet.symbol)
    safe_name = html.escape(sheet.name)
    safe_cat = html.escape(sheet.category)
    safe_ccy = html.escape(sheet.currency)
    safe_desc = html.escape(sheet.description_es)
    safe_price = html.escape(sheet.price_text)
    pill_1d = format_delta_pill_html(format_signed_pct(sheet.change_1d_pct))
    pill_30d_html = (
        f'<span class="qpa-sheet-delta-item">30D {format_delta_pill_html(format_signed_pct(sheet.change_30d_pct))}</span>'
        if sheet.change_30d_pct is not None
        else ""
    )
    saved_pill_html = (
        '<span class="qpa-pill-saved">En Mi lista</span>' if in_watchlist else ""
    )

    with st.container(key="qpa_market_asset_sheet"):
        info_col, action_col = st.columns([2.35, 1.0], vertical_alignment="center")
        with info_col:
            sheet_html = (
                '<div class="qpa-asset-sheet-body">'
                '<div class="qpa-asset-sheet-heading">'
                f'<span class="qpa-asset-sheet-symbol">{safe_sym}</span>'
                f'<span class="qpa-asset-sheet-name">{safe_name}</span>'
                f'<span class="qpa-pill-neutral">{safe_cat}</span>'
                f'<span class="qpa-pill-neutral">{safe_ccy}</span>'
                f"{saved_pill_html}"
                "</div>"
                '<div class="qpa-asset-sheet-pricing">'
                f'<span class="qpa-asset-sheet-price tabular-nums">{safe_price}</span>'
                f'<span class="qpa-sheet-delta-item">1D {pill_1d}</span>'
                f"{pill_30d_html}"
                "</div>"
                f'<p class="qpa-asset-sheet-desc">{safe_desc}</p>'
                "</div>"
            )
            st.markdown(sheet_html, unsafe_allow_html=True)
        with action_col:
            if st.button(
                "Abrir en Simulador",
                icon=":material/query_stats:",
                type="primary",
                use_container_width=True,
                key="market_quick_to_simulator_btn",
            ):
                _dispatch_to_simulator(sheet.symbol)
            if st.button(
                "Quitar de Mi lista" if in_watchlist else "Agregar a Mi lista",
                icon=":material/bookmark_added:" if in_watchlist else ":material/bookmark_add:",
                type="secondary",
                use_container_width=True,
                key="market_sheet_watchlist_btn",
            ):
                _toggle_watchlist_membership(store, sheet.symbol)
                st.rerun()


def _render_watchlist_section(
    store: SessionStateStore,
    snapshot: MarketOverviewSnapshot,
) -> None:
    """Renderiza la sección dedicada de `Mi lista` con estado vacío claro y acciones directas."""
    watchlist_symbols = list_watchlist_tickers(store)
    watchlist_sheets = build_watchlist_sheets(watchlist_symbols, snapshot)
    count = len(watchlist_sheets)
    count_label = "1 guardado" if count == 1 else f"{count} guardados"

    header_html = (
        '<div class="qpa-section-header-row">'
        '<div class="qpa-section-label" style="margin:0;">Mi lista</div>'
        f'<span class="qpa-pill-neutral">{html.escape(count_label)}</span>'
        "</div>"
    )
    st.markdown(header_html, unsafe_allow_html=True)

    if not watchlist_sheets:
        empty_html = (
            '<div class="qpa-watchlist-empty">'
            '<div class="qpa-watchlist-empty-title">Tu lista de seguimiento está vacía</div>'
            '<div class="qpa-watchlist-empty-copy">'
            "Guarda instrumentos con el botón <strong>Agregar a Mi lista</strong> desde el buscador, "
            "la ficha superior o las tarjetas por categoría para vigilarlos en tu sesión y simularlos en un clic."
            "</div>"
            "</div>"
        )
        st.markdown(empty_html, unsafe_allow_html=True)
        return

    for row_start in range(0, len(watchlist_sheets), 3):
        row_chunk = watchlist_sheets[row_start : row_start + 3]
        cols = st.columns(3)
        for col, sheet in zip(cols, row_chunk):
            token = _safe_key_token(sheet.symbol)
            safe_sym = html.escape(sheet.symbol)
            safe_name = html.escape(sheet.name)
            safe_cat = html.escape(sheet.category)
            safe_ccy = html.escape(sheet.currency)
            safe_price = html.escape(sheet.price_text)
            pill_1d = format_delta_pill_html(format_signed_pct(sheet.change_1d_pct))

            with col:
                with st.container(key=f"qpa_watchlist_card_{token}"):
                    card_html = (
                        '<div class="qpa-instrument-card-body">'
                        '<div class="qpa-instrument-card-top">'
                        '<div style="display:flex; align-items:center; gap:0.35rem; flex-wrap:wrap;">'
                        f'<span class="qpa-pill-tag" style="margin-bottom:0;">{safe_cat}</span>'
                        f'<span class="qpa-pill-neutral">{safe_ccy}</span>'
                        "</div>"
                        f"{pill_1d}"
                        "</div>"
                        f'<div class="qpa-card-value" style="margin-top:0.45rem;">{safe_sym}</div>'
                        f'<div class="qpa-instrument-card-name">{safe_name}</div>'
                        f'<div class="qpa-instrument-card-price tabular-nums">{safe_price}</div>'
                        "</div>"
                    )
                    st.markdown(card_html, unsafe_allow_html=True)
                    act_c1, act_c2 = st.columns(2, gap="small", wrap=False)
                    with act_c1:
                        if st.button(
                            "Ficha",
                            icon=":material/visibility:",
                            type="secondary",
                            use_container_width=True,
                            key=f"market_watchlist_inspect_{token}",
                        ):
                            _inspect_asset_in_sheet(sheet.symbol)
                            st.rerun()
                    with act_c2:
                        if st.button(
                            "Quitar",
                            icon=":material/bookmark_remove:",
                            type="secondary",
                            use_container_width=True,
                            key=f"market_watchlist_remove_{token}",
                        ):
                            remove_watchlist_ticker(store, sheet.symbol)
                            st.session_state["_market_toast_payload"] = (
                                f"{sheet.symbol} quitado de Mi lista.",
                                ":material/bookmark_remove:",
                            )
                            st.rerun()
                    if st.button(
                        "Simular",
                        icon=":material/arrow_forward:",
                        type="primary",
                        use_container_width=True,
                        key=f"market_watchlist_sim_{token}",
                    ):
                        _dispatch_to_simulator(sheet.symbol)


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


def render_market_view() -> None:
    """Renderiza la vista `Mercado` conectada exclusivamente a `services/`."""
    _flush_pending_market_toast()
    store = SessionStateStore(st.session_state)
    active_ticker = get_selected_ticker(st.session_state, default="VOO")

    with st.spinner("Consultando cotizaciones de mercado..."):
        snapshot = fetch_market_overview(overview_provider=_get_cached_market_overview)

    # 1. Encabezado estático compacto con insignia CDMX y botón discreto Actualizar en la misma fila
    with st.container(key="qpa_market_header_bar"):
        with st.container(key="qpa_market_status_row"):
            st.markdown(_build_market_status_pill_html(snapshot), unsafe_allow_html=True)
            refresh_clicked = st.button(
                "Actualizar",
                icon=":material/refresh:",
                type="secondary",
                key="market_refresh_btn",
                help=(
                    "Limpia el caché de 5 minutos y consulta precios recientes "
                    f"(última lectura: {snapshot.fetched_at_hms})."
                ),
            )
        st.markdown(_build_market_header_html(snapshot), unsafe_allow_html=True)

    if refresh_clicked:
        _get_cached_market_overview.clear()
        st.session_state["_market_toast_payload"] = (
            "Precios de mercado actualizados.",
            ":material/refresh:",
        )
        st.rerun()

    if not snapshot.any_live_data:
        st.caption(
            ":material/cloud_off: Sin conexión temporal con el proveedor de cotizaciones; "
            "el catálogo local permanece disponible para buscar, revisar fichas y enviar símbolos a Simulador."
        )

    # 2. Buscador inteligente centrado (catálogo local sin red + símbolo libre de Yahoo Finance)
    with st.container(key="qpa_market_search_panel"):
        search_col, go_col = st.columns([3.8, 1.05], vertical_alignment="center")
        with search_col:
            custom_raw = st.text_input(
                "Buscar instrumento o símbolo",
                value="",
                placeholder=(
                    "Busca por nombre, alias o símbolo de Yahoo Finance "
                    "(ej. Apple, S&P 500, Walmart, VOO, SPY)"
                ),
                key="market_custom_ticker_input",
                label_visibility="collapsed",
                icon=":material/search:",
            )
        with go_col:
            go_clicked = st.button(
                "Simular",
                icon=":material/arrow_forward:",
                type="primary",
                use_container_width=True,
                key="market_custom_ticker_btn",
            )

        if go_clicked:
            try:
                clear_dismissible_warning("market_search_warning")
                resolved_symbol = resolve_market_query_to_symbol(custom_raw)
                _dispatch_to_simulator(resolved_symbol)
            except MarketDataError as err:
                set_dismissible_warning("market_search_warning", str(err))

        render_dismissible_warning(
            "market_search_warning",
            close_button_key="market_search_warning_close_btn",
        )

        cleaned_query = custom_raw.strip()
        if cleaned_query:
            search_res = search_market_assets(cleaned_query, snapshot, limit=5)
            if search_res.catalog_matches:
                st.caption(
                    f"Coincidencias en el catálogo local ({len(search_res.catalog_matches)}) — "
                    "revisa su ficha, guárdalas en Mi lista o simula directo:"
                )
                for match_sheet in search_res.catalog_matches:
                    _render_search_result_row(
                        match_sheet,
                        store=store,
                        key_prefix="cat_hit",
                    )
            if search_res.free_symbol_sheet is not None:
                st.caption("Símbolo directo compatible con Yahoo Finance:")
                _render_search_result_row(
                    search_res.free_symbol_sheet,
                    store=store,
                    key_prefix="free_hit",
                    badge_override="Símbolo libre",
                )
            if not search_res.catalog_matches and search_res.free_symbol_sheet is None:
                st.caption(
                    "No encontramos coincidencias en el catálogo local ni un formato válido "
                    "de símbolo en Yahoo Finance. Prueba con otro nombre o código (ej. Apple, VOO, WALMEX.MX)."
                )
        else:
            st.caption(
                "Escribe el nombre de una empresa o índice (`apple`, `sp500`, `walmart`, `cetes`) "
                "o cualquier ticker libre de Yahoo Finance (`VOO`, `SPY`, `PLTR`)."
            )

    # 3. Ficha limpia del activo seleccionado (con Simular y Agregar/Quitar de Mi lista)
    try:
        active_sheet = build_market_asset_sheet(active_ticker, snapshot)
    except MarketDataError:
        active_sheet = build_market_asset_sheet("VOO", snapshot)
    _render_asset_sheet(active_sheet, snapshot=snapshot, store=store)

    # 4. Sección dedicada Mi lista (watchlist)
    _render_watchlist_section(store, snapshot)

    st.divider()

    # 5. Referencias principales (S&P 500, NASDAQ 100, IPC México y USD/MXN)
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
                f'<div class="qpa-card-label">{safe_name} <span style="opacity:0.75;">({safe_sym})</span></div>'
                '<div style="display:flex; align-items:baseline; justify-content:space-between; gap:0.5rem; flex-wrap:wrap;">'
                f'<div class="qpa-card-value">{safe_val}</div>'
                f"{delta_pill}"
                "</div>"
                f'<div class="qpa-card-meta">{safe_desc}</div>'
                "</div>"
            )
            st.markdown(idx_html, unsafe_allow_html=True)

    st.divider()

    # 6. Explorar por categoría + tarjetas cohesivas con Ficha, Mi lista y Simular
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

    st.markdown('<div class="qpa-section-label">Instrumentos destacados</div>', unsafe_allow_html=True)
    popular_items = select_popular_catalog_items(snapshot.catalog, active_category)

    if popular_items:
        pop_cols = st.columns(len(popular_items))
        for col, item in zip(pop_cols, popular_items):
            token = _safe_key_token(item.ticker)
            in_watchlist = is_ticker_in_watchlist(store, item.ticker)
            safe_ticker = html.escape(item.ticker)
            safe_name = html.escape(item.name)
            safe_cat = html.escape(item.category)
            safe_ccy = html.escape(item.currency)
            safe_desc = html.escape(item.description_es)
            safe_price = html.escape(format_catalog_price(item, include_currency=True))
            pill_1d = format_delta_pill_html(format_signed_pct(item.change_1d_pct))
            pill_30d = format_delta_pill_html(format_signed_pct(item.change_30d_pct))

            with col:
                with st.container(key=f"qpa_catalog_card_{token}"):
                    card_html = (
                        '<div class="qpa-instrument-card-body">'
                        '<div class="qpa-instrument-card-top">'
                        '<div style="display:flex; align-items:center; gap:0.35rem; flex-wrap:wrap;">'
                        f'<span class="qpa-pill-tag" style="margin-bottom:0;">{safe_cat}</span>'
                        f'<span class="qpa-pill-neutral">{safe_ccy}</span>'
                        "</div>"
                        f"{pill_1d}"
                        "</div>"
                        f'<div class="qpa-card-value" style="margin-top:0.45rem;">{safe_ticker}</div>'
                        f'<div class="qpa-instrument-card-name">{safe_name}</div>'
                        f'<div class="qpa-instrument-card-price tabular-nums">{safe_price}</div>'
                        f'<div class="qpa-card-meta">30D: {pill_30d}</div>'
                        f'<div class="qpa-instrument-card-desc">{safe_desc}</div>'
                        "</div>"
                    )
                    st.markdown(card_html, unsafe_allow_html=True)
                    sub_c1, sub_c2 = st.columns(2, gap="small", wrap=False)
                    with sub_c1:
                        if st.button(
                            "Ficha",
                            icon=":material/visibility:",
                            type="secondary",
                            use_container_width=True,
                            key=f"market_inspect_btn_{token}",
                        ):
                            _inspect_asset_in_sheet(item.ticker)
                            st.rerun()
                    with sub_c2:
                        if st.button(
                            "Guardado" if in_watchlist else "Mi lista",
                            icon=":material/bookmark_added:" if in_watchlist else ":material/bookmark_add:",
                            type="secondary",
                            use_container_width=True,
                            key=f"market_fav_btn_{token}",
                        ):
                            _toggle_watchlist_membership(store, item.ticker)
                            st.rerun()
                    if st.button(
                        "Simular",
                        icon=":material/arrow_forward:",
                        type="primary",
                        use_container_width=True,
                        key=f"market_popular_btn_{item.ticker}",
                    ):
                        _dispatch_to_simulator(item.ticker)

    st.divider()

    # 7. Desplegable 1: Catálogo completo y tabla comparativa
    with st.expander(
        "Catálogo completo y tabla comparativa",
        expanded=False,
        icon=":material/table_rows:",
    ):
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
            default_idx = (
                catalog_tickers.index(active_ticker) if active_ticker in catalog_tickers else 0
            )
            chosen_ticker = st.selectbox(
                "Elegir activo para Simulador",
                options=catalog_tickers,
                index=default_idx,
                key="market_dispatch_select",
            )

        catalog_df = build_catalog_table_dataframe(
            snapshot.catalog,
            active_category=active_category,
            query=query,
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
                f"Abrir {chosen_ticker} en Simulador",
                icon=":material/arrow_forward:",
                type="primary",
                use_container_width=True,
                key="market_dispatch_btn",
            ):
                _dispatch_to_simulator(chosen_ticker)

    # 8. Desplegable 2: Guía rápida educativa al final de la vista
    _render_quick_beginner_guide()


from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

if get_script_run_ctx(suppress_warning=True) is not None:
    render_market_view()
