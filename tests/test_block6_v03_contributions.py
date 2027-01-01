"""
Pruebas del Bloque 6 (v0.3 Matemática de aportaciones) — 100% deterministas y sin red.

Cobertura:
    1. Paridad estricta con aportación 0 frente a una implementación de referencia del motor
       previo (Block Bootstrap y MBG, misma semilla, igualdad bit a bit).
    2. Calendario determinista de depósitos (semanal, quincenal y mensual sobre 252 días/año).
    3. Caso "José Luis": arranque desde 0 con ahorro pequeño, sin NaN/Inf y con separación
       exacta entre lo aportado (`C_T`) y la ganancia neta (`V_T - C_T`).
    4. Trayectorias analíticas exactas (r = 0 y r constante) y recurrencia paso a paso.
    5. Tiempos de paro contra `C_t` (incluye que un depósito no dispare la meta).
    6. Guardrails de validación, Modo Meta, comparación contra $0 y convención de tipo de cambio.
    7. Propagación vía `services/`, candados de arquitectura y rendimiento (< 2 s).
"""

from __future__ import annotations

import ast
from dataclasses import astuple
import math
from pathlib import Path
import re
import time
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from data.market_data import AssetMarketData, build_asset_market_data, compute_multi_period_returns
from engine.contributions import (
    MAX_HORIZON_DAYS,
    build_contribution_plan,
    build_wealth_paths,
    contribution_day_indices,
    first_contribution_day,
    normalize_contribution_frequency,
)
from engine.currency import convert_prices_to_investor_currency, to_investor_currency_log_returns
from engine.simulation import (
    compute_goal_metrics,
    compute_stopping_times,
    run_simulation_report,
    simulate_block_bootstrap_paths,
    simulate_gbm_paths,
    solve_contribution_for_goal,
)
from services import (
    CONTRIBUTION_FREQUENCIES,
    analyze_loaded_asset,
    preview_contribution_plan,
    run_asset_analysis,
    solve_goal_contribution,
)

ROOT_DIR = Path(__file__).resolve().parent.parent

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2139"
    "]"
)


# =============================================================================
# Utilidades: referencia del motor previo (contrato sin aportaciones) y mocks
# =============================================================================


def _legacy_clean(log_returns: np.ndarray) -> np.ndarray:
    arr = np.asarray(log_returns, dtype=np.float64).ravel()
    return arr[np.isfinite(arr)]


def _legacy_gbm_paths(log_returns, amount, horizon, n_sims, seed) -> np.ndarray:
    arr = _legacy_clean(log_returns)
    rng = np.random.default_rng(seed)
    shocks = rng.normal(loc=float(np.mean(arr)), scale=float(np.std(arr, ddof=1)), size=(n_sims, horizon))
    paths = np.empty((n_sims, horizon + 1), dtype=np.float64)
    paths[:, 0] = float(amount)
    np.cumsum(shocks, axis=1, out=paths[:, 1:])
    np.exp(paths[:, 1:], out=paths[:, 1:])
    paths[:, 1:] *= float(amount)
    return paths


def _legacy_bootstrap_paths(log_returns, amount, horizon, n_sims, block_size, seed) -> np.ndarray:
    arr = _legacy_clean(log_returns)
    eff = min(int(block_size), int(horizon), int(arr.size))
    n_blocks = (horizon + eff - 1) // eff
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, int(arr.size) - eff + 1, size=(n_sims, n_blocks))
    idx = (starts[:, :, None] + np.arange(eff, dtype=np.intp)[None, None, :]).reshape(n_sims, n_blocks * eff)[
        :, :horizon
    ]
    paths = np.empty((n_sims, horizon + 1), dtype=np.float64)
    paths[:, 0] = float(amount)
    np.cumsum(arr[idx], axis=1, out=paths[:, 1:])
    np.exp(paths[:, 1:], out=paths[:, 1:])
    paths[:, 1:] *= float(amount)
    return paths


def _legacy_stopping_tuple(paths, amount, gain, loss) -> tuple:
    loss = abs(loss)
    gain_money = float(amount * (1.0 + gain))
    loss_money = float(amount * (1.0 - loss))
    gain_hits = paths[:, 1:] >= gain_money
    loss_hits = paths[:, 1:] <= loss_money
    ever_g = np.any(gain_hits, axis=1)
    ever_l = np.any(loss_hits, axis=1)
    tau_g = np.where(ever_g, np.argmax(gain_hits, axis=1) + 1, np.inf)
    tau_l = np.where(ever_l, np.argmax(loss_hits, axis=1) + 1, np.inf)
    return (
        float(gain),
        -loss,
        gain_money,
        loss_money,
        float(np.mean(ever_g)),
        float(np.mean(ever_l)),
        float(np.mean(ever_g & (tau_g < tau_l))),
        float(np.mean(ever_l & (tau_l < tau_g))),
        float(np.median(tau_g[ever_g])) if np.any(ever_g) else None,
        float(np.median(tau_l[ever_l])) if np.any(ever_l) else None,
    )


