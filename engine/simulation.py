"""
Motor vectorizado de simulación estocástica y tiempos de paro (`engine/simulation.py`).

Diseño de alto rendimiento (< 2 segundos en tiempo real):
    - Todas las trayectorias (`2,000` a `10,000` rutas) se generan mediante operaciones
      matriciales puras de NumPy sin bucles en Python sobre simulaciones.
    - Incluye dos motores complementarios:
        1. **Bootstrap Empírico por Bloques (`block_bootstrap`)**: Remuestrea bloques de
           `h` días hábiles consecutivos de la historia real, conservando la asimetría,
           las colas pesadas y los clústeres de volatilidad observados en el mercado.
           Aplica automáticamente `effective_block = min(block_size, horizon_days, n_obs)`
           para horizontes cortos menores a 20 días.
        2. **Movimiento Browniano Geométrico (`gbm`)**: Modelo paramétrico continuo
           clásico, implementado respetando exactamente la corrección de Itô sin caer en
           el error común de restar dos veces `0.5 * sigma^2`.

Aportaciones periódicas (Bloque 6, ver `engine/contributions.py`):
    - Ambos motores generan primero la matriz de rendimientos logarítmicos diarios `r_t`
      `(N, T)` y después aplican la MISMA recurrencia `V_t = V_{t-1} * exp(r_t) + a_t`,
      con `C_t = C_{t-1} + a_t` como capital aportado acumulado.
    - Con aportación `0` las trayectorias, percentiles, tiempos de paro y métricas coinciden
      bit a bit con el motor previo para la misma semilla.
    - Tiempos de paro con DCA: los umbrales se evalúan contra `C_t` (no contra el monto
      inicial) y solo en días con `C_t > 0`:
          meta:   primer `t >= 1` con `V_t >= C_t * (1 + g)`
          límite: primer `t >= 1` con `V_t <= C_t * (1 - l)`
      Con `a_t = 0` y `C_0 > 0` se reduce exactamente a `V_t >= C_0 (1 + g)` y `V_t <= C_0 (1 - l)`.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

import numpy as np

from engine.contributions import (
    CONTRIBUTION_FREQUENCIES,
    CONTRIBUTION_FREQUENCY_LABELS_ES,
    MAX_HORIZON_DAYS,
    TRADING_DAYS_PER_YEAR,
    ContributionFrequency,
    ContributionPlan,
    build_contribution_plan,
    build_wealth_paths,
    build_wealth_paths_with_terminal_log,
    contribution_day_indices,
)

SimulationMethod = Literal["block_bootstrap", "gbm"]
DEFAULT_BLOCK_SIZE_DAYS: int = 20

__all__ = [
    "CONTRIBUTION_FREQUENCIES",
    "CONTRIBUTION_FREQUENCY_LABELS_ES",
    "DEFAULT_BLOCK_SIZE_DAYS",
    "MAX_HORIZON_DAYS",
    "TRADING_DAYS_PER_YEAR",
    "ContributionBaselineComparison",
    "ContributionFrequency",
    "ContributionOutcome",
    "ContributionPlan",
    "FanChartPercentiles",
    "GoalContributionSolution",
    "GoalMetrics",
    "SimulationMethod",
    "SimulationReport",
    "StoppingTimeMetrics",
    "build_contribution_plan",
    "build_wealth_paths",
    "compute_contribution_outcome",
    "compute_fan_chart_percentiles",
    "compute_goal_metrics",
    "compute_stopping_times",
    "contribution_day_indices",
    "run_simulation_report",
    "simulate_block_bootstrap_paths",
    "simulate_gbm_paths",
    "solve_contribution_for_goal",
]


@dataclass(frozen=True)
class FanChartPercentiles:
    """Bandas intercuantílicas día a día expresadas directamente en moneda real."""

    days: np.ndarray
    p10_money: np.ndarray
    p25_money: np.ndarray
    p50_money: np.ndarray
    p75_money: np.ndarray
    p90_money: np.ndarray


@dataclass(frozen=True)
class StoppingTimeMetrics:
    """
    Métricas de primer cruce de umbrales (tiempos de paro / first-passage times).

    Por qué importan financieramente:
        Evaluar solo el valor al día final `H` oculta el riesgo de trayectoria (*path risk*):
        un inversionista con límite de pérdida o stop-loss en `-10%` puede quedar fuera de la
        posición a mitad de camino aunque la trayectoria se recupere después.

    Con aportaciones periódicas los umbrales son dinámicos (`C_t * (1 + g)` y `C_t * (1 - l)`);
    `target_gain_money` y `stop_loss_money` reportan su valor al cierre del horizonte (`C_T`).
    Sin aportaciones coinciden con el umbral fijo sobre el monto inicial.
    """

    target_gain_pct: float
    stop_loss_pct: float
    target_gain_money: float
    stop_loss_money: float
    prob_hit_gain_anytime: float
    prob_hit_loss_anytime: float
    prob_gain_before_loss: float
    prob_loss_before_gain: float
    median_days_to_gain: float | None
    median_days_to_loss: float | None


@dataclass(frozen=True)
class ContributionOutcome:
    """
    Separación honesta entre dinero propio aportado (`C_T`) y resultado de mercado (`V_T - C_T`).

    Como `C_T` es determinista, los percentiles de ganancia neta son `percentil(V_T) - C_T`.
    """

    initial_investment: float
    periodic_contribution: float
    contribution_frequency: ContributionFrequency
    num_contributions: int
    total_contributed: float
    final_value_p10: float
    final_value_p50: float
    final_value_p90: float
    net_gain_p10: float
    net_gain_p50: float
    net_gain_p90: float
    net_return_p10: float
    net_return_p50: float
    net_return_p90: float
    expected_net_gain: float
    prob_net_gain_positive: float
    prob_net_loss: float


@dataclass(frozen=True)
class ContributionBaselineComparison:
    """
    Comparación pareada contra aportación `$0` (mismas trayectorias de mercado, misma semilla).

    `baseline` = solo el monto inicial invertido (`I * exp(G_T)`); `extra_final_value` =
    `V_T - baseline_T` por trayectoria (siempre `>= 0`), y `market_gain_on_contributions` =
    `extra_final_value - (C_T - I)` es la ganancia o pérdida de mercado generada por los depósitos.
    """

    baseline_total_contributed: float
    contributions_added: float
    baseline_final_p10: float
    baseline_final_p50: float
    baseline_final_p90: float
    extra_final_value_p10: float
    extra_final_value_p50: float
    extra_final_value_p90: float
    market_gain_on_contributions_p50: float


@dataclass(frozen=True)
class GoalMetrics:
    """Modo Meta: probabilidad de reunir un monto objetivo (ej. unas vacaciones) en el plazo."""

    goal_amount: float
    prob_reach_goal_at_horizon: float
    prob_reach_goal_anytime: float
    median_days_to_goal: float | None
    total_contributed: float
    savings_only_gap: float
    contributions_alone_reach_goal: bool
    final_value_p50: float
    shortfall_p50: float


@dataclass(frozen=True)
class GoalContributionSolution:
    """
    Aportación periódica mínima para reunir `goal_amount` con probabilidad `success_probability`.

    Se resuelve de forma exacta sobre las mismas trayectorias simuladas usando la linealidad
    `V_T(a) = I * exp(G_T) + a * S`, con `S = sum_k exp(G_T - G_{t_k})` por trayectoria.
    """

    goal_amount: float
    initial_investment: float
    contribution_frequency: ContributionFrequency
    horizon_days: int
    num_contributions: int
    success_probability: float
    required_contribution: float
    total_contributed: float
    savings_only_contribution: float
    achieved_probability: float
    method: SimulationMethod
    n_simulations: int


@dataclass(frozen=True)
class SimulationReport:
    """Resultado completo de proyección futura y análisis de barreras."""

    method: SimulationMethod
    investment_amount: float
    horizon_days: int
    n_simulations: int
    effective_block_size: int | None
    paths_money: np.ndarray
    fan_chart: FanChartPercentiles
    stopping_time: StoppingTimeMetrics
    prob_positive_at_horizon: float
    initial_investment: float
    periodic_contribution: float
    contribution_frequency: ContributionFrequency
    num_contributions: int
    total_contributed: float
    contributed_path: np.ndarray
    contribution_outcome: ContributionOutcome
    baseline_comparison: ContributionBaselineComparison
    goal: GoalMetrics | None = None


def _validate_sim_inputs(
    log_returns: np.ndarray,
    horizon_days: int,
    n_simulations: int,
) -> np.ndarray:
    """Valida insumos comunes de los simuladores vectorizados (los montos los valida el plan)."""
    arr = np.asarray(log_returns, dtype=np.float64).ravel()
    arr = arr[np.isfinite(arr)]

    if arr.size < 20:
        raise ValueError("Se requieren al menos 20 rendimientos diarios válidos para simular trayectorias.")
    if horizon_days < 1:
        raise ValueError("El horizonte temporal en días hábiles debe ser al menos 1.")
    if horizon_days > MAX_HORIZON_DAYS:
        raise ValueError(f"El horizonte máximo es de 30 años ({MAX_HORIZON_DAYS:,} días hábiles).")
    if n_simulations < 100:
        raise ValueError("El número de simulaciones debe ser al menos 100 para estimar cuantiles estables.")

    return arr


def _sample_gbm_log_returns(
    arr: np.ndarray,
    horizon_days: int,
    n_simulations: int,
    seed: int | None,
) -> np.ndarray:
    """
    Nota didáctica sobre el Lema de Itô:
        Bajo `dS_t / S_t = mu_aritm * dt + sigma * dW_t`, el incremento del log-precio es
        `r_t = ln(S_t / S_{t-1}) = (mu_aritm - 0.5 * sigma^2) * dt + sigma * sqrt(dt) * Z_t`.
        Como `mean(log_returns)` ya estima directamente `E[r_t] = (mu_aritm - 0.5 * sigma^2) * dt`,
        simular `N(mean(log_returns), std(log_returns)^2)` respeta exactamente el Lema de Itô
        sin descontar `0.5 * sigma^2` por segunda vez.
    """
    mu_log = float(np.mean(arr))
    sigma_log = float(np.std(arr, ddof=1))

    rng = np.random.default_rng(seed)
    return rng.normal(
        loc=mu_log,
        scale=sigma_log,
        size=(n_simulations, horizon_days),
    )


def _sample_block_bootstrap_log_returns(
    arr: np.ndarray,
    horizon_days: int,
    n_simulations: int,
    block_size: int | None,
    seed: int | None,
) -> tuple[np.ndarray, int]:
    """Remuestrea bloques consecutivos y devuelve `(matriz (N, T) de r_t, bloque efectivo)`."""
    requested_block = DEFAULT_BLOCK_SIZE_DAYS if block_size is None else int(block_size)
    if requested_block < 1:
        raise ValueError("El tamaño de bloque debe ser al menos 1 día hábil.")

    effective_block = min(requested_block, int(horizon_days), int(arr.size))
    n_blocks = (horizon_days + effective_block - 1) // effective_block
    max_start_idx = int(arr.size) - effective_block

    rng = np.random.default_rng(seed)
    # Índices iniciales aleatorios de cada bloque: shape (n_simulations, n_blocks)
    block_starts = rng.integers(0, max_start_idx + 1, size=(n_simulations, n_blocks))
    offsets = np.arange(effective_block, dtype=np.intp)

    # Tensor 3D de índices por broadcasting -> aplanado y recortado exactamente a horizon_days
    idx_matrix = (block_starts[:, :, None] + offsets[None, None, :]).reshape(
        n_simulations, n_blocks * effective_block
    )[:, :horizon_days]

    return arr[idx_matrix], effective_block


def _sample_log_returns(
    arr: np.ndarray,
    method: SimulationMethod,
    horizon_days: int,
    n_simulations: int,
    block_size: int | None,
    seed: int | None,
) -> tuple[np.ndarray, int | None]:
    if method == "block_bootstrap":
        return _sample_block_bootstrap_log_returns(arr, horizon_days, n_simulations, block_size, seed)
    if method == "gbm":
        return _sample_gbm_log_returns(arr, horizon_days, n_simulations, seed), None
    raise ValueError(f"Método de simulación no soportado: '{method}'. Usa 'block_bootstrap' o 'gbm'.")


def simulate_gbm_paths(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    n_simulations: int = 3000,
    seed: int | None = 42,
    *,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
) -> np.ndarray:
    """
    Simula trayectorias de riqueza bajo Movimiento Browniano Geométrico (MBG).

    Con aportaciones aplica `V_t = V_{t-1} * exp(r_t) + a_t` sobre los mismos choques `r_t`.
    """
    arr = _validate_sim_inputs(log_returns, horizon_days, n_simulations)
    plan = build_contribution_plan(investment_amount, horizon_days, periodic_contribution, contribution_frequency)
    daily_log_shocks = _sample_gbm_log_returns(arr, horizon_days, n_simulations, seed)
    return build_wealth_paths(daily_log_shocks, plan)


def simulate_block_bootstrap_paths(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    n_simulations: int = 3000,
    block_size: int | None = DEFAULT_BLOCK_SIZE_DAYS,
    seed: int | None = 42,
    *,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
) -> tuple[np.ndarray, int]:
    """
    Simula trayectorias concatenando bloques aleatorios de `h` días históricos consecutivos.

    Por qué bloques consecutivos en lugar de días independientes (i.i.d.):
        En mercados reales la volatilidad se agrupa (*volatility clustering*): los días de
        pánico suelen ir seguidos de más turbulencia o rebotes violentos. Extraer bloques
        contiguos de longitud `h` preserva esa dependencia de corto plazo.

    Guardrail de horizonte corto:
        El tamaño efectivo del bloque se ajusta siempre mediante
        `min(block_size, horizon_days, len(log_returns))` para funcionar limpiamente cuando
        el horizonte seleccionado es menor a 20 días hábiles.
    """
    arr = _validate_sim_inputs(log_returns, horizon_days, n_simulations)
    plan = build_contribution_plan(investment_amount, horizon_days, periodic_contribution, contribution_frequency)
    sampled_log_returns, effective_block = _sample_block_bootstrap_log_returns(
        arr, horizon_days, n_simulations, block_size, seed
    )
    return build_wealth_paths(sampled_log_returns, plan), effective_block


def compute_fan_chart_percentiles(paths_money: np.ndarray) -> FanChartPercentiles:
    """Extrae las curvas percentiles P10, P25, P50, P75 y P90 a lo largo del horizonte."""
    if paths_money.ndim != 2 or paths_money.shape[1] < 2:
        raise ValueError("`paths_money` debe ser una matriz 2D con forma (n_sims, horizon_days + 1).")

    q = np.percentile(paths_money, [10, 25, 50, 75, 90], axis=0)
    days = np.arange(paths_money.shape[1], dtype=np.int32)

    return FanChartPercentiles(
        days=days,
        p10_money=q[0],
        p25_money=q[1],
        p50_money=q[2],
        p75_money=q[3],
        p90_money=q[4],
    )


def _resolve_contributed_path(
    paths_money: np.ndarray,
    investment_amount: float,
    contributed_path: np.ndarray | None,
) -> np.ndarray:
    n_cols = paths_money.shape[1]
    if contributed_path is None:
        if not (investment_amount > 0) or not math.isfinite(float(investment_amount)):
            raise ValueError("El monto inicial debe ser positivo.")
        return np.full(n_cols, float(investment_amount), dtype=np.float64)

    c_path = np.asarray(contributed_path, dtype=np.float64).ravel()
    if c_path.shape[0] != n_cols:
        raise ValueError("`contributed_path` debe tener longitud horizon_days + 1, igual que las trayectorias.")
    if not np.all(np.isfinite(c_path)) or np.any(c_path < 0.0):
        raise ValueError("`contributed_path` debe contener montos finitos mayores o iguales a 0.")
    if np.any(np.diff(c_path) < 0.0):
        raise ValueError("`contributed_path` debe ser no decreciente (solo hay depósitos, no retiros).")
    if not c_path[-1] > 0.0:
        raise ValueError("El capital aportado al final del horizonte debe ser positivo.")
    return c_path


def compute_stopping_times(
    paths_money: np.ndarray,
    investment_amount: float,
    target_gain_pct: float = 0.15,
    stop_loss_pct: float = 0.10,
    contributed_path: np.ndarray | None = None,
) -> StoppingTimeMetrics:
    """
    Calcula tiempos de paro (primer día hábil `tau` en que la riqueza cruza una barrera)
    de manera 100% vectorizada sobre la matriz de trayectorias.

    Parámetros:
        target_gain_pct: Ganancia objetivo en proporción positiva (ej. `0.15` para `+15%`).
        stop_loss_pct: Magnitud del límite de pérdida (acepta `0.10` o `-0.10` como `-10%`).
        contributed_path: Capital aportado acumulado `C_t` (longitud `T + 1`). Si es `None`,
            se usa `C_t = investment_amount` constante (regla original sin aportaciones).

    Regla con aportaciones (solo en días con `C_t > 0`):
        meta `tau_g = min{t >= 1 : V_t >= C_t (1 + g)}`, límite `tau_l = min{t >= 1 : V_t <= C_t (1 - l)}`.
    """
    if paths_money.ndim != 2 or paths_money.shape[1] < 2:
        raise ValueError("`paths_money` debe tener dimensiones (n_simulations, horizon_days + 1).")
    c_path = _resolve_contributed_path(paths_money, investment_amount, contributed_path)
    if target_gain_pct <= 0:
        raise ValueError("La meta de ganancia porcentual debe ser mayor a 0 (ej. 0.15 para +15%).")

    loss_magnitude = abs(float(stop_loss_pct))
    if not (0.0 < loss_magnitude < 1.0):
        raise ValueError("El límite de pérdida debe ubicarse entre 0% y 100% (ej. 0.10 para -10%).")

    gain_factor = 1.0 + float(target_gain_pct)
    loss_factor = 1.0 - loss_magnitude
    target_gain_money = float(c_path[-1] * gain_factor)
    stop_loss_money = float(c_path[-1] * loss_factor)

    # Evaluamos cruces desde el día 1 hasta H y solo donde ya existe capital aportado (C_t > 0)
    future_paths = paths_money[:, 1:]
    future_contrib = c_path[1:]
    active_days = future_contrib > 0.0
    gain_hits = (future_paths >= future_contrib * gain_factor) & active_days
    loss_hits = (future_paths <= future_contrib * loss_factor) & active_days

    ever_gain = np.any(gain_hits, axis=1)
    ever_loss = np.any(loss_hits, axis=1)

    # np.argmax sobre booleanos devuelve la primera posición True en O(1) vectorizado
    tau_gain = np.where(ever_gain, np.argmax(gain_hits, axis=1) + 1, np.inf)
    tau_loss = np.where(ever_loss, np.argmax(loss_hits, axis=1) + 1, np.inf)

    prob_gain_any = float(np.mean(ever_gain))
    prob_loss_any = float(np.mean(ever_loss))

    # Carrera entre barreras absorbentes: ¿qué umbral se toca primero en la trayectoria?
    prob_gain_first = float(np.mean(ever_gain & (tau_gain < tau_loss)))
    prob_loss_first = float(np.mean(ever_loss & (tau_loss < tau_gain)))

    median_gain_days = float(np.median(tau_gain[ever_gain])) if np.any(ever_gain) else None
    median_loss_days = float(np.median(tau_loss[ever_loss])) if np.any(ever_loss) else None

    return StoppingTimeMetrics(
        target_gain_pct=float(target_gain_pct),
        stop_loss_pct=-loss_magnitude,
        target_gain_money=target_gain_money,
        stop_loss_money=stop_loss_money,
        prob_hit_gain_anytime=prob_gain_any,
        prob_hit_loss_anytime=prob_loss_any,
        prob_gain_before_loss=prob_gain_first,
        prob_loss_before_gain=prob_loss_first,
        median_days_to_gain=median_gain_days,
        median_days_to_loss=median_loss_days,
    )


def compute_contribution_outcome(final_values: np.ndarray, plan: ContributionPlan) -> ContributionOutcome:
    """Resume `V_T` frente a `C_T`: ganancia neta en dinero y en proporción de lo aportado."""
    v_t = np.asarray(final_values, dtype=np.float64).ravel()
    c_t = plan.total_contributed
    q = np.percentile(v_t, [10, 50, 90])
    net = v_t - c_t
    return ContributionOutcome(
        initial_investment=plan.initial_investment,
        periodic_contribution=plan.periodic_contribution,
        contribution_frequency=plan.contribution_frequency,
        num_contributions=plan.num_contributions,
        total_contributed=c_t,
        final_value_p10=float(q[0]),
        final_value_p50=float(q[1]),
        final_value_p90=float(q[2]),
        net_gain_p10=float(q[0] - c_t),
        net_gain_p50=float(q[1] - c_t),
        net_gain_p90=float(q[2] - c_t),
        net_return_p10=float(q[0] / c_t - 1.0),
        net_return_p50=float(q[1] / c_t - 1.0),
        net_return_p90=float(q[2] / c_t - 1.0),
        expected_net_gain=float(np.mean(net)),
        prob_net_gain_positive=float(np.mean(v_t > c_t)),
        prob_net_loss=float(np.mean(v_t < c_t)),
    )


def _compute_baseline_comparison(
    final_values: np.ndarray,
    terminal_log: np.ndarray,
    plan: ContributionPlan,
) -> ContributionBaselineComparison:
    if plan.has_contributions:
        baseline_final = plan.initial_investment * np.exp(terminal_log)
        extra = final_values - baseline_final
    else:
        baseline_final = final_values
        extra = np.zeros_like(final_values)
    contributions_added = float(plan.total_contributed - plan.initial_investment)
    qb = np.percentile(baseline_final, [10, 50, 90])
    qe = np.percentile(extra, [10, 50, 90])
    return ContributionBaselineComparison(
        baseline_total_contributed=plan.initial_investment,
        contributions_added=contributions_added,
        baseline_final_p10=float(qb[0]),
        baseline_final_p50=float(qb[1]),
        baseline_final_p90=float(qb[2]),
        extra_final_value_p10=float(qe[0]),
        extra_final_value_p50=float(qe[1]),
        extra_final_value_p90=float(qe[2]),
        market_gain_on_contributions_p50=float(qe[1] - contributions_added),
    )


def compute_goal_metrics(
    paths_money: np.ndarray,
    goal_amount: float,
    contributed_path: np.ndarray,
) -> GoalMetrics:
    """Modo Meta: `P(V_T >= meta)`, primer día en que se alcanza y brecha frente a solo ahorrar."""
    goal = float(goal_amount)
    if not math.isfinite(goal) or goal <= 0.0:
        raise ValueError("El monto meta debe ser un número positivo.")
    if paths_money.ndim != 2 or paths_money.shape[1] < 2:
        raise ValueError("`paths_money` debe tener dimensiones (n_simulations, horizon_days + 1).")

    c_path = np.asarray(contributed_path, dtype=np.float64).ravel()
    final_values = paths_money[:, -1]
    hits = paths_money[:, 1:] >= goal
    ever_hit = np.any(hits, axis=1)
    tau_goal = np.argmax(hits, axis=1) + 1
    median_p50 = float(np.median(final_values))
    total_contributed = float(c_path[-1])

    return GoalMetrics(
        goal_amount=goal,
        prob_reach_goal_at_horizon=float(np.mean(final_values >= goal)),
        prob_reach_goal_anytime=float(np.mean(ever_hit)),
        median_days_to_goal=float(np.median(tau_goal[ever_hit])) if np.any(ever_hit) else None,
        total_contributed=total_contributed,
        savings_only_gap=float(goal - total_contributed),
        contributions_alone_reach_goal=bool(total_contributed >= goal),
        final_value_p50=median_p50,
        shortfall_p50=float(max(goal - median_p50, 0.0)),
    )


def run_simulation_report(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    method: SimulationMethod = "block_bootstrap",
    n_simulations: int = 3000,
    block_size: int | None = DEFAULT_BLOCK_SIZE_DAYS,
    target_gain_pct: float = 0.15,
    stop_loss_pct: float = 0.10,
    seed: int | None = 42,
    *,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
    goal_amount: float | None = None,
) -> SimulationReport:
    """
    Orquesta la simulación elegida, el abanico de cuantiles, los tiempos de paro y el
    desglose de aportaciones (capital propio vs. resultado de mercado).
    """
    if method not in ("block_bootstrap", "gbm"):
        raise ValueError(f"Método de simulación no soportado: '{method}'. Usa 'block_bootstrap' o 'gbm'.")
    arr = _validate_sim_inputs(log_returns, horizon_days, n_simulations)
    plan = build_contribution_plan(investment_amount, horizon_days, periodic_contribution, contribution_frequency)

    sampled, eff_block = _sample_log_returns(arr, method, horizon_days, n_simulations, block_size, seed)
    paths, terminal_log = build_wealth_paths_with_terminal_log(sampled, plan)
    del sampled

    fan_chart = compute_fan_chart_percentiles(paths)
    stopping = compute_stopping_times(
        paths_money=paths,
        investment_amount=plan.initial_investment,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        contributed_path=plan.contributed_path,
    )
    final_values = paths[:, -1]
    prob_positive = float(np.mean(final_values > plan.total_contributed))
    outcome = compute_contribution_outcome(final_values, plan)
    baseline = _compute_baseline_comparison(final_values, terminal_log, plan)
    goal = (
        compute_goal_metrics(paths, goal_amount, plan.contributed_path)
        if goal_amount is not None
        else None
    )

    return SimulationReport(
        method=method,
        investment_amount=plan.initial_investment,
        horizon_days=int(horizon_days),
        n_simulations=int(n_simulations),
        effective_block_size=eff_block,
        paths_money=paths,
        fan_chart=fan_chart,
        stopping_time=stopping,
        prob_positive_at_horizon=prob_positive,
        initial_investment=plan.initial_investment,
        periodic_contribution=plan.periodic_contribution,
        contribution_frequency=plan.contribution_frequency,
        num_contributions=plan.num_contributions,
        total_contributed=plan.total_contributed,
        contributed_path=plan.contributed_path,
        contribution_outcome=outcome,
        baseline_comparison=baseline,
        goal=goal,
    )


def solve_contribution_for_goal(
    log_returns: np.ndarray,
    goal_amount: float,
    horizon_days: int,
    contribution_frequency: str,
    initial_investment: float = 0.0,
    success_probability: float = 0.5,
    method: SimulationMethod = "block_bootstrap",
    n_simulations: int = 3000,
    block_size: int | None = DEFAULT_BLOCK_SIZE_DAYS,
    seed: int | None = 42,
) -> GoalContributionSolution:
    """
    Modo Meta inverso: aportación periódica mínima (redondeada hacia arriba al centavo) para que
    `P(V_T >= meta) >= success_probability` con las mismas trayectorias y semilla.

    Por trayectoria `i`, la aportación que alcanza justo la meta es
    `a_i = max(0, (meta - I * exp(G_T,i)) / S_i)`; la solución es el cuantil de orden
    `ceil(p * N)` de los `a_i`. `savings_only_contribution` es la aportación que reúne la meta
    sin ningún rendimiento de mercado (`(meta - I) / n`).
    """
    goal = float(goal_amount)
    if not math.isfinite(goal) or goal <= 0.0:
        raise ValueError("El monto meta debe ser un número positivo.")
    p = float(success_probability)
    if not (0.0 < p < 1.0):
        raise ValueError("La probabilidad de éxito debe ubicarse entre 0 y 1 (ej. 0.5 o 0.8).")
    if method not in ("block_bootstrap", "gbm"):
        raise ValueError(f"Método de simulación no soportado: '{method}'. Usa 'block_bootstrap' o 'gbm'.")

    arr = _validate_sim_inputs(log_returns, horizon_days, n_simulations)
    # Plan unitario (I = 0, a = 1) para obtener S_i; valida frecuencia y que haya depósitos.
    unit_plan = build_contribution_plan(0.0, horizon_days, 1.0, contribution_frequency)
    if unit_plan.contribution_frequency == "none":
        raise ValueError("El Modo Meta requiere una frecuencia de aportación semanal, quincenal o mensual.")
    initial = float(initial_investment)
    if not math.isfinite(initial) or initial < 0.0:
        raise ValueError("El monto inicial debe ser un número finito mayor o igual a 0.")

    sampled, _ = _sample_log_returns(arr, method, horizon_days, n_simulations, block_size, seed)
    unit_paths, terminal_log = build_wealth_paths_with_terminal_log(sampled, unit_plan)
    del sampled
    unit_factor = unit_paths[:, -1]  # S_i > 0
    baseline_final = initial * np.exp(terminal_log)

    per_path_required = np.maximum(goal - baseline_final, 0.0) / unit_factor
    order_index = max(int(math.ceil(p * n_simulations - 1e-9)) - 1, 0)
    critical = float(np.sort(per_path_required)[order_index])
    cents = math.ceil(critical * 100.0)
    required = cents / 100.0
    if required < critical:  # Guardrail de redondeo binario: nunca quedar por debajo del crítico
        required = (cents + 1) / 100.0

    n_deposits = unit_plan.num_contributions
    return GoalContributionSolution(
        goal_amount=goal,
        initial_investment=initial,
        contribution_frequency=unit_plan.contribution_frequency,
        horizon_days=int(horizon_days),
        num_contributions=n_deposits,
        success_probability=p,
        required_contribution=float(required),
        total_contributed=float(initial + required * n_deposits),
        savings_only_contribution=float(max(goal - initial, 0.0) / n_deposits),
        achieved_probability=float(np.mean(per_path_required <= required)),
        method=method,
        n_simulations=int(n_simulations),
    )
