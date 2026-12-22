"""
Vista de Trading (`ui/views/analyzer.py`).

Migra intacta toda la funcionalidad cuantitativa de v0.1 (semáforo de riesgo,
abanico de escenarios, acordeones Modo Pro y exportación en memoria a PDF/Excel),
integrada al estado compartido `st.session_state["selected_ticker"]`.
"""

from __future__ import annotations

import streamlit as st

from data.market_data import MarketDataError, get_asset_market_data
from engine.risk import (
    build_risk_report,
    compute_distribution_overlay,
    summarize_period_returns,
)
from engine.simulation import SimulationMethod, run_simulation_report
from engine.verdict import evaluate_verdict
from export.reports import (
    build_report_filename,
    generate_excel_report,
    generate_pdf_report,
)
from ui.pro_details import render_risk_pro_expander, render_simulation_pro_expander
from ui.projection_view import render_projection_view
from ui.summary_card import render_asset_header, render_summary_card

HORIZON_OPTIONS: dict[int, str] = {
    15: "15 días hábiles (~3 semanas)",
    21: "21 días hábiles (~1 mes)",
    63: "63 días hábiles (~3 meses)",
    126: "126 días hábiles (~6 meses)",
    252: "252 días hábiles (~1 año)",
    504: "504 días hábiles (~2 años)",
    756: "756 días hábiles (~3 años)",
}


def _sync_selected_ticker_from_input() -> None:
    """Sincroniza la edición manual del ticker hacia el estado compartido global."""
    st.session_state["selected_ticker"] = (
        str(st.session_state.get("_analyzer_ticker_input", "")).strip().upper()
    )


def render_analyzer_view() -> None:
    """Ejecuta el flujo completo `data/ -> engine/ -> ui/` para el activo seleccionado."""
    current_ticker = str(st.session_state.get("selected_ticker", "VOO")).strip().upper()
    st.session_state["_analyzer_ticker_input"] = current_ticker

    # =========================================================================
    # BARRA LATERAL: Parámetros técnicos y exportación
    # =========================================================================
    with st.sidebar:
        st.markdown("#### Configurar simulación")
        st.caption("Ajusta el activo, tu monto y el plazo para ver escenarios.")

        raw_ticker = st.text_input(
            "Activo a analizar",
            key="_analyzer_ticker_input",
            on_change=_sync_selected_ticker_from_input,
            placeholder="Ej. VOO, BRK-B, NVDA, AAPL",
            help="Símbolo cotizado en bolsa (Yahoo Finance). Ejemplos: VOO, BRK-B, NVDA, MSFT.",
        )
        st.session_state["selected_ticker"] = raw_ticker.strip().upper()

        investment_amount = float(
            st.number_input(
                "¿Cuánto quieres invertir?",
                min_value=100.0,
                max_value=100_000_000.0,
                value=10_000.0,
                step=500.0,
                format="%.2f",
            )
        )

        horizon_days = int(
            st.selectbox(
                "¿Por cuánto tiempo?",
                options=list(HORIZON_OPTIONS.keys()),
                index=4,  # 252 días (~1 año) por defecto
                format_func=lambda d: HORIZON_OPTIONS[d],
            )
        )

        st.markdown("#### Meta y límite")
        target_gain_pct = (
            float(
                st.slider(
                    "Meta de ganancia (%)",
                    min_value=2,
                    max_value=150,
                    value=15,
                    step=1,
                    format="+%d%%",
                )
            )
            / 100.0
        )

        stop_loss_pct = (
            float(
                st.slider(
                    "Límite de pérdida (%)",
                    min_value=2,
                    max_value=60,
                    value=10,
                    step=1,
                    format="-%d%%",
                )
            )
            / 100.0
        )

        st.divider()
        show_pro_default = bool(
            st.toggle(
                "Abrir Modo Pro por defecto",
                value=False,
                help="Despliega automáticamente las secciones técnicas con VaR, CVaR y modelos estadísticos.",
            )
        )

    # =========================================================================
    # ORQUESTACIÓN: data/ -> engine/
    # =========================================================================
    confidence_level = float(st.session_state["pro_confidence_level"])
    history_period = str(st.session_state["pro_history_period"])
    sim_method: SimulationMethod = st.session_state["pro_sim_method"]
    n_simulations = int(st.session_state["pro_n_simulations"])
    block_size = int(st.session_state["pro_block_size"])

    try:
        with st.spinner("Cargando historial del activo..."):
            asset = get_asset_market_data(
                ticker=raw_ticker,
                period=history_period,
            )
    except MarketDataError as err:
        st.error(str(err), icon=":material/error:")
        st.info(
            "Revisa que el símbolo sea correcto. Ejemplos válidos: **VOO**, **BRK-B**, **NVDA**, **MSFT**, **SPY**.",
            icon=":material/info:",
        )
        return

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
        seed=42,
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
        seed=42,
    )

    verdict = evaluate_verdict(
        risk=risk_report,
        simulation=primary_sim,
        fundamentals=None,
    )

    # =========================================================================
    # EXPORTACIÓN EN BARRA LATERAL (PDF y Excel en memoria)
    # =========================================================================
    pdf_bytes = generate_pdf_report(
        asset=asset,
        risk=risk_report,
        simulation=primary_sim,
        verdict=verdict,
    )
    excel_bytes = generate_excel_report(
        asset=asset,
        risk=risk_report,
        simulation=primary_sim,
        verdict=verdict,
    )

    with st.sidebar:
        st.divider()
        st.markdown("#### Descargar reporte")
        dl_col1, dl_col2 = st.columns(2)
        with dl_col1:
            st.download_button(
                label="PDF",
                icon=":material/picture_as_pdf:",
                data=pdf_bytes,
                file_name=build_report_filename(asset.ticker, "pdf"),
                mime="application/pdf",
                use_container_width=True,
            )
        with dl_col2:
            st.download_button(
                label="Excel",
                icon=":material/table_view:",
                data=excel_bytes,
                file_name=build_report_filename(asset.ticker, "xlsx"),
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
            )
        st.caption(
            "Uso estrictamente educativo y cuantitativo. No constituye asesoría financiera personalizada."
        )

    # =========================================================================
    # RENDERIZADO VERTICAL POR CAPAS (Revelación Progresiva)
    # =========================================================================
    render_asset_header(asset, investment_amount)

    render_summary_card(
        verdict=verdict,
        currency=asset.currency,
        confidence_level=risk_report.confidence_level,
    )
    render_risk_pro_expander(
        risk=risk_report,
        daily_log_returns=asset.returns.log_daily,
        overlay=overlay_curve,
        period_summary_rows=period_rows,
        currency=asset.currency,
        expanded_default=show_pro_default,
    )

    st.divider()

    render_projection_view(
        simulation=primary_sim,
        currency=asset.currency,
    )
    render_simulation_pro_expander(
        primary_sim=primary_sim,
        comparison_sim=comparison_sim,
        currency=asset.currency,
        expanded_default=show_pro_default,
    )


render_analyzer_view()
