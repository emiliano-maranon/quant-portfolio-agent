"""
Pruebas automatizadas del Bloque 5 (v0.3 Mercado, Ficha y Mi lista) — 100% con mocks y sin red:
    1. Retiro de elementos pesados de v0.2: ausencia total del hero con imagen externa (Pixabay /
       `assets/market_hero.*` / `.qpa-market-hero*`) y de la cinta bursátil animada (`.qpa-marquee*` /
       `@keyframes qpa-marquee-scroll*`), sustituidos por el encabezado estático compacto con hora
       `CDMX` y botón de actualizar precios con `st.toast`.
    2. Buscador inteligente sin red (`services/market_service.py`) + integración UI (`AppTest`):
       búsqueda por nombre común, alias o símbolo (`"apple"`, `"sp500"`, `"nvidia"`, `"walmart"`,
       `"VOO"`, `"cetes"`), inspección en la ficha del activo, despacho a `Simulador` tanto desde
       el catálogo como con cualquier símbolo libre de Yahoo Finance (`"PLTR"`), y alerta amarilla
       cerrable con botón `X` cuando el campo está vacío o tiene formato inválido.
    3. Flujo completo de `Mi lista` (watchlist) en `Mercado`: estado vacío claro, agregar desde
       buscador / ficha / tarjetas por categoría, prevención de duplicados, inspección en ficha,
       despacho directo a `Simulador`, eliminación y aislamiento estricto entre sesiones.
    4. Microajuste móvil del Bloque 4 en `ui/styles.py` (centrado exacto del texto en las 3 cápsulas
       superiores a `<= 768px` sin espacio residual izquierdo) y cumplimiento estricto de arquitectura
       (cero `st.sidebar`, cero emojis Unicode, cero `"tiempo real"`, cero imports directos de
       `data/` o `engine/` en `app.py` y `ui/views/`).
"""

from __future__ import annotations

import ast
from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
import re
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from services.market_service import (
    MarketDataError,
    build_market_asset_sheet,
    build_watchlist_sheets,
    fetch_market_overview,
    resolve_market_query_to_symbol,
    search_market_assets,
)
from ui.styles import _build_theme_css
from ui.views.market import _build_market_header_html, _build_market_status_pill_html

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2139"
    "]"
)


@pytest.fixture(autouse=True)
def _clear_streamlit_caches() -> Generator[None, None, None]:
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _make_mock_yf_router(base_series: pd.Series) -> MagicMock:
    """Construye un router determinista sin red para `yfinance.Ticker`."""
    prices_by_symbol: dict[str, float] = {
        "VOO": 530.0,
        "NVDA": 142.0,
        "AAPL": 228.0,
        "MSFT": 440.0,
        "SPY": 575.0,
        "PLTR": 88.5,
        "WALMEX.MX": 62.4,
        "FUNO11.MX": 24.5,
        "IVVPESO.MX": 110.0,
        "MXN=X": 20.0,
        "^GSPC": 5950.0,
        "^NDX": 21100.0,
        "^MXX": 51800.0,
    }

    def _side_effect(symbol: str) -> MagicMock:
        target_last = prices_by_symbol.get(symbol, 450.0)
        scaled = base_series * (target_last / float(base_series.iloc[-1]))
        ccy = "MXN" if symbol.endswith(".MX") else "USD"
        mock_t = MagicMock()
        mock_t.history.return_value = pd.DataFrame({"Close": scaled})
        mock_t.get_history_metadata.return_value = {"currency": ccy}
        mock_t.info = {"shortName": f"Mock {symbol}", "currency": ccy}
        return mock_t

    return MagicMock(side_effect=_side_effect)