def _make_mock_yf_ticker(prices: pd.Series, currency: str = "USD") -> MagicMock:
    mock_t = MagicMock()
    mock_t.history.return_value = pd.DataFrame({"Close": prices})
    mock_t.get_history_metadata.return_value = {"currency": currency}
    mock_t.info = {"shortName": "Activo Simulado", "currency": currency}
    return mock_t


@pytest.fixture
def log_r(brkb_like_prices: pd.Series) -> np.ndarray:
    return compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()


@pytest.fixture
def mocked_asset(brkb_like_prices: pd.Series) -> AssetMarketData:
    with patch("data.market_data.yf.Ticker", return_value=_make_mock_yf_ticker(brkb_like_prices)):
        return build_asset_market_data("voo", period="5y")


def _reference_recurrence(r: np.ndarray, initial: float, schedule: np.ndarray) -> np.ndarray:
    """Recurrencia literal `V_t = V_{t-1} * exp(r_t) + a_t` con bucles en Python (solo para pruebas)."""
    n_sims, horizon = r.shape
    out = np.empty((n_sims, horizon + 1))
    for i in range(n_sims):
        v = initial
        out[i, 0] = v
        for t in range(1, horizon + 1):
            v = v * math.exp(r[i, t - 1]) + schedule[t]
            out[i, t] = v
    return out


# =============================================================================
# 1. Paridad estricta con aportación 0
# =============================================================================


@pytest.mark.parametrize("method", ["block_bootstrap", "gbm"])
@pytest.mark.parametrize("horizon", [12, 126, 252])
def test_zero_contribution_is_bit_exact_with_previous_engine(log_r: np.ndarray, method: str, horizon: int) -> None:
    amount, n_sims, seed, gain, loss = 12_500.0, 2000, 99, 0.15, 0.10
    if method == "gbm":
        legacy_paths = _legacy_gbm_paths(log_r, amount, horizon, n_sims, seed)
    else:
        legacy_paths = _legacy_bootstrap_paths(log_r, amount, horizon, n_sims, 20, seed)
    legacy_st = _legacy_stopping_tuple(legacy_paths, amount, gain, loss)
    legacy_q = np.percentile(legacy_paths, [10, 25, 50, 75, 90], axis=0)

    variants = [
        {},
        {"periodic_contribution": 0.0, "contribution_frequency": "monthly"},
        {"periodic_contribution": 500.0, "contribution_frequency": "none"},
    ]
    for extra in variants:
        rep = run_simulation_report(
            log_r, amount, horizon, method=method, n_simulations=n_sims, block_size=20,
            target_gain_pct=gain, stop_loss_pct=loss, seed=seed, **extra,
        )
        assert np.array_equal(rep.paths_money, legacy_paths)
        assert astuple(rep.stopping_time) == legacy_st
        assert rep.prob_positive_at_horizon == float(np.mean(legacy_paths[:, -1] > amount))
        assert np.array_equal(rep.fan_chart.p10_money, legacy_q[0])
        assert np.array_equal(rep.fan_chart.p50_money, legacy_q[2])
        assert np.array_equal(rep.fan_chart.p90_money, legacy_q[4])
        assert rep.periodic_contribution == 0.0
        assert rep.contribution_frequency == "none"
        assert rep.num_contributions == 0
        assert rep.total_contributed == amount
        assert np.array_equal(rep.contributed_path, np.full(horizon + 1, amount))
        # Sin aportaciones la comparación contra $0 es idéntica a la propia simulación
        assert rep.baseline_comparison.extra_final_value_p50 == 0.0
        assert rep.baseline_comparison.baseline_final_p50 == rep.contribution_outcome.final_value_p50


def test_simulator_helpers_keep_positional_contract(log_r: np.ndarray) -> None:
    gbm = simulate_gbm_paths(log_r, 1_000.0, 60, 500, 7)
    assert np.array_equal(gbm, _legacy_gbm_paths(log_r, 1_000.0, 60, 500, 7))
    boot, eff = simulate_block_bootstrap_paths(log_r, 1_000.0, 60, 500, 20, 7)
    assert eff == 20
    assert np.array_equal(boot, _legacy_bootstrap_paths(log_r, 1_000.0, 60, 500, 20, 7))


# =============================================================================
# 2. Calendario determinista
# =============================================================================


