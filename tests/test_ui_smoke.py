"""Pruebas de humo extremo a extremo de `app.py` multipágina (v0.2) con `AppTest`."""

from __future__ import annotations

from pathlib import Path
import re
from unittest.mock import MagicMock, patch
import pandas as pd
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parent.parent
APP_PATH = ROOT_DIR / "app.py"

# Bloques Unicode estándar de emojis y pictogramas decorativos
_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2139"  # ℹ️ base symbol
    "]"
)


def _mock_yfinance_ticker(prices: pd.Series, short_name: str = "Vanguard S&P 500 ETF") -> MagicMock:
    mock_df = pd.DataFrame({"Close": prices})
    mock_ticker_instance = MagicMock()
    mock_ticker_instance.history.return_value = mock_df
    mock_ticker_instance.info = {"shortName": short_name, "currency": "USD"}
    return mock_ticker_instance


def test_multipage_navigation_and_analyzer_layers(brkb_like_prices: pd.Series) -> None:
    """Verifica arranque en Mercado, navegación a Mi Portafolio y las 3 capas del Analizador."""
    mock_instance = _mock_yfinance_ticker(brkb_like_prices)

    with patch("data.market_data.yf.Ticker", return_value=mock_instance):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()

        # 1. Vista inicial: Mercado
        assert not at.exception, f"Excepción en vista inicial Mercado: {at.exception}"
        assert at.session_state["selected_ticker"] == "VOO"
        assert len(at.tabs) == 0

        # 2. Vista Mi Portafolio
        at.switch_page("ui/views/portfolio.py").run()
        assert not at.exception, f"Excepción en vista Mi Portafolio: {at.exception}"
        assert len(at.metric) == 4

        # 3. Vista Analizador (funcionalidad v0.1 intacta)
        at.switch_page("ui/views/analyzer.py").run()
        assert not at.exception, f"Excepción en vista Analizador: {at.exception}"
        assert len(at.tabs) == 0
        assert len(at.expander) == 2
        assert "Modo Pro" in at.expander[0].label
        assert "Modo Pro" in at.expander[1].label


def test_selected_ticker_dispatch_from_market_to_analyzer(brkb_like_prices: pd.Series) -> None:
    """Verifica que enviar un ticker desde Mercado actualice `selected_ticker` en el Analizador."""
    mock_instance = _mock_yfinance_ticker(brkb_like_prices, short_name="Microsoft Corporation")

    with patch("data.market_data.yf.Ticker", return_value=mock_instance) as mock_yf:
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception

        at.selectbox(key="market_dispatch_select").select("MSFT").run()
        at.button(key="market_dispatch_btn").click().run()

        assert not at.exception, f"Excepción tras despacho desde Mercado: {at.exception}"
        assert at.session_state["selected_ticker"] == "MSFT"
        mock_yf.assert_called_with("MSFT")
        assert len(at.expander) == 2


def test_ui_codebase_contains_zero_emojis() -> None:
    """Garantiza que `app.py` y `ui/**/*.py` no contengan emojis Unicode decorativos."""
    targets = [APP_PATH, *sorted((ROOT_DIR / "ui").rglob("*.py"))]
    offenders: list[str] = []
    for path in targets:
        content = path.read_text(encoding="utf-8")
        match = _EMOJI_PATTERN.search(content)
        if match:
            offenders.append(f"{path.relative_to(ROOT_DIR)} (carácter {match.group(0)!r})")
    assert not offenders, f"Se detectaron emojis no permitidos en UI: {offenders}"
