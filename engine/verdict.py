"""
Motor transparente de veredicto y traducción a español humano (`engine/verdict.py`).

Guardrails de interpretación obligatorios:
    - Cero interpretaciones ingenuas: NUNCA se califica un activo como "buena inversión"
      solo por tener asimetría positiva o curtosis alta.
    - Penalización calibrada de cola izquierda pesada: Se dispara alerta de desplomes
      abruptos cuando simultáneamente la asimetría es marcadamente negativa (`< -0.5`) y
      la curtosis total de Pearson supera `5.0` (evitando falsos positivos en ETFs
      diversificados como VOO o acciones estables como BRK-B que naturalmente exhiben
      curtosis total > 3.0).
    - Transparencia de alcance v0.1 vs. v0.2: El reporte aclara explícitamente que en
      v0.1 el semáforo evalúa perfil de riesgo y comportamiento histórico de precios,
      dejando listo el contrato `fundamentals` para integrar salud financiera en v0.2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

from engine.risk import (
    HEAVY_TAIL_PEARSON_KURTOSIS_THRESHOLD,
    HEAVY_TAIL_SKEW_THRESHOLD,
    RiskReport,
)
from engine.simulation import SimulationReport

TrafficLight = Literal["GREEN", "YELLOW", "RED"]


@dataclass(frozen=True)
class FundamentalSnapshotPlaceholder:
    """Contrato puente reservado para acoplar `engine/fundamentals.py` en la v0.2."""

    fundamental_score: float
    health_tier: Literal["STRONG", "NEUTRAL", "WEAK", "NOT_APPLICABLE"]
    summary_flags_es: list[str]


@dataclass(frozen=True)
class VerdictReport:
    """Dictamen ejecutivo libre de jerga estadística para la Capa 1 de la interfaz."""

    status: TrafficLight
    status_label_es: str
    headline_es: str
    plain_explanation_es: str
    bad_day_loss_money: float
    extreme_day_loss_money: float
    bad_day_loss_pct: float
    extreme_day_loss_pct: float
    risk_alerts_es: list[str]
    scope_disclaimer_es: str
    includes_fundamentals: bool


def evaluate_verdict(
    risk: RiskReport,
    simulation: SimulationReport,
    fundamentals: Optional[FundamentalSnapshotPlaceholder] = None,
) -> VerdictReport:
    """
    Evalúa el semáforo de riesgo mediante reglas auditables y genera textos claros.
    """
    ann_vol = risk.descriptive.annualized_volatility
    skew = risk.descriptive.skewness
    pearson_kurt = risk.descriptive.total_kurtosis

    # Magnitudes positivas de pérdida para comunicación clara en español humano
    bad_day_money = abs(risk.primary_metric.var_money_change)
    extreme_day_money = abs(risk.primary_metric.cvar_money_change)
    bad_day_pct = abs(risk.primary_metric.var_simple_return)
    extreme_day_pct = abs(risk.primary_metric.cvar_simple_return)

    # Ajustamos umbrales de CVaR diario según el nivel de confianza activo (95% vs 99%)
    # para que cambiar el lente diagnóstico en Modo Pro no distorsione el semáforo.
    is_high_conf = risk.confidence_level >= 0.985
    moderate_cvar_threshold = 0.058 if is_high_conf else 0.038
    severe_cvar_threshold = 0.090 if is_high_conf else 0.060

    risk_points = 0
    alerts: list[str] = []

    # 1. Evaluación de oscilación anualizada (volatilidad)
    if ann_vol > 0.38:
        risk_points += 2
        alerts.append(
            "Sus precios suben y bajan con mucha fuerza a lo largo del año; requiere alta tolerancia emocional a retrocesos temporales."
        )
    elif ann_vol > 0.23:
        risk_points += 1
        alerts.append(
            "Presenta oscilaciones intermedias-altas típicas de acciones individuales en crecimiento."
        )

    # 2. Severidad de pérdida en días extremos de mercado (CVaR)
    if extreme_day_pct > severe_cvar_threshold:
        risk_points += 2
        alerts.append(
            f"En jornadas de pánico bursátil, las caídas de un solo día han promediado alrededor de {extreme_day_pct * 100:.1f}% de tu inversión."
        )
    elif extreme_day_pct > moderate_cvar_threshold:
        risk_points += 1

    # 3. Alerta calibrada de desplomes abruptos (asimetría < -0.5 y curtosis Pearson > 5.0)
    has_crash_tail = (
        skew < HEAVY_TAIL_SKEW_THRESHOLD
        and pearson_kurt > HEAVY_TAIL_PEARSON_KURTOSIS_THRESHOLD
    )
    if has_crash_tail:
        risk_points += 1
        alerts.append(
            "Historial con propensión a desplomes abruptos: cuando el mercado se estresa, sus caídas bruscas han sido más frecuentes y profundas que sus saltos positivos."
        )

    # 4. Coherencia entre oscilación natural del activo y el límite de pérdida del usuario
    st_metrics = simulation.stopping_time
    if (
        st_metrics.prob_loss_before_gain > 0.55
        and simulation.prob_positive_at_horizon < 0.48
    ):
        risk_points += 1
        alerts.append(
            "Con el horizonte y límite de pérdida seleccionados, es más probable tocar primero tu freno de pérdida que tu meta de ganancia."
        )

    # 5. Gancho preparado para v0.2 (salud fundamental)
    includes_fundamentals = fundamentals is not None
    if fundamentals is not None:
        if fundamentals.health_tier == "WEAK":
            risk_points += 2
        alerts.extend(fundamentals.summary_flags_es)

    # Clasificación determinista del semáforo
    if risk_points == 0:
        status: TrafficLight = "GREEN"
        status_label = "Riesgo Contenido • Comportamiento Estable"
        headline = "Activo con fluctuaciones históricas moderadas y sin señales de fragilidad extrema"
        explanation = (
            "En su historial reciente este instrumento se ha movido dentro de rangos manejables "
            "para un inversionista paciente. Aun así, como cualquier activo de mercado, puede "
            "atravesar rachas negativas temporales que conviene dimensionar en dinero real."
        )
    elif risk_points <= 2:
        status = "YELLOW"
        status_label = "Riesgo Moderado-Alto • Requiere Paciencia"
        headline = "Activo con movimientos amplios: ofrece potencial, pero exige aguantar sacudidas"
        explanation = (
            "Sus variaciones diarias y mensuales son perceptibles. Es fundamental invertir solo "
            "capital que no necesites en el corto plazo para evitar vender por nerviosismo "
            "durante una corrección normal."
        )
    else:
        status = "RED"
        status_label = "Riesgo Elevado • Alta Turbulencia"
        headline = "Activo propenso a sacudidas fuertes o caídas bruscas en días de estrés"
        explanation = (
            "El historial muestra turbulencia elevada o bajadas súbitas profundas en días malos "
            "de mercado. Si decides participar, conviene limitar el tamaño de la posición para "
            "que una caída fuerte no comprometa tu tranquilidad financiera."
        )

    if includes_fundamentals:
        scope_disclaimer = (
            "Este semáforo combina el perfil de riesgo estadístico de precios con indicadores "
            "fundamentales de salud financiera (v0.2)."
        )
    else:
        scope_disclaimer = (
            "Alcance v0.1: Este semáforo evalúa únicamente el perfil de riesgo y comportamiento "
            "histórico de precios (no califica si el activo está barato o caro). En la v0.2 "
            "sumará salud financiera fundamental (múltiplos, márgenes, crecimiento y deuda)."
        )

    return VerdictReport(
        status=status,
        status_label_es=status_label,
        headline_es=headline,
        plain_explanation_es=explanation,
        bad_day_loss_money=bad_day_money,
        extreme_day_loss_money=extreme_day_money,
        bad_day_loss_pct=bad_day_pct,
        extreme_day_loss_pct=extreme_day_pct,
        risk_alerts_es=alerts,
        scope_disclaimer_es=scope_disclaimer,
        includes_fundamentals=includes_fundamentals,
    )
