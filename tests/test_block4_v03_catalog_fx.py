"""
Pruebas automatizadas del Bloque 4 (v0.3 Catálogo local y motor multi-divisa ISO) — 100% con mocks y sin red:
    1. Catálogo local (`data/catalog.py` expuesto vía `services/market_service.py`):
       búsqueda insensible a mayúsculas y acentos por símbolo exacto, prefijo de ticker,
       nombre común y alias (`"s&p 500"`, `"sp500"`, `"apple"`, `"nvidia"`, `"walmart mexico"`,
       `"oro"`, `"cetes"`, `"fibras"`, `"brk.b"`), orden de relevancia y cero llamadas de red.
    2. Normalización de subunidades (`data/fx.py` expuesto vía `services/portfolio_service.py`):
       `GBp`/`GBX` -> `GBP * 0.01`, `ZAc`/`ZAC` -> `ZAR * 0.01`, `ILA`/`ILX` -> `ILS * 0.01`,
       comprobando que `GBP`, `ZAR` e `ILS` NO se dividen entre 100.
    3. Triangulación determinista vía USD, pares directos e invertidos (`EURUSD=X`, `GBPUSD=X`,
       `AUDUSD=X`, `NZDUSD=X`), conversiones cruzadas (`MXN -> EUR`, `BRL -> GBP`, `GBp -> MXN`,
       `COP -> JPY`, identidad `X -> X`), detección de cotización vencida (`as_of_date`, `is_stale`)
       y aislamiento trazable de errores cuando falta una tasa.
    4. Valuación e importación/exportación de portafolio en nuevas divisas ISO (`EUR`, `BRL`, `GBP`
       y posiciones en `GBp`) manteniendo paridad exacta en `MXN`, `USD` y `COP`.
    5. Integración UI del buscador de moneda en `qpa_topbar` (`AppTest`): sugerencias principales,
       búsqueda por texto libre (`"euro"`, `"brasil"`, `"libra"`, `"japon"`), confirmación con
       sincronización inmediata en `SessionStateStore` y `Mi Portafolio`, contraste Claro/Oscuro
       y respeto estricto de candados arquitectónicos (cero `st.sidebar`, cero emojis).
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from pathlib import Path
import re
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from data.fx import FxHistoryObservation
from services.market_service import (
    CATALOG_CATEGORIES,
    LOCAL_INSTRUMENT_CATALOG,
    get_catalog_instrument_by_symbol,
    get_catalog_instruments,
    search_catalog,
)
from services.portfolio_service import (
    FEATURED_CURRENCY_CODES,
    ISO_CURRENCY_CODES,
    FxRateUnavailableError,
    PortfolioPosition,
    PortfolioValidationError,
    SUPPORTED_CURRENCIES,
    compute_triangulated_fx_rate,
    convert_amount_triangulated,
    export_stored_portfolio_csv,
    export_stored_portfolio_excel,
    format_currency_option_label,
    get_currency_catalog,
    import_portfolio_into_store,
    infer_default_currency_for_ticker,
    normalize_currency,
    normalize_subunit_amount,
    resolve_currency_and_subunit,
    resolve_usd_rate_for_currency,
    search_currencies,
    valuate_portfolio_positions,
)
from services.storage import SessionStateStore
from ui.styles import _build_theme_css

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
    """Router determinista sin red para pruebas integrales con `AppTest`."""
    prices_by_symbol: dict[str, float] = {
        "VOO": 500.0,
        "NVDA": 140.0,
        "IVVPESO.MX": 100.0,
        "FUNO11.MX": 25.0,
        "MXN=X": 20.0,
        "USDMXN=X": 20.0,
        "COP=X": 4000.0,
        "USDCOP=X": 4000.0,
        "EURUSD=X": 1.10,
        "GBPUSD=X": 1.25,
        "USDBRL=X": 5.00,
        "BRL=X": 5.00,
        "USDJPY=X": 150.0,
        "JPY=X": 150.0,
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


# =============================================================================
# 1. Catálogo local de instrumentos (cero red, acentos, alias y relevancia)
# =============================================================================


def test_local_catalog_search_relevance_accents_aliases_and_zero_network() -> None:
    """
    Valida búsqueda local por ticker exacto, prefijo, nombre y alias sin acentos,
    filtrado por categoría y ausencia total de llamadas a `yfinance`.
    """
    assert len(LOCAL_INSTRUMENT_CATALOG) >= 35
    assert set(CATALOG_CATEGORIES) == {"ETFs", "Acciones", "FIBRAs", "Índices", "Divisas"}

    with patch("yfinance.Ticker", side_effect=AssertionError("Prohibido usar red en search_catalog")):
        # 1. Orden de relevancia: símbolo exacto antes que prefijos o menciones en alias
        meta_hits = search_catalog("meta")
        assert meta_hits[0].symbol == "META"
        meta_symbols = [item.symbol for item in meta_hits]
        assert "GLD" in meta_symbols  # alias "metales preciosos" queda después del ticker exacto META
        assert meta_symbols.index("META") < meta_symbols.index("GLD")

        # 2. Prefijo de ticker antes que coincidencias internas de texto
        nv_hits = search_catalog("nv")
        assert nv_hits[0].symbol == "NVDA"

        # 3. Normalización de clase accionaria ('brk.b' -> 'BRK-B')
        brk_hits = search_catalog("brk.b")
        assert brk_hits[0].symbol == "BRK-B"
        assert get_catalog_instrument_by_symbol("brk.b") is not None
        assert get_catalog_instrument_by_symbol("brk.b").symbol == "BRK-B"  # type: ignore[union-attr]

        # 4. Búsquedas por términos comunes y sin acentos para el usuario mexicano/LATAM
        sp_hits_1 = [x.symbol for x in search_catalog("s&p 500")]
        sp_hits_2 = [x.symbol for x in search_catalog("sp500")]
        for sym in ("VOO", "SPY", "IVVPESO.MX", "^GSPC"):
            assert sym in sp_hits_1
            assert sym in sp_hits_2

        assert search_catalog("apple")[0].symbol == "AAPL"
        assert search_catalog("nvidia")[0].symbol == "NVDA"
        assert search_catalog("walmart mexico")[0].symbol == "WALMEX.MX"
        assert search_catalog("WALMART MÉXICO")[0].symbol == "WALMEX.MX"

        cetes_symbols = [x.symbol for x in search_catalog("cetes")]
        assert "CETETRC.MX" in cetes_symbols
        assert get_catalog_instrument_by_symbol("CETETRC.MX").currency == "MXN"  # type: ignore[union-attr]

        oro_symbols = [x.symbol for x in search_catalog("oro")]
        assert "GLD" in oro_symbols and "GC=F" in oro_symbols

        # 5. Filtro por categoría (insensible a acentos: "Indices" == "Índices")
        fibras = search_catalog("fibras", category="FIBRAs")
        assert len(fibras) >= 5
        assert all(item.category == "FIBRAs" and item.currency == "MXN" for item in fibras)

        indices_plain = get_catalog_instruments(category="Indices")
        indices_accent = get_catalog_instruments(category="Índices")
        assert indices_plain == indices_accent
        assert len(indices_plain) >= 4

        assert search_catalog("voo", limit=0) == []


# =============================================================================
# 2. Catálogo ISO de divisas y normalización sensible a subunidades
# =============================================================================


def test_iso_currency_catalog_featured_order_and_text_search() -> None:
    """Verifica cobertura >= 25 divisas ISO, sugerencias destacadas primero y búsqueda por país/alias."""
    catalog = get_currency_catalog()
    assert len(catalog) >= 28
    assert SUPPORTED_CURRENCIES == ISO_CURRENCY_CODES

    expected_featured = ("MXN", "USD", "EUR", "BRL", "GBP", "COP", "CAD", "JPY", "CHF", "CLP", "PEN")
    assert FEATURED_CURRENCY_CODES == expected_featured
    assert ISO_CURRENCY_CODES[: len(expected_featured)] == expected_featured

    assert search_currencies("euro")[0].code == "EUR"
    assert search_currencies("europa")[0].code == "EUR"
    assert search_currencies("brasil")[0].code == "BRL"
    assert search_currencies("real")[0].code == "BRL"
    assert search_currencies("libra")[0].code == "GBP"
    assert search_currencies("reino unido")[0].code == "GBP"
    assert search_currencies("japon")[0].code == "JPY"
    assert search_currencies("JAPÓN")[0].code == "JPY"
    assert search_currencies("BRL")[0].code == "BRL"
    assert search_currencies("gbp")[0].code == "GBP"
    assert "Peso mexicano" in format_currency_option_label("MXN")


def test_subunit_normalization_preserves_uppercase_gbp_zar_ils() -> None:
    """
    Comprueba la sensibilidad a mayúsculas/minúsculas de subunidades:
        - `1000 GBp` = `10.00 GBP` y `1000 GBX` = `10.00 GBP`, mientras `1000 GBP` = `1000.00 GBP`.
        - `1000 ZAc` / `1000 ZAC` = `10.00 ZAR`, mientras `1000 ZAR` = `1000.00 ZAR`.
        - `1000 ILA` / `1000 ILX` = `10.00 ILS`, mientras `1000 ILS` = `1000.00 ILS`.
    """
    gbp_pence = normalize_subunit_amount(1000.0, "GBp")
    assert gbp_pence.iso_code == "GBP"
    assert gbp_pence.is_subunit is True
    assert np.isclose(gbp_pence.scale_factor, 0.01)
    assert np.isclose(gbp_pence.normalized_amount, 10.0)

    gbx_pence = normalize_subunit_amount(1000.0, "GBX")
    assert gbx_pence.iso_code == "GBP"
    assert gbx_pence.is_subunit is True
    assert np.isclose(gbx_pence.normalized_amount, 10.0)

    # GBP en mayúsculas (y 'gbp' escrito por usuario como código ISO) NO se divide entre 100
    for full_gbp_code in ("GBP", "gbp"):
        gbp_full = normalize_subunit_amount(1000.0, full_gbp_code)
        assert gbp_full.iso_code == "GBP"
        assert gbp_full.is_subunit is False
        assert np.isclose(gbp_full.scale_factor, 1.0)
        assert np.isclose(gbp_full.normalized_amount, 1000.0)

    for zac_code in ("ZAc", "ZAC"):
        zac_norm = normalize_subunit_amount(2500.0, zac_code)
        assert zac_norm.iso_code == "ZAR"
        assert zac_norm.is_subunit is True
        assert np.isclose(zac_norm.normalized_amount, 25.0)

    zar_full = normalize_subunit_amount(2500.0, "ZAR")
    assert zar_full.iso_code == "ZAR" and zar_full.is_subunit is False
    assert np.isclose(zar_full.normalized_amount, 2500.0)

    for ila_code in ("ILA", "ILX"):
        ila_norm = normalize_subunit_amount(1500.0, ila_code)
        assert ila_norm.iso_code == "ILS"
        assert ila_norm.is_subunit is True
        assert np.isclose(ila_norm.normalized_amount, 15.0)

    ils_full = normalize_subunit_amount(1500.0, "ILS")
    assert ils_full.iso_code == "ILS" and ils_full.is_subunit is False
    assert np.isclose(ils_full.normalized_amount, 1500.0)

    with pytest.raises(ValueError):
        resolve_currency_and_subunit("XYZ")


# =============================================================================
# 3. Triangulación vía USD, pares directos/invertidos, fechas vencidas y errores
# =============================================================================


def test_usd_triangulation_direct_inverted_subunits_stale_and_missing_isolation() -> None:
    """
    Verifica conversiones cruzadas exactas vía USD (`MXN -> EUR`, `BRL -> GBP`,
    `GBp -> MXN`, `COP -> JPY`, identidad `X -> X`), pares invertidos de Yahoo,
    detección de fecha vencida (`is_stale`) y aislamiento de tasas faltantes.
    """
    ref_day = date(2026, 12, 30)
    fresh_day = date(2026, 12, 29)
    stale_day = date(2026, 12, 10)  # 20 días de antigüedad (> max_age_days=5)

    # Cotizaciones como las entrega Yahoo Finance:
    # - Directas (unidades por 1 USD): MXN=20.0, BRL=5.0, COP=4000.0, JPY=150.0, ZAR=18.0, ILS=3.6
    # - Invertidas (USD por 1 unidad): EURUSD=1.10 (1 EUR = 1.10 USD), GBPUSD=1.25 (1 GBP = 1.25 USD),
    #   AUDUSD=0.65 (1 AUD = 0.65 USD), NZDUSD=0.58 (1 NZD = 0.58 USD)
    quotes: dict[str, FxHistoryObservation] = {
        "USDMXN=X": FxHistoryObservation("USDMXN=X", 20.0, fresh_day, True),
        "USDBRL=X": FxHistoryObservation("USDBRL=X", 5.0, fresh_day, True),
        "USDCOP=X": FxHistoryObservation("USDCOP=X", 4000.0, fresh_day, True),
        "USDJPY=X": FxHistoryObservation("USDJPY=X", 150.0, fresh_day, True),
        "USDZAR=X": FxHistoryObservation("USDZAR=X", 18.0, fresh_day, True),
        "USDILS=X": FxHistoryObservation("USDILS=X", 3.6, fresh_day, True),
        "EURUSD=X": FxHistoryObservation("EURUSD=X", 1.10, fresh_day, True),
        "GBPUSD=X": FxHistoryObservation("GBPUSD=X", 1.25, fresh_day, True),
        "AUDUSD=X": FxHistoryObservation("AUDUSD=X", 0.65, fresh_day, True),
        "NZDUSD=X": FxHistoryObservation("NZDUSD=X", 0.58, stale_day, True),
    }

    # 1. Identidad (X -> X y GBp -> GBP) sin consultar red
    with patch("yfinance.Ticker", side_effect=AssertionError("Identidad no debe tocar red")):
        id_eur = convert_amount_triangulated(250.0, "EUR", "EUR")
        assert id_eur.is_available is True and id_eur.status == "ok"
        assert np.isclose(id_eur.effective_rate or 0.0, 1.0)
        assert np.isclose(id_eur.converted_amount or 0.0, 250.0)

        id_gbp_sub = convert_amount_triangulated(1000.0, "GBp", "GBP")
        assert id_gbp_sub.is_available is True
        assert np.isclose(id_gbp_sub.effective_rate or 0.0, 0.01)
        assert np.isclose(id_gbp_sub.converted_amount or 0.0, 10.0)

    # 2. MXN -> EUR: 220 MXN -> 11.0 USD -> 11.0 / 1.10 = 10.0 EUR
    mxn_to_eur = convert_amount_triangulated(
        220.0,
        "MXN",
        "EUR",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
    )
    assert mxn_to_eur.status == "ok" and mxn_to_eur.is_stale is False
    assert mxn_to_eur.as_of_date == fresh_day
    assert np.isclose(mxn_to_eur.amount_usd or 0.0, 11.0)
    assert np.isclose(mxn_to_eur.converted_amount or 0.0, 10.0)

    # 3. BRL -> GBP: 25 BRL -> 5.0 USD -> 5.0 / 1.25 = 4.0 GBP
    brl_to_gbp = convert_amount_triangulated(
        25.0,
        "BRL",
        "GBP",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
    )
    assert brl_to_gbp.status == "ok"
    assert np.isclose(brl_to_gbp.amount_usd or 0.0, 5.0)
    assert np.isclose(brl_to_gbp.converted_amount or 0.0, 4.0)

    # 4. GBp -> MXN: 1000 GBp -> 10.0 GBP -> 12.50 USD -> 250.0 MXN (vs 1000 GBP -> 25,000.0 MXN)
    gbp_sub_to_mxn = convert_amount_triangulated(
        1000.0,
        "GBp",
        "MXN",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
    )
    gbp_full_to_mxn = convert_amount_triangulated(
        1000.0,
        "GBP",
        "MXN",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
    )
    assert np.isclose(gbp_sub_to_mxn.normalized_source_amount, 10.0)
    assert np.isclose(gbp_sub_to_mxn.amount_usd or 0.0, 12.5)
    assert np.isclose(gbp_sub_to_mxn.converted_amount or 0.0, 250.0)
    assert np.isclose(gbp_full_to_mxn.converted_amount or 0.0, 25_000.0)

    # 5. COP -> JPY: 40,000 COP -> 10.0 USD -> 1,500 JPY
    cop_to_jpy = convert_amount_triangulated(
        40_000.0,
        "COP",
        "JPY",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
    )
    assert np.isclose(cop_to_jpy.amount_usd or 0.0, 10.0)
    assert np.isclose(cop_to_jpy.converted_amount or 0.0, 1_500.0)

    # 6. Subunidades ZAc e ILA hacia USD y EUR
    zac_to_usd = convert_amount_triangulated(1800.0, "ZAc", "USD", quotes_by_symbol=quotes, reference_date=ref_day)
    assert np.isclose(zac_to_usd.converted_amount or 0.0, 1.0)  # 1800 ZAc = 18 ZAR = 1 USD
    ila_to_eur = convert_amount_triangulated(396.0, "ILA", "EUR", quotes_by_symbol=quotes, reference_date=ref_day)
    assert np.isclose(ila_to_eur.converted_amount or 0.0, 1.0)  # 396 ILA = 3.96 ILS = 1.10 USD = 1.00 EUR

    # 7. Par invertido AUD y detección de cotización vencida en NZD (stale_day)
    aud_quote = resolve_usd_rate_for_currency("AUD", quotes_by_symbol=quotes, reference_date=ref_day)
    assert aud_quote.is_inverted_quote is True
    assert np.isclose(aud_quote.units_per_usd or 0.0, 1.0 / 0.65)
    assert aud_quote.status == "ok"

    nzd_conv = convert_amount_triangulated(
        100.0,
        "USD",
        "NZD",
        quotes_by_symbol=quotes,
        reference_date=ref_day,
        max_age_days=5,
    )
    assert nzd_conv.is_available is True
    assert nzd_conv.is_stale is True
    assert nzd_conv.status == "stale"
    assert nzd_conv.as_of_date == stale_day
    assert np.isclose(nzd_conv.converted_amount or 0.0, 100.0 / 0.58)

    # 8. Fallback ordenado de candidatos (si EURUSD=X falla, usa USDEUR=X directo)
    called_candidates: list[str] = []

    def _fallback_fetcher(sym: str) -> FxHistoryObservation:
        called_candidates.append(sym)
        if sym == "EURUSD=X":
            return FxHistoryObservation(sym, None, None, False)
        if sym == "USDEUR=X":
            return FxHistoryObservation(sym, 0.90, fresh_day, True)
        return FxHistoryObservation(sym, None, None, False)

    eur_via_backup = resolve_usd_rate_for_currency("EUR", fetcher=_fallback_fetcher, reference_date=ref_day)
    assert called_candidates == ["EURUSD=X", "USDEUR=X"]
    assert eur_via_backup.source_symbol == "USDEUR=X"
    assert eur_via_backup.is_inverted_quote is False
    assert np.isclose(eur_via_backup.units_per_usd or 0.0, 0.90)

    # 9. Aislamiento limpio ante tasa ausente (sin tirar la app; trazable; strict opcional)
    missing_res = convert_amount_triangulated(
        500.0,
        "MXN",
        "PLN",  # PLN no está en `quotes`
        quotes_by_symbol=quotes,
        allow_fallback=False,
        strict=False,
        reference_date=ref_day,
    )
    assert missing_res.is_available is False
    assert missing_res.status == "unavailable"
    assert missing_res.converted_amount is None
    assert missing_res.error_message is not None and "PLN" in missing_res.error_message

    with pytest.raises(FxRateUnavailableError, match="PLN"):
        convert_amount_triangulated(
            500.0,
            "MXN",
            "PLN",
            quotes_by_symbol=quotes,
            allow_fallback=False,
            strict=True,
        )

    fb_res = convert_amount_triangulated(
        500.0,
        "MXN",
        "PLN",
        quotes_by_symbol=quotes,
        allow_fallback=True,
        reference_date=ref_day,
    )
    assert fb_res.used_fallback is True
    assert fb_res.status == "fallback"
    assert fb_res.converted_amount is not None and fb_res.converted_amount > 0.0


# =============================================================================
# 4. Valuación de portafolio en EUR, BRL, GBP (+ GBp) y paridad MXN/USD/COP
# =============================================================================


def test_portfolio_valuation_new_iso_currencies_and_subunits_plus_mxn_usd_cop_parity() -> None:
    """
    Valúa un portafolio internacional con posiciones en `USD`, `MXN`, `EUR` y peniques `GBp`
    en `EUR`, `BRL`, `GBP`, `MXN`, `USD` y `COP`, verificando consistencia exacta y roundtrip CSV/XLSX.
    """
    positions = [
        PortfolioPosition(ticker="VOO", shares=2.0, avg_cost=450.0, currency="USD"),         # Costo=900 USD, Hoy=1000 USD
        PortfolioPosition(ticker="FUNO11.MX", shares=100.0, avg_cost=20.0, currency="MXN"),  # Costo=2000 MXN (100 USD), Hoy=2400 MXN (120 USD)
        PortfolioPosition(ticker="SAP.DE", shares=5.0, avg_cost=180.0, currency="EUR"),      # Costo=900 EUR (990 USD), Hoy=200 EUR->1000 EUR (1100 USD)
        PortfolioPosition(ticker="AZN.L", shares=10.0, avg_cost=10_000.0, currency="GBp"),   # Costo=100,000 GBp = 1,000 GBP (1,250 USD), Hoy=11,000 GBp -> 1,100 GBP (1,375 USD)
    ]
    # Totales exactos en USD:
    # Costo USD = 900 + 100 + 990 + 1250 = 3,240.00 USD
    # Valor USD = 1000 + 120 + 1100 + 1375 = 3,595.00 USD
    # PnL USD   = +355.00 USD

    quote_map = {
        "VOO": MagicMock(is_available=True, last_price=500.0),
        "FUNO11.MX": MagicMock(is_available=True, last_price=24.0),
        "SAP.DE": MagicMock(is_available=True, last_price=200.0),
        "AZN.L": MagicMock(is_available=True, last_price=11_000.0),
        "MXN=X": MagicMock(is_available=True, last_price=20.0),       # 1 USD = 20 MXN
        "COP=X": MagicMock(is_available=True, last_price=4000.0),     # 1 USD = 4000 COP
        "USDBRL=X": MagicMock(is_available=True, last_price=5.0),     # 1 USD = 5 BRL
        "EURUSD=X": MagicMock(is_available=True, last_price=1.10),    # 1 EUR = 1.10 USD
        "GBPUSD=X": MagicMock(is_available=True, last_price=1.25),    # 1 GBP = 1.25 USD
    }

    snap_usd = valuate_portfolio_positions(positions, base_currency="USD", quotes_override=quote_map)
    snap_mxn = valuate_portfolio_positions(positions, base_currency="MXN", quotes_override=quote_map)
    snap_cop = valuate_portfolio_positions(positions, base_currency="COP", quotes_override=quote_map)
    snap_eur = valuate_portfolio_positions(positions, base_currency="EUR", quotes_override=quote_map)
    snap_brl = valuate_portfolio_positions(positions, base_currency="BRL", quotes_override=quote_map)
    snap_gbp = valuate_portfolio_positions(positions, base_currency="GBP", quotes_override=quote_map)

    assert snap_usd.used_fx_fallback is False
    assert np.isclose(snap_usd.total_cost_base, 3_240.0)
    assert np.isclose(snap_usd.total_value_base, 3_595.0)
    assert np.isclose(snap_usd.total_pnl_base, 355.0)

    # Paridad exacta escalada en todas las divisas base
    assert np.isclose(snap_mxn.total_value_base, 3_595.0 * 20.0)
    assert np.isclose(snap_cop.total_value_base, 3_595.0 * 4_000.0)
    assert np.isclose(snap_brl.total_value_base, 3_595.0 * 5.0)
    assert np.isclose(snap_eur.total_value_base, 3_595.0 / 1.10)
    assert np.isclose(snap_gbp.total_value_base, 3_595.0 / 1.25)

    for snap in (snap_usd, snap_mxn, snap_cop, snap_eur, snap_brl, snap_gbp):
        assert snap.used_fx_fallback is False
        assert np.isclose(snap.total_pnl_pct, 355.0 / 3_240.0)
        assert np.isclose(sum(p.weight_pct for p in snap.positions), 100.0)

    # Roundtrip de almacenamiento CSV y Excel conservando EUR, BRL y subunidad GBp
    store = SessionStateStore({})
    csv_bytes = export_stored_portfolio_csv(positions)
    xlsx_bytes = export_stored_portfolio_excel(positions, valuation=snap_eur)

    cnt_csv, loaded_csv = import_portfolio_into_store(store, filename="intl.csv", content=csv_bytes)
    assert cnt_csv == 4
    assert [p.currency for p in loaded_csv] == ["USD", "MXN", "EUR", "GBp"]

    cnt_xlsx, loaded_xlsx = import_portfolio_into_store(store, filename="intl.xlsx", content=xlsx_bytes)
    assert cnt_xlsx == 4
    assert loaded_xlsx == loaded_csv

    # Inferencia inteligente de moneda por catálogo/sufijo y rechazo de subunidad como moneda base
    assert [p.ticker for p in loaded_csv][-1] == "AZN.L"  # sufijo de Londres preservado (no 'AZN-L')
    assert infer_default_currency_for_ticker("WALMEX.MX") == "MXN"
    assert infer_default_currency_for_ticker("PETR4.SA") == "BRL"
    assert infer_default_currency_for_ticker("SAP.DE") == "EUR"
    assert infer_default_currency_for_ticker("AZN.L") == "GBP"
    with pytest.raises(PortfolioValidationError):
        normalize_currency("GBp", allow_subunits=False)
    assert compute_triangulated_fx_rate("GBp", "GBP", {"GBP": 0.80}) == pytest.approx(0.01)


# =============================================================================
# 5. Integración UI del buscador de moneda en qpa_topbar (Claro/Oscuro, 0 emojis)
# =============================================================================


def test_topbar_currency_search_suggestions_and_portfolio_refresh_ui(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Valida en `AppTest` el buscador de moneda en `qpa_topbar`:
        - Muestra sugerencias principales al abrir (`MXN`, `USD`, `EUR`, `BRL`, `GBP`, `COP`, ...).
        - Permite escribir libremente (`"euro"`, `"brasil"`, `"libra"`, `"japon"`) y confirmar
          la divisa elegida actualizando `SessionStateStore` y refrescando `Mi Portafolio`.
        - Funciona en Modo Claro y Modo Oscuro sin excepciones ni emojis.
    """
    router = _make_mock_yf_router(brkb_like_prices)

    with patch("yfinance.Ticker", router):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.run()
        assert not at.exception
        assert len(at.sidebar) == 0

        # Estado inicial: MXN activo y sugerencias principales disponibles en el popover
        assert at.session_state["portfolio_base_currency"] == "MXN"
        for quick_code in ("MXN", "USD", "EUR", "BRL", "GBP", "COP"):
            assert at.button(key=f"topbar_ccy_pick_{quick_code}").label == quick_code

        # Navegar a Mi Portafolio y cargar cartera de ejemplo
        at.button(key="topbar_nav_portfolio").click().run()
        assert not at.exception
        at.button(key="portfolio_load_sample_btn").click().run()
        assert not at.exception
        assert "MXN" in at.metric[0].value

        # 1. Buscar escribiendo "brasil" -> filtra a BRL y al confirmar actualiza Mi Portafolio a BRL
        at.text_input(key="topbar_currency_search").set_value("brasil").run()
        assert not at.exception
        brl_btn = at.button(key="topbar_ccy_pick_BRL")
        assert "BRL" in brl_btn.label and "Real" in brl_btn.label
        brl_btn.click().run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "BRL"
        assert at.session_state["topbar_currency_search"] == ""
        assert "BRL" in at.metric[0].value

        # 2. Buscar escribiendo "libra" -> filtra a GBP y al confirmar actualiza Mi Portafolio a GBP
        at.text_input(key="topbar_currency_search").set_value("libra").run()
        assert not at.exception
        gbp_btn = at.button(key="topbar_ccy_pick_GBP")
        assert "GBP" in gbp_btn.label and "Libra" in gbp_btn.label
        gbp_btn.click().run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "GBP"
        assert "GBP" in at.metric[0].value

        # 3. Buscar escribiendo "euro" en Modo Oscuro -> filtra a EUR y refresca métricas en EUR
        at.toggle(key="theme_dark_toggle").set_value(True).run()
        assert not at.exception
        assert at.session_state["theme_mode"] == "dark"

        at.text_input(key="topbar_currency_search").set_value("euro").run()
        assert not at.exception
        at.button(key="topbar_ccy_pick_EUR").click().run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "EUR"
        assert "EUR" in at.metric[0].value

        # 4. Buscar escribiendo "japon" -> filtra a JPY y actualiza sesión
        at.text_input(key="topbar_currency_search").set_value("japon").run()
        assert not at.exception
        at.button(key="topbar_ccy_pick_JPY").click().run()
        assert not at.exception
        assert at.session_state["portfolio_base_currency"] == "JPY"
        assert "JPY" in at.metric[0].value
        assert at.selectbox(key="topbar_base_currency").value == "JPY"


def test_block4_css_and_zero_emojis_across_new_and_modified_modules() -> None:
    """Verifica reglas CSS del buscador de divisas en Claro/Oscuro y cero emojis en todo el código."""
    for mode in ("light", "dark"):
        css = _build_theme_css(mode)  # type: ignore[arg-type]
        assert ".st-key-topbar_currency_popover" in css
        assert ".st-key-topbar_currency_suggestions" in css
        assert ".st-key-topbar_currency_matches" in css
        assert '[data-testid="stPopoverBody"]' in css

    targets = [
        APP_PATH,
        *sorted((ROOT_DIR / "data").rglob("*.py")),
        *sorted((ROOT_DIR / "services").rglob("*.py")),
        *sorted((ROOT_DIR / "ui").rglob("*.py")),
    ]
    for path in targets:
        source = path.read_text(encoding="utf-8")
        hit = _EMOJI_PATTERN.search(source)
        assert hit is None, f"Emoji detectado en {path.relative_to(ROOT_DIR)}: {hit.group(0)!r}"
