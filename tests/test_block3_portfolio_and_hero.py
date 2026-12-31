"""
Pruebas unitarias y de integración UI (100% con mocks, sin red) para el Bloque 3 (cierre de v0.2):
    - Hero de `Mercado`: detección automática de `assets/market_hero.{jpg,jpeg,png,webp}` en base64,
      compresión en memoria, crédito a Pixabay y respaldo automático al fondo SVG si no existe imagen.
    - `data/portfolio_service.py`: contratos de posiciones, valuación multi-divisa (`MXN`, `USD`, `COP`),
      tipos de cambio `MXN=X` / `COP=X`, aislamiento de fallos por activo/FX, consolidación ponderada,
      cartera de ejemplo e importación/exportación CSV y Excel (`.xlsx`).
    - `ui/views/portfolio.py`: estado aislado por sesión, conservación estricta de `len(at.metric) == 4`,
      carga de ejemplo en 1 clic, gráficas Plotly duales Claro/Oscuro, alta/baja manual, despacho a
      `Trading`, cero sangrías HTML >= 4 espacios y cero emojis Unicode.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
import re
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from data.market_overview import MarketOverviewSnapshot
from data.portfolio_service import (
    PortfolioPosition,
    PortfolioValidationError,
    consolidate_positions,
    export_portfolio_csv,
    export_portfolio_excel,
    generate_portfolio_template_csv,
    generate_portfolio_template_excel,
    get_sample_portfolio,
    import_portfolio_file,
    parse_portfolio_csv,
    parse_portfolio_excel,
    remove_position_by_ticker,
    upsert_position,
    valuate_portfolio,
)
from ui.styles import _build_theme_css
from ui.views.market import (
    _PIXABAY_HERO_CREDIT_URL,
    _build_market_hero_html,
    _encode_hero_image_cached,
    resolve_market_hero_data_uri,
)
from ui.views.portfolio import (
    build_portfolio_allocation_figure,
    build_portfolio_pnl_bars_figure,
)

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
def _clear_caches_between_tests() -> Generator[None, None, None]:
    """Limpia cachés de Streamlit y LRU del hero antes y después de cada prueba."""
    st.cache_data.clear()
    _encode_hero_image_cached.cache_clear()
    yield
    st.cache_data.clear()
    _encode_hero_image_cached.cache_clear()


def _make_price_series(last_price: float, prev_price: float | None = None, n_days: int = 30) -> pd.Series:
    dates = pd.date_range(start="2026-11-01", periods=n_days, freq="D")
    vals = np.full(n_days, prev_price if prev_price is not None else last_price, dtype=np.float64)
    vals[-1] = last_price
    return pd.Series(vals, index=dates, name="Close")


def _make_mock_yf_ticker(last_price: float, currency: str = "USD", n_days: int = 30) -> MagicMock:
    series = _make_price_series(last_price=last_price, prev_price=last_price * 0.98, n_days=n_days)
    mock_t = MagicMock()
    mock_t.history.return_value = pd.DataFrame({"Close": series})
    mock_t.get_history_metadata.return_value = {"currency": currency}
    mock_t.info = {"shortName": "Instrumento Simulado", "currency": currency}
    return mock_t


def _dummy_market_snapshot() -> MarketOverviewSnapshot:
    return MarketOverviewSnapshot(
        indices=(),
        catalog=(),
        fetched_at_hms="12:30",
        any_live_data=True,
        has_partial_fallbacks=False,
    )


def test_market_hero_detects_real_and_custom_images_and_falls_back_to_svg(tmp_path: Path) -> None:
    """Verifica incrustación base64 + crédito Pixabay cuando existe imagen y fallback SVG cuando falta."""
    snap = _dummy_market_snapshot()

    # 1. Cuando el directorio no tiene imagen, retorna None y renderiza el SVG sin crédito ni excepción
    empty_assets = tmp_path / "empty_assets"
    empty_assets.mkdir()
    assert resolve_market_hero_data_uri(assets_dir=empty_assets) is None

    svg_html = _build_market_hero_html(snap, assets_dir=empty_assets)
    assert "<svg viewBox=" in svg_html
    assert "qpa-market-hero-bg-photo" not in svg_html
    assert "qpa-market-hero-credit" not in svg_html
    assert not any(line.startswith("    ") for line in svg_html.splitlines())

    # 2. Detección por extensión soportada (.png y .webp) y prioridad de nombres
    webp_assets = tmp_path / "webp_assets"
    webp_assets.mkdir()
    (webp_assets / "market_hero.webp").write_bytes(b"RIFF-fake-webp-payload")
    webp_uri = resolve_market_hero_data_uri(assets_dir=webp_assets)
    assert webp_uri is not None
    assert webp_uri.startswith("data:image/webp;base64,")

    photo_html = _build_market_hero_html(snap, assets_dir=webp_assets)
    assert "qpa-market-hero-bg-photo" in photo_html
    assert "qpa-market-hero-overlay-photo" in photo_html
    assert _PIXABAY_HERO_CREDIT_URL in photo_html
    assert "Imagen vía Pixabay" in photo_html
    assert "<svg" not in photo_html
    assert not any(line.startswith("    ") for line in photo_html.splitlines())

    # 3. Si existe assets/market_hero.jpg real en el repositorio, debe comprimirse a un URI ligero
    real_assets = ROOT_DIR / "assets"
    if (real_assets / "market_hero.jpg").is_file():
        real_uri = resolve_market_hero_data_uri(assets_dir=real_assets)
        assert real_uri is not None
        assert real_uri.startswith("data:image/jpeg;base64,")
        assert len(real_uri) < 550_000


def test_portfolio_multicurrency_valuation_across_mxn_usd_and_cop() -> None:
    """Valida conversión exacta entre USD, MXN y COP usando `MXN=X` y `COP=X`."""
    positions = [
        PortfolioPosition(ticker="VOO", shares=2.0, avg_cost=450.0, currency="USD"),       # Costo=900 USD, Hoy=1000 USD
        PortfolioPosition(ticker="FUNO11.MX", shares=100.0, avg_cost=20.0, currency="MXN"), # Costo=2000 MXN (100 USD), Hoy=2500 MXN (125 USD)
        PortfolioPosition(ticker="ICOLCAP", shares=10.0, avg_cost=40000.0, currency="COP"), # Costo=400,000 COP (100 USD), Hoy=480,000 COP (120 USD)
    ]

    quote_prices: dict[str, float] = {
        "VOO": 500.0,
        "FUNO11.MX": 25.0,
        "ICOLCAP": 48000.0,
        "MXN=X": 20.0,     # 1 USD = 20 MXN
        "COP=X": 4000.0,   # 1 USD = 4000 COP
    }

    def _mock_side_effect(symbol: str) -> MagicMock:
        return _make_mock_yf_ticker(quote_prices[symbol])

    with patch("data.portfolio_service.yf.Ticker", side_effect=_mock_side_effect):
        snap_usd = valuate_portfolio(positions, base_currency="USD", use_cache=False)
        snap_mxn = valuate_portfolio(positions, base_currency="MXN", use_cache=False)
        snap_cop = valuate_portfolio(positions, base_currency="COP", use_cache=False)

    # En USD: Costo = 900 + 100 + 100 = 1,100 USD | Valor = 1,000 + 125 + 120 = 1,245 USD | P&L = +145 USD
    assert snap_usd.asset_count == 3
    assert snap_usd.used_fx_fallback is False
    assert snap_usd.has_price_fallbacks is False
    assert np.isclose(snap_usd.total_cost_base, 1100.0)
    assert np.isclose(snap_usd.total_value_base, 1245.0)
    assert np.isclose(snap_usd.total_pnl_base, 145.0)
    assert np.isclose(snap_usd.total_pnl_pct, 145.0 / 1100.0)
    assert np.isclose(sum(p.weight_pct for p in snap_usd.positions), 100.0)

    # En MXN (1 USD = 20 MXN): Costo = 22,000 MXN | Valor = 24,900 MXN | P&L = +2,900 MXN
    assert np.isclose(snap_mxn.total_cost_base, 22_000.0)
    assert np.isclose(snap_mxn.total_value_base, 24_900.0)
    assert np.isclose(snap_mxn.total_pnl_base, 2_900.0)
    assert np.isclose(snap_mxn.total_pnl_pct, snap_usd.total_pnl_pct)
    assert np.isclose(sum(p.weight_pct for p in snap_mxn.positions), 100.0)

    # En COP (1 USD = 4000 COP): Costo = 4,400,000 COP | Valor = 4,980,000 COP | P&L = +580,000 COP
    assert np.isclose(snap_cop.total_cost_base, 4_400_000.0)
    assert np.isclose(snap_cop.total_value_base, 4_980_000.0)
    assert np.isclose(snap_cop.total_pnl_base, 580_000.0)
    assert np.isclose(snap_cop.total_pnl_pct, snap_usd.total_pnl_pct)
    assert np.isclose(sum(p.weight_pct for p in snap_cop.positions), 100.0)


def test_portfolio_per_asset_and_fx_fallbacks_isolate_errors() -> None:
    """Si un activo o un par FX falla en vivo, aplica respaldo sin romper la cartera ni perder capital."""
    positions = [
        PortfolioPosition(ticker="VOO", shares=4.0, avg_cost=500.0, currency="USD"),
        PortfolioPosition(ticker="NVDA", shares=10.0, avg_cost=120.0, currency="USD"),
    ]

    def _faulty_side_effect(symbol: str) -> MagicMock:
        if symbol == "NVDA":
            raise ConnectionError("Fallo simulado en NVDA")
        if symbol == "MXN=X":
            empty_mock = MagicMock()
            empty_mock.history.return_value = pd.DataFrame()
            return empty_mock
        return _make_mock_yf_ticker(550.0)

    with patch("data.portfolio_service.yf.Ticker", side_effect=_faulty_side_effect):
        snap = valuate_portfolio(positions, base_currency="MXN", use_cache=False)

    assert snap.has_price_fallbacks is True
    assert snap.fallback_tickers == ("NVDA",)
    assert snap.used_fx_fallback is True

    by_ticker = {p.ticker: p for p in snap.positions}
    assert by_ticker["VOO"].is_live_price is True
    assert by_ticker["NVDA"].is_live_price is False
    assert by_ticker["NVDA"].current_price_native is None
    assert np.isclose(by_ticker["NVDA"].effective_price_native, 120.0)
    assert np.isclose(by_ticker["NVDA"].pnl_money_base, 0.0)
    assert np.isclose(sum(p.weight_pct for p in snap.positions), 100.0)


def test_portfolio_consolidation_sample_and_csv_excel_roundtrip() -> None:
    """Valida consolidación ponderada, cartera de ejemplo, round-trip CSV/XLSX y errores en español."""
    # 1. Consolidación por costo promedio ponderado: (4*100 + 6*150) / 10 = 130.0
    merged = consolidate_positions(
        [
            PortfolioPosition("voo", 4.0, 100.0, "USD"),
            PortfolioPosition("VOO", 6.0, 150.0, "USD"),
        ]
    )
    assert len(merged) == 1
    assert merged[0].ticker == "VOO"
    assert np.isclose(merged[0].shares, 10.0)
    assert np.isclose(merged[0].avg_cost, 130.0)

    replaced = upsert_position(merged, PortfolioPosition("VOO", 3.0, 200.0, "USD"), mode="replace")
    assert len(replaced) == 1 and np.isclose(replaced[0].shares, 3.0)
    assert remove_position_by_ticker(replaced, "VOO") == []

    # 2. Cartera de ejemplo válida y realista
    sample = get_sample_portfolio()
    assert len(sample) >= 4
    sample_tickers = {p.ticker for p in sample}
    assert {"VOO", "NVDA", "IVVPESO.MX", "FUNO11.MX"}.issubset(sample_tickers)

    # 3. Round-trip CSV y Excel (.xlsx)
    csv_bytes = export_portfolio_csv(sample)
    parsed_from_csv = import_portfolio_file("mi_cartera.csv", csv_bytes)
    assert parsed_from_csv == sample

    xlsx_bytes = export_portfolio_excel(sample)
    parsed_from_xlsx = import_portfolio_file("mi_cartera.xlsx", xlsx_bytes)
    assert parsed_from_xlsx == sample

    # 4. Alias en español con punto y coma y formato monetario
    spanish_csv = (
        "Activo;Títulos;Precio promedio;Divisa\n"
        "brk.b;2.5;$420.50;usd\n"
        "funo11.mx;300;$21.40;mxn\n"
    )
    parsed_es = parse_portfolio_csv(spanish_csv)
    assert [p.ticker for p in parsed_es] == ["BRK-B", "FUNO11.MX"]
    assert np.isclose(parsed_es[0].shares, 2.5)
    assert np.isclose(parsed_es[0].avg_cost, 420.50)

    # 5. Plantillas vacías generan bytes válidos y fallan con mensaje claro si se importan sin llenar
    tpl_csv = generate_portfolio_template_csv()
    tpl_xlsx = generate_portfolio_template_excel()
    assert b"ticker,shares,avg_cost,currency" in tpl_csv
    assert tpl_xlsx[:2] == b"PK"

    with pytest.raises(PortfolioValidationError, match="no contiene posiciones"):
        parse_portfolio_csv(tpl_csv)
    with pytest.raises(PortfolioValidationError, match="no contiene posiciones"):
        parse_portfolio_excel(tpl_xlsx)

    # 6. Errores claros en español ante columnas faltantes, tipos inválidos, tickers o divisas
    with pytest.raises(PortfolioValidationError, match="Faltan columnas obligatorias"):
        parse_portfolio_csv("ticker,shares\nVOO,5\n")
    with pytest.raises(PortfolioValidationError, match="Fila 2"):
        parse_portfolio_csv("ticker,shares,avg_cost,currency\nVOO,-3,450,USD\n")
    with pytest.raises(PortfolioValidationError, match="no es un número válido"):
        parse_portfolio_csv("ticker,shares,avg_cost,currency\nVOO,cinco,450,USD\n")
    with pytest.raises(PortfolioValidationError, match="divisa 'EUR' no es compatible"):
        parse_portfolio_csv("ticker,shares,avg_cost,currency\nVOO,5,450,EUR\n")
    with pytest.raises(PortfolioValidationError, match="caracteres no válidos"):
        parse_portfolio_csv("ticker,shares,avg_cost,currency\nTICKER MALO!!,5,450,USD\n")
    with pytest.raises(PortfolioValidationError, match="no soportado"):
        import_portfolio_file("cartera.pdf", b"%PDF-1.4")


def test_portfolio_plotly_figures_adapt_to_light_and_dark_themes() -> None:
    """Verifica que las 2 gráficas de `Mi Portafolio` respeten `get_plotly_theme` en Claro y Oscuro."""
    sample = get_sample_portfolio()
    with patch("data.portfolio_service.yf.Ticker", return_value=_make_mock_yf_ticker(520.0)):
        snap = valuate_portfolio(sample, base_currency="MXN", use_cache=False)

    donut_light = build_portfolio_allocation_figure(snap, theme_mode="light")
    donut_dark = build_portfolio_allocation_figure(snap, theme_mode="dark")
    assert donut_light.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert donut_dark.layout.paper_bgcolor == "rgba(0,0,0,0)"
    assert donut_light.layout.font.color == "#111827"
    assert donut_dark.layout.font.color == "#E6EDF3"

    bars_light = build_portfolio_pnl_bars_figure(snap, theme_mode="light")
    bars_dark = build_portfolio_pnl_bars_figure(snap, theme_mode="dark")
    assert bars_light.layout.font.color == "#111827"
    assert bars_dark.layout.font.color == "#E6EDF3"
    assert len(bars_dark.data[0].x) == snap.asset_count


def test_portfolio_ui_live_flow_metrics_currency_crud_dark_mode_and_dispatch(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Prueba extremo a extremo `Mi Portafolio` con `AppTest` y mocks:
        - Estado inicial vacío con exactamente 4 `st.metric`.
        - Botón de 1 clic `Cargar cartera de ejemplo` manteniendo `len(at.metric) == 4`.
        - Cambio de moneda base `MXN` -> `USD` -> `COP`.
        - Alta manual y eliminación de activo.
        - Modo Oscuro sin sangrías HTML >= 4 espacios y despacho de un activo hacia `Trading`.
    """
    analyzer_mock = _make_mock_yf_ticker(520.0, n_days=len(brkb_like_prices))
    analyzer_mock.history.return_value = pd.DataFrame({"Close": brkb_like_prices})

    prices_by_symbol: dict[str, float] = {
        "VOO": 530.0,
        "NVDA": 142.0,
        "IVVPESO.MX": 110.0,
        "FUNO11.MX": 24.5,
        "MSFT": 440.0,
        "MXN=X": 20.0,
        "COP=X": 4100.0,
    }

    def _router_side_effect(symbol: str) -> MagicMock:
        if symbol in prices_by_symbol:
            # Si viene del Analizador (que requiere >= 126 observaciones), entregamos serie larga
            long_series = brkb_like_prices * (prices_by_symbol[symbol] / float(brkb_like_prices.iloc[-1]))
            m = MagicMock()
            m.history.return_value = pd.DataFrame({"Close": long_series})
            m.get_history_metadata.return_value = {"currency": "USD"}
            m.info = {"shortName": f"Mock {symbol}", "currency": "USD"}
            return m
        return analyzer_mock

    with patch("yfinance.Ticker", side_effect=_router_side_effect):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception

        # Verificar que el hero de Mercado renderiza sin excepción y sin sangrías HTML >= 4 espacios
        market_md = "\n".join(m.value for m in at.markdown)
        assert "qpa-market-hero" in market_md

        # Navegar a Mi Portafolio (estado inicial vacío aislado en session_state)
        at.switch_page("ui/views/portfolio.py").run()
        assert not at.exception, f"Excepción en Mi Portafolio vacío: {at.exception}"
        assert len(at.metric) == 4
        assert at.session_state["portfolio_positions"] == []
        assert at.metric[3].value == "0"

        # 1 clic en "Cargar cartera de ejemplo"
        at.button(key="portfolio_load_sample_btn").click().run()
        assert not at.exception, f"Excepción tras cargar cartera de ejemplo: {at.exception}"
        assert len(at.metric) == 4
        assert at.metric[3].value == "4"
        assert "MXN" in at.metric[0].value
        assert at.metric[0].value != "$0.00 MXN"

        # Cambiar moneda base a USD y luego a COP desde el selector global de la barra superior
        at.selectbox(key="topbar_base_currency").select("USD").run()
        assert not at.exception
        assert len(at.metric) == 4
        assert "USD" in at.metric[0].value

        at.selectbox(key="topbar_base_currency").select("COP").run()
        assert not at.exception
        assert len(at.metric) == 4
        assert "COP" in at.metric[0].value

        # Alta manual de posición (MSFT) -> sube a 5 activos
        at.text_input(key="portfolio_add_ticker").set_value("msft").run()
        at.number_input(key="portfolio_add_shares").set_value(3.0).run()
        at.number_input(key="portfolio_add_avg_cost").set_value(400.0).run()
        at.button(key="portfolio_add_btn").click().run()
        assert not at.exception
        assert len(at.metric) == 4
        assert at.metric[3].value == "5"

        # Eliminar MSFT -> regresa a 4 activos
        at.selectbox(key="portfolio_edit_ticker_select").select("MSFT").run()
        at.button(key="portfolio_remove_btn").click().run()
        assert not at.exception
        assert at.metric[3].value == "4"

        # Alternar a modo Oscuro en Mi Portafolio y verificar cero sangrías >= 4 espacios en HTML
        at.toggle(key="theme_dark_toggle").set_value(True).run()
        assert not at.exception
        assert at.session_state["theme_mode"] == "dark"
        assert len(at.metric) == 4

        for md_elem in at.markdown:
            if md_elem.value.startswith("<div") or md_elem.value.startswith("<table"):
                for line in md_elem.value.splitlines():
                    assert not line.startswith("    "), f"Sangría peligrosa en HTML Markdown: {line!r}"

        # Despacho rápido de un activo de la cartera hacia Trading
        at.selectbox(key="portfolio_holding_dispatch_select").select("NVDA").run()
        at.button(key="portfolio_holding_dispatch_btn").click().run()
        assert not at.exception, f"Excepción al despachar activo a Trading: {at.exception}"
        assert at.session_state["selected_ticker"] == "NVDA"


def test_full_codebase_data_and_ui_contains_zero_emojis_and_hero_css() -> None:
    """Garantiza cero emojis Unicode en `app.py`, `ui/**` y `data/**` y reglas CSS nuevas."""
    targets = [
        APP_PATH,
        *sorted((ROOT_DIR / "ui").rglob("*.py")),
        *sorted((ROOT_DIR / "data").rglob("*.py")),
    ]
    offenders: list[str] = []
    for path in targets:
        content = path.read_text(encoding="utf-8")
        match = _EMOJI_PATTERN.search(content)
        if match:
            offenders.append(f"{path.relative_to(ROOT_DIR)} (carácter {match.group(0)!r})")
    assert not offenders, f"Se detectaron emojis Unicode no permitidos: {offenders}"

    for mode in ("light", "dark"):
        css = _build_theme_css(mode)  # type: ignore[arg-type]
        assert ".qpa-market-hero-bg-photo" in css
        assert ".qpa-market-hero-overlay-photo" in css
        assert ".qpa-market-hero-credit" in css
        assert '[data-testid="stFileUploaderDropzone"]' in css
