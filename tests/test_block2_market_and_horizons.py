"""
Pruebas unitarias y de integración UI (100% con mocks, sin internet) para el Bloque 2 (v0.2):
    - `data/market_overview.py`: 4 referencias, 18 activos en 4 categorías (incluyendo Divisas),
      cálculo exacto 1D/30D, deduplicación de `MXN=X` y aislamiento de errores por símbolo.
    - `ui/horizon.py`: conversión `1 día = 1`, `1 mes = 21`, `1 año = 252` y límites `[5, 1260]`.
    - `ui/views/market.py` y `ui/views/analyzer.py`: marquee, guía educativa, buscador libre,
      plazos flexibles y contraste de controles segmentados en modo Oscuro.
"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from data.market_overview import (
    CURATED_CATALOG_SPEC,
    REFERENCE_INDICES_SPEC,
    build_market_overview,
    build_marquee_items,
    format_catalog_price,
    format_reference_price,
    format_signed_pct,
)
from ui.horizon import (
    MAX_HORIZON_DAYS,
    MIN_HORIZON_DAYS,
    convert_horizon_to_trading_days,
    convert_trading_days_to_unit_amount,
    format_horizon_equivalence_es,
)
from ui.styles import _build_theme_css

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"


@pytest.fixture(autouse=True)
def _clear_streamlit_caches_around_test() -> Generator[None, None, None]:
    """Limpia cachés de `@st.cache_data` antes y después para no contaminar `test_ui_smoke.py`."""
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _build_deterministic_3mo_series() -> pd.Series:
    """
    Construye una serie diaria de 50 días naturales con valores conocidos:
    - Todos los días iniciales = 80.0 (incluyendo `end - 30 días`)
    - Penúltima sesión = 100.0
    - Última sesión = 105.0
    => `last_price = 105.0`, `change_1d = +5.0% (0.05)`, `change_30d = +31.25% (0.3125)`.
    """
    dates = pd.date_range(start="2026-10-01", periods=50, freq="D")
    vals = np.full(50, 80.0, dtype=np.float64)
    vals[-2] = 100.0
    vals[-1] = 105.0
    return pd.Series(vals, index=dates, name="Close")


def _make_mock_ticker(series: pd.Series, currency: str = "USD") -> MagicMock:
    mock_t = MagicMock()
    mock_t.history.return_value = pd.DataFrame({"Close": series})
    mock_t.get_history_metadata.return_value = {"currency": currency}
    mock_t.info = {"shortName": "Activo Simulado", "currency": currency}
    return mock_t


def test_market_overview_catalog_categories_and_deduplicated_marquee() -> None:
    """Verifica referencias, 4 categorías (incluyendo Divisas), métricas 1D/30D y no duplicar `MXN=X`."""
    series = _build_deterministic_3mo_series()
    called_symbols: list[str] = []

    def _side_effect(symbol: str) -> MagicMock:
        called_symbols.append(symbol)
        return _make_mock_ticker(series, currency="USD")

    with patch("data.market_overview.yf.Ticker", side_effect=_side_effect):
        snapshot = build_market_overview()

    # 1. 4 referencias principales exactas
    ref_symbols = [r.symbol for r in snapshot.indices]
    assert ref_symbols == ["^GSPC", "^NDX", "^MXX", "MXN=X"]
    assert all(r.is_available for r in snapshot.indices)
    assert np.isclose(snapshot.indices[0].last_price or 0.0, 105.0)
    assert np.isclose(snapshot.indices[0].change_1d_pct or 0.0, 0.05)

    # 2. Catálogo curado dividido en las 4 categorías requeridas
    by_cat: dict[str, list[str]] = {}
    for item in snapshot.catalog:
        by_cat.setdefault(item.category, []).append(item.ticker)
        assert item.description_es.strip()
        assert np.isclose(item.last_price or 0.0, 105.0)
        assert np.isclose(item.change_1d_pct or 0.0, 0.05)
        assert np.isclose(item.change_30d_pct or 0.0, 0.3125)

    assert by_cat["ETFs"] == ["VOO", "QQQ", "VT", "IVVPESO.MX"]
    assert by_cat["Acciones"] == ["NVDA", "AAPL", "MSFT", "AMZN", "BRK-B", "NU", "TBBB"]
    assert by_cat["FIBRAs"] == ["FUNO11.MX", "FMTY14.MX", "FIBRAPL14.MX"]
    assert by_cat["Divisas"] == ["MXN=X", "COP=X", "EURUSD=X", "BRL=X"]

    # Divisas y activos .MX preservan su divisa curada exacta
    curr_map = {item.ticker: item.currency for item in snapshot.catalog}
    assert curr_map["IVVPESO.MX"] == "MXN"
    assert curr_map["FUNO11.MX"] == "MXN"
    assert curr_map["MXN=X"] == "MXN"
    assert curr_map["COP=X"] == "COP"
    assert curr_map["EURUSD=X"] == "USD"
    assert curr_map["BRL=X"] == "BRL"

    # 3. `MXN=X` se consulta una sola vez al proveedor y aparece una sola vez en el marquee
    assert called_symbols.count("MXN=X") == 1
    marquee_items = build_marquee_items(snapshot)
    marquee_symbols = [m.symbol for m in marquee_items]
    assert marquee_symbols.count("MXN=X") == 1
    assert "COP=X" in marquee_symbols
    assert "EURUSD=X" in marquee_symbols
    assert "BRL=X" in marquee_symbols
    assert len(marquee_items) == len({s.symbol for s in REFERENCE_INDICES_SPEC} | {c.ticker for c in CURATED_CATALOG_SPEC})


def test_market_overview_per_symbol_error_isolation_and_fallback() -> None:
    """Si algunos símbolos fallan o devuelven vacío, el resto sigue disponible sin excepción."""
    valid_series = _build_deterministic_3mo_series()
    one_row_series = valid_series.iloc[-1:]

    def _faulty_side_effect(symbol: str) -> MagicMock:
        if symbol == "NVDA":
            raise ConnectionError("Fallo simulado de red para NVDA")
        if symbol == "COP=X":
            empty_mock = MagicMock()
            empty_mock.history.return_value = pd.DataFrame()
            return empty_mock
        if symbol == "TBBB":
            return _make_mock_ticker(one_row_series)
        return _make_mock_ticker(valid_series)

    with patch("data.market_overview.yf.Ticker", side_effect=_faulty_side_effect):
        snapshot = build_market_overview()

    assert snapshot.any_live_data is True
    assert snapshot.has_partial_fallbacks is True

    cat_by_ticker = {q.ticker: q for q in snapshot.catalog}

    nvda = cat_by_ticker["NVDA"]
    assert nvda.is_available is False
    assert nvda.last_price is None
    assert format_catalog_price(nvda) == "—"
    assert format_signed_pct(nvda.change_1d_pct) == "—"

    cop = cat_by_ticker["COP=X"]
    assert cop.is_available is False
    assert format_catalog_price(cop, include_currency=True) == "—"

    tbbb = cat_by_ticker["TBBB"]
    assert tbbb.is_available is True
    assert tbbb.last_price == 105.0
    assert tbbb.change_1d_pct is None
    assert tbbb.change_30d_pct is None

    voo = cat_by_ticker["VOO"]
    assert voo.is_available is True
    assert np.isclose(voo.change_1d_pct or 0.0, 0.05)
    assert format_reference_price(snapshot.indices[0]) == "105.00 pts"


def test_horizon_conversion_bounds_and_unit_transitions() -> None:
    """Valida equivalencias `1 día = 1`, `1 mes = 21`, `1 año = 252` y límites `[5, 1260]`."""
    assert convert_horizon_to_trading_days(15, "Días") == 15
    assert convert_horizon_to_trading_days(1, "Meses") == 21
    assert convert_horizon_to_trading_days(6, "Meses") == 126
    assert convert_horizon_to_trading_days(1, "Años") == 252
    assert convert_horizon_to_trading_days(5, "Años") == 1260

    # Clamping defensivo a [MIN_HORIZON_DAYS=5, MAX_HORIZON_DAYS=1260]
    assert convert_horizon_to_trading_days(1, "Días") == MIN_HORIZON_DAYS == 5
    assert convert_horizon_to_trading_days(2500, "Días") == MAX_HORIZON_DAYS == 1260
    assert convert_horizon_to_trading_days(90, "Meses") == MAX_HORIZON_DAYS == 1260
    assert convert_horizon_to_trading_days(10, "Años") == MAX_HORIZON_DAYS == 1260

    # Transiciones suaves entre unidades
    assert convert_trading_days_to_unit_amount(252, "Meses") == 12
    assert convert_trading_days_to_unit_amount(126, "Días") == 126
    assert convert_trading_days_to_unit_amount(15, "Años") == 1

    # Leyendas explícitas en español
    assert "252 días hábiles" in format_horizon_equivalence_es(1, "Años")
    assert "126 días hábiles" in format_horizon_equivalence_es(6, "Meses")
    assert format_horizon_equivalence_es(45, "Días") == "45 días hábiles"

    with pytest.raises(ValueError):
        convert_horizon_to_trading_days(10, "Semanas")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        convert_horizon_to_trading_days(float("nan"), "Días")


def test_market_ui_live_marquee_guide_fx_and_custom_ticker_dispatch(
    brkb_like_prices: pd.Series,
) -> None:
    """Verifica marquee, guía con Divisas, filtro de Divisas y buscador libre hacia Trading."""
    mock_instance = _make_mock_ticker(brkb_like_prices, currency="USD")

    with patch("data.market_data.yf.Ticker", return_value=mock_instance):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception, f"Excepción en vista Mercado: {at.exception}"

        all_markdown = "\n".join(m.value for m in at.markdown)
        assert "qpa-market-hero" in all_markdown
        assert "qpa-marquee-viewport" in all_markdown
        assert "qpa-marquee-track-reverse" in all_markdown
        assert "animation-play-state: paused" in all_markdown
        # Verifica que MXN=X (USD/MXN) aparezca exactamente 2 veces en el HTML del marquee
        # (1 en la pista principal + 1 en la copia gemela de bucle continuo, sin duplicación extra)
        marquee_blocks = [m.value for m in at.markdown if '<div class="qpa-marquee-viewport"' in m.value]
        assert len(marquee_blocks) == 1
        assert marquee_blocks[0].count(">USD/MXN<") == 2
        assert "qpa-marquee-track-reverse" in marquee_blocks[0]

        # Ningún bloque HTML (div/table) debe tener líneas con 4+ espacios que disparen <pre><code> en CommonMark
        for md_elem in at.markdown:
            if md_elem.value.startswith("<div") or md_elem.value.startswith("<table"):
                for line in md_elem.value.splitlines():
                    assert not line.startswith("    "), f"Sangría peligrosa en HTML Markdown: {line!r}"

        # Alternar a modo Oscuro en Mercado y verificar que renderice sin excepción
        at.toggle(key="theme_dark_toggle").set_value(True).run()
        assert not at.exception
        assert at.session_state["theme_mode"] == "dark"

        # 2 desplegables discretos al final: Catálogo completo + Guía rápida con Divisas
        assert len(at.expander) == 2
        assert "Catálogo completo" in at.expander[0].label
        assert "Guía rápida" in at.expander[1].label
        assert "divisas" in at.expander[1].label.lower()

        # Filtrado por la nueva 4ta categoría "Divisas"
        at.button_group(key="market_quick_category").select("Divisas").run()
        assert not at.exception
        divisas_md = "\n".join(m.value for m in at.markdown)
        assert "COP=X" in divisas_md
        assert "EURUSD=X" in divisas_md
        assert "BRL=X" in divisas_md

        # Buscador directo de cualquier ticker personalizado hacia Trading
        at.text_input(key="market_custom_ticker_input").set_value("eurusd=x").run()
        at.button(key="market_custom_ticker_btn").click().run()

        assert not at.exception, f"Excepción tras buscador personalizado: {at.exception}"
        assert at.session_state["selected_ticker"] == "EURUSD=X"
        assert len(at.expander) == 2


def test_trading_flexible_horizon_units_and_dark_theme_css(
    brkb_like_prices: pd.Series,
) -> None:
    """Verifica selección de Meses/Días/Años en Trading y reglas CSS de contraste en modo Oscuro."""
    mock_instance = _make_mock_ticker(brkb_like_prices, currency="USD")

    with patch("data.market_data.yf.Ticker", return_value=mock_instance):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        at.switch_page("ui/views/analyzer.py").run()
        assert not at.exception

        # Por defecto: 1 Año = 252 días hábiles
        captions_init = "\n".join(c.value for c in at.caption)
        assert "252 días hábiles" in captions_init

        # Cambiar unidad a Meses y elegir 6 meses -> 126 días hábiles
        at.button_group(key="analyzer_horizon_unit").select("Meses").run()
        assert not at.exception
        at.number_input(key="analyzer_horizon_value").set_value(6).run()
        assert not at.exception

        captions_months = "\n".join(c.value for c in at.caption)
        assert "126 días hábiles" in captions_months
        assert "6 meses" in captions_months

        # Cambiar unidad a Días y elegir 30 días -> 30 días hábiles
        at.button_group(key="analyzer_horizon_unit").select("Días").run()
        assert not at.exception
        at.number_input(key="analyzer_horizon_value").set_value(30).run()
        assert not at.exception

        captions_days = "\n".join(c.value for c in at.caption)
        assert "30 días hábiles" in captions_days
        assert len(at.expander) == 2

    # Verificación estática del CSS en modo Oscuro y Claro (segmentados, botones secundarios y switch)
    dark_css = _build_theme_css("dark")
    assert 'section[data-testid="stSidebar"] [data-testid="stButtonGroup"] button' in dark_css
    assert "#4F46E5" in dark_css
    assert "#21262D" in dark_css
    assert "#1F2633" in dark_css
    assert "#F8FAFC" in dark_css
    assert "#2A3446" in dark_css
    assert "#E2E8F0" in dark_css
    assert ".st-key-theme_dock" in dark_css
    assert "input:checked + div" in dark_css

    light_css = _build_theme_css("light")
    assert "#E6EAF2" in light_css
    assert "#111827" in light_css
