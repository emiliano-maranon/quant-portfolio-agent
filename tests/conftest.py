"""Fixtures deterministas con semilla fija para validar motores cuantitativos."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def brkb_like_prices() -> pd.Series:
    """
    Serie sintética calibrada al perfil estadístico real de `BRK-B` / `VOO` (5 años, 1260 días):
    - Media anual ~10%, volatilidad anual ~17%, colas moderadas (nu = 6.0 -> curtosis Pearson ~4.0 > 3.0)
      y asimetría ligera (~ -0.15), ideal para verificar que NO dispare falsos positivos de crash.
    """
    rng = np.random.default_rng(202601)
    n_days = 1260
    df = 6.0
    daily_vol = 0.17 / np.sqrt(252.0)
    # Estandarizamos t-Student a varianza 1 antes de escalar por daily_vol
    raw_t = rng.standard_t(df=df, size=n_days) / np.sqrt(df / (df - 2.0))
    log_rets = (0.10 / 252.0) + daily_vol * raw_t

    dates = pd.bdate_range(start="2021-01-04", periods=n_days + 1)
    prices = np.empty(n_days + 1, dtype=np.float64)
    prices[0] = 400.0
    prices[1:] = 400.0 * np.exp(np.cumsum(log_rets))
    return pd.Series(prices, index=dates, name="BRK-B")


@pytest.fixture
def crash_prone_log_returns() -> np.ndarray:
    """
    Rendimientos diarios con asimetría negativa severa (< -0.5) y curtosis total de Pearson > 5.0,
    simulando un activo sujeto a desplomes abruptos de cola izquierda.
    """
    rng = np.random.default_rng(202602)
    base = rng.normal(loc=0.0005, scale=0.011, size=1000)
    # Inyectamos episodios de caída abrupta en el 2.5% de las sesiones
    crash_idx = rng.choice(1000, size=25, replace=False)
    base[crash_idx] -= rng.uniform(0.055, 0.11, size=25)
    return base


@pytest.fixture
def ultra_heavy_tail_returns() -> np.ndarray:
    """
    Serie con colas tipo Cauchy / t-Student (nu = 1.35 <= 2.1) para probar el guardrail
    automático de fallback hacia VaR/CVaR Empírico.
    """
    rng = np.random.default_rng(202603)
    return 0.008 * rng.standard_t(df=1.35, size=1200)
