"""
Calendario determinista y recurrencia de aportaciones periódicas (DCA) (`engine/contributions.py`).

Convenciones (base de 252 días hábiles por año, malla discreta `t = 0, 1, ..., T`):

    Frecuencias soportadas (claves canónicas y alias en español):
        - `"none"`     (`"ninguna"`, `"sin"`):  sin aportaciones periódicas.
        - `"weekly"`   (`"semanal"`):           cada 5 días hábiles -> `t_k = 5k`.
        - `"biweekly"` (`"quincenal"`):         24 quincenas por año -> `t_k = floor(21k / 2)`
                                                (pasos alternados de 10 y 11 días: 10, 21, 31, 42, ...).
        - `"monthly"`  (`"mensual"`):           cada 21 días hábiles -> `t_k = 21k` (12 por año).

    Momento del depósito:
        - El depósito `k >= 1` ocurre al CIERRE del día hábil `t_k`, después de aplicar el
          rendimiento de ese día; por lo tanto no gana ni pierde nada ese mismo día.
        - En `t = 0` solo existe el capital inicial (no hay aportación periódica en `t = 0`).
        - Solo cuentan los depósitos con `t_k <= T`.

    Recurrencia de riqueza (`V`) y capital aportado (`C`):
        - `V_0 = I`, `C_0 = I` (con `I = initial_investment`).
        - Para `t = 1, ..., T`:
              `V_t = V_{t-1} * exp(r_t) + a_t`
              `C_t = C_{t-1} + a_t`
          donde `a_t = periodic_contribution` si `t` es día de depósito y `0` en otro caso.
        - Forma cerrada equivalente (útil para pruebas analíticas):
              `V_T = I * exp(G_T) + sum_k a * exp(G_T - G_{t_k})`, con `G_t = r_1 + ... + r_t`.

    Paridad: si no hay aportaciones (`a_t = 0` para todo `t`), la construcción de trayectorias
    ejecuta exactamente las mismas operaciones de punto flotante que el motor previo
    (`I * exp(cumsum(r))`), de modo que los resultados coinciden bit a bit.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

import numpy as np

ContributionFrequency = Literal["none", "weekly", "biweekly", "monthly"]

TRADING_DAYS_PER_YEAR: int = 252
MAX_HORIZON_YEARS: int = 30
MAX_HORIZON_DAYS: int = MAX_HORIZON_YEARS * TRADING_DAYS_PER_YEAR  # 7,560 días hábiles

CONTRIBUTION_FREQUENCIES: tuple[ContributionFrequency, ...] = ("none", "weekly", "biweekly", "monthly")

CONTRIBUTION_FREQUENCY_LABELS_ES: dict[ContributionFrequency, str] = {
    "none": "Sin aportaciones",
    "weekly": "Semanal",
    "biweekly": "Quincenal",
    "monthly": "Mensual",
}

# Paso de calendario como fracción exacta (numerador, denominador) de días hábiles:
# t_k = floor(k * numerador / denominador). Se usa aritmética entera para evitar redondeos.
CONTRIBUTION_STEP_FRACTIONS: dict[ContributionFrequency, tuple[int, int]] = {
    "weekly": (5, 1),
    "biweekly": (21, 2),
    "monthly": (21, 1),
}

CONTRIBUTIONS_PER_YEAR: dict[ContributionFrequency, float] = {
    "none": 0.0,
    "weekly": TRADING_DAYS_PER_YEAR / 5.0,  # 50.4 depósitos por cada 252 días hábiles
    "biweekly": 24.0,
    "monthly": 12.0,
}

_FREQUENCY_ALIASES: dict[str, ContributionFrequency] = {
    "none": "none",
    "ninguna": "none",
    "ninguno": "none",
    "sin": "none",
    "sin aportaciones": "none",
    "weekly": "weekly",
    "semanal": "weekly",
    "biweekly": "biweekly",
    "quincenal": "biweekly",
    "monthly": "monthly",
    "mensual": "monthly",
}


@dataclass(frozen=True)
class ContributionPlan:
    """
    Plan determinista y validado de aportaciones sobre la malla `t = 0, ..., T`.

    Atributos:
        schedule: Vector `a_t` de longitud `T + 1` (con `a_0 = 0`).
        contributed_path: Vector `C_t` de longitud `T + 1` (dinero salido del bolsillo del usuario).
        contribution_days: Días hábiles `t_k` (ordenados, `1 <= t_k <= T`) en que ocurre un depósito.
    """

    initial_investment: float
    periodic_contribution: float
    contribution_frequency: ContributionFrequency
    horizon_days: int
    contribution_days: np.ndarray
    schedule: np.ndarray
    contributed_path: np.ndarray

    @property
    def num_contributions(self) -> int:
        return int(self.contribution_days.size)

    @property
    def total_contributed(self) -> float:
        return float(self.contributed_path[-1])

    @property
    def has_contributions(self) -> bool:
        return self.num_contributions > 0


def normalize_contribution_frequency(frequency: str | None) -> ContributionFrequency:
    """Normaliza la frecuencia (clave canónica o alias en español, sin distinguir mayúsculas)."""
    if frequency is None:
        return "none"
    if not isinstance(frequency, str):
        raise ValueError(f"Frecuencia de aportación no válida: {frequency!r}.")
    key = " ".join(frequency.strip().lower().split())
    if key in _FREQUENCY_ALIASES:
        return _FREQUENCY_ALIASES[key]
    valid = ", ".join(CONTRIBUTION_FREQUENCIES)
    raise ValueError(f"Frecuencia de aportación no válida: {frequency!r}. Usa una de: {valid}.")


def _validate_horizon_days(horizon_days: int) -> int:
    if isinstance(horizon_days, bool) or not isinstance(horizon_days, (int, np.integer)):
        raise ValueError("El horizonte en días hábiles debe ser un número entero.")
    days = int(horizon_days)
    if days < 1:
        raise ValueError("El horizonte temporal en días hábiles debe ser al menos 1.")
    if days > MAX_HORIZON_DAYS:
        raise ValueError(
            f"El horizonte máximo es de {MAX_HORIZON_YEARS} años ({MAX_HORIZON_DAYS:,} días hábiles)."
        )
    return days


def contribution_day_indices(horizon_days: int, frequency: str | None) -> np.ndarray:
    """
    Devuelve los días hábiles `t_k = floor(k * paso)` (`k >= 1`, `t_k <= horizon_days`) de cada depósito.

    Ejemplos (T = 252): semanal -> 50 depósitos (5, 10, ..., 250); quincenal -> 24
    (10, 21, 31, ..., 252); mensual -> 12 (21, 42, ..., 252).
    """
    days = _validate_horizon_days(horizon_days)
    freq = normalize_contribution_frequency(frequency)
    if freq == "none":
        return np.empty(0, dtype=np.intp)
    num, den = CONTRIBUTION_STEP_FRACTIONS[freq]
    n_deposits = (days * den) // num  # mayor k con floor(k * num / den) <= days
    k = np.arange(1, n_deposits + 1, dtype=np.int64)
    return ((k * num) // den).astype(np.intp)


def first_contribution_day(frequency: str | None) -> int | None:
    """Día hábil del primer depósito periódico (`None` si no hay aportaciones)."""
    freq = normalize_contribution_frequency(frequency)
    if freq == "none":
        return None
    num, den = CONTRIBUTION_STEP_FRACTIONS[freq]
    return num // den


def build_contribution_plan(
    initial_investment: float,
    horizon_days: int,
    periodic_contribution: float = 0.0,
    contribution_frequency: str | None = "none",
) -> ContributionPlan:
    """
    Valida los montos y construye el calendario `a_t` y el capital aportado `C_t`.

    Reglas de validación (pensadas para perfiles que arrancan desde cero):
        - `initial_investment` y `periodic_contribution` deben ser finitos y `>= 0`.
        - La frecuencia debe ser válida aunque la aportación sea `0`.
        - Si `periodic_contribution == 0` o la frecuencia es `"none"`, el plan se normaliza a
          `(0.0, "none")`.
        - `initial_investment == 0` solo se permite si hay al menos un depósito dentro del horizonte.
    """
    days = _validate_horizon_days(horizon_days)
    freq = normalize_contribution_frequency(contribution_frequency)

    try:
        initial = float(initial_investment)
        periodic = float(periodic_contribution)
    except (TypeError, ValueError) as exc:
        raise ValueError("Los montos de inversión y aportación deben ser numéricos.") from exc

    if not math.isfinite(initial) or initial < 0.0:
        raise ValueError("El monto inicial debe ser un número finito mayor o igual a 0.")
    if not math.isfinite(periodic) or periodic < 0.0:
        raise ValueError("La aportación periódica debe ser un número finito mayor o igual a 0.")

    if periodic == 0.0 or freq == "none":
        periodic = 0.0
        freq = "none"

    contribution_days = contribution_day_indices(days, freq)

    if initial == 0.0:
        if periodic == 0.0:
            raise ValueError(
                "Indica un monto inicial mayor a 0 o una aportación periódica con frecuencia "
                "semanal, quincenal o mensual."
            )
        if contribution_days.size == 0:
            first_day = first_contribution_day(freq)
            raise ValueError(
                f"Con monto inicial de 0 el plazo de {days} días hábiles es demasiado corto: el primer "
                f"depósito {CONTRIBUTION_FREQUENCY_LABELS_ES[freq].lower()} ocurre en el día hábil {first_day}."
            )

    schedule = np.zeros(days + 1, dtype=np.float64)
    schedule[contribution_days] = periodic

    # C_t se acumula en el mismo orden secuencial que la recurrencia de V_t
    # ((I + a) + a) + ..., de modo que con r_t = 0 se cumple V_t == C_t exactamente.
    increments = schedule.copy()
    increments[0] = initial
    contributed_path = np.cumsum(increments)

    for arr in (contribution_days, schedule, contributed_path):
        arr.setflags(write=False)

    return ContributionPlan(
        initial_investment=initial,
        periodic_contribution=periodic,
        contribution_frequency=freq,
        horizon_days=days,
        contribution_days=contribution_days,
        schedule=schedule,
        contributed_path=contributed_path,
    )


def build_wealth_paths_with_terminal_log(
    daily_log_returns: np.ndarray,
    plan: ContributionPlan,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Construye `V_t` para todas las trayectorias y devuelve también `G_T = sum_t r_t` por trayectoria.

    Implementación vectorizada:
        - `G_t = cumsum(r_t)` se calcula una sola vez sobre la matriz `(N, T)`.
        - Sin aportaciones: `V_t = I * exp(G_t)` (mismas operaciones que el motor previo).
        - Con aportaciones: la malla se divide en segmentos entre depósitos
          `[t_k, t_{k+1})`; dentro de cada segmento `V_t = W_k * exp(G_t - G_{t_k})`, y al cierre
          del siguiente día de depósito `W_{k+1} = V_{t_{k+1} - 1} * exp(r_{t_{k+1}}) + a`.
          Solo se itera sobre los depósitos (eje corto: 12 por año si es mensual), siempre
          vectorizado sobre las `N` simulaciones y sin exponenciales acumuladas de gran magnitud.
    """
    r = np.asarray(daily_log_returns, dtype=np.float64)
    if r.ndim == 1:
        r = r[None, :]
    if r.ndim != 2:
        raise ValueError("`daily_log_returns` debe ser una matriz 2D con forma (n_sims, horizon_days).")
    n_sims, horizon = r.shape
    if horizon != plan.horizon_days:
        raise ValueError(
            f"La matriz de rendimientos tiene {horizon} días, pero el plan de aportaciones cubre "
            f"{plan.horizon_days} días hábiles."
        )

    initial = float(plan.initial_investment)
    paths = np.empty((n_sims, horizon + 1), dtype=np.float64)
    paths[:, 0] = initial
    np.cumsum(r, axis=1, out=paths[:, 1:])
    terminal_log = paths[:, -1].copy()

    if not plan.has_contributions:
        np.exp(paths[:, 1:], out=paths[:, 1:])
        paths[:, 1:] *= initial
        return paths, terminal_log

    paths[:, 0] = 0.0  # G_0 = 0 durante la construcción segmentada
    deposit_days = [int(d) for d in plan.contribution_days]
    anchors = [0, *deposit_days]
    ends = [*deposit_days, horizon + 1]
    contribution = float(plan.periodic_contribution)

    anchor_value = np.full(n_sims, initial, dtype=np.float64)
    for start, end in zip(anchors, ends):
        segment = paths[:, start:end]
        anchor_log = segment[:, 0].copy()
        segment -= anchor_log[:, None]
        np.exp(segment, out=segment)
        segment *= anchor_value[:, None]
        if end <= horizon:
            # Día de depósito `end`: primero rinde el día (r_end = r[:, end - 1]) y luego se deposita.
            anchor_value = segment[:, -1] * np.exp(r[:, end - 1]) + contribution

    return paths, terminal_log


def build_wealth_paths(daily_log_returns: np.ndarray, plan: ContributionPlan) -> np.ndarray:
    """Versión pública que devuelve solo la matriz `V_t` con forma `(N, T + 1)`."""
    paths, _ = build_wealth_paths_with_terminal_log(daily_log_returns, plan)
    return paths
