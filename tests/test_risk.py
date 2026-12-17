"""Pruebas unitarias exhaustivas para `data/market_data.py`, `engine/risk.py` y `engine/verdict.py`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch
import numpy as np
import pandas as pd
import pytest

from data.market_data import (
    MarketDataError,
    build_asset_market_data,
    compute_multi_period_returns,
    normalize_ticker,
)
from engine.risk import (
    MIN_RELIABLE_STUDENT_T_DF,
    build_risk_report,
    compute_var_cvar_empirical,
    compute_var_cvar_normal,
    log_return_to_money_change,
)
from engine.simulation import run_simulation_report
from engine.verdict import evaluate_verdict


def test_cvar_always_less_or_equal_var_and_left_tail_signs(brkb_like_prices: pd.Series) -> None:
    """Verifica signos negativos en cola izquierda, `CVaR <= VaR` y traducción exacta a dinero."""
    returns = compute_multi_period_returns(brkb_like_prices)
    log_r = returns.log_daily.to_numpy()
    monto = 10_000.0

    for alpha in (0.95, 0.99):
        report = build_risk_report(log_r, investment_amount=monto, confidence_level=alpha)
        for metric in (report.normal, report.t_student, report.empirical, report.primary_metric):
            assert metric.var_log_return < 0.0
            assert metric.cvar_log_return <= metric.var_log_return
            assert metric.cvar_simple_return <= metric.var_simple_return < 0.0
            assert metric.cvar_money_change <= metric.var_money_change < 0.0

            # Verificación exacta de la fórmula obligatoria monto * (exp(r) - 1)
            expected_var_money = monto * (np.exp(metric.var_log_return) - 1.0)
            expected_cvar_money = monto * (np.exp(metric.cvar_log_return) - 1.0)
            assert np.isclose(metric.var_money_change, expected_var_money, rtol=1e-12)
            assert np.isclose(metric.cvar_money_change, expected_cvar_money, rtol=1e-12)


def test_99_confidence_is_stricter_than_95(brkb_like_prices: pd.Series) -> None:
    """El VaR y CVaR al 99% deben ser más severos (más negativos) que al 95%."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()
    r95 = build_risk_report(log_r, investment_amount=15_000.0, confidence_level=0.95)
    r99 = build_risk_report(log_r, investment_amount=15_000.0, confidence_level=0.99)

    assert r99.normal.var_log_return < r95.normal.var_log_return
    assert r99.t_student.cvar_log_return < r95.t_student.cvar_log_return
    assert r99.empirical.var_log_return <= r95.empirical.var_log_return


def test_mle_guardrail_fallback_when_nu_below_2_1_or_unconverged(
    ultra_heavy_tail_returns: np.ndarray,
    brkb_like_prices: pd.Series,
) -> None:
    """
    Ajuste técnico #1: Si `nu <= 2.1` o el MLE no converge, `primary_metric` debe caer
    automáticamente a `empirical` y poblar la nota técnica para el Modo Pro.
    """
    report_heavy = build_risk_report(ultra_heavy_tail_returns, investment_amount=10_000.0)
    assert report_heavy.t_fit.df <= MIN_RELIABLE_STUDENT_T_DF
    assert report_heavy.used_empirical_fallback is True
    assert report_heavy.primary_metric.method == "empirical"
    assert report_heavy.primary_metric == report_heavy.empirical
    assert report_heavy.fallback_reason_es is not None
    assert "Empírico" in report_heavy.fallback_reason_es

    # También validamos falta total de convergencia simulando excepción en scipy.stats.t.fit
    normal_like = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()
    with patch("engine.risk.stats.t.fit", side_effect=RuntimeError("MLE failed")):
        report_fail = build_risk_report(normal_like, investment_amount=10_000.0)
        assert report_fail.t_fit.converged is False
        assert report_fail.used_empirical_fallback is True
        assert report_fail.primary_metric.method == "empirical"
        assert report_fail.fallback_reason_es is not None


