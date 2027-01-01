"""
Servicio determinista de análisis de riesgo, simulación estocástica y veredicto (`services/analysis_service.py`).

Diseño arquitectónico:
    - 100% desacoplado de `streamlit`.
    - Coordina la obtención del historial ajustado (`data/market_data.py`) con los motores
      matemáticos puros (`engine/risk.py`, `engine/simulation.py`, `engine/verdict.py`).
    - Permite inyectar opcionalmente un `asset_loader` externo (por ejemplo, un adaptador
      con `@st.cache_data` desde la capa de interfaz) mientras conserva por defecto la
      carga pura sin decoradores de UI.

Aportaciones periódicas (Bloque 6):
    - `periodic_contribution` y `contribution_frequency` (`"none"`, `"weekly"`, `"biweekly"`,
      `"monthly"` o sus alias en español) se propagan a ambos motores de simulación con la
      misma semilla. Con aportación `0` el resultado es idéntico al flujo previo.
    - `goal_amount` activa el Modo Meta (probabilidad de reunir un monto objetivo) y
      `solve_goal_contribution` calcula la aportación mínima para alcanzarlo.
    - Riesgo de un día (VaR/CVaR): se expresa sobre `risk_reference_amount`, que es el monto
      inicial o, si el usuario arranca desde `0`, el monto de una aportación (el primer dinero
      realmente expuesto al mercado).
    - Tipo de cambio: si se inyecta `fx_rate_history` (unidades de la divisa del inversionista
      por 1 unidad de la divisa del activo), riesgo y simulaciones usan
      `r_t + ln(X_t / X_{t-1})` (ver `engine/currency.py`). El resumen multi-periodo se
      mantiene en la divisa nativa del activo.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd

from data.market_data import (
    AssetMarketData,
    MarketDataError,
    MultiPeriodReturns,
    build_asset_market_data,
    normalize_ticker,
)
from engine.contributions import (
    CONTRIBUTION_FREQUENCIES,
    CONTRIBUTION_FREQUENCY_LABELS_ES,
    MAX_HORIZON_DAYS,
    ContributionFrequency,
    ContributionPlan,
    build_contribution_plan,
    normalize_contribution_frequency,
)
from engine.currency import to_investor_currency_log_returns
from engine.risk import (
    DistributionOverlayCurve,
    PeriodReturnSummaryRow,
    RiskMethod,
    RiskReport,
    TailRiskMetric,
    build_risk_report,
    compute_distribution_overlay,
    summarize_period_returns,
)
from engine.simulation import (
    DEFAULT_BLOCK_SIZE_DAYS,
    ContributionBaselineComparison,
    ContributionOutcome,
    GoalContributionSolution,
    GoalMetrics,
    SimulationMethod,
    SimulationReport,
    run_simulation_report,
    solve_contribution_for_goal,
)
from engine.verdict import TrafficLight, VerdictReport, evaluate_verdict

AssetDataLoader = Callable[[str, str], AssetMarketData]

__all__ = [
    "AssetAnalysisRequest",
    "AssetAnalysisResult",
    "AssetDataLoader",
    "AssetMarketData",
    "CONTRIBUTION_FREQUENCIES",
    "CONTRIBUTION_FREQUENCY_LABELS_ES",
    "ContributionBaselineComparison",
    "ContributionFrequency",
    "ContributionOutcome",
    "ContributionPlan",
    "DistributionOverlayCurve",
    "GoalContributionSolution",
    "GoalMetrics",
    "MAX_HORIZON_DAYS",
    "MarketDataError",
    "MultiPeriodReturns",
    "PeriodReturnSummaryRow",
    "RiskMethod",
    "RiskReport",
    "SimulationMethod",
    "SimulationReport",
    "TailRiskMetric",
    "TrafficLight",
    "VerdictReport",
    "analyze_loaded_asset",
    "load_asset_market_data",
    "normalize_contribution_frequency",
    "normalize_ticker",
    "preview_contribution_plan",
    "resolve_simulation_log_returns",
    "run_asset_analysis",
    "solve_goal_contribution",
]


@dataclass(frozen=True)
class AssetAnalysisRequest:
    """Parámetros de entrada inmutables para ejecutar el flujo completo de análisis y simulación."""

    ticker: str
    investment_amount: float = 10_000.0
    horizon_days: int = 252
    confidence_level: float = 0.95
    history_period: str = "5y"
    sim_method: SimulationMethod = "block_bootstrap"
    n_simulations: int = 3000
    block_size: int = DEFAULT_BLOCK_SIZE_DAYS
    target_gain_pct: float = 0.15
    stop_loss_pct: float = 0.10
    seed: int | None = 42
    min_observations: int = 126
    periodic_contribution: float = 0.0
    contribution_frequency: str = "none"
    goal_amount: float | None = None


@dataclass(frozen=True)
class AssetAnalysisResult:
    """Resultado consolidado inmutable listo para consumo de vistas y generadores `export/`."""

    asset: AssetMarketData
    risk_report: RiskReport
    overlay_curve: DistributionOverlayCurve
    period_summary_rows: tuple[PeriodReturnSummaryRow, ...]
    primary_simulation: SimulationReport
    comparison_simulation: SimulationReport
    verdict: VerdictReport
    contribution_plan: ContributionPlan | None = None
    risk_reference_amount: float | None = None
    fx_adjusted: bool = False


def load_asset_market_data(
    ticker: str,
    period: str = "5y",
    min_observations: int = 126,
) -> AssetMarketData:
    """Carga y valida la serie histórica de `ticker` sin depender de caché de interfaz."""
    return build_asset_market_data(
        ticker=ticker,
        period=period,
        min_observations=min_observations,
    )


def preview_contribution_plan(
    initial_investment: float,
    horizon_days: int,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
) -> ContributionPlan:
    """
    Calendario y capital aportado sin simular (número de depósitos, `C_t` y total `C_T`).

    Lanza `ValueError` con mensajes en español ante montos o frecuencias inválidas.
    """
    return build_contribution_plan(
        initial_investment=initial_investment,
        horizon_days=horizon_days,
        periodic_contribution=periodic_contribution,
        contribution_frequency=contribution_frequency,
    )


def resolve_simulation_log_returns(
    asset: AssetMarketData,
    fx_rate_history: pd.Series | None = None,
) -> np.ndarray:
    """
    Rendimientos logarítmicos diarios usados por riesgo y simulación.

    Sin `fx_rate_history` se usan los rendimientos nativos del activo; con él, los rendimientos
    en la divisa del inversionista (`r_t + ln(X_t / X_{t-1})`).
    """
    if fx_rate_history is None:
        return asset.returns.log_daily.to_numpy(dtype="float64")
    return to_investor_currency_log_returns(asset.prices, fx_rate_history).to_numpy(dtype="float64")


def analyze_loaded_asset(
    asset: AssetMarketData,
    *,
    investment_amount: float = 10_000.0,
    horizon_days: int = 252,
    confidence_level: float = 0.95,
    sim_method: SimulationMethod = "block_bootstrap",
    n_simulations: int = 3000,
    block_size: int = DEFAULT_BLOCK_SIZE_DAYS,
    target_gain_pct: float = 0.15,
    stop_loss_pct: float = 0.10,
    seed: int | None = 42,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
    goal_amount: float | None = None,
    fx_rate_history: pd.Series | None = None,
) -> AssetAnalysisResult:
    """
    Ejecuta de forma determinista `engine/risk.py`, `engine/simulation.py` y `engine/verdict.py`
    sobre un `AssetMarketData` ya construido.
    """
    # Validación temprana de montos, frecuencia y horizonte (mensajes claros antes de calcular).
    plan = build_contribution_plan(
        initial_investment=investment_amount,
        horizon_days=horizon_days,
        periodic_contribution=periodic_contribution,
        contribution_frequency=contribution_frequency,
    )
    risk_reference_amount = (
        plan.initial_investment if plan.initial_investment > 0.0 else plan.periodic_contribution
    )

    daily_log_arr = resolve_simulation_log_returns(asset, fx_rate_history)

    risk_report = build_risk_report(
        log_returns=daily_log_arr,
        investment_amount=risk_reference_amount,
        confidence_level=confidence_level,
    )
    overlay_curve = compute_distribution_overlay(
        log_returns=daily_log_arr,
        t_fit=risk_report.t_fit,
    )
    period_rows = summarize_period_returns(
        [
            ("Diario", asset.returns.log_daily.to_numpy(), asset.returns.simple_daily.to_numpy()),
            ("Semanal (Vie)", asset.returns.log_weekly.to_numpy(), asset.returns.simple_weekly.to_numpy()),
            ("Mensual", asset.returns.log_monthly.to_numpy(), asset.returns.simple_monthly.to_numpy()),
            ("Anual", asset.returns.log_annual.to_numpy(), asset.returns.simple_annual.to_numpy()),
        ]
    )

    primary_sim = run_simulation_report(
        log_returns=daily_log_arr,
        investment_amount=plan.initial_investment,
        horizon_days=horizon_days,
        method=sim_method,
        n_simulations=n_simulations,
        block_size=block_size,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        seed=seed,
        periodic_contribution=plan.periodic_contribution,
        contribution_frequency=plan.contribution_frequency,
        goal_amount=goal_amount,
    )
    alt_method: SimulationMethod = "gbm" if sim_method == "block_bootstrap" else "block_bootstrap"
    comparison_sim = run_simulation_report(
        log_returns=daily_log_arr,
        investment_amount=plan.initial_investment,
        horizon_days=horizon_days,
        method=alt_method,
        n_simulations=n_simulations,
        block_size=block_size,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        seed=seed,
        periodic_contribution=plan.periodic_contribution,
        contribution_frequency=plan.contribution_frequency,
        goal_amount=goal_amount,
    )

    verdict = evaluate_verdict(
        risk=risk_report,
        simulation=primary_sim,
        fundamentals=None,
    )

    return AssetAnalysisResult(
        asset=asset,
        risk_report=risk_report,
        overlay_curve=overlay_curve,
        period_summary_rows=tuple(period_rows),
        primary_simulation=primary_sim,
        comparison_simulation=comparison_sim,
        verdict=verdict,
        contribution_plan=plan,
        risk_reference_amount=float(risk_reference_amount),
        fx_adjusted=fx_rate_history is not None,
    )


def solve_goal_contribution(
    asset: AssetMarketData,
    *,
    goal_amount: float,
    horizon_days: int,
    contribution_frequency: str,
    initial_investment: float = 0.0,
    success_probability: float = 0.5,
    sim_method: SimulationMethod = "block_bootstrap",
    n_simulations: int = 3000,
    block_size: int = DEFAULT_BLOCK_SIZE_DAYS,
    seed: int | None = 42,
    fx_rate_history: pd.Series | None = None,
) -> GoalContributionSolution:
    """Modo Meta inverso: aportación periódica mínima para reunir `goal_amount` en el plazo."""
    return solve_contribution_for_goal(
        log_returns=resolve_simulation_log_returns(asset, fx_rate_history),
        goal_amount=goal_amount,
        horizon_days=horizon_days,
        contribution_frequency=contribution_frequency,
        initial_investment=initial_investment,
        success_probability=success_probability,
        method=sim_method,
        n_simulations=n_simulations,
        block_size=block_size,
        seed=seed,
    )


def run_asset_analysis(
    ticker: str,
    *,
    investment_amount: float = 10_000.0,
    horizon_days: int = 252,
    confidence_level: float = 0.95,
    history_period: str = "5y",
    sim_method: SimulationMethod = "block_bootstrap",
    n_simulations: int = 3000,
    block_size: int = DEFAULT_BLOCK_SIZE_DAYS,
    target_gain_pct: float = 0.15,
    stop_loss_pct: float = 0.10,
    seed: int | None = 42,
    min_observations: int = 126,
    asset_loader: Callable[..., AssetMarketData] | None = None,
    periodic_contribution: float = 0.0,
    contribution_frequency: str = "none",
    goal_amount: float | None = None,
    fx_rate_history: pd.Series | None = None,
) -> AssetAnalysisResult:
    """
    Punto de entrada único para el flujo de análisis y simulación de un activo.

    Si `asset_loader` se proporciona (ej. función cacheada en la capa UI), se invoca para
    obtener el `AssetMarketData`; de lo contrario usa `load_asset_market_data` directamente.
    """
    if asset_loader is not None:
        if min_observations == 126:
            asset = asset_loader(ticker, history_period)
        else:
            asset = asset_loader(ticker, history_period, min_observations)
    else:
        asset = load_asset_market_data(
            ticker=ticker,
            period=history_period,
            min_observations=min_observations,
        )

    return analyze_loaded_asset(
        asset=asset,
        investment_amount=investment_amount,
        horizon_days=horizon_days,
        confidence_level=confidence_level,
        sim_method=sim_method,
        n_simulations=n_simulations,
        block_size=block_size,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        seed=seed,
        periodic_contribution=periodic_contribution,
        contribution_frequency=contribution_frequency,
        goal_amount=goal_amount,
        fx_rate_history=fx_rate_history,
    )
