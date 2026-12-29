"""
Pruebas unitarias y de integración UI (100% con mocks, sin red) para el Bloque 1 (v0.3 Base):
    - `requirements.txt`: versión fijada de `streamlit==` y presencia de `tzdata`.
    - `data/market_overview.py`: conversión determinista a `America/Mexico_City` con reloj simulado
      y etiqueta explícita `CDMX`.
    - `ui/views/` y `data/market_overview.py`: ausencia de texto engañoso "tiempo real".
    - `ui/styles.py`: estilos de alto contraste para alertas (`stAlert`) y `stToast` en Claro/Oscuro.
    - `ui/views/market.py` y `ui/views/portfolio.py`: confirmaciones transitorias vía `st.toast`.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from data.market_overview import (
    CDMX_TIMEZONE,
    build_market_overview,
    format_cdmx_time,
    format_cdmx_updated_label,
)
from ui.styles import _build_theme_css

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"


@pytest.fixture(autouse=True)
def _clear_streamlit_caches() -> Generator[None, None, None]:
    st.cache_data.clear()
    yield
    st.cache_data.clear()


def _make_mock_ticker(prices: pd.Series, currency: str = "USD") -> MagicMock:
    mock_t = MagicMock()
    mock_t.history.return_value = pd.DataFrame({"Close": prices})
    mock_t.get_history_metadata.return_value = {"currency": currency}
    mock_t.info = {"shortName": "Activo Simulado", "currency": currency}
    return mock_t


def test_requirements_pins_streamlit_and_includes_tzdata() -> None:
    """Verifica que `requirements.txt` fije `streamlit==` e incluya `tzdata`."""
    req_lines = [
        line.strip()
        for line in (ROOT_DIR / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line.startswith("streamlit==") for line in req_lines), (
        f"Streamlit no está fijado con '==': {req_lines}"
    )
    assert any(line.lower().startswith("tzdata") for line in req_lines), (
        f"Falta 'tzdata' en requirements.txt: {req_lines}"
    )


def test_cdmx_timezone_formatting_with_simulated_clock() -> None:
    """Valida conversión UTC -> America/Mexico_City sin depender de la hora local del sistema."""
    assert str(CDMX_TIMEZONE) == "America/Mexico_City"

    # UTC fijo en verano (México no aplica horario de verano desde 2022 -> UTC-6)
    utc_summer = datetime(2026, 6, 15, 20, 45, tzinfo=timezone.utc)
    assert format_cdmx_time(utc_summer) == "14:45 CDMX"
    assert format_cdmx_updated_label(utc_summer) == "Actualizado 14:45 CDMX"

    # Cruce de medianoche hacia atrás (02:10 UTC -> 20:10 CDMX del día anterior)
    utc_midnight = datetime(2026, 1, 15, 2, 10, tzinfo=timezone.utc)
    assert format_cdmx_time(utc_midnight) == "20:10 CDMX"

    # Datetime naive se interpreta como UTC de forma determinista
    naive_utc = datetime(2026, 11, 20, 18, 5)
    assert format_cdmx_time(naive_utc) == "12:05 CDMX"

    # Datetime con otro huso horario (UTC+2 -> 22:00+02:00 == 20:00 UTC == 14:00 CDMX)
    plus_two = datetime(2026, 7, 1, 22, 0, tzinfo=timezone(timedelta(hours=2)))
    assert format_cdmx_time(plus_two) == "14:00 CDMX"


def test_build_market_overview_uses_injected_clock_in_cdmx() -> None:
    """`build_market_overview(now=...)` propaga la hora formateada en CDMX al snapshot."""
    dates = pd.date_range(start="2026-10-01", periods=35, freq="D")
    series = pd.Series(np.linspace(90.0, 105.0, 35), index=dates, name="Close")
    fixed_utc = datetime(2026, 12, 1, 16, 30, tzinfo=timezone.utc)

    with patch("data.market_overview.yf.Ticker", return_value=_make_mock_ticker(series)):
        snapshot = build_market_overview(now=fixed_utc)

    assert snapshot.fetched_at_hms == "10:30 CDMX"


def test_no_misleading_tiempo_real_copy_in_views_or_market_overview() -> None:
    """Garantiza que no quede texto engañoso de 'tiempo real' en vistas ni panorama de mercado."""
    targets = [
        ROOT_DIR / "data" / "market_overview.py",
        *sorted((ROOT_DIR / "ui" / "views").glob("*.py")),
    ]
    offenders: list[str] = []
    for path in targets:
        content = path.read_text(encoding="utf-8")
        if "tiempo real" in content.lower():
            offenders.append(str(path.relative_to(ROOT_DIR)))
    assert not offenders, f"Se encontró texto 'tiempo real' en: {offenders}"


def test_alert_and_toast_css_support_light_and_dark_themes() -> None:
    """Verifica reglas CSS dedicadas y de alto contraste para alertas y toasts en ambos temas."""
    light_css = _build_theme_css("light")
    dark_css = _build_theme_css("dark")

    for css in (light_css, dark_css):
        assert '[data-testid="stAlert"]' in css
        assert '[data-testid="stAlertContainer"]' in css
        assert "stAlertContentInfo" in css
        assert "stAlertContentSuccess" in css
        assert "stAlertContentWarning" in css
        assert "stAlertContentError" in css
        assert '[data-testid="stToast"]' in css

    # Fondos oscuros explícitos en modo Oscuro (sin heredar fondos claros ilegibles)
    assert "#292012" in dark_css
    assert "#2C1619" in dark_css
    assert "#172033" in dark_css
    assert "#12261E" in dark_css

    # Fondos claros de alto contraste en modo Claro
    assert "#FFFBEB" in light_css
    assert "#FEF2F2" in light_css
    assert "#EEF2FF" in light_css
    assert "#ECFDF5" in light_css


def test_ui_cdmx_label_and_transient_toasts_without_network(
    brkb_like_prices: pd.Series,
) -> None:
    """Verifica etiqueta CDMX en Mercado y avisos `st.toast` en Mercado y Mi Portafolio."""
    mock_instance = _make_mock_ticker(brkb_like_prices, currency="USD")

    with patch("yfinance.Ticker", return_value=mock_instance):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception

        market_md = "\n".join(m.value for m in at.markdown)
        assert "CDMX" in market_md
        assert "tiempo real" not in market_md.lower()

        # Refrescar precios en Mercado dispara st.toast transitorio
        at.button(key="market_refresh_btn").click().run()
        assert not at.exception
        assert len(at.toast) == 1
        assert "actualizados" in at.toast[0].value.lower()

        # Cargar cartera de ejemplo en Mi Portafolio dispara st.toast transitorio
        at.switch_page("ui/views/portfolio.py").run()
        assert not at.exception
        portfolio_md = "\n".join(m.value for m in at.markdown)
        assert "tiempo real" not in portfolio_md.lower()

        at.button(key="portfolio_load_sample_btn").click().run()
        assert not at.exception
        assert len(at.toast) == 1
        assert "ejemplo" in at.toast[0].value.lower()
