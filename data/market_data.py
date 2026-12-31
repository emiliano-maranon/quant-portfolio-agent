"""
Capa de ingesta, validación y transformación de datos de mercado (`yfinance`).

Diseño arquitectónico:
    - Separa las funciones puras (`download_price_history`, `compute_multi_period_returns`)
      del envoltorio con caché de Streamlit (`get_asset_market_data`), permitiendo
      ejecutar pruebas unitarias en `pytest` sin acoplamiento al runtime de UI.
    - Utiliza precios de cierre ajustados (`auto_adjust=True`) para incorporar el efecto
      económico real de dividendos y splits accionarios en los rendimientos totales.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import numpy as np
import pandas as pd
import streamlit as st
import yfinance as yf


class MarketDataError(Exception):
    """Error controlado y legible en español para fallos de ticker, red o historial corto."""


@dataclass(frozen=True)
class MultiPeriodReturns:
    """
    Rendimientos históricos tanto logarítmicos como discretos en cuatro horizontes.

    Por qué ambos tipos de rendimiento:
        - Logarítmicos `r_t = ln(P_t / P_{t-1})`: son aditivos en el tiempo, simétricos
          ante alzas/bajas equivalentes y constituyen la base natural para modelado
          estadístico continuo (MBG, ajuste t-Student MLE y VaR/CVaR).
        - Discretos o simples `R_t = P_t / P_{t-1} - 1`: miden la variación porcentual
          directa del capital en un periodo dado y son aditivos transversalmente entre
          activos (útil para carteras en v0.3).
    """

    log_daily: pd.Series
    simple_daily: pd.Series
    log_weekly: pd.Series
    simple_weekly: pd.Series
    log_monthly: pd.Series
    simple_monthly: pd.Series
    log_annual: pd.Series
    simple_annual: pd.Series


@dataclass(frozen=True)
class AssetMarketData:
    """Contenedor inmutable con la serie ajustada, metadatos y rendimientos del activo."""

    ticker: str
    short_name: str
    currency: str
    prices: pd.Series
    last_price: float
    start_date: pd.Timestamp
    end_date: pd.Timestamp
    n_observations: int
    returns: MultiPeriodReturns


def normalize_ticker(raw_ticker: str) -> str:
    """
    Limpia espacios, estandariza mayúsculas y corrige clases accionarias de EE. UU.

    Ejemplo: `brk.b` -> `BRK-B` (convención de Yahoo Finance), preservando sufijos
    de bolsas internacionales de 2+ letras como `WALMEX.MX` o `VOD.L`.
    """
    cleaned = raw_ticker.strip().upper()
    if not cleaned:
        raise MarketDataError("Por favor ingresa un símbolo bursátil (ej. VOO, BRK-B, NVDA).")

    # Convierte clases accionarias tipo BRK.B o BF.A al formato con guion de Yahoo Finance,
    # preservando sufijos de bolsa de una sola letra (`.L` Londres, `.T` Tokio).
    cleaned = re.sub(r"\.([A-KM-SU-Z])$", r"-\1", cleaned)

    if not re.match(r"^[A-Z0-9\-\.\^=]{1,20}$", cleaned):
        raise MarketDataError(
            f"El símbolo '{raw_ticker}' contiene caracteres no válidos. "
            "Prueba con un ticker estándar como VOO, BRK-B o NVDA."
        )
    return cleaned


def _compute_log_and_simple(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Calcula pares `(log_returns, simple_returns)` sobre una serie de precios al cierre."""
    if len(series) < 2:
        empty = pd.Series(dtype="float64", name=series.name)
        return empty, empty

    simple = series.pct_change().dropna().astype("float64")
    log = np.log(series / series.shift(1)).dropna().astype("float64")
    return log, simple


def compute_multi_period_returns(prices: pd.Series) -> MultiPeriodReturns:
    """
    Calcula rendimientos logarítmicos y discretos en frecuencias diaria, semanal,
    mensual y anual a partir de cierres de fin de periodo.

    Nota financiera:
        Calcular sobre el último precio ajustado de cada semana/mes/año captura
        exactamente la capitalización compuesta real del periodo, manejando días
        inhábiles bursátiles sin distorsiones.
    """
    if prices.empty or len(prices) < 2:
        raise MarketDataError("Se requieren al menos 2 precios válidos para calcular rendimientos.")

    clean_prices = prices.dropna().astype("float64").sort_index()
    if (clean_prices <= 0).any():
        raise MarketDataError("La serie de precios contiene valores no positivos inválidos.")

    log_daily, simple_daily = _compute_log_and_simple(clean_prices)

    weekly_prices = clean_prices.resample("W-FRI").last().dropna()
    log_weekly, simple_weekly = _compute_log_and_simple(weekly_prices)

    monthly_prices = clean_prices.resample("ME").last().dropna()
    log_monthly, simple_monthly = _compute_log_and_simple(monthly_prices)

    annual_prices = clean_prices.resample("YE").last().dropna()
    log_annual, simple_annual = _compute_log_and_simple(annual_prices)

    return MultiPeriodReturns(
        log_daily=log_daily,
        simple_daily=simple_daily,
        log_weekly=log_weekly,
        simple_weekly=simple_weekly,
        log_monthly=log_monthly,
        simple_monthly=simple_monthly,
        log_annual=log_annual,
        simple_annual=simple_annual,
    )


