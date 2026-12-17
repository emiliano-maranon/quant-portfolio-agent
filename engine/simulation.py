"""
Motor vectorizado de simulación estocástica y tiempos de paro (`engine/simulation.py`).

Diseño de alto rendimiento (< 2 segundos en tiempo real):
    - Todas las trayectorias (`2,000` a `10,000` rutas) se generan mediante operaciones
      matriciales puras de NumPy sin bucles en Python sobre simulaciones ni sobre días.
    - Incluye dos motores complementarios:
        1. **Bootstrap Empírico por Bloques (`block_bootstrap`)**: Remuestrea bloques de
           `h` días hábiles consecutivos de la historia real, conservando la asimetría,
           las colas pesadas y los clústeres de volatilidad observados en el mercado.
           Aplica automáticamente `effective_block = min(block_size, horizon_days, n_obs)`
           para horizontes cortos menores a 20 días.
        2. **Movimiento Browniano Geométrico (`gbm`)**: Modelo paramétrico continuo
           clásico, implementado respetando exactamente la corrección de Itô sin caer en
           el error común de restar dos veces `0.5 * sigma^2`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import numpy as np

SimulationMethod = Literal["block_bootstrap", "gbm"]
DEFAULT_BLOCK_SIZE_DAYS: int = 20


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


def _validate_sim_inputs(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    n_simulations: int,
) -> np.ndarray:
    """Valida insumos comunes de los simuladores vectorizados."""
    arr = np.asarray(log_returns, dtype=np.float64).ravel()
    arr = arr[np.isfinite(arr)]

    if arr.size < 20:
        raise ValueError("Se requieren al menos 20 rendimientos diarios válidos para simular trayectorias.")
    if investment_amount <= 0 or not np.isfinite(investment_amount):
        raise ValueError("El monto a invertir debe ser estrictamente positivo.")
    if horizon_days < 1:
        raise ValueError("El horizonte temporal en días hábiles debe ser al menos 1.")
    if n_simulations < 100:
        raise ValueError("El número de simulaciones debe ser al menos 100 para estimar cuantiles estables.")

    return arr


def simulate_gbm_paths(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    n_simulations: int = 3000,
    seed: int | None = 42,
) -> np.ndarray:
    """
    Simula trayectorias de riqueza bajo Movimiento Browniano Geométrico (MBG).

    Nota didáctica sobre el Lema de Itô:
        Bajo `dS_t / S_t = mu_aritm * dt + sigma * dW_t`, el incremento del log-precio es
        `r_t = ln(S_t / S_{t-1}) = (mu_aritm - 0.5 * sigma^2) * dt + sigma * sqrt(dt) * Z_t`.
        Como `mean(log_returns)` ya estima directamente `E[r_t] = (mu_aritm - 0.5 * sigma^2) * dt`,
        simular `N(mean(log_returns), std(log_returns)^2)` respeta exactamente el Lema de Itô
        sin descontar `0.5 * sigma^2` por segunda vez.
    """
    arr = _validate_sim_inputs(log_returns, investment_amount, horizon_days, n_simulations)

    mu_log = float(np.mean(arr))
    sigma_log = float(np.std(arr, ddof=1))

    rng = np.random.default_rng(seed)
    daily_log_shocks = rng.normal(
        loc=mu_log,
        scale=sigma_log,
        size=(n_simulations, horizon_days),
    )

    paths = np.empty((n_simulations, horizon_days + 1), dtype=np.float64)
    paths[:, 0] = float(investment_amount)
    np.cumsum(daily_log_shocks, axis=1, out=paths[:, 1:])
    np.exp(paths[:, 1:], out=paths[:, 1:])
    paths[:, 1:] *= float(investment_amount)

    return paths


def simulate_block_bootstrap_paths(
    log_returns: np.ndarray,
    investment_amount: float,
    horizon_days: int,
    n_simulations: int = 3000,
    block_size: int | None = DEFAULT_BLOCK_SIZE_DAYS,
    seed: int | None = 42,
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
    arr = _validate_sim_inputs(log_returns, investment_amount, horizon_days, n_simulations)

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

    sampled_log_returns = arr[idx_matrix]

    paths = np.empty((n_simulations, horizon_days + 1), dtype=np.float64)
    paths[:, 0] = float(investment_amount)
    np.cumsum(sampled_log_returns, axis=1, out=paths[:, 1:])
    np.exp(paths[:, 1:], out=paths[:, 1:])
    paths[:, 1:] *= float(investment_amount)

    return paths, effective_block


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


def compute_stopping_times(
    paths_money: np.ndarray,
    investment_amount: float,
    target_gain_pct: float = 0.15,
    stop_loss_pct: float = 0.10,
) -> StoppingTimeMetrics:
    """
    Calcula tiempos de paro (primer día hábil `tau` en que la riqueza cruza una barrera)
    de manera 100% vectorizada sobre la matriz de trayectorias.

    Parámetros:
        target_gain_pct: Ganancia objetivo en proporción positiva (ej. `0.15` para `+15%`).
        stop_loss_pct: Magnitud del límite de pérdida (acepta `0.10` o `-0.10` como `-10%`).
    """
    if paths_money.ndim != 2 or paths_money.shape[1] < 2:
        raise ValueError("`paths_money` debe tener dimensiones (n_simulations, horizon_days + 1).")
    if investment_amount <= 0:
        raise ValueError("El monto inicial debe ser positivo.")
    if target_gain_pct <= 0:
        raise ValueError("La meta de ganancia porcentual debe ser mayor a 0 (ej. 0.15 para +15%).")

    loss_magnitude = abs(float(stop_loss_pct))
    if not (0.0 < loss_magnitude < 1.0):
        raise ValueError("El límite de pérdida debe ubicarse entre 0% y 100% (ej. 0.10 para -10%).")

    target_gain_money = float(investment_amount * (1.0 + target_gain_pct))
    stop_loss_money = float(investment_amount * (1.0 - loss_magnitude))

    # Evaluamos cruces desde el día 1 hasta H
    future_paths = paths_money[:, 1:]
    gain_hits = future_paths >= target_gain_money
    loss_hits = future_paths <= stop_loss_money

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
) -> SimulationReport:
    """Orquesta la simulación elegida, el abanico de cuantiles y los tiempos de paro."""
    if method == "block_bootstrap":
        paths, eff_block = simulate_block_bootstrap_paths(
            log_returns=log_returns,
            investment_amount=investment_amount,
            horizon_days=horizon_days,
            n_simulations=n_simulations,
            block_size=block_size,
            seed=seed,
        )
    elif method == "gbm":
        paths = simulate_gbm_paths(
            log_returns=log_returns,
            investment_amount=investment_amount,
            horizon_days=horizon_days,
            n_simulations=n_simulations,
            seed=seed,
        )
        eff_block = None
    else:
        raise ValueError(f"Método de simulación no soportado: '{method}'. Usa 'block_bootstrap' o 'gbm'.")

    fan_chart = compute_fan_chart_percentiles(paths)
    stopping = compute_stopping_times(
        paths_money=paths,
        investment_amount=investment_amount,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
    )
    prob_positive = float(np.mean(paths[:, -1] > investment_amount))

    return SimulationReport(
        method=method,
        investment_amount=float(investment_amount),
        horizon_days=int(horizon_days),
        n_simulations=int(n_simulations),
        effective_block_size=eff_block,
        paths_money=paths,
        fan_chart=fan_chart,
        stopping_time=stopping,
        prob_positive_at_horizon=prob_positive,
    )
