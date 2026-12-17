"""
Orquestador principal Streamlit — Quant Portfolio Agent (v0.1 Alpha).

Principio UX de Revelación Progresiva:
    - Una sola pantalla vertical limpia, sin pestañas separadas por nivel de usuario.
    - Capa 1: Veredicto claro del semáforo y pérdida traducida a dinero real.
    - Capa 2: Abanico interactivo P10/P50/P90 en dinero real y tiempos de paro.
    - Capa 3: Acordeones colapsables "Ver más detalles (Modo Pro)" debajo de cada bloque.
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


def _init_pro_session_defaults() -> None:
    """Inicializa parámetros del Modo Pro en `session_state` para lectura consistente."""
    defaults: dict[str, object] = {
        "pro_confidence_level": 0.95,
        "pro_history_period": "5y",
        "pro_sim_method": "block_bootstrap",
        "pro_n_simulations": 3000,
        "pro_block_size": 20,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def main() -> None:
    st.set_page_config(
        page_title="Quant Portfolio Agent • v0.1 Alpha",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _init_pro_session_defaults()

    # =========================================================================
    # BARRA LATERAL: Controles limpios e intuitivos
    # =========================================================================
    with st.sidebar:
        st.markdown("## Parámetros de Inversión")
        st.caption("Explora el riesgo real en dinero y los escenarios futuros de un activo.")

        raw_ticker = st.text_input(
            "Ticker del activo",
            value="VOO",
            placeholder="Ej. VOO, BRK-B, NVDA, AAPL",
            help="Símbolo cotizado en Yahoo Finance. Ejemplos: VOO (S&P 500), BRK-B (Berkshire), NVDA (NVIDIA).",
        )

        investment_amount = float(
            st.number_input(
                "Monto a invertir",
                min_value=100.0,
                max_value=100_000_000.0,
                value=10_000.0,
                step=500.0,
                format="%.2f",
            )
        )

        horizon_days = int(
            st.selectbox(
                "Horizonte temporal",
                options=list(HORIZON_OPTIONS.keys()),
                index=4,  # 252 días (~1 año) por defecto
                format_func=lambda d: HORIZON_OPTIONS[d],
            )
        )

        st.markdown("#### Tus Umbrales Personales")
        target_gain_pct = (
            float(
                st.slider(
                    "Meta de ganancia objetivo (%)",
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
                    "Límite de pérdida tolerable (%)",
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
                "Mostrar detalles técnicos por defecto",
                value=False,
                help="Abre automáticamente todos los acordeones del Modo Pro debajo de cada sección.",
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
        with st.spinner("Descargando y validando historial de mercado..."):
            asset = get_asset_market_data(
                ticker=raw_ticker,
                period=history_period,
            )
    except MarketDataError as err:
        st.error(str(err))
        st.info("Sugerencia: Prueba con símbolos líquidos como **VOO**, **BRK-B**, **NVDA**, **MSFT** o **SPY**.")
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
    # SECCIÓN DISCRETA DE EXPORTACIÓN EN BARRA LATERAL (PDF y Excel en memoria)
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
        st.markdown("#### Exportar Reporte")
        dl_col1, dl_col2 = st.columns(2)
        with dl_col1:
            st.download_button(
                label="Descargar PDF",
                data=pdf_bytes,
                file_name=build_report_filename(asset.ticker, "pdf"),
                mime="application/pdf",
                use_container_width=True,
            )
        with dl_col2:
            st.download_button(
                label="Descargar Excel",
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

    # Bloque 1: Vista inmediata + Acordeón Modo Pro de Riesgo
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

    # Bloque 2: Proyección y metas + Acordeón Modo Pro de Simulación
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


if __name__ == "__main__":
    main()
