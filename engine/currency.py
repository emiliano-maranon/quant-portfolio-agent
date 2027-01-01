"""
Convención de tipo de cambio para simular en la divisa del inversionista (`engine/currency.py`).

Problema:
    José Luis piensa y aporta en MXN, pero un activo como `VOO` cotiza en USD. Simular en MXN
    usando solo los rendimientos en USD ignoraría el riesgo cambiario (un peso que se aprecia
    reduce la ganancia en MXN aunque el activo suba en USD).

Convención adoptada (Bloque 6):
    1. `fx_rates` es el precio de 1 unidad de la divisa del activo expresado en la divisa del
       inversionista (ej. `USDMXN = 17.20` MXN por USD).
    2. El precio del activo en la divisa del inversionista es `P^inv_t = P_t * X_t`, por lo que
       su rendimiento logarítmico es la suma exacta `r^inv_t = r_t + ln(X_t / X_{t-1})`.
    3. Alineación de calendarios: el tipo de cambio se alinea a las fechas de cierre del activo
       tomando el último dato disponible en o antes de cada fecha (*as-of*, relleno hacia
       adelante); se descartan las fechas iniciales sin tipo de cambio previo.
    4. Las simulaciones (Block Bootstrap y MBG) y el riesgo de un día se calculan sobre
       `r^inv_t`, de modo que la volatilidad cambiaria y su correlación con el activo quedan
       incluidas. Monto inicial, aportaciones, metas y resultados quedan en la divisa del
       inversionista; no se convierte cada aportación a un tipo de cambio futuro.
    5. Si la divisa del activo y la del inversionista coinciden, no se aplica ningún ajuste.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _clean_positive_series(series: pd.Series, label: str) -> pd.Series:
    if not isinstance(series, pd.Series):
        raise ValueError(f"`{label}` debe ser una serie de pandas indexada por fecha.")
    clean = pd.to_numeric(series, errors="coerce").astype("float64")
    clean = clean[np.isfinite(clean)]
    if (clean <= 0).any():
        raise ValueError(f"`{label}` contiene valores no positivos.")
    clean = clean.copy()
    clean.index = pd.to_datetime(clean.index)
    clean = clean[~clean.index.duplicated(keep="last")].sort_index()
    return clean


def convert_prices_to_investor_currency(asset_prices: pd.Series, fx_rates: pd.Series) -> pd.Series:
    """
    Expresa los precios del activo en la divisa del inversionista: `P^inv_t = P_t * X_t`.

    El tipo de cambio se alinea *as-of* a las fechas del activo (último dato en o antes de cada fecha).
    """
    prices = _clean_positive_series(asset_prices, "asset_prices")
    fx = _clean_positive_series(fx_rates, "fx_rates")
    if prices.empty or fx.empty:
        raise ValueError("Se requieren precios del activo y tipos de cambio no vacíos.")

    aligned_fx = fx.reindex(fx.index.union(prices.index)).ffill().reindex(prices.index)
    converted = (prices * aligned_fx).dropna()
    if len(converted) < 2:
        raise ValueError("No hay suficientes fechas en común entre el activo y el tipo de cambio.")
    converted.name = prices.name
    return converted


def to_investor_currency_log_returns(asset_prices: pd.Series, fx_rates: pd.Series) -> pd.Series:
    """
    Rendimientos logarítmicos diarios del activo en la divisa del inversionista.

    Equivale exactamente a `ln(P_t / P_{t-1}) + ln(X_t / X_{t-1})` sobre las fechas alineadas.
    """
    converted = convert_prices_to_investor_currency(asset_prices, fx_rates)
    log_returns = np.log(converted).diff().dropna()
    log_returns.name = converted.name
    return log_returns
