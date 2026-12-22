"""
Punto de entrada principal multipágina — Quant Portfolio Agent (v0.2).

Responsabilidades exclusivas:
    1. Configuración de página, inyección global de estilos (`ui/styles.py`) y switch de tema al pie del sidebar.
    2. Inicialización y persistencia de estado compartido (`theme_mode`, `selected_ticker` y Modo Pro).
    3. Enrutamiento superior mediante `st.navigation(..., position="top")` (`Mercado`, `Mi Portafolio`, `Trading`).
"""

from __future__ import annotations

import streamlit as st

from ui.styles import inject_app_styles, normalize_theme_mode


def _on_theme_toggle_change() -> None:
    """Sincroniza el switch deslizable con `theme_mode` al primer clic sin lag."""
    st.session_state["theme_mode"] = (
        "dark" if bool(st.session_state.get("theme_dark_toggle", False)) else "light"
    )


def _init_shared_session_state() -> None:
    """Inicializa y preserva claves compartidas entre vistas durante la navegación."""
    st.session_state.setdefault("theme_mode", "light")
    st.session_state.setdefault(
        "theme_dark_toggle",
        normalize_theme_mode(st.session_state.get("theme_mode", "light")) == "dark",
    )

    defaults: dict[str, object] = {
        "selected_ticker": "VOO",
        "portfolio_base_currency": "MXN",
        "horizon_unit": "Años",
        "horizon_value": 1,
        "pro_confidence_level": 0.95,
        "pro_history_period": "5y",
        "pro_sim_method": "block_bootstrap",
        "pro_n_simulations": 3000,
        "pro_block_size": 20,
    }
    for key, default_val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = default_val
        else:
            # Reafirma la propiedad en el entrypoint para evitar limpieza al desmontar widgets
            st.session_state[key] = st.session_state[key]

    # Lista independiente por sesión de usuario (evita compartir referencias entre sesiones concurrentes)
    if "portfolio_positions" not in st.session_state or not isinstance(
        st.session_state["portfolio_positions"], list
    ):
        st.session_state["portfolio_positions"] = []
    else:
        st.session_state["portfolio_positions"] = list(st.session_state["portfolio_positions"])


def _render_theme_selector_footer() -> None:
    """Renderiza la cápsula compacta sol/luna anclada en la esquina inferior izquierda del sidebar."""
    current_mode = normalize_theme_mode(st.session_state.get("theme_mode", "light"))
    st.session_state["theme_dark_toggle"] = current_mode == "dark"

    with st.sidebar:
        with st.container(key="theme_dock"):
            col_sun, col_toggle, col_moon = st.columns(
                [1, 1, 1],
                vertical_alignment="center",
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


def main() -> None:
    st.set_page_config(
        page_title="Quant Portfolio Agent",
        page_icon=":material/monitoring:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_shared_session_state()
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
    trading_page = st.Page(
        "ui/views/analyzer.py",
        title="Trading",
        icon=":material/query_stats:",
    )

    navigation = st.navigation(
        [market_page, portfolio_page, trading_page],
        position="top",
    )
    navigation.run()
    _render_theme_selector_footer()


if __name__ == "__main__":
    main()
