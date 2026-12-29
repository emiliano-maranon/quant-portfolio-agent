"""
Servicio determinista de análisis de riesgo, simulación estocástica y veredicto (`services/analysis_service.py`).

Diseño arquitectónico:
    - 100% desacoplado de `streamlit`.
    - Coordina la obtención del historial ajustado (`data/market_data.py`) con los motores
      matemáticos puros (`engine/risk.py`, `engine/simulation.py`, `engine/verdict.py`).
    - Permite inyectar opcionalmente un `asset_loader` externo (por ejemplo, un adaptador
      con `@st.cache_data` desde la capa de interfaz) mientras conserva por defecto la
      carga pura sin decoradores de UI.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from data.market_data import (
    AssetMarketData,
    MarketDataError,
    MultiPeriodReturns,
    build_asset_market_data,
    normalize_ticker,
)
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
    SimulationMethod,
    SimulationReport,
    run_simulation_report,
)
from engine.verdict import TrafficLight, VerdictReport, evaluate_verdict

AssetDataLoader = Callable[[str, str], AssetMarketData]

__all__ = [
    "AssetAnalysisRequest",
    "AssetAnalysisResult",
    "AssetDataLoader",
    "AssetMarketData",
    "DistributionOverlayCurve",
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
    "normalize_ticker",
    "run_asset_analysis",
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
) -> AssetAnalysisResult:
    """
    Ejecuta de forma determinista `engine/risk.py`, `engine/simulation.py` y `engine/verdict.py`
    sobre un `AssetMarketData` ya construido.
    """
    daily_log_arr = asset.returns.log_daily.to_numpy(dtype="float64")

    risk_report = build_risk_report(
        log_returns=daily_log_arr,
        investment_amount=investment_amount,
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
        investment_amount=investment_amount,
        horizon_days=horizon_days,
        method=sim_method,
        n_simulations=n_simulations,
        block_size=block_size,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        seed=seed,
    )
    alt_method: SimulationMethod = "gbm" if sim_method == "block_bootstrap" else "block_bootstrap"
    comparison_sim = run_simulation_report(
        log_returns=daily_log_arr,
        investment_amount=investment_amount,
        horizon_days=horizon_days,
        method=alt_method,
        n_simulations=n_simulations,
        block_size=block_size,
        target_gain_pct=target_gain_pct,
        stop_loss_pct=stop_loss_pct,
        seed=seed,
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
    )