def _extract_imported_root_packages(py_path: Path) -> set[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


# =============================================================================
# 1. Retiro de hero con imagen y de cinta bursátil animada + microajuste CSS móvil
# =============================================================================


def test_hero_image_and_animated_marquee_removed_from_market_css_and_assets(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Comprueba que el hero de Pixabay (`assets/market_hero.*`, `.qpa-market-hero*`) y la
    cinta animada (`.qpa-marquee*`, `@keyframes qpa-marquee-scroll*`) fueron retirados de
    `Mercado`, `ui/styles.py` y `assets/`, y que el texto de las 3 cápsulas móviles queda centrado.
    """
    assets_dir = ROOT_DIR / "assets"
    for hero_ext in ("jpg", "jpeg", "png", "webp"):
        assert not (assets_dir / f"market_hero.{hero_ext}").exists()

    market_source = (ROOT_DIR / "ui" / "views" / "market.py").read_text(encoding="utf-8")
    assert "pixabay" not in market_source.lower()
    assert "qpa-market-hero" not in market_source
    assert "qpa-marquee" not in market_source

    for mode in ("light", "dark"):
        css = _build_theme_css(mode)  # type: ignore[arg-type]
        assert ".qpa-market-hero" not in css
        assert ".qpa-marquee" not in css
        assert "qpa-marquee-scroll" not in css
        # Nuevas clases de Bloque 5 presentes en ambos temas
        assert ".qpa-market-header" in css
        assert ".st-key-qpa_market_search_panel" in css
        assert ".st-key-qpa_market_asset_sheet" in css
        assert ".qpa-watchlist-empty" in css
        assert "border-left: 4px" not in css
        assert ".st-key-qpa_market_status_row" in css
        # Microajuste Bloque 4: centrado exacto de cápsulas móviles sin hueco izquierdo del ícono
        assert "gap: 0 !important;" in css
        assert "justify-content: center !important;" in css
        assert "text-align: center !important;" in css
        assert ':has([data-testid="stIconMaterial"]):not(:has([data-testid="stMarkdownContainer"]))' in css

    router = _make_mock_yf_router(brkb_like_prices)
    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        rendered_md = "\n".join(m.value for m in at.markdown)
        assert "qpa-market-header" in rendered_md
        assert "qpa-market-status-pill" in rendered_md
        assert at.button(key="market_refresh_btn").label == "Actualizar"
        assert "#### Acceso rápido" not in rendered_md
        assert "CDMX" in rendered_md
        assert "qpa-market-hero" not in rendered_md
        assert "qpa-marquee-viewport" not in rendered_md
        assert "pixabay" not in rendered_md.lower()


# =============================================================================
# 2. Buscador inteligente local sin red + soporte de símbolo libre en services/
# =============================================================================


def test_market_service_search_resolution_and_asset_sheets_without_network(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Valida en `services/market_service.py` que la búsqueda y resolución por nombre común,
    alias, ticker de catálogo y símbolo libre de Yahoo Finance opere con cero llamadas de red.
    """
    router = _make_mock_yf_router(brkb_like_prices)
    fixed_now = datetime(2026, 12, 31, 20, 15, tzinfo=timezone.utc)
    with patch("yfinance.Ticker", router):
        snapshot = fetch_market_overview(now=fixed_now)

    with patch("yfinance.Ticker", side_effect=AssertionError("Prohibido tocar red en buscador local")):
        # Resolución directa por nombre común, alias, clase accionaria y ticker libre
        assert resolve_market_query_to_symbol("apple") == "AAPL"
        assert resolve_market_query_to_symbol("sp500") == "VOO"
        assert resolve_market_query_to_symbol("S&P 500") == "VOO"
        assert resolve_market_query_to_symbol("nvidia") == "NVDA"
        assert resolve_market_query_to_symbol("walmart") == "WALMEX.MX"
        assert resolve_market_query_to_symbol("WALMART MÉXICO") == "WALMEX.MX"
        assert resolve_market_query_to_symbol("VOO") == "VOO"
        assert resolve_market_query_to_symbol("brk.b") == "BRK-B"
        assert resolve_market_query_to_symbol("pltr") == "PLTR"
        assert resolve_market_query_to_symbol("DIS") == "DIS"

        with pytest.raises(MarketDataError):
            resolve_market_query_to_symbol("   ")
        with pytest.raises(MarketDataError):
            resolve_market_query_to_symbol("TICKER MALO!!")

        # Respuesta estructurada para coincidencias locales vs símbolo libre
        apple_res = search_market_assets("apple", snapshot)
        assert apple_res.catalog_matches[0].symbol == "AAPL"
        assert apple_res.catalog_matches[0].has_live_quote is True
        assert apple_res.free_symbol_sheet is None  # 'apple' es alias exacto; no sugiere ticker falso APPLE

        sp_res = search_market_assets("sp500", snapshot)
        sp_syms = [m.symbol for m in sp_res.catalog_matches]
        assert "VOO" in sp_syms and "IVVPESO.MX" in sp_syms
        assert sp_res.free_symbol_sheet is None

        free_res = search_market_assets("pltr", snapshot)
        assert free_res.catalog_matches == ()
        assert free_res.free_symbol_sheet is not None
        assert free_res.free_symbol_sheet.symbol == "PLTR"
        assert free_res.free_symbol_sheet.is_catalog_instrument is False
        assert free_res.free_symbol_sheet.category == "Símbolo libre"

        # Enriquecimiento de fichas para catálogo extendido (WALMEX.MX) y Mi lista deduplicada
        walmex_sheet = build_market_asset_sheet("walmex.mx", snapshot)
        assert walmex_sheet.symbol == "WALMEX.MX"
        assert walmex_sheet.currency == "MXN"
        assert walmex_sheet.is_catalog_instrument is True
        assert "Walmart" in walmex_sheet.name

        wl_sheets = build_watchlist_sheets(["voo", "PLTR", "VOO", "walmex.mx"], snapshot)
        assert [s.symbol for s in wl_sheets] == ["VOO", "PLTR", "WALMEX.MX"]


# =============================================================================
# 3. Flujo UI en Mercado: buscar (catálogo y libre), ficha, alerta X y Simulador
# =============================================================================


def test_market_ui_search_catalog_free_ticker_inspect_sheet_and_empty_warning(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Prueba extremo a extremo en `Mercado`:
        - Alerta amarilla cerrable con `X` al pulsar `Simular` vacío.
        - Búsqueda por alias/nombre (`"walmart"`, `"apple"`), inspección en ficha y despacho a `Simulador`.
        - Búsqueda y despacho de un símbolo libre de Yahoo Finance (`"pltr"`).
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        # 1. Alerta cerrable con X cuando se intenta simular vacío
        at.button(key="market_custom_ticker_btn").click().run()
        assert not at.exception
        assert "market_search_warning" in at.session_state
        at.button(key="market_search_warning_close_btn").click().run()
        assert not at.exception
        assert "market_search_warning" not in at.session_state

        # 2. Escribir "walmart" -> muestra coincidencia local WALMEX.MX -> abrir en Ficha del activo
        at.text_input(key="market_custom_ticker_input").set_value("walmart").run()
        assert not at.exception
        assert at.button(key="market_cat_hit_inspect_WALMEX_MX").label == "Ficha"

        at.button(key="market_cat_hit_inspect_WALMEX_MX").click().run()
        assert not at.exception
        assert at.session_state["selected_ticker"] == "WALMEX.MX"
        sheet_md = "\n".join(m.value for m in at.markdown)
        assert 'qpa-asset-sheet-symbol">WALMEX.MX<' in sheet_md
        assert "Walmart de México" in sheet_md
        assert "#### Acceso rápido" not in sheet_md

        # 3. Buscar "apple" y simular directo desde la coincidencia del catálogo -> navega con AAPL
        at.text_input(key="market_custom_ticker_input").set_value("apple").run()
        assert not at.exception
        at.button(key="market_cat_hit_sim_AAPL").click().run()
        assert not at.exception
        assert at.session_state["selected_ticker"] == "AAPL"
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in at.markdown)

        # 4. Regresar a Mercado y simular un símbolo libre de Yahoo Finance ("pltr")
        at.button(key="topbar_nav_market").click().run()
        assert not at.exception
        at.text_input(key="market_custom_ticker_input").set_value("pltr").run()
        assert not at.exception
        assert at.button(key="market_free_hit_inspect_PLTR").label == "Ficha"

        at.button(key="market_free_hit_sim_PLTR").click().run()
        assert not at.exception
        assert at.session_state["selected_ticker"] == "PLTR"
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in at.markdown)


# =============================================================================
# 4. Flujo completo de Mi lista en UI + aislamiento entre sesiones
# =============================================================================


def test_market_ui_watchlist_add_deduplicate_remove_simulate_and_session_isolation(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Valida en `AppTest` el flujo completo de `Mi lista` en `Mercado`:
        - Estado inicial vacío claro (`0 guardados`).
        - Agregar desde la ficha (`VOO`), desde tarjeta destacada (`NVDA`) y desde buscador (`WALMEX.MX`).
        - Cero duplicados en `watchlist_tickers`.
        - Quitar activos y simular directamente desde `Mi lista`.
        - Aislamiento estricto frente a una segunda sesión concurrente (`AppTest` independiente).
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        session_a = AppTest.from_file(APP_PATH, default_timeout=25)
        session_a.run()
        assert not session_a.exception

        # Estado vacío inicial
        assert session_a.session_state["watchlist_tickers"] == []
        init_md = "\n".join(m.value for m in session_a.markdown)
        assert "Tu lista de seguimiento está vacía" in init_md
        assert "0 guardados" in init_md

        # 1. Agregar activo activo (VOO) desde el botón de la Ficha del activo
        assert session_a.button(key="market_sheet_watchlist_btn").label == "Agregar a Mi lista"
        session_a.button(key="market_sheet_watchlist_btn").click().run()
        assert not session_a.exception
        assert session_a.session_state["watchlist_tickers"] == ["VOO"]
        assert session_a.button(key="market_sheet_watchlist_btn").label == "Quitar de Mi lista"

        # 2. Agregar NVDA desde su tarjeta en Instrumentos destacados
        session_a.button(key="market_fav_btn_NVDA").click().run()
        assert not session_a.exception
        assert session_a.session_state["watchlist_tickers"] == ["VOO", "NVDA"]
        assert session_a.button(key="market_fav_btn_NVDA").label == "Guardado"

        # 3. Buscar "sp500" -> VOO ya aparece como "Guardado" (sin duplicarse); agregar SPY desde buscador
        session_a.text_input(key="market_custom_ticker_input").set_value("sp500").run()
        assert not session_a.exception
        assert session_a.button(key="market_cat_hit_fav_VOO").label == "Guardado"
        session_a.button(key="market_cat_hit_fav_SPY").click().run()
        assert not session_a.exception
        assert session_a.session_state["watchlist_tickers"] == ["VOO", "NVDA", "SPY"]

        populated_md = "\n".join(m.value for m in session_a.markdown)
        assert "3 guardados" in populated_md
        assert "Tu lista de seguimiento está vacía" not in populated_md

        # 4. Una segunda sesión independiente arranca con Mi lista completamente vacía
        session_b = AppTest.from_file(APP_PATH, default_timeout=25)
        session_b.run()
        assert not session_b.exception
        assert session_b.session_state["watchlist_tickers"] == []
        assert session_a.session_state["watchlist_tickers"] == ["VOO", "NVDA", "SPY"]

        # 5. Quitar VOO desde la sección dedicada de Mi lista en sesión A
        session_a.text_input(key="market_custom_ticker_input").set_value("").run()
        session_a.button(key="market_watchlist_remove_VOO").click().run()
        assert not session_a.exception
        assert session_a.session_state["watchlist_tickers"] == ["NVDA", "SPY"]

        # 6. Inspeccionar SPY en la ficha desde Mi lista y alternar a Modo Oscuro sin errores ni sangrías >= 4 espacios
        session_a.button(key="market_watchlist_inspect_SPY").click().run()
        assert not session_a.exception
        assert session_a.session_state["selected_ticker"] == "SPY"

        session_a.toggle(key="theme_dark_toggle").set_value(True).run()
        assert not session_a.exception
        assert session_a.session_state["theme_mode"] == "dark"
        for md_elem in session_a.markdown:
            if md_elem.value.startswith("<div") or md_elem.value.startswith("<table"):
                for line in md_elem.value.splitlines():
                    assert not line.startswith("    "), f"Sangría peligrosa en HTML: {line!r}"

        # 7. Simular NVDA directamente desde su tarjeta en Mi lista
        session_a.button(key="market_watchlist_sim_NVDA").click().run()
        assert not session_a.exception
        assert session_a.session_state["selected_ticker"] == "NVDA"
        assert any('<h1 class="qpa-title">Simulador</h1>' in m.value for m in session_a.markdown)


# =============================================================================
# 5. Candados arquitectónicos vigentes (AST, emojis, sidebar, tiempo real)
# =============================================================================


def test_block5_architecture_locks_sidebar_emojis_and_honest_copy() -> None:
    """
    Garantiza todos los candados arquitectónicos tras el rediseño de `Mercado`:
        - `services/` nunca importa `streamlit` ni `ui`.
        - `app.py` y `ui/views/*.py` solo coordinan mediante `services/` (cero `data/` o `engine/`).
        - Cero `st.sidebar` en `app.py` y `ui/**/*.py`.
        - Cero emojis Unicode en `app.py`, `ui/**`, `services/**` y `data/**`.
        - Cero `"tiempo real"` en `ui/views/*.py` y `data/market_overview.py`.
    """
    for svc_file in sorted((ROOT_DIR / "services").rglob("*.py")):
        roots = _extract_imported_root_packages(svc_file)
        assert not (roots & {"streamlit", "ui"}), (
            f"{svc_file.relative_to(ROOT_DIR)} importa módulos de UI prohibidos: {roots}"
        )

    view_entrypoints = [
        APP_PATH,
        *(p for p in sorted((ROOT_DIR / "ui" / "views").glob("*.py")) if p.name != "__init__.py"),
    ]
    for view_file in view_entrypoints:
        roots = _extract_imported_root_packages(view_file)
        assert "services" in roots
        assert not (roots & {"data", "engine"}), (
            f"{view_file.relative_to(ROOT_DIR)} importa data/ o engine/ directamente: {roots}"
        )

    for ui_file in [APP_PATH, *sorted((ROOT_DIR / "ui").rglob("*.py"))]:
        src = ui_file.read_text(encoding="utf-8")
        assert "st.sidebar" not in src
        tree = ast.parse(src, filename=str(ui_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "sidebar":
                pytest.fail(f"Uso prohibido de .sidebar en {ui_file.relative_to(ROOT_DIR)}")

    for code_file in [
        APP_PATH,
        *sorted((ROOT_DIR / "ui").rglob("*.py")),
        *sorted((ROOT_DIR / "services").rglob("*.py")),
        *sorted((ROOT_DIR / "data").rglob("*.py")),
    ]:
        content = code_file.read_text(encoding="utf-8")
        emoji_match = _EMOJI_PATTERN.search(content)
        assert emoji_match is None, (
            f"Emoji detectado en {code_file.relative_to(ROOT_DIR)}: {emoji_match.group(0)!r}"
        )

    for copy_target in [
        ROOT_DIR / "data" / "market_overview.py",
        *sorted((ROOT_DIR / "ui" / "views").glob("*.py")),
    ]:
        assert "tiempo real" not in copy_target.read_text(encoding="utf-8").lower()
