"""Pruebas unitarias para `engine/simulation.py`: semillas, bloques cortos, tiempos de paro y velocidad."""

from __future__ import annotations

import time
import numpy as np
import pandas as pd
import pytest

from data.market_data import compute_multi_period_returns
from engine.simulation import (
    compute_stopping_times,
    run_simulation_report,
    simulate_block_bootstrap_paths,
    simulate_gbm_paths,
)


def test_fixed_seed_reproducibility_and_dimensions(brkb_like_prices: pd.Series) -> None:
    """La misma semilla debe producir matrices idénticas con forma `(n_sims, horizon + 1)`."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()
    monto = 12_500.0
    horizon = 126
    n_sims = 2000

    gbm_a = simulate_gbm_paths(log_r, monto, horizon, n_simulations=n_sims, seed=99)
    gbm_b = simulate_gbm_paths(log_r, monto, horizon, n_simulations=n_sims, seed=99)
    assert gbm_a.shape == (n_sims, horizon + 1)
    assert np.allclose(gbm_a[:, 0], monto)
    assert np.array_equal(gbm_a, gbm_b)
    assert np.all(gbm_a > 0.0)

    boot_a, eff_a = simulate_block_bootstrap_paths(
        log_r, monto, horizon, n_simulations=n_sims, block_size=20, seed=99
    )
    boot_b, eff_b = simulate_block_bootstrap_paths(
        log_r, monto, horizon, n_simulations=n_sims, block_size=20, seed=99
    )
    assert eff_a == eff_b == 20
    assert boot_a.shape == (n_sims, horizon + 1)
    assert np.array_equal(boot_a, boot_b)


def test_short_horizon_clamps_effective_block_size(brkb_like_prices: pd.Series) -> None:
    """
    Ajuste técnico #2: Si `horizon_days < block_size` (ej. 12 días < 20), el tamaño efectivo
    del bloque debe ajustarse automáticamente a `min(block_size, horizon_days)`.
    """
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()

    report_short = run_simulation_report(
        log_returns=log_r,
        investment_amount=10_000.0,
        horizon_days=12,
        method="block_bootstrap",
        n_simulations=1500,
        block_size=20,
        seed=42,
    )
    assert report_short.effective_block_size == 12
    assert report_short.paths_money.shape == (1500, 13)


def test_fan_chart_percentile_ordering_and_stopping_time_bounds(brkb_like_prices: pd.Series) -> None:
    """Verifica orden monótono `P10 <= P25 <= P50 <= P75 <= P90` y coherencia de probabilidades."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()
    report = run_simulation_report(
        log_returns=log_r,
        investment_amount=10_000.0,
        horizon_days=252,
        method="block_bootstrap",
        n_simulations=3000,
        target_gain_pct=0.15,
        stop_loss_pct=0.10,
        seed=42,
    )

    fan = report.fan_chart
    assert np.all(fan.p10_money <= fan.p25_money)
    assert np.all(fan.p25_money <= fan.p50_money)
    assert np.all(fan.p50_money <= fan.p75_money)
    assert np.all(fan.p75_money <= fan.p90_money)

    st_m = report.stopping_time
    assert 0.0 <= st_m.prob_hit_gain_anytime <= 1.0
    assert 0.0 <= st_m.prob_hit_loss_anytime <= 1.0
    assert 0.0 <= report.prob_positive_at_horizon <= 1.0
    # Eventos disjuntos: ganar antes de perder + perder antes de ganar <= 1.0
    assert st_m.prob_gain_before_loss <= st_m.prob_hit_gain_anytime + 1e-12
    assert st_m.prob_loss_before_gain <= st_m.prob_hit_loss_anytime + 1e-12
    assert (st_m.prob_gain_before_loss + st_m.prob_loss_before_gain) <= 1.0 + 1e-12