def test_contribution_calendar_on_252_business_days() -> None:
    weekly = contribution_day_indices(252, "weekly")
    biweekly = contribution_day_indices(252, "biweekly")
    monthly = contribution_day_indices(252, "monthly")

    assert weekly.size == 50 and weekly[0] == 5 and weekly[-1] == 250
    assert np.all(np.diff(weekly) == 5)
    assert biweekly.size == 24 and biweekly[-1] == 252
    assert list(biweekly[:6]) == [10, 21, 31, 42, 52, 63]
    assert set(np.diff(biweekly).tolist()) == {10, 11}
    assert monthly.size == 12 and list(monthly[:3]) == [21, 42, 63] and monthly[-1] == 252
    # Cada mes contiene exactamente dos quincenas: la quincena par coincide con el mes
    assert np.array_equal(biweekly[1::2], monthly)

    assert contribution_day_indices(126, "weekly").size == 25
    assert contribution_day_indices(126, "biweekly").size == 12
    assert contribution_day_indices(126, "monthly").size == 6
    assert contribution_day_indices(252, "none").size == 0
    assert first_contribution_day("weekly") == 5
    assert first_contribution_day("quincenal") == 10
    assert first_contribution_day("mensual") == 21
    assert first_contribution_day("none") is None


def test_frequency_aliases_and_normalization() -> None:
    assert CONTRIBUTION_FREQUENCIES == ("none", "weekly", "biweekly", "monthly")
    assert normalize_contribution_frequency(" Semanal ") == "weekly"
    assert normalize_contribution_frequency("QUINCENAL") == "biweekly"
    assert normalize_contribution_frequency("mensual") == "monthly"
    assert normalize_contribution_frequency(None) == "none"

    plan = build_contribution_plan(2_000.0, 252, 100.0, "none")
    assert (plan.periodic_contribution, plan.contribution_frequency, plan.num_contributions) == (0.0, "none", 0)
    plan = build_contribution_plan(2_000.0, 252, 0.0, "weekly")
    assert (plan.periodic_contribution, plan.contribution_frequency) == (0.0, "none")

    plan = build_contribution_plan(2_000.0, 252, 100.0, "semanal")
    assert plan.contribution_frequency == "weekly"
    assert plan.contributed_path[0] == 2_000.0
    assert plan.contributed_path[4] == 2_000.0
    assert plan.contributed_path[5] == 2_100.0
    assert plan.total_contributed == 2_000.0 + 50 * 100.0
    assert plan.schedule[0] == 0.0 and plan.schedule.sum() == 5_000.0
    assert not plan.contributed_path.flags.writeable


# =============================================================================
# 3. Caso José Luis: arranque desde 0 y ahorro pequeño
# =============================================================================


@pytest.mark.parametrize(
    ("frequency", "amount", "horizon", "expected_n"),
    [
        ("biweekly", 1_000.0, 252, 24),
        ("biweekly", 1_000.0, 126, 12),
        ("weekly", 500.0, 126, 25),
        ("monthly", 1_500.0, 126, 6),
        ("monthly", 1_500.0, 378, 18),
    ],
)
@pytest.mark.parametrize("method", ["block_bootstrap", "gbm"])
def test_jose_luis_starting_from_zero(
    log_r: np.ndarray, method: str, frequency: str, amount: float, horizon: int, expected_n: int
) -> None:
    rep = run_simulation_report(
        log_r, 0.0, horizon, method=method, n_simulations=2000, seed=42,
        periodic_contribution=amount, contribution_frequency=frequency, goal_amount=expected_n * amount * 1.03,
    )
    paths = rep.paths_money
    first_day = first_contribution_day(frequency)

    assert rep.initial_investment == 0.0 and rep.investment_amount == 0.0
    assert rep.contributed_path.shape == (horizon + 1,)
    assert rep.contributed_path[0] == 0.0
    assert rep.num_contributions == expected_n
    assert rep.total_contributed == expected_n * amount
    assert rep.contributed_path[-1] == rep.total_contributed
    assert np.all(np.isfinite(paths)) and np.all(paths >= 0.0)
    assert np.all(paths[:, :first_day] == 0.0)
    assert np.all(paths[:, first_day] == amount)  # el depósito llega al cierre: aún no rinde

    for q in (rep.fan_chart.p10_money, rep.fan_chart.p50_money, rep.fan_chart.p90_money):
        assert np.all(np.isfinite(q))

    out = rep.contribution_outcome
    final = paths[:, -1]
    q10, q50, q90 = np.percentile(final, [10, 50, 90])
    assert out.total_contributed == rep.total_contributed
    assert (out.final_value_p10, out.final_value_p50, out.final_value_p90) == (q10, q50, q90)
    assert out.net_gain_p50 == q50 - rep.total_contributed
    assert out.net_gain_p10 <= out.net_gain_p50 <= out.net_gain_p90
    assert math.isclose(out.net_return_p50, q50 / rep.total_contributed - 1.0)
    assert math.isclose(out.expected_net_gain, float(np.mean(final - rep.total_contributed)), rel_tol=1e-12, abs_tol=1e-9)
    assert out.prob_net_gain_positive == float(np.mean(final > rep.total_contributed))
    assert rep.prob_positive_at_horizon == out.prob_net_gain_positive
    assert out.prob_net_gain_positive + out.prob_net_loss <= 1.0 + 1e-12
    for value in astuple(out)[4:]:
        assert math.isfinite(float(value))

    st_m = rep.stopping_time
    for value in astuple(st_m):
        assert value is None or math.isfinite(float(value))
    assert st_m.target_gain_money == rep.total_contributed * 1.15

    # Comparación contra $0: sin capital inicial, no aportar significa terminar con $0
    base = rep.baseline_comparison
    assert base.baseline_final_p50 == 0.0 and base.baseline_total_contributed == 0.0
    assert base.contributions_added == rep.total_contributed
    assert base.extra_final_value_p50 == q50

    goal = rep.goal
    assert goal is not None
    assert goal.prob_reach_goal_at_horizon == float(np.mean(final >= goal.goal_amount))
    assert goal.contributions_alone_reach_goal is False
    assert math.isclose(goal.savings_only_gap, 0.03 * rep.total_contributed)


