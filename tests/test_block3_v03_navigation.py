"""
Pruebas automatizadas del Bloque 3 (v0.3 Navegación + correcciones QA visual 1440 px / 390 px) — 100% con mocks y sin red:
    1. Análisis estático (AST y texto): cero usos de `st.sidebar` en `app.py` y `ui/**`,
       `initial_sidebar_state="collapsed"`, `st.navigation(..., position="hidden")` gobernado desde
       una única barra superior (`qpa_topbar`), ocultación CSS total del sidebar y ausencia de
       interruptor `Aprender / Pro` en la barra.
    2. Reglas CSS de Modo Claro y Modo Oscuro: `padding-top` anti-recorte en móvil (`<= 768px`),
       estilizado oscuro explícito de `[data-baseweb="select"]` y `stSelectbox` / `stSelectboxVirtualDropdown`,
       pista y borde visibles en `st.toggle` apagado, `fill: none` en íconos `?` (`stTooltipIcon`),
       mayor luminosidad de textos secundarios (`#AAB4C8`) y alerta amarilla cerrable en una sola fila.
    3. Navegación horizontal visible y clicable con exactamente 3 vistas (`Mercado`, `Mi Portafolio`,
       `Simulador`), cero elementos en `at.sidebar`, ausencia de `Trading` en etiquetas visibles y
       botón limpio `"Simular"` en `Mercado`.
    4. Control único de moneda activa visible (sin pastilla duplicada `Moneda: MXN`) sincronizado
       bidireccionalmente con `Mi Portafolio`, y cambio de tema Claro/Oscuro desde `Ajustes`.
    5. Alerta amarilla cerrable con botón `X` (`:material/close:`) cuando se pulsa `Simular` con el
       buscador vacío en `Mercado`, que desaparece al pulsar `X` o al enviar un símbolo válido.
    6. Conservación e interactividad al 100% de todos los controles migrados al cuerpo de cada vista.
"""

from __future__ import annotations

import ast
from collections.abc import Generator
from pathlib import Path
import re
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from ui.styles import DARK_PALETTE, _TOUCH_TOOLTIP_BRIDGE_HTML, _build_theme_css

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"
UI_DIR = ROOT_DIR / "ui"

_TRADING_WORD_RE = re.compile(r"\btrading\b", re.IGNORECASE)


@pytest.fixture(autouse=True)
def _clear_streamlit_caches_around_test() -> Generator[None, None, None]:
    """Limpia cachés de `@st.cache_data` antes y después de cada prueba."""
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _make_mock_yf_router(base_series: pd.Series) -> MagicMock:
    """Construye un router determinista sin red para `yfinance.Ticker`."""
    prices_by_symbol: dict[str, float] = {
        "VOO": 530.0,
        "MSFT": 440.0,
        "NVDA": 142.0,
        "SPY": 575.0,
        "FUNO11.MX": 24.5,
        "IVVPESO.MX": 110.0,
        "MXN=X": 20.0,
        "COP=X": 4100.0,
    }

    def _side_effect(symbol: str) -> MagicMock:
        target_last = prices_by_symbol.get(symbol, 500.0)
        scaled = base_series * (target_last / float(base_series.iloc[-1]))
        ccy = "MXN" if symbol.endswith(".MX") else "USD"
        mock_t = MagicMock()
        mock_t.history.return_value = pd.DataFrame({"Close": scaled})
        mock_t.get_history_metadata.return_value = {"currency": ccy}
        mock_t.info = {"shortName": f"Activo {symbol}", "currency": ccy}
        return mock_t

    return MagicMock(side_effect=_side_effect)


def _collect_visible_ui_strings(at: AppTest) -> list[str]:
    """Extrae todos los textos y etiquetas visibles de la vista activa en `AppTest`."""
    texts: list[str] = []
    for md in at.markdown:
        val = str(md.value)
        if not val.lstrip().startswith("<style>"):
            texts.append(val)
    for cap in at.caption:
        texts.append(str(cap.value))
    for btn in at.button:
        texts.append(str(btn.label))
    for dl in at.download_button:
        texts.append(str(dl.label))
    for sb in at.selectbox:
        texts.append(str(sb.label))
    for ti in at.text_input:
        texts.append(str(ti.label))
        if ti.placeholder:
            texts.append(str(ti.placeholder))
    for ni in at.number_input:
        texts.append(str(ni.label))
    for sl in at.slider:
        texts.append(str(sl.label))
    for ss in at.select_slider:
        texts.append(str(ss.label))
    for tg in at.toggle:
        texts.append(str(tg.label))
    for rd in at.radio:
        texts.append(str(rd.label))
    for exp in at.expander:
        texts.append(str(exp.label))
    for met in at.metric:
        texts.append(str(met.label))
        texts.append(str(met.value))
    return texts