def test_stopping_times_exact_known_trajectories() -> None:
    """Valida tiempos de paro exactos sobre 4 trayectorias deterministas construidas a mano."""
    # Monto inicial = 100, Meta = +10% (110), Límite = -10% (90)
    paths = np.array(
        [
            [100.0, 105.0, 112.0, 88.0],   # Toca meta en día 2 ANTES que límite en día 3
            [100.0, 89.0, 115.0, 120.0],   # Toca límite en día 1 ANTES que meta en día 2
            [100.0, 101.0, 103.0, 104.0],  # Permanece dentro del corredor sin cruzar barreras
            [100.0, 102.0, 108.0, 111.0],  # Solo toca meta en día 3
        ]
    )
    metrics = compute_stopping_times(paths, investment_amount=100.0, target_gain_pct=0.10, stop_loss_pct=0.10)

    assert np.isclose(metrics.prob_hit_gain_anytime, 3.0 / 4.0)
    assert np.isclose(metrics.prob_hit_loss_anytime, 2.0 / 4.0)
    assert np.isclose(metrics.prob_gain_before_loss, 2.0 / 4.0)  # Rutas 0 y 3
    assert np.isclose(metrics.prob_loss_before_gain, 1.0 / 4.0)  # Ruta 1
    assert np.isclose(metrics.median_days_to_gain or 0.0, 2.0)   # tau_gain = [2, 2, 3] -> mediana 2
    assert np.isclose(metrics.median_days_to_loss or 0.0, 2.0)   # tau_loss = [3, 1] -> mediana 2


def test_gbm_ito_drift_has_no_double_variance_subtraction() -> None:
    """
    Verifica que el MBG no reste `0.5 * sigma^2` dos veces:
    Si `r_t ~ N(m, s^2)`, entonces `E[S_H] = S_0 * exp((m + 0.5 * s^2) * H)`.
    """
    rng = np.random.default_rng(777)
    true_m = 0.0004
    true_s = 0.015
    synthetic_log_r = rng.normal(loc=true_m, scale=true_s, size=10_000)

    m_hat = float(np.mean(synthetic_log_r))
    s_hat = float(np.std(synthetic_log_r, ddof=1))
    horizon = 100
    s0 = 1_000.0

    paths = simulate_gbm_paths(synthetic_log_r, s0, horizon_days=horizon, n_simulations=25_000, seed=123)
    theoretical_mean_wealth = s0 * np.exp((m_hat + 0.5 * (s_hat**2)) * horizon)
    simulated_mean_wealth = float(np.mean(paths[:, -1]))

    assert np.isclose(simulated_mean_wealth, theoretical_mean_wealth, rtol=0.025)


def test_realtime_vectorized_performance_under_two_seconds(brkb_like_prices: pd.Series) -> None:
    """Guardrail de ingeniería: 5,000 trayectorias a 1 año (252 días) deben correr en < 2 segundos."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()

    t0 = time.perf_counter()
    _ = run_simulation_report(
        log_returns=log_r,
        investment_amount=10_000.0,
        horizon_days=252,
        method="block_bootstrap",
        n_simulations=5000,
        seed=42,
    )
    _ = run_simulation_report(
        log_returns=log_r,
        investment_amount=10_000.0,
        horizon_days=252,
        method="gbm",
        n_simulations=5000,
        seed=42,
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"Las simulaciones tardaron {elapsed:.3f}s (límite máximo permitido: 2.0s)"


def test_simulation_invalid_inputs_raise_value_error(brkb_like_prices: pd.Series) -> None:
    """Verifica validación de parámetros inválidos en simuladores."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()

    with pytest.raises(ValueError):
        simulate_gbm_paths(log_r, investment_amount=1000.0, horizon_days=0)
    with pytest.raises(ValueError):
        simulate_block_bootstrap_paths(log_r, investment_amount=1000.0, horizon_days=30, block_size=0)
    with pytest.raises(ValueError):
        compute_stopping_times(np.ones((10, 5)), investment_amount=100.0, target_gain_pct=-0.1)