# =============================================================================
# 4. Trayectorias analíticas exactas
# =============================================================================


def test_zero_returns_give_wealth_equal_to_contributed_capital() -> None:
    for initial, periodic, freq in [(0.0, 1_000.0, "biweekly"), (2_000.0, 100.0, "weekly"), (1_234.56, 0.1, "monthly")]:
        plan = build_contribution_plan(initial, 252, periodic, freq)
        paths = build_wealth_paths(np.zeros((3, 252)), plan)
        assert np.array_equal(paths, np.broadcast_to(plan.contributed_path, paths.shape))

    # Extremo a extremo: historia con r = 0 -> MBG con sigma = 0 produce r_t = 0 exactos
    rep = run_simulation_report(
        np.zeros(200), 0.0, 252, method="gbm", n_simulations=200, seed=1,
        periodic_contribution=1_000.0, contribution_frequency="biweekly",
    )
    assert np.array_equal(rep.paths_money[0], rep.contributed_path)
    assert rep.contribution_outcome.net_gain_p10 == rep.contribution_outcome.net_gain_p90 == 0.0
    assert rep.prob_positive_at_horizon == 0.0
    assert rep.stopping_time.prob_hit_gain_anytime == 0.0
    assert rep.stopping_time.prob_hit_loss_anytime == 0.0
    assert rep.stopping_time.median_days_to_gain is None


@pytest.mark.parametrize("daily_r", [0.0008, -0.0011])
@pytest.mark.parametrize("freq", ["weekly", "biweekly", "monthly"])
def test_constant_returns_match_geometric_closed_form(daily_r: float, freq: str) -> None:
    horizon, initial, periodic = 252, 2_000.0, 100.0
    plan = build_contribution_plan(initial, horizon, periodic, freq)
    paths = build_wealth_paths(np.full((2, horizon), daily_r), plan)

    t_grid = np.arange(horizon + 1)
    expected = initial * np.exp(daily_r * t_grid)
    for t_k in plan.contribution_days:
        expected = expected + np.where(t_grid >= t_k, periodic * np.exp(daily_r * (t_grid - t_k)), 0.0)
    assert np.allclose(paths[0], expected, rtol=1e-12, atol=0.0)

    closed_form_final = initial * math.exp(daily_r * horizon) + sum(
        periodic * math.exp(daily_r * (horizon - int(t_k))) for t_k in plan.contribution_days
    )
    assert math.isclose(paths[0, -1], closed_form_final, rel_tol=1e-12)

    # Extremo a extremo con Block Bootstrap sobre una historia constante
    rep = run_simulation_report(
        np.full(120, daily_r), initial, horizon, method="block_bootstrap", n_simulations=150, seed=3,
        periodic_contribution=periodic, contribution_frequency=freq,
    )
    assert np.allclose(rep.paths_money[:, -1], closed_form_final, rtol=1e-12)
    net = closed_form_final - plan.total_contributed
    assert math.isclose(rep.contribution_outcome.net_gain_p50, net, rel_tol=1e-9, abs_tol=1e-9)
    assert rep.prob_positive_at_horizon == (1.0 if daily_r > 0 else 0.0)


def test_vectorized_paths_match_literal_recurrence() -> None:
    rng = np.random.default_rng(11)
    r = rng.normal(0.0004, 0.015, size=(6, 90))
    for initial, periodic, freq in [(0.0, 750.0, "weekly"), (2_000.0, 100.0, "biweekly"), (500.0, 1_500.0, "monthly")]:
        plan = build_contribution_plan(initial, 90, periodic, freq)
        assert np.allclose(build_wealth_paths(r, plan), _reference_recurrence(r, initial, plan.schedule), rtol=1e-12)


# =============================================================================
# 5. Tiempos de paro contra el capital aportado C_t
# =============================================================================