# =============================================================================
# 1. Análisis estático (AST + texto + CSS)
# =============================================================================


def test_zero_st_sidebar_in_ast_and_source_across_app_and_ui() -> None:
    """Garantiza por AST y por texto que `app.py` y `ui/**/*.py` no usen `st.sidebar`."""
    targets = [APP_PATH, *sorted(UI_DIR.rglob("*.py"))]
    assert len(targets) >= 8

    for py_file in targets:
        source = py_file.read_text(encoding="utf-8")
        assert "st.sidebar" not in source, (
            f"Se encontró referencia textual a st.sidebar en {py_file.relative_to(ROOT_DIR)}"
        )

        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "sidebar":
                pytest.fail(
                    f"Uso prohibido del atributo `.sidebar` en {py_file.relative_to(ROOT_DIR)} "
                    f"(línea {node.lineno})"
                )


def test_app_page_config_single_topbar_three_views_and_no_learn_pro_switch() -> None:
    """
    Verifica por AST en `app.py`:
        - `st.set_page_config(..., initial_sidebar_state="collapsed")`.
        - Exactamente 3 páginas en `st.Page`: `Mercado` (`default=True`), `Mi Portafolio`, `Simulador`.
        - `st.navigation(..., position="hidden")` para evitar doble barra en 1440 px y evitar que
          Streamlit colapse las 3 vistas al sidebar oculto en 390 px.
        - Ausencia de interruptor `Aprender / Pro` y ausencia de pastilla redundante `Moneda: ` en `app.py`.
    """
    source = APP_PATH.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(APP_PATH))

    sidebar_state_values: list[str] = []
    page_specs: list[tuple[str, str, bool]] = []
    nav_positions: list[str] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func_name = node.func.attr if isinstance(node.func, ast.Attribute) else None

        if func_name == "set_page_config":
            for kw in node.keywords:
                if kw.arg == "initial_sidebar_state" and isinstance(kw.value, ast.Constant):
                    sidebar_state_values.append(str(kw.value.value))

        elif func_name == "Page":
            path_arg = (
                str(node.args[0].value)
                if node.args and isinstance(node.args[0], ast.Constant)
                else ""
            )
            title_val = ""
            is_default = False
            for kw in node.keywords:
                if kw.arg == "title" and isinstance(kw.value, ast.Constant):
                    title_val = str(kw.value.value)
                elif kw.arg == "default" and isinstance(kw.value, ast.Constant):
                    is_default = bool(kw.value.value)
            page_specs.append((path_arg, title_val, is_default))

        elif func_name == "navigation":
            for kw in node.keywords:
                if kw.arg == "position" and isinstance(kw.value, ast.Constant):
                    nav_positions.append(str(kw.value.value))

    assert sidebar_state_values == ["collapsed"]
    assert page_specs == [
        ("ui/views/market.py", "Mercado", True),
        ("ui/views/portfolio.py", "Mi Portafolio", False),
        ("ui/views/analyzer.py", "Simulador", False),
    ]
    assert nav_positions == ["hidden"]

    lowered_app = source.lower()
    assert "aprender" not in lowered_app, (
        "Prohibido incluir un interruptor Aprender/Pro en la barra superior de app.py."
    )
    assert "qpa-currency-pill" not in source
    assert "Moneda:" not in source


