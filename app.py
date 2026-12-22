"""
Punto de entrada principal multipágina — Quant Portfolio Agent (v0.2).

Responsabilidades exclusivas:
    1. Configuración de página e inyección global de estilos (`ui/styles.py`).
    2. Inicialización y persistencia de estado compartido (`selected_ticker` y Modo Pro).
    3. Enrutamiento lateral mediante `st.navigation` (`Mercado`, `Mi Portafolio`, `Analizador`).
"""

from __future__ import annotations

import streamlit as st

from ui.styles import inject_terminal_styles


def _init_shared_session_state() -> None:
    """Inicializa y preserva claves compartidas entre vistas durante la navegación."""
    defaults: dict[str, object] = {
        "selected_ticker": "VOO",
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


def main() -> None:
    st.set_page_config(
        page_title="Quant Portfolio Agent • v0.2",
        page_icon=":material/monitoring:",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_shared_session_state()
    inject_terminal_styles()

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
    analyzer_page = st.Page(
        "ui/views/analyzer.py",
        title="Analizador",
        icon=":material/query_stats:",
    )

    navigation = st.navigation(
        [market_page, portfolio_page, analyzer_page],
        position="sidebar",
    )
    navigation.run()


if __name__ == "__main__":
    main()