def test_stopping_times_against_contributed_capital_hand_built() -> None:
    c_path = np.array([100.0, 100.0, 200.0, 200.0, 300.0])
    paths = np.array(
        [
            [100.0, 105.0, 215.0, 225.0, 310.0],  # meta C_t*1.1 = 220 cruzada en t = 3
            [100.0, 95.0, 175.0, 190.0, 300.0],   # límite C_t*0.9 = 180 cruzado en t = 2
            [100.0, 100.0, 200.0, 200.0, 300.0],  # r = 0: los depósitos no disparan nada
            [100.0, 108.0, 230.0, 150.0, 300.0],  # meta en t = 2 y luego límite en t = 3
        ]
    )
    m = compute_stopping_times(paths, 100.0, target_gain_pct=0.10, stop_loss_pct=0.10, contributed_path=c_path)
    assert math.isclose(m.prob_hit_gain_anytime, 2 / 4)
    assert math.isclose(m.prob_hit_loss_anytime, 2 / 4)
    assert math.isclose(m.prob_gain_before_loss, 2 / 4)
    assert math.isclose(m.prob_loss_before_gain, 1 / 4)
    assert m.median_days_to_gain == 2.5  # tau_g = [3, 2]
    assert m.median_days_to_loss == 2.5  # tau_l = [2, 3]
    assert math.isclose(m.target_gain_money, 330.0)
    assert math.isclose(m.stop_loss_money, 270.0)

    # La regla original sobre el monto inicial dispararía falsamente la meta con el depósito (ruta 2)
    legacy = compute_stopping_times(paths[2:3], 100.0, target_gain_pct=0.10, stop_loss_pct=0.10)
    assert legacy.prob_hit_gain_anytime == 1.0
    fixed = compute_stopping_times(paths[2:3], 100.0, 0.10, 0.10, contributed_path=c_path)
    assert fixed.prob_hit_gain_anytime == 0.0


def test_stopping_times_ignore_days_without_contributed_capital() -> None:
    c_path = np.array([0.0, 0.0, 100.0, 100.0, 200.0])
    paths = np.array(
        [
            [0.0, 0.0, 100.0, 112.0, 190.0],  # t = 1 inactivo (C = 0); meta 110 en t = 3
            [0.0, 0.0, 100.0, 85.0, 200.0],   # límite 90 en t = 3
        ]
    )
    m = compute_stopping_times(paths, 0.0, 0.10, 0.10, contributed_path=c_path)
    assert m.prob_hit_gain_anytime == 0.5 and m.median_days_to_gain == 3.0
    assert m.prob_hit_loss_anytime == 0.5 and m.median_days_to_loss == 3.0
    assert m.prob_gain_before_loss == 0.5 and m.prob_loss_before_gain == 0.5

    with pytest.raises(ValueError):
        compute_stopping_times(paths, 0.0, 0.10, 0.10)  # sin C_t el monto 0 no es válido
    with pytest.raises(ValueError):
        compute_stopping_times(paths, 0.0, 0.10, 0.10, contributed_path=np.zeros(5))
    with pytest.raises(ValueError):
        compute_stopping_times(paths, 0.0, 0.10, 0.10, contributed_path=np.array([0.0, 50.0, 10.0, 10.0, 20.0]))


@pytest.mark.parametrize(
    ("daily_r", "expected_day", "legacy_loss_or_gain_day"),
    [(0.002, 27, 21), (-0.002, 28, None)],
)
def test_stopping_time_exact_day_with_monthly_deposits(
    daily_r: float, expected_day: int, legacy_loss_or_gain_day: int | None
) -> None:
    initial, periodic, horizon, pct = 1_000.0, 100.0, 63, 0.05
    plan = build_contribution_plan(initial, horizon, periodic, "monthly")

    # Cálculo independiente del día exacto con la recurrencia escalar
    v, independent_day = initial, None
    for t in range(1, horizon + 1):
        v = v * math.exp(daily_r) + plan.schedule[t]
        c_t = plan.contributed_path[t]
        hit = v >= c_t * (1 + pct) if daily_r > 0 else v <= c_t * (1 - pct)
        if hit:
            independent_day = t
            break
    assert independent_day == expected_day

    rep = run_simulation_report(
        np.full(100, daily_r), initial, horizon, method="block_bootstrap", n_simulations=120, seed=5,
        target_gain_pct=pct, stop_loss_pct=pct, periodic_contribution=periodic, contribution_frequency="monthly",
    )
    st_m = rep.stopping_time
    if daily_r > 0:
        assert st_m.prob_hit_gain_anytime == 1.0 and st_m.median_days_to_gain == float(expected_day)
        assert st_m.prob_hit_loss_anytime == 0.0
    else:
        assert st_m.prob_hit_loss_anytime == 1.0 and st_m.median_days_to_loss == float(expected_day)
        assert st_m.prob_hit_gain_anytime == 0.0

    # Contraste contra umbral fijo C_0 sobre las mismas rutas con depósitos:
    # - Con r > 0 dispara falsamente la meta en t = 21 por el propio depósito (+100).
    # - Con r < 0 los depósitos enmascaran la caída frente a C_0 = 1000 (nunca baja de 950 -> None,
    #   e incluso cruzaría falsamente 1050 en t = 21 pese a perder todos los días).
    legacy = compute_stopping_times(rep.paths_money, initial, pct, pct)
    legacy_tau = legacy.median_days_to_gain if daily_r > 0 else legacy.median_days_to_loss
    if legacy_loss_or_gain_day is None:
        assert legacy_tau is None
        assert legacy.prob_hit_gain_anytime == 1.0
    else:
        assert legacy_tau == float(legacy_loss_or_gain_day)


