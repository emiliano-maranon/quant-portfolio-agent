"""Pruebas unitarias para el módulo de exportación en memoria (`export/reports.py`)."""

from __future__ import annotations

from datetime import date
import io
import numpy as np
import openpyxl
import pandas as pd

from data.market_data import AssetMarketData, compute_multi_period_returns
from engine.risk import build_risk_report
from engine.simulation import run_simulation_report
from engine.verdict import evaluate_verdict
from export.reports import (
    build_report_filename,
    generate_excel_report,
    generate_pdf_report,
)


def _make_sample_bundle(
    prices: pd.Series,
    ticker: str = "VOO",
    short_name: str = "Vanguard S&P 500 ETF — Acción Índices & Ñandú",
    horizon_days: int = 63,
) -> tuple[AssetMarketData, object, object, object]:
    returns = compute_multi_period_returns(prices)
    asset = AssetMarketData(
        ticker=ticker,
        short_name=short_name,
        currency="USD",
        prices=prices,
        last_price=float(prices.iloc[-1]),
        start_date=pd.Timestamp(prices.index[0]),
        end_date=pd.Timestamp(prices.index[-1]),
        n_observations=len(prices),
        returns=returns,
    )
    log_r = returns.log_daily.to_numpy(dtype=np.float64)
    risk = build_risk_report(log_r, investment_amount=10_000.0, confidence_level=0.95)
    sim = run_simulation_report(
        log_returns=log_r,
        investment_amount=10_000.0,
        horizon_days=horizon_days,
        method="block_bootstrap",
        n_simulations=1000,
        seed=42,
    )
    verdict = evaluate_verdict(risk, sim)
    return asset, risk, sim, verdict


def test_build_report_filename_formats_cleanly() -> None:
    d = date(2026, 12, 17)
    assert build_report_filename("voo", "pdf", report_date=d) == "reporte_VOO_2026-12-17.pdf"
    assert build_report_filename("BRK-B", "xlsx", report_date=d) == "reporte_BRK-B_2026-12-17.xlsx"
    assert build_report_filename("^GSPC", "pdf", report_date=d) == "reporte__GSPC_2026-12-17.pdf"


def test_generate_pdf_report_returns_valid_pdf_bytes_with_spanish_accents(
    brkb_like_prices: pd.Series,
) -> None:
    asset, risk, sim, verdict = _make_sample_bundle(brkb_like_prices)
    pdf_bytes = generate_pdf_report(
        asset=asset,
        risk=risk,
        simulation=sim,
        verdict=verdict,
        report_date=date(2026, 12, 17),
    )

    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 1500
    assert pdf_bytes.startswith(b"%PDF")
    assert b"%%EOF" in pdf_bytes[-64:]


def test_generate_pdf_handles_mle_fallback_unicode_symbols_cleanly(
    brkb_like_prices: pd.Series,
    ultra_heavy_tail_returns: np.ndarray,
) -> None:
    """Valida que la nota de fallback con símbolos `ν` y `≤` se exporte sin error de codificación."""
    asset, _, sim, _ = _make_sample_bundle(brkb_like_prices, ticker="MEME")
    risk_heavy = build_risk_report(ultra_heavy_tail_returns, investment_amount=10_000.0)
    assert risk_heavy.used_empirical_fallback is True
    verdict_heavy = evaluate_verdict(risk_heavy, sim)

    pdf_bytes = generate_pdf_report(
        asset=asset,
        risk=risk_heavy,
        simulation=sim,
        verdict=verdict_heavy,
        report_date=date(2026, 12, 17),
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1500


def test_generate_excel_report_returns_valid_3_sheet_workbook(
    brkb_like_prices: pd.Series,
) -> None:
    horizon = 63
    asset, risk, sim, verdict = _make_sample_bundle(brkb_like_prices, horizon_days=horizon)
    xlsx_bytes = generate_excel_report(
        asset=asset,
        risk=risk,
        simulation=sim,
        verdict=verdict,
        report_date=date(2026, 12, 17),
    )

    assert isinstance(xlsx_bytes, bytes)
    assert len(xlsx_bytes) > 4000
    # Un archivo .xlsx válido es un archivo ZIP (cabecera PK)
    assert xlsx_bytes[:2] == b"PK"

    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Resumen", "Proyeccion", "Rendimientos"]

    # Hoja Resumen: ticker y cabecera principal presentes
    ws_res = wb["Resumen"]
    assert "VOO" in str(ws_res["A1"].value)
    assert ws_res["B4"].value == "VOO"

    # Hoja Proyeccion: incluye todos los días 0..horizon en la tabla del abanico
    ws_proj = wb["Proyeccion"]
    day_values = [
        ws_proj.cell(row=r, column=1).value
        for r in range(1, ws_proj.max_row + 1)
        if isinstance(ws_proj.cell(row=r, column=1).value, int)
    ]
    assert len(day_values) == horizon + 1
    assert day_values[0] == 0
    assert day_values[-1] == horizon

    # Hoja Rendimientos: cabecera + exactamente 252 sesiones recientes
    ws_ret = wb["Rendimientos"]
    assert ws_ret.max_row == 253
    assert ws_ret.cell(row=1, column=1).value == "Fecha"
    assert isinstance(ws_ret.cell(row=2, column=2).value, float)
    assert isinstance(ws_ret.cell(row=2, column=3).value, float)
    assert isinstance(ws_ret.cell(row=2, column=4).value, float)