def test_sidebar_hidden_mobile_padding_and_dark_mode_select_toggle_tooltip_css() -> None:
    """
    Verifica en `ui/styles.py`:
        - Ocultación total del sidebar y controles colapsados.
        - `padding-top` suficiente en `.stMainBlockContainer` y `@media (max-width: 768px)` (sin recorte a 390 px).
        - Barra superior horizontal sin envolver las 3 pestañas (`.st-key-qpa_topbar_nav` con `flex-wrap: nowrap`).
        - Estilizado oscuro explícito de `[data-baseweb="select"]`, `stSelectbox`, `stSelectboxVirtualDropdown`,
          `st.toggle` apagado (`#334155`), `stTooltipIcon` (`fill: none !important;`), texto secundario
          luminoso (`#AAB4C8`) y alerta cerrable en una sola fila (`flex-wrap: nowrap !important`).
    """
    assert DARK_PALETTE["muted"] == "#AAB4C8"
    assert "qpa-touch-tooltip-bridge" in _TOUCH_TOOLTIP_BRIDGE_HTML
    assert "pointerdown" in _TOUCH_TOOLTIP_BRIDGE_HTML

    for mode in ("light", "dark"):
        css = _build_theme_css(mode)  # type: ignore[arg-type]
        assert '[data-testid="stSidebar"]' in css
        assert '[data-testid="collapsedControl"]' in css
        assert '[data-testid="stSidebarCollapsedControl"]' in css
        assert '[data-testid="stExpandSidebarButton"]' in css
        assert "display: none !important;" in css
        assert ".stMainBlockContainer" in css
        assert '[data-testid="stMainBlockContainer"]' in css
        assert "padding-top: 4.5rem !important;" in css
        assert ".st-key-qpa_topbar" in css
        assert ".st-key-qpa_topbar_nav" in css
        assert "grid-template-columns: 1fr auto 1fr !important;" in css
        assert "grid-template-columns: 1fr 1.28fr 1fr !important;" in css
        assert "grid-template-columns: 46fr 54fr !important;" in css
        assert "text-overflow: clip !important;" in css
        assert "@media (min-width: 769px)" in css
        assert "@media (max-width: 768px)" in css
        assert "overflow-x: hidden !important;" in css
        assert '[data-baseweb="select"]' in css
        assert '[data-baseweb="popover"]' in css
        assert '[data-testid="stSelectbox"] .react-aria-Group' in css
        assert '[data-testid="stSelectboxVirtualDropdown"]' in css
        assert '[role="option"]' in css
        assert "label.react-aria-SwitchButton:not([data-selected]) > span + div" in css
        assert '[data-testid="stTooltipIcon"] svg' in css
        assert "fill: none !important;" in css
        assert "z-index: 1000050 !important;" in css
        assert '[class*="st-key-qpa_dismissible_warning_"]' in css

    dark_css = _build_theme_css("dark")
    assert "#334155" in dark_css
    assert "#AAB4C8" in dark_css
    assert "#CBD5E1" in dark_css


# =============================================================================
# 2. Navegación horizontal en barra única, ausencia de Trading y copia "Simular"
# =============================================================================


def test_three_views_unified_topbar_buttons_zero_sidebar_and_zero_trading_labels(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Comprueba que las 3 pestañas horizontales en `qpa_topbar` naveguen entre vistas,
    que `len(at.sidebar) == 0` y que no quede ninguna etiqueta `Trading` ni `"Simular en Simulador"`.
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        # 1. Mercado (vista por defecto) y botones de navegación visibles en qpa_topbar
        assert len(at.sidebar) == 0
        assert at.button(key="topbar_nav_market").label == "Mercado"
        assert at.button(key="topbar_nav_portfolio").label == "Mi Portafolio"
        assert at.button(key="topbar_nav_simulator").label == "Simulador"

        market_texts = _collect_visible_ui_strings(at)
        assert not any(_TRADING_WORD_RE.search(t) for t in market_texts), (
            f"Quedó texto 'Trading' visible en Mercado: {[t for t in market_texts if _TRADING_WORD_RE.search(t)]}"
        )
        assert not any("Simular en Simulador" in t for t in market_texts)
        assert at.button(key="market_custom_ticker_btn").label == "Simular"
        assert at.button(key="market_quick_to_simulator_btn").label == "Abrir en Simulador"
        assert at.selectbox(key="market_dispatch_select").label == "Elegir activo para Simulador"
        assert "en Simulador" in at.button(key="market_dispatch_btn").label

        # 2. Navegar a Mi Portafolio haciendo clic directo en la pestaña superior de qpa_topbar
        at.button(key="topbar_nav_portfolio").click().run()
        assert not at.exception
        assert len(at.sidebar) == 0
        at.button(key="portfolio_load_sample_btn").click().run()
        assert not at.exception
        assert len(at.sidebar) == 0

        portfolio_texts = _collect_visible_ui_strings(at)
        assert not any(_TRADING_WORD_RE.search(t) for t in portfolio_texts), (
            f"Quedó texto 'Trading' visible en Mi Portafolio: {[t for t in portfolio_texts if _TRADING_WORD_RE.search(t)]}"
        )
        assert at.button(key="portfolio_to_analyzer_btn").label == "Abrir en Simulador"
        assert (
            at.selectbox(key="portfolio_holding_dispatch_select").label
            == "Simular riesgo de uno de tus activos en Simulador"
        )
        assert "en Simulador" in at.button(key="portfolio_holding_dispatch_btn").label

        # 3. Navegar a Simulador haciendo clic directo en la pestaña superior de qpa_topbar
        at.button(key="topbar_nav_simulator").click().run()
        assert not at.exception
        assert len(at.sidebar) == 0
        simulator_texts = _collect_visible_ui_strings(at)
        assert not any(_TRADING_WORD_RE.search(t) for t in simulator_texts), (
            f"Quedó texto 'Trading' visible en Simulador: {[t for t in simulator_texts if _TRADING_WORD_RE.search(t)]}"
        )
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in at.markdown)

        # Regresar a Mercado desde la pestaña superior de qpa_topbar
        at.button(key="topbar_nav_market").click().run()
        assert not at.exception
        assert any("qpa-market-hero" in m.value for m in at.markdown)