# =============================================================================
# 6. Guardrails, Modo Meta, comparación contra $0 y tipo de cambio
# =============================================================================


def test_validation_guardrails(log_r: np.ndarray) -> None:
    bad_cases = [
        {"investment_amount": 0.0, "periodic_contribution": 0.0, "contribution_frequency": "monthly"},
        {"investment_amount": 0.0, "periodic_contribution": 500.0, "contribution_frequency": "none"},
        {"investment_amount": -1.0, "periodic_contribution": 100.0, "contribution_frequency": "weekly"},
        {"investment_amount": 1_000.0, "periodic_contribution": -50.0, "contribution_frequency": "weekly"},
        {"investment_amount": 1_000.0, "periodic_contribution": 100.0, "contribution_frequency": "daily"},
        {"investment_amount": 1_000.0, "periodic_contribution": 0.0, "contribution_frequency": "anual"},
        {"investment_amount": 1_000.0, "periodic_contribution": float("nan"), "contribution_frequency": "weekly"},
        {"investment_amount": float("inf"), "periodic_contribution": 0.0, "contribution_frequency": "none"},
    ]
    for case in bad_cases:
        with pytest.raises(ValueError):
            run_simulation_report(log_r, horizon_days=252, n_simulations=200, **case)

    # Horizonte sin ningún depósito con capital inicial 0
    for horizon, freq in [(4, "weekly"), (9, "biweekly"), (20, "monthly")]:
        with pytest.raises(ValueError, match="demasiado corto"):
            run_simulation_report(log_r, 0.0, horizon, n_simulations=200, periodic_contribution=100.0, contribution_frequency=freq)
    # ... pero con el primer depósito exacto ya es válido
    ok = run_simulation_report(log_r, 0.0, 5, n_simulations=200, periodic_contribution=100.0, contribution_frequency="weekly")
    assert ok.num_contributions == 1 and ok.total_contributed == 100.0

    with pytest.raises(ValueError):
        run_simulation_report(log_r, 1_000.0, MAX_HORIZON_DAYS + 1, n_simulations=200)
    with pytest.raises(ValueError):
        simulate_gbm_paths(log_r, 0.0, 30, periodic_contribution=0.0)
    with pytest.raises(ValueError):
        preview_contribution_plan(0.0, 252, 0.0, "none")


def test_thirty_year_horizon_with_monthly_contributions(log_r: np.ndarray) -> None:
    assert MAX_HORIZON_DAYS == 30 * 252
    rep = run_simulation_report(
        log_r, 2_000.0, MAX_HORIZON_DAYS, method="gbm", n_simulations=300, seed=9,
        periodic_contribution=1_000.0, contribution_frequency="monthly",
    )
    assert rep.num_contributions == 360
    assert rep.total_contributed == 2_000.0 + 360 * 1_000.0
    assert np.all(np.isfinite(rep.paths_money))
    assert rep.paths_money.shape == (300, MAX_HORIZON_DAYS + 1)


def test_paired_comparison_against_zero_contribution(log_r: np.ndarray) -> None:
    kwargs = dict(horizon_days=252, method="block_bootstrap", n_simulations=1500, seed=21)
    with_dca = run_simulation_report(log_r, 2_000.0, periodic_contribution=100.0, contribution_frequency="weekly", **kwargs)
    no_dca = run_simulation_report(log_r, 2_000.0, **kwargs)

    base = with_dca.baseline_comparison
    q = np.percentile(no_dca.paths_money[:, -1], [10, 50, 90])
    assert (base.baseline_final_p10, base.baseline_final_p50, base.baseline_final_p90) == tuple(q)
    assert base.baseline_total_contributed == 2_000.0
    assert base.contributions_added == 5_000.0
    # Trayectoria por trayectoria aportar nunca reduce la riqueza final
    extra = with_dca.paths_money[:, -1] - no_dca.paths_money[:, -1]
    assert np.all(extra > 0.0)
    assert np.isclose(base.extra_final_value_p50, np.percentile(extra, 50), rtol=1e-12)
    assert np.isclose(base.market_gain_on_contributions_p50, np.percentile(extra, 50) - 5_000.0, rtol=1e-12)


