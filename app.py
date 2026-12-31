"""
Punto de entrada principal multipágina — Quant Portfolio Agent (v0.3).

Responsabilidades exclusivas:
    1. Configuración de página con barra lateral colapsada y oculta globalmente (`ui/styles.py`).
    2. Inicialización y persistencia de estado compartido (`theme_mode`, `selected_ticker`, moneda y Modo Pro).
    3. Enrutamiento oculto (`st.navigation(..., position="hidden")`) gobernado desde una única barra
       superior unificada (`qpa_topbar`):
       - Escritorio (`> 768px`): 1 fila balanceada en 3 zonas con las 3 vistas centradas y
         buscador compacto de divisa + `Ajustes` a la derecha sin solapamientos.
       - Móvil (`<= 768px`): 2 filas explícitas (Fila 1 con los nombres completos `Mercado`,
         `Mi Portafolio`, `Simulador`; Fila 2 con buscador de divisa y `Ajustes` lado a lado).
"""

from __future__ import annotations

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from services.portfolio_service import (
    FEATURED_CURRENCY_CODES,
    SUPPORTED_CURRENCIES,
    format_currency_option_label,
    get_currency_spec,
    search_currencies,
)
from services.storage import SessionStateStore, initialize_session_state
from ui.styles import inject_app_styles, normalize_theme_mode

_QUICK_SUGGESTION_CODES: tuple[str, ...] = FEATURED_CURRENCY_CODES[:9]


def _on_theme_toggle_change() -> None:
    """Sincroniza el interruptor de Ajustes con `theme_mode` al primer clic sin retraso."""
    st.session_state["theme_mode"] = (
        "dark" if bool(st.session_state.get("theme_dark_toggle", False)) else "light"
    )


def _apply_topbar_currency(currency_code: str) -> None:
    """Actualiza la divisa base en `SessionStateStore` y limpia el filtro de búsqueda."""
    if currency_code in SUPPORTED_CURRENCIES:
        clean_ccy = SessionStateStore(st.session_state).set_base_currency(currency_code)
        st.session_state["topbar_base_currency"] = clean_ccy
        st.session_state["topbar_currency_search"] = ""


def _on_topbar_currency_change() -> None:
    """Sincroniza el catálogo desplegable de moneda con el estado de sesión."""
    raw_ccy = st.session_state.get("topbar_base_currency")
    if raw_ccy in SUPPORTED_CURRENCIES:
        clean_ccy = SessionStateStore(st.session_state).set_base_currency(str(raw_ccy))
        st.session_state["topbar_base_currency"] = clean_ccy
        st.session_state["topbar_currency_search"] = ""


def _init_shared_session_state() -> SessionStateStore:
    """Inicializa y preserva claves compartidas entre vistas durante la navegación."""
    st.session_state.setdefault("theme_mode", "light")
    st.session_state.setdefault(
        "theme_dark_toggle",
        normalize_theme_mode(st.session_state.get("theme_mode", "light")) == "dark",
    )
    st.session_state.setdefault("topbar_currency_search", "")
    return initialize_session_state(st.session_state)


def _render_currency_picker_popover(active_currency: str) -> None:
    """Renderiza el buscador compacto de divisas ISO con sugerencias rápidas y filtro libre."""
    active_spec = get_currency_spec(active_currency)
    active_desc = (
        f"{active_spec.name_es} ({active_spec.symbol})"
        if active_spec is not None
        else active_currency
    )

    with st.popover(
        active_currency,
        icon=":material/payments:",
        key="topbar_currency_popover",
        help=f"Divisa base activa ({active_currency} — {active_desc}). Busca por nombre, país o código ISO.",
    ):
        st.markdown("**Moneda base**")
        st.caption(f"Activa en tu sesión: **{active_currency}** — {active_desc}")

        search_query = st.text_input(
            "Buscar divisa por nombre, país o código ISO",
            placeholder="Escribe euro, brasil, libra, japon, BRL...",
            key="topbar_currency_search",
            label_visibility="collapsed",
            icon=":material/search:",
        )

        cleaned_query = search_query.strip()
        if not cleaned_query:
            st.caption("Sugerencias principales")
            with st.container(key="topbar_currency_suggestions"):
                for row_start in range(0, len(_QUICK_SUGGESTION_CODES), 3):
                    row_codes = _QUICK_SUGGESTION_CODES[row_start : row_start + 3]
                    cols = st.columns(3, gap="small", wrap=False)
                    for col, code in zip(cols, row_codes):
                        spec = get_currency_spec(code)
                        tooltip = f"{spec.name_es} ({spec.symbol})" if spec is not None else code
                        with col:
                            st.button(
                                code,
                                key=f"topbar_ccy_pick_{code}",
                                type="primary" if code == active_currency else "secondary",
                                use_container_width=True,
                                help=tooltip,
                                on_click=_apply_topbar_currency,
                                args=(code,),
                            )
        else:
            matches = search_currencies(cleaned_query, limit=6)
            if matches:
                st.caption("Resultados — haz clic para elegir divisa")
                with st.container(key="topbar_currency_matches"):
                    for spec in matches:
                        st.button(
                            f"{spec.code} — {spec.name_es} ({spec.symbol})",
                            key=f"topbar_ccy_pick_{spec.code}",
                            type="primary" if spec.code == active_currency else "secondary",
                            use_container_width=True,
                            on_click=_apply_topbar_currency,
                            args=(spec.code,),
                        )
            else:
                st.caption(
                    "Sin coincidencias para tu búsqueda. Prueba con otro país, moneda o código ISO (ej. EUR, Brasil, Libra)."
                )

        st.caption("Catálogo ISO completo")
        st.selectbox(
            "Moneda activa",
            options=list(SUPPORTED_CURRENCIES),
            format_func=format_currency_option_label,
            key="topbar_base_currency",
            on_change=_on_topbar_currency_change,
            label_visibility="collapsed",
        )


