"""
Conversión pura y validación de plazos flexibles para la vista `Simulador` (`ui/horizon.py`).

Reglas de conversión hacia el motor cuantitativo intacto (`engine/simulation.py`):
    - 1 día  = 1 día hábil
    - 1 mes  = 21 días hábiles
    - 1 año  = 252 días hábiles
    - Rango seguro permitido: `[5, 1260]` días hábiles (~1 semana a 5 años bursátiles).
"""

from __future__ import annotations

import math
from typing import Literal

HorizonUnit = Literal["Días", "Meses", "Años"]

HORIZON_UNITS: tuple[HorizonUnit, ...] = ("Días", "Meses", "Años")

MIN_HORIZON_DAYS: int = 5
MAX_HORIZON_DAYS: int = 1260

TRADING_DAYS_PER_UNIT: dict[HorizonUnit, int] = {
    "Días": 1,
    "Meses": 21,
    "Años": 252,
}

UNIT_INPUT_BOUNDS: dict[HorizonUnit, tuple[int, int]] = {
    "Días": (MIN_HORIZON_DAYS, MAX_HORIZON_DAYS),  # 5 a 1,260 días hábiles
    "Meses": (1, MAX_HORIZON_DAYS // 21),          # 1 a 60 meses (21 a 1,260 días hábiles)
    "Años": (1, MAX_HORIZON_DAYS // 252),          # 1 a 5 años (252 a 1,260 días hábiles)
}


def normalize_horizon_unit(raw_unit: str | None, fallback: HorizonUnit = "Años") -> HorizonUnit:
    """Normaliza la unidad seleccionada; aplica respaldo seguro si el control devuelve `None`."""
    if raw_unit == "Días":
        return "Días"
    if raw_unit == "Meses":
        return "Meses"
    if raw_unit == "Años":
        return "Años"
    return fallback


def clamp_unit_amount(amount: int | float, unit: HorizonUnit) -> int:
    """Acota una cantidad numérica a los límites válidos de su unidad (`Días`, `Meses` o `Años`)."""
    if unit not in UNIT_INPUT_BOUNDS:
        raise ValueError(f"Unidad de horizonte no soportada: {unit!r}")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(float(amount)):
        raise ValueError("La cantidad del plazo debe ser un número finito válido.")

    min_val, max_val = UNIT_INPUT_BOUNDS[unit]
    rounded = int(round(float(amount)))
    return max(min_val, min(max_val, rounded))


def convert_horizon_to_trading_days(amount: int | float, unit: HorizonUnit) -> int:
    """
    Convierte `(amount, unit)` a días hábiles enteros para el motor de simulación,
    garantizando siempre el intervalo seguro `[MIN_HORIZON_DAYS, MAX_HORIZON_DAYS]`.
    """
    if unit not in TRADING_DAYS_PER_UNIT:
        raise ValueError(f"Unidad de horizonte no soportada: {unit!r}")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not math.isfinite(float(amount)):
        raise ValueError("La cantidad del plazo debe ser un número finito válido.")

    raw_days = int(round(float(amount))) * TRADING_DAYS_PER_UNIT[unit]
    return max(MIN_HORIZON_DAYS, min(MAX_HORIZON_DAYS, raw_days))


def convert_trading_days_to_unit_amount(horizon_days: int, target_unit: HorizonUnit) -> int:
    """
    Traduce un número de días hábiles a la cantidad entera más cercana en `target_unit`,
    acotada a `UNIT_INPUT_BOUNDS[target_unit]` para transiciones suaves en la interfaz.
    """
    if target_unit not in TRADING_DAYS_PER_UNIT:
        raise ValueError(f"Unidad de horizonte no soportada: {target_unit!r}")
    factor = TRADING_DAYS_PER_UNIT[target_unit]
    approx = round(float(horizon_days) / float(factor))
    return clamp_unit_amount(approx, target_unit)


def format_human_horizon_es(amount: int, unit: HorizonUnit) -> str:
    """Devuelve la etiqueta natural en español del plazo elegido (ej. `'1 año'`, `'6 meses'`, `'45 días'`)."""
    clean_amt = clamp_unit_amount(amount, unit)
    if unit == "Años":
        noun = "año" if clean_amt == 1 else "años"
        return f"{clean_amt} {noun}"
    if unit == "Meses":
        noun = "mes" if clean_amt == 1 else "meses"
        return f"{clean_amt} {noun}"
    noun = "día hábil" if clean_amt == 1 else "días hábiles"
    return f"{clean_amt:,} {noun}"


def format_horizon_equivalence_es(amount: int, unit: HorizonUnit) -> str:
    """
    Construye el mensaje explícito de equivalencia en días hábiles mostrado en pantalla.
    Ejemplos:
        - `(1, "Años")`  -> `'252 días hábiles (1 año × 252 días)'`
        - `(6, "Meses")` -> `'126 días hábiles (6 meses × 21 días)'`
        - `(30, "Días")` -> `'30 días hábiles'`
    """
    clean_amt = clamp_unit_amount(amount, unit)
    days = convert_horizon_to_trading_days(clean_amt, unit)
    if unit == "Días":
        return f"{days:,} días hábiles"
    human = format_human_horizon_es(clean_amt, unit)
    factor = TRADING_DAYS_PER_UNIT[unit]
    return f"{days:,} días hábiles ({human} × {factor} días)"