def test_heavy_left_tail_calibration_avoids_false_positive_on_brkb_voo(
    brkb_like_prices: pd.Series,
    crash_prone_log_returns: np.ndarray,
) -> None:
    """
    Ajuste técnico #3: Un activo estable tipo BRK-B/VOO con curtosis Pearson > 3.0 pero <= 5.0
    NO debe activar la penalización de cola pesada, mientras que asimetría < -0.5 y
    curtosis Pearson > 5.0 SÍ debe activarla.
    """
    stable_log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()
    stable_risk = build_risk_report(stable_log_r, investment_amount=10_000.0)
    stable_sim = run_simulation_report(stable_log_r, investment_amount=10_000.0, horizon_days=252, seed=42)
    stable_verdict = evaluate_verdict(stable_risk, stable_sim)

    assert stable_risk.descriptive.total_kurtosis > 3.0
    assert stable_risk.has_heavy_left_tail is False
    assert stable_verdict.status == "GREEN"

    crash_risk = build_risk_report(crash_prone_log_returns, investment_amount=10_000.0)
    crash_sim = run_simulation_report(crash_prone_log_returns, investment_amount=10_000.0, horizon_days=252, seed=42)
    crash_verdict = evaluate_verdict(crash_risk, crash_sim)

    assert crash_risk.descriptive.skewness < -0.5
    assert crash_risk.descriptive.total_kurtosis > 5.0
    assert crash_risk.has_heavy_left_tail is True
    assert any("desplomes abruptos" in alert for alert in crash_verdict.risk_alerts_es)


def test_ticker_normalization_and_market_data_error_handling(brkb_like_prices: pd.Series) -> None:
    """Verifica normalización `brk.b -> BRK-B`, aditividad de rendimientos y errores limpios."""
    assert normalize_ticker("  brk.b ") == "BRK-B"
    assert normalize_ticker("voo") == "VOO"
    assert normalize_ticker("walmex.mx") == "WALMEX.MX"

    with pytest.raises(MarketDataError):
        normalize_ticker("   ")
    with pytest.raises(MarketDataError):
        normalize_ticker("TICKER CON ESPACIOS!!")

    # Verificación del pipeline completo `build_asset_market_data` con activo de referencia BRK-B
    mock_df = pd.DataFrame({"Close": brkb_like_prices})
    mock_ticker_instance = MagicMock()
    mock_ticker_instance.history.return_value = mock_df
    mock_ticker_instance.info = {"shortName": "Berkshire Hathaway Inc.", "currency": "USD"}

    with patch("data.market_data.yf.Ticker", return_value=mock_ticker_instance):
        asset = build_asset_market_data("brk.b", period="5y")
        assert asset.ticker == "BRK-B"
        assert asset.short_name == "Berkshire Hathaway Inc."
        assert asset.n_observations == len(brkb_like_prices)
        # Suma total de log-rendimientos diarios == ln(P_final / P_inicial)
        total_log = float(asset.returns.log_daily.sum())
        expected_total_log = float(np.log(brkb_like_prices.iloc[-1] / brkb_like_prices.iloc[0]))
        assert np.isclose(total_log, expected_total_log, rtol=1e-10)

    # Historial insuficiente (< 126 días) debe lanzar MarketDataError amigable
    short_df = pd.DataFrame({"Close": brkb_like_prices.iloc[:40]})
    mock_short = MagicMock()
    mock_short.history.return_value = short_df
    with patch("data.market_data.yf.Ticker", return_value=mock_short):
        with pytest.raises(MarketDataError, match="días de historial"):
            build_asset_market_data("IPO-NEW", period="1y", min_observations=126)


def test_invalid_risk_parameters_raise_value_error(brkb_like_prices: pd.Series) -> None:
    """Entradas inválidas (monto <= 0, confianza fuera de rango, serie constante) deben fallar."""
    log_r = compute_multi_period_returns(brkb_like_prices).log_daily.to_numpy()

    with pytest.raises(ValueError):
        log_return_to_money_change(-0.02, investment_amount=0.0)
    with pytest.raises(ValueError):
        compute_var_cvar_normal(log_r, investment_amount=-500.0)
    with pytest.raises(ValueError):
        compute_var_cvar_empirical(log_r, investment_amount=1000.0, confidence_level=1.05)
    with pytest.raises(ValueError):
        build_risk_report(np.zeros(150), investment_amount=1000.0)