def _render_top_utility_bar(
    store: SessionStateStore,
    *,
    market_page: StreamlitPage,
    portfolio_page: StreamlitPage,
    simulator_page: StreamlitPage,
    active_page: StreamlitPage,
) -> None:
    """Renderiza la barra superior única con vistas centradas en escritorio y 2 filas en móvil."""
    current_mode = normalize_theme_mode(st.session_state.get("theme_mode", "light"))
    st.session_state["theme_dark_toggle"] = current_mode == "dark"

    active_currency = store.get_base_currency()
    st.session_state["topbar_base_currency"] = active_currency
    mode_label_es = "Oscuro" if current_mode == "dark" else "Claro"

    nav_items: tuple[tuple[str, str, str, StreamlitPage], ...] = (
        ("topbar_nav_market", "Mercado", ":material/candlestick_chart:", market_page),
        ("topbar_nav_portfolio", "Mi Portafolio", ":material/account_balance_wallet:", portfolio_page),
        ("topbar_nav_simulator", "Simulador", ":material/query_stats:", simulator_page),
    )

    with st.container(key="qpa_topbar"):
        with st.container(key="qpa_topbar_nav"):
            for btn_key, label, icon, target_page in nav_items:
                is_current = active_page == target_page
                if st.button(
                    label,
                    icon=icon,
                    type="primary" if is_current else "secondary",
                    key=btn_key,
                ):
                    if not is_current:
                        st.switch_page(target_page)

        with st.container(key="qpa_topbar_actions"):
            _render_currency_picker_popover(active_currency)

            with st.popover(
                "Ajustes",
                icon=":material/settings:",
                key="topbar_settings_popover",
            ):
                st.markdown("**Apariencia**")
                st.caption("Alterna entre tema Claro y Oscuro.")
                with st.container(key="theme_dock"):
                    col_sun, col_toggle, col_moon = st.columns(
                        [1, 1, 1],
                        vertical_alignment="center",
                        wrap=False,
                    )
                    with col_sun:
                        st.markdown(":material/light_mode:")
                    with col_toggle:
                        st.toggle(
                            "Tema oscuro",
                            key="theme_dark_toggle",
                            on_change=_on_theme_toggle_change,
                            label_visibility="collapsed",
                        )
                    with col_moon:
                        st.markdown(":material/dark_mode:")
                st.caption(f"Tema activo: **{mode_label_es}**")


def main() -> None:
    st.set_page_config(
        page_title="Quant Portfolio Agent",
        page_icon=":material/monitoring:",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    store = _init_shared_session_state()
    inject_app_styles(st.session_state["theme_mode"])

    market_page = st.Page(
        "ui/views/market.py",
        title="Mercado",
        icon=":material/candlestick_chart:",
        default=True,
    )
    portfolio_page = st.Page(
        "ui/views/portfolio.py",
        title="Mi Portafolio",
        icon=":material/account_balance_wallet:",
    )
    simulator_page = st.Page(
        "ui/views/analyzer.py",
        title="Simulador",
        icon=":material/query_stats:",
    )

    navigation = st.navigation(
        [market_page, portfolio_page, simulator_page],
        position="hidden",
    )
    _render_top_utility_bar(
        store=store,
        market_page=market_page,
        portfolio_page=portfolio_page,
        simulator_page=simulator_page,
        active_page=navigation,
    )
    navigation.run()


if __name__ == "__main__":
    main()