def download_price_history(
    ticker: str,
    period: str = "5y",
    min_observations: int = 126,
) -> tuple[pd.Series, dict[str, str]]:
    """
    Descarga precios históricos ajustados y metadatos básicos desde `yfinance`.

    Parámetros:
        ticker: Símbolo bursátil ya normalizado o crudo.
        period: Ventana histórica compatible con Yahoo Finance (`1y`, `3y`, `5y`, `10y`, `max`).
        min_observations: Mínimo de cierres diarios exigidos (~6 meses hábiles = 126 días)
            para evitar cuantiles empíricos degenerados en la cola del 95%/99%.
    """
    clean_ticker = normalize_ticker(ticker)

    try:
        yf_ticker = yf.Ticker(clean_ticker)
        hist = yf_ticker.history(period=period, interval="1d", auto_adjust=True)
    except Exception as exc:
        raise MarketDataError(
            f"No fue posible conectar con el proveedor de datos para '{clean_ticker}'. "
            "Verifica tu conexión a internet e inténtalo nuevamente."
        ) from exc

    if hist is None or hist.empty:
        raise MarketDataError(
            f"No encontramos datos históricos para el ticker '{clean_ticker}'. "
            "Verifica que el símbolo esté bien escrito (ej. BRK-B en lugar de BRKB)."
        )

    # Aplanado defensivo ante posibles columnas MultiIndex en distintas versiones de yfinance
    if isinstance(hist.columns, pd.MultiIndex):
        if "Close" in hist.columns.get_level_values(0):
            close_obj = hist["Close"]
        else:
            close_obj = hist.iloc[:, 0]
    else:
        if "Close" not in hist.columns:
            raise MarketDataError(f"La respuesta de mercado para '{clean_ticker}' no incluye precios de cierre.")
        close_obj = hist["Close"]

    if isinstance(close_obj, pd.DataFrame):
        prices = close_obj.iloc[:, 0]
    else:
        prices = close_obj

    prices = pd.to_numeric(prices, errors="coerce").dropna()
    prices = prices[prices > 0].sort_index()

    # Removemos zona horaria del DatetimeIndex para garantizar resampling uniforme
    dt_index = pd.to_datetime(prices.index)
    if dt_index.tz is not None:
        dt_index = dt_index.tz_localize(None)
    prices.index = dt_index
    prices.name = clean_ticker

    if len(prices) < min_observations:
        raise MarketDataError(
            f"El activo '{clean_ticker}' solo cuenta con {len(prices)} días de historial válido "
            f"(se requieren al menos {min_observations} días hábiles para estimar riesgo de cola con rigor)."
        )

    # Extracción tolerante a fallos de nombre corto y moneda
    short_name = clean_ticker
    currency = "USD"
    try:
        fast_info = getattr(yf_ticker, "fast_info", None)
        if fast_info is not None:
            curr = fast_info.get("currency") if hasattr(fast_info, "get") else getattr(fast_info, "currency", None)
            if curr:
                currency = str(curr).upper()
    except Exception:
        pass

    try:
        info = yf_ticker.info or {}
        short_name = str(info.get("shortName") or info.get("longName") or clean_ticker)
        if info.get("currency"):
            currency = str(info["currency"]).upper()
    except Exception:
        pass

    metadata = {
        "ticker": clean_ticker,
        "short_name": short_name,
        "currency": currency,
    }
    return prices, metadata


def build_asset_market_data(
    ticker: str,
    period: str = "5y",
    min_observations: int = 126,
) -> AssetMarketData:
    """Construye `AssetMarketData` completo sin depender del decorador de Streamlit."""
    prices, meta = download_price_history(
        ticker=ticker,
        period=period,
        min_observations=min_observations,
    )
    returns = compute_multi_period_returns(prices)

    return AssetMarketData(
        ticker=meta["ticker"],
        short_name=meta["short_name"],
        currency=meta["currency"],
        prices=prices,
        last_price=float(prices.iloc[-1]),
        start_date=pd.Timestamp(prices.index[0]),
        end_date=pd.Timestamp(prices.index[-1]),
        n_observations=int(len(prices)),
        returns=returns,
    )


@st.cache_data(ttl=3600, show_spinner=False)
def get_asset_market_data(
    ticker: str,
    period: str = "5y",
    min_observations: int = 126,
) -> AssetMarketData:
    """
    Punto de entrada cacheado (1 hora) para la interfaz Streamlit.

    Evita descargas repetitivas a Yahoo Finance cuando el usuario mueve sliders de monto,
    horizonte, confianza o número de simulaciones sobre el mismo activo.
    """
    return build_asset_market_data(
        ticker=ticker,
        period=period,
        min_observations=min_observations,
    )
