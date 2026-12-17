"""Prueba de humo extremo a extremo de `app.py` mediante `streamlit.testing.v1.AppTest`."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch
import pandas as pd
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def test_streamlit_app_renders_all_progressive_disclosure_layers(brkb_like_prices: pd.Series) -> None:
    """Verifica que `app.py` arranque y renderice las 3 capas sin excepciones ni pestañas."""
    mock_df = pd.DataFrame({"Close": brkb_like_prices})
    mock_ticker_instance = MagicMock()
    mock_ticker_instance.history.return_value = mock_df
    mock_ticker_instance.info = {"shortName": "Vanguard S&P 500 ETF", "currency": "USD"}

    with patch("data.market_data.yf.Ticker", return_value=mock_ticker_instance):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()

        assert not at.exception, f"Excepción inesperada en app.py: {at.exception}"
        # Confirmamos que NO se utilizan pestañas (st.tabs) para dividir perfiles
        assert len(at.tabs) == 0
        # Confirmamos los 2 acordeones Modo Pro (riesgo y simulación)
        assert len(at.expander) == 2
        assert "Modo Pro" in at.expander[0].label
        assert "Modo Pro" in at.expander[1].label