def test_topbar_single_currency_control_sync_and_settings_theme_switch(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Valida el selector único de moneda en la barra superior (sin pastilla duplicada `Moneda: MXN`),
    su sincronización bidireccional con `Mi Portafolio` y el cambio Claro/Oscuro desde `Ajustes`.
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        # Moneda inicial MXN en el selector único (cero pastilla duplicada "Moneda: MXN")
        assert at.session_state["portfolio_base_currency"] == "MXN"
        assert at.selectbox(key="topbar_base_currency").value == "MXN"
        assert not any("Moneda: MXN" in m.value for m in at.markdown)

        # Cambiar moneda desde la barra superior a USD -> impacta sesión y Mi Portafolio
        # (y Mi Portafolio NO renderiza ningún control duplicado de Moneda base en el cuerpo)
        at.selectbox(key="topbar_base_currency").select("USD").run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "USD"
        assert at.selectbox(key="topbar_base_currency").value == "USD"

        at.button(key="topbar_nav_portfolio").click().run()
        assert not at.exception
        assert not any(bg.key == "portfolio_base_ccy_control" for bg in at.button_group)
        assert "USD" in at.metric[0].value
        assert len(at.html) >= 1

        # Cambiar moneda desde la barra superior estando en Mi Portafolio a COP -> persiste en Simulador
        at.selectbox(key="topbar_base_currency").select("COP").run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "COP"
        assert at.selectbox(key="topbar_base_currency").value == "COP"
        assert "COP" in at.metric[0].value

        at.button(key="topbar_nav_simulator").click().run()
        assert not at.exception
        assert at.selectbox(key="topbar_base_currency").value == "COP"

        # Cambio de tema Claro -> Oscuro -> Claro desde el menú Ajustes
        assert at.session_state["theme_mode"] == "light"
        assert any("Tema activo: **Claro**" in c.value for c in at.caption)

        at.toggle(key="theme_dark_toggle").set_value(True).run()
        assert not at.exception
        assert at.session_state["theme_mode"] == "dark"
        assert any("color-scheme: dark;" in m.value for m in at.markdown)
        assert any("Tema activo: **Oscuro**" in c.value for c in at.caption)

        at.toggle(key="theme_dark_toggle").set_value(False).run()
        assert not at.exception
        assert at.session_state["theme_mode"] == "light"
        assert any("color-scheme: light;" in m.value for m in at.markdown)
        assert any("Tema activo: **Claro**" in c.value for c in at.caption)


# =============================================================================
# 3. Alerta amarilla cerrable con botón X en Mercado
# =============================================================================


def test_market_empty_search_shows_dismissible_warning_and_closes_on_x_or_valid_symbol(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Valida que pulsar `Simular` con campo vacío en `Mercado` muestre la alerta amarilla
    cerrable con botón `X` (`:material/close:`), que desaparezca al pulsar la `X`, y que
    también se limpie automáticamente al enviar un símbolo válido.
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception
        assert "market_search_warning" not in at.session_state

        # 1. Clic en "Simular" con el buscador vacío -> aparece la alerta amarilla cerrable con botón X
        at.button(key="market_custom_ticker_btn").click().run()
        assert not at.exception
        assert "market_search_warning" in at.session_state
        warning_text = str(at.session_state["market_search_warning"])
        assert warning_text
        assert any(warning_text in m.value for m in at.markdown)
        close_btn = at.button(key="market_search_warning_close_btn")
        assert close_btn is not None

        # 2. Clic en el botón X -> limpia el estado y la alerta desaparece de inmediato
        close_btn.click().run()
        assert not at.exception
        assert "market_search_warning" not in at.session_state
        assert not any(warning_text in m.value for m in at.markdown)
        close_keys = [b.key for b in at.button]
        assert "market_search_warning_close_btn" not in close_keys

        # 3. Disparar de nuevo la alerta y luego enviar un símbolo válido -> limpia la alerta y navega
        at.button(key="market_custom_ticker_btn").click().run()
        assert "market_search_warning" in at.session_state

        at.text_input(key="market_custom_ticker_input").set_value("spy").run()
        at.button(key="market_custom_ticker_btn").click().run()
        assert not at.exception
        assert "market_search_warning" not in at.session_state
        assert at.session_state["selected_ticker"] == "SPY"
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in at.markdown)


# =============================================================================
# 4. Verificación exhaustiva de controles migrados del sidebar al cuerpo
# =============================================================================


def test_all_migrated_controls_operate_in_view_bodies_without_loss(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Garantiza que cada control, input, botón y caption que antes vivía en `st.sidebar`
    siga presente y 100% operativo en el cuerpo principal de `Mercado`, `Mi Portafolio` y `Simulador`.
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        # A. Controles migrados en Mercado: Acceso rápido, captions de activo/caché y botón a Simulador
        market_md = "\n".join(m.value for m in at.markdown)
        market_caps = "\n".join(c.value for c in at.caption)
        assert "#### Acceso rápido" in market_md
        assert "Activo seleccionado: `VOO`" in market_caps
        assert "Caché automática de 5 min" in market_caps

        at.button(key="market_quick_to_simulator_btn").click().run()
        assert not at.exception
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in at.markdown)

        # B. Controles migrados en Mi Portafolio: Ir a Simulador, buscador rápido, botón y caption de sesión
        at.button(key="topbar_nav_portfolio").click().run()
        assert not at.exception
        port_md = "\n".join(m.value for m in at.markdown)
        port_caps = "\n".join(c.value for c in at.caption)
        assert "#### Ir a Simulador" in port_md
        assert "Moneda base activa: `MXN`" in port_caps
        assert "Cartera privada en tu sesión actual." in port_caps

        at.text_input(key="portfolio_quick_ticker").set_value("msft").run()
        at.button(key="portfolio_to_analyzer_btn").click().run()
        assert not at.exception
        assert at.session_state["selected_ticker"] == "MSFT"

        # C. Controles migrados en Simulador: parámetros, plazo, meta/límite, Modo Pro y descargas PDF/Excel
        assert len(at.sidebar) == 0
        sim_md = "\n".join(m.value for m in at.markdown)
        sim_caps = "\n".join(c.value for c in at.caption)
        assert "#### Configurar simulación" in sim_md
        assert "Ajusta el activo, tu monto y el plazo para ver escenarios." in sim_caps
        assert "#### Meta y límite" in sim_md
        assert "#### Descargar reporte" in sim_md
        assert "Uso estrictamente educativo y cuantitativo." in sim_caps

        # Modificar símbolo, monto, plazo, meta, límite y toggle de Modo Pro en el cuerpo del Simulador
        at.text_input(key="_analyzer_ticker_input").set_value("spy").run()
        at.number_input(key="analyzer_investment_amount").set_value(2500.0).run()
        at.button_group(key="analyzer_horizon_unit").select("Meses").run()
        at.number_input(key="analyzer_horizon_value").set_value(6).run()
        at.slider(key="analyzer_target_gain_pct").set_value(20).run()
        at.slider(key="analyzer_stop_loss_pct").set_value(12).run()
        at.toggle(key="analyzer_show_pro_default").set_value(True).run()
        assert not at.exception

        assert at.session_state["selected_ticker"] == "SPY"
        updated_md = "\n".join(m.value for m in at.markdown)
        updated_caps = "\n".join(c.value for c in at.caption)
        assert "$2,500.00" in updated_md
        assert "126 días hábiles" in updated_caps

        # Controles internos de Modo Pro y botones de descarga PDF/Excel siguen presentes y operativos
        assert at.radio(key="pro_confidence_level").value == 0.95
        assert at.selectbox(key="pro_history_period").value == "5y"
        assert at.selectbox(key="pro_sim_method").value == "block_bootstrap"
        assert at.select_slider(key="pro_n_simulations").value == 3000
        assert at.slider(key="pro_block_size").value == 20
        assert at.download_button(key="analyzer_download_pdf_btn").label == "PDF"
        assert at.download_button(key="analyzer_download_excel_btn").label == "Excel"