def test_goal_mode_metrics_and_required_contribution(log_r: np.ndarray) -> None:
    # Sin rendimiento (r = 0) la aportación requerida es exactamente la de solo ahorrar
    flat = solve_contribution_for_goal(np.zeros(100), 15_000.0, 252, "biweekly", method="gbm", n_simulations=200)
    assert flat.num_contributions == 24
    assert flat.savings_only_contribution == 625.0
    assert flat.required_contribution == 625.0
    assert flat.achieved_probability == 1.0

    for p in (0.5, 0.8):
        sol = solve_contribution_for_goal(
            log_r, 15_000.0, 252, "quincenal", initial_investment=2_000.0, success_probability=p,
            method="block_bootstrap", n_simulations=2000, seed=42,
        )
        assert sol.contribution_frequency == "biweekly"
        assert sol.achieved_probability >= p
        assert sol.required_contribution == math.ceil(sol.required_contribution * 100 - 1e-6) / 100
        assert math.isclose(sol.total_contributed, 2_000.0 + 24 * sol.required_contribution)

        check = run_simulation_report(
            log_r, 2_000.0, 252, method="block_bootstrap", n_simulations=2000, seed=42,
            periodic_contribution=sol.required_contribution, contribution_frequency="biweekly", goal_amount=15_000.0,
        )
        assert check.goal is not None
        assert check.goal.prob_reach_goal_at_horizon >= p - 1.0 / 2000
        assert check.goal.prob_reach_goal_anytime >= check.goal.prob_reach_goal_at_horizon

    # Un centavo menos ya no alcanza la probabilidad objetivo
    sol = solve_contribution_for_goal(log_r, 15_000.0, 252, "biweekly", initial_investment=2_000.0, success_probability=0.8)
    below = run_simulation_report(
        log_r, 2_000.0, 252, n_simulations=3000, seed=42,
        periodic_contribution=sol.required_contribution - 0.01, contribution_frequency="biweekly", goal_amount=15_000.0,
    )
    assert below.goal is not None and below.goal.prob_reach_goal_at_horizon < 0.8

    with pytest.raises(ValueError):
        solve_contribution_for_goal(log_r, 15_000.0, 252, "none")
    with pytest.raises(ValueError):
        solve_contribution_for_goal(log_r, 15_000.0, 252, "monthly", success_probability=1.0)
    with pytest.raises(ValueError):
        solve_contribution_for_goal(log_r, -5.0, 252, "monthly")
    with pytest.raises(ValueError):
        compute_goal_metrics(np.ones((3, 4)), 0.0, np.ones(4))


def test_fx_convention_adds_currency_log_returns() -> None:
    dates = pd.bdate_range("2025-01-06", periods=6)
    asset = pd.Series([100.0, 102.0, 101.0, 105.0, 104.0, 108.0], index=dates)
    # FX sin dato el día 3 (feriado cambiario): se usa el último dato disponible (as-of)
    fx = pd.Series([17.0, 17.2, 17.1, 17.5, 17.4], index=dates.delete(3))

    converted = convert_prices_to_investor_currency(asset, fx)
    aligned_fx = np.array([17.0, 17.2, 17.1, 17.1, 17.5, 17.4])
    assert np.allclose(converted.to_numpy(), asset.to_numpy() * aligned_fx, rtol=1e-15)

    inv_r = to_investor_currency_log_returns(asset, fx)
    expected = np.diff(np.log(asset.to_numpy())) + np.diff(np.log(aligned_fx))
    assert np.allclose(inv_r.to_numpy(), expected, rtol=1e-12, atol=1e-15)
    assert inv_r.iloc[2] == pytest.approx(math.log(105.0 / 101.0))  # FX sin cambio ese día

    with pytest.raises(ValueError):
        to_investor_currency_log_returns(asset, pd.Series([17.0, -1.0], index=dates[:2]))


# =============================================================================
# 7. Propagación vía services/, candados y rendimiento
# =============================================================================


def test_services_propagate_contributions_with_exact_engine_parity(
    mocked_asset: AssetMarketData, log_r: np.ndarray
) -> None:
    daily = mocked_asset.returns.log_daily.to_numpy(dtype="float64")
    kwargs = dict(horizon_days=126, n_simulations=1500, seed=42, target_gain_pct=0.12, stop_loss_pct=0.08)

    svc = analyze_loaded_asset(
        mocked_asset, investment_amount=0.0, periodic_contribution=1_000.0, contribution_frequency="quincenal",
        goal_amount=13_000.0, **kwargs,
    )
    direct = run_simulation_report(
        daily, 0.0, method="block_bootstrap", periodic_contribution=1_000.0, contribution_frequency="biweekly",
        goal_amount=13_000.0, **kwargs,
    )
    direct_alt = run_simulation_report(
        daily, 0.0, method="gbm", periodic_contribution=1_000.0, contribution_frequency="biweekly",
        goal_amount=13_000.0, **kwargs,
    )
    prim = svc.primary_simulation
    assert np.array_equal(prim.paths_money, direct.paths_money)
    assert np.array_equal(prim.contributed_path, direct.contributed_path)
    assert prim.contribution_outcome == direct.contribution_outcome
    assert prim.baseline_comparison == direct.baseline_comparison
    assert prim.stopping_time == direct.stopping_time
    assert prim.goal == direct.goal
    assert np.array_equal(svc.comparison_simulation.paths_money, direct_alt.paths_money)
    assert svc.comparison_simulation.contribution_frequency == "biweekly"
    assert prim.num_contributions == 12 and prim.total_contributed == 12_000.0
    # Riesgo de un día expresado sobre el primer dinero realmente expuesto (una aportación)
    assert svc.risk_reference_amount == 1_000.0
    assert svc.risk_report.investment_amount == 1_000.0
    assert svc.contribution_plan is not None and svc.contribution_plan.num_contributions == 12
    assert svc.fx_adjusted is False

    # Aportación 0 vía services: idéntico al flujo por defecto previo
    default = run_asset_analysis("voo", asset_loader=lambda _t, _p: mocked_asset, investment_amount=15_000.0, **kwargs)
    zero = run_asset_analysis(
        "voo", asset_loader=lambda _t, _p: mocked_asset, investment_amount=15_000.0,
        periodic_contribution=0.0, contribution_frequency="weekly", **kwargs,
    )
    legacy_paths = _legacy_bootstrap_paths(daily, 15_000.0, 126, 1500, 20, 42)
    assert np.array_equal(default.primary_simulation.paths_money, legacy_paths)
    assert np.array_equal(zero.primary_simulation.paths_money, legacy_paths)
    assert zero.primary_simulation.stopping_time == default.primary_simulation.stopping_time
    assert zero.risk_report == default.risk_report
    assert zero.verdict == default.verdict
    assert default.risk_reference_amount == 15_000.0

    with pytest.raises(ValueError):
        analyze_loaded_asset(mocked_asset, investment_amount=0.0, periodic_contribution=0.0, **kwargs)

    sol = solve_goal_contribution(
        mocked_asset, goal_amount=15_000.0, horizon_days=252, contribution_frequency="biweekly", initial_investment=2_000.0
    )
    direct_sol = solve_contribution_for_goal(daily, 15_000.0, 252, "biweekly", initial_investment=2_000.0)
    assert sol == direct_sol


def test_services_fx_adjusted_simulation(mocked_asset: AssetMarketData) -> None:
    prices = mocked_asset.prices
    constant_fx = pd.Series(17.0, index=prices.index)
    kwargs = dict(investment_amount=2_000.0, horizon_days=63, n_simulations=500, seed=4,
                  periodic_contribution=100.0, contribution_frequency="weekly")
    native = analyze_loaded_asset(mocked_asset, **kwargs)
    fx_const = analyze_loaded_asset(mocked_asset, fx_rate_history=constant_fx, **kwargs)
    assert fx_const.fx_adjusted is True
    # Un tipo de cambio constante no agrega riesgo cambiario: mismas trayectorias (salvo redondeo)
    assert np.allclose(fx_const.primary_simulation.paths_money, native.primary_simulation.paths_money, rtol=1e-9)

    rng = np.random.default_rng(8)
    moving_fx = pd.Series(17.0 * np.exp(np.cumsum(rng.normal(0.0, 0.006, len(prices)))), index=prices.index)
    fx_moving = analyze_loaded_asset(mocked_asset, fx_rate_history=moving_fx, **kwargs)
    assert fx_moving.risk_report.descriptive.annualized_volatility != native.risk_report.descriptive.annualized_volatility
    assert fx_moving.primary_simulation.total_contributed == native.primary_simulation.total_contributed


def test_architecture_locks_for_block6_files() -> None:
    new_or_modified = [
        ROOT_DIR / "engine" / "contributions.py",
        ROOT_DIR / "engine" / "currency.py",
        ROOT_DIR / "engine" / "simulation.py",
        ROOT_DIR / "services" / "analysis_service.py",
        ROOT_DIR / "services" / "__init__.py",
        Path(__file__),
    ]
    for path in new_or_modified:
        source = path.read_text(encoding="utf-8")
        assert _EMOJI_PATTERN.search(source) is None, f"Emoji no permitido en {path.name}"
        tree = ast.parse(source)
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                roots.add(node.module.split(".")[0])
        assert not roots & {"streamlit", "ui"}, f"{path.name} no debe importar streamlit ni ui"
        if path.parent.name == "engine":
            assert not roots & {"services", "data", "export"}, f"{path.name} debe ser un motor puro"

    for path in sorted((ROOT_DIR / "services").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] in {"streamlit", "ui"} for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in {"streamlit", "ui"}


def test_contribution_simulation_performance_under_two_seconds(log_r: np.ndarray) -> None:
    t0 = time.perf_counter()
    for method in ("block_bootstrap", "gbm"):
        rep = run_simulation_report(
            log_r, 0.0, 252, method=method, n_simulations=3000, seed=42,
            periodic_contribution=500.0, contribution_frequency="weekly", goal_amount=30_000.0,
        )
        assert rep.num_contributions == 50
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"Simulaciones con aportaciones tardaron {elapsed:.3f}s (límite 2.0s)"
