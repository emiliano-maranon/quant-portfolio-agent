"""
Vista de Simulador (`ui/views/analyzer.py`).

Conserva íntegra toda la funcionalidad cuantitativa (semáforo de riesgo,
abanico de escenarios, acordeones Modo Pro y exportación en memoria a PDF/Excel),
integrada al estado compartido `st.session_state["selected_ticker"]`, con
todos los controles y descargas integrados en el cuerpo de la vista (sin barra lateral)
y selección flexible de plazos en Días, Meses o Años.
"""

from __future__ import annotations

import streamlit as st

from export.reports import (
    build_report_filename,
    generate_excel_report,
    generate_pdf_report,
)
from services.analysis_service import (
    AssetMarketData,
    MarketDataError,
    SimulationMethod,
    load_asset_market_data,
    run_asset_analysis,
)
from services.storage import get_selected_ticker
from ui.horizon import (
    HORIZON_UNITS,
    UNIT_INPUT_BOUNDS,
    HorizonUnit,
    clamp_unit_amount,
    convert_horizon_to_trading_days,
    convert_trading_days_to_unit_amount,
    format_horizon_equivalence_es,
    format_human_horizon_es,
    normalize_horizon_unit,
)
from ui.pro_details import render_risk_pro_expander, render_simulation_pro_expander
from ui.projection_view import render_projection_view
from ui.styles import render_view_header
from ui.summary_card import render_asset_header, render_summary_card

_UNIT_NUMBER_LABELS: dict[HorizonUnit, str] = {
    "Días": "Cantidad de días hábiles (5 a 1,260)",
    "Meses": "Cantidad de meses (1 a 60)",
    "Años": "Cantidad de años (1 a 5)",
}


def _sync_selected_ticker_from_input() -> None:
    """Sincroniza la edición manual del ticker hacia el estado compartido global."""
    st.session_state["selected_ticker"] = (
        str(st.session_state.get("_analyzer_ticker_input", "")).strip().upper()
    )


def _on_horizon_unit_change() -> None:
    """Mantiene una unidad activa válida y convierte el plazo equivalente al cambiar de escala."""
    old_unit = normalize_horizon_unit(st.session_state.get("horizon_unit"), fallback="Años")
    old_val = clamp_unit_amount(st.session_state.get("horizon_value", 1), old_unit)
    raw_new = st.session_state.get("analyzer_horizon_unit")

    if raw_new not in HORIZON_UNITS:
        st.session_state["analyzer_horizon_unit"] = old_unit
        return

    new_unit: HorizonUnit = raw_new
    prev_days = convert_horizon_to_trading_days(old_val, old_unit)
    converted_val = convert_trading_days_to_unit_amount(prev_days, new_unit)
    st.session_state["horizon_unit"] = new_unit
    st.session_state["horizon_value"] = converted_val
    st.session_state["analyzer_horizon_value"] = converted_val


def _sync_horizon_value_from_input() -> None:
    """Sincroniza la cantidad numérica del horizonte hacia el estado compartido persistente."""
    active_unit = normalize_horizon_unit(st.session_state.get("horizon_unit"), fallback="Años")
    raw_val = st.session_state.get("analyzer_horizon_value", 1)
    st.session_state["horizon_value"] = clamp_unit_amount(raw_val, active_unit)


@st.cache_data(ttl=3600, show_spinner=False)
def _get_cached_asset_market_data(
    ticker: str,
    period: str = "5y",
    min_observations: int = 126,
) -> AssetMarketData:
    """Adaptador delgado de caché (1 hora) en la capa UI para historiales de `services/`."""
    return load_asset_market_data(
        ticker=ticker,
        period=period,
        min_observations=min_observations,
    )


def render_analyzer_view() -> None:
    """Ejecuta el flujo completo `services/ -> ui/` en la vista `Simulador`."""
    current_ticker = get_selected_ticker(st.session_state, default="VOO")
    st.session_state["_analyzer_ticker_input"] = current_ticker

    persisted_unit = normalize_horizon_unit(st.session_state.get("horizon_unit"), fallback="Años")
    persisted_amount = clamp_unit_amount(st.session_state.get("horizon_value", 1), persisted_unit)

    if (
        "analyzer_horizon_unit" not in st.session_state
        or st.session_state["analyzer_horizon_unit"] not in HORIZON_UNITS
    ):
        st.session_state["analyzer_horizon_unit"] = persisted_unit

    render_view_header(
        title="Simulador",
        subtitle="Configura el activo, tu monto, el plazo y tus umbrales para explorar escenarios de riesgo.",
    )

    # =========================================================================
    # PANEL DE CONTROLES EN EL CUERPO PRINCIPAL (migrado del antiguo sidebar)
    # =========================================================================
    with st.container(key="simulator_controls_panel"):
        st.markdown("#### Configurar simulación")
        st.caption("Ajusta el activo, tu monto y el plazo para ver escenarios.")

        cfg_col1, cfg_col2 = st.columns(2)
        with cfg_col1:
            raw_ticker = st.text_input(
                "Activo a analizar",
                key="_analyzer_ticker_input",
                on_change=_sync_selected_ticker_from_input,
                placeholder="Ej. VOO, BRK-B, NVDA, MXN=X",
                help="Símbolo cotizado en bolsa o par cambiario (Yahoo Finance). Ejemplos: VOO, BRK-B, NVDA, FUNO11.MX, MXN=X.",
            )
            st.session_state["selected_ticker"] = raw_ticker.strip().upper()

        with cfg_col2:
            investment_amount = float(
                st.number_input(
                    "¿Cuánto quieres invertir?",
                    min_value=100.0,
                    max_value=100_000_000.0,
                    value=10_000.0,
                    step=500.0,
                    format="%.2f",
                    key="analyzer_investment_amount",
                )
            )

        hor_col1, hor_col2 = st.columns(2)
        with hor_col1:
            st.markdown("¿Por cuánto tiempo?")
            selected_unit_raw = st.segmented_control(
                "Unidad del plazo",
                options=list(HORIZON_UNITS),
                selection_mode="single",
                key="analyzer_horizon_unit",
                on_change=_on_horizon_unit_change,
                label_visibility="collapsed",
            )
            active_unit = normalize_horizon_unit(selected_unit_raw, fallback=persisted_unit)

        if active_unit != persisted_unit:
            prev_days = convert_horizon_to_trading_days(persisted_amount, persisted_unit)
            safe_initial_val = convert_trading_days_to_unit_amount(prev_days, active_unit)
            st.session_state["horizon_unit"] = active_unit
            st.session_state["horizon_value"] = safe_initial_val
            st.session_state["analyzer_horizon_value"] = safe_initial_val
        else:
            current_raw_val = st.session_state.get("analyzer_horizon_value", persisted_amount)
            st.session_state["analyzer_horizon_value"] = clamp_unit_amount(current_raw_val, active_unit)

        unit_min, unit_max = UNIT_INPUT_BOUNDS[active_unit]
        with hor_col2:
            horizon_amount = int(
                st.number_input(
                    _UNIT_NUMBER_LABELS[active_unit],
                    min_value=unit_min,
                    max_value=unit_max,
                    step=1,
                    key="analyzer_horizon_value",
                    on_change=_sync_horizon_value_from_input,
                )
            )
        st.session_state["horizon_unit"] = active_unit
        st.session_state["horizon_value"] = horizon_amount

        horizon_days = convert_horizon_to_trading_days(horizon_amount, active_unit)
        human_horizon_label = format_human_horizon_es(horizon_amount, active_unit)
        equivalence_label = format_horizon_equivalence_es(horizon_amount, active_unit)
        st.caption(f":material/calendar_month: Simulando **{equivalence_label}**.")

        st.divider()
        st.markdown("#### Meta y límite")
        lim_col1, lim_col2, lim_col3 = st.columns([1.4, 1.4, 1.1], vertical_alignment="center")
        with lim_col1:
            target_gain_pct = (
                float(
                    st.slider(
                        "Meta de ganancia (%)",
                        min_value=2,
                        max_value=150,
                        value=15,
                        step=1,
                        format="+%d%%",
                        key="analyzer_target_gain_pct",
                    )
                )
                / 100.0
            )
        with lim_col2:
            stop_loss_pct = (
                float(
                    st.slider(
                        "Límite de pérdida (%)",
                        min_value=2,
                        max_value=60,
                        value=10,
                        step=1,
                        format="-%d%%",
                        key="analyzer_stop_loss_pct",
                    )
                )
                / 100.0
            )
        with lim_col3:
            show_pro_default = bool(
                st.toggle(
                    "Abrir Modo Pro por defecto",
                    value=False,
                    key="analyzer_show_pro_default",
                    help="Despliega automáticamente las secciones técnicas con VaR, CVaR y modelos estadísticos.",
                )
            )

    # =========================================================================
    # ORQUESTACIÓN: services/ (data/ -> engine/)
    # =========================================================================
    confidence_level = float(st.session_state["pro_confidence_level"])
    history_period = str(st.session_state["pro_history_period"])
    sim_method: SimulationMethod = st.session_state["pro_sim_method"]
    n_simulations = int(st.session_state["pro_n_simulations"])
    block_size = int(st.session_state["pro_block_size"])

    try:
        with st.spinner("Cargando historial del activo..."):
            analysis = run_asset_analysis(
                ticker=raw_ticker,
                investment_amount=investment_amount,
                horizon_days=horizon_days,
                confidence_level=confidence_level,
                history_period=history_period,
                sim_method=sim_method,
                n_simulations=n_simulations,
                block_size=block_size,
                target_gain_pct=target_gain_pct,
                stop_loss_pct=stop_loss_pct,
                seed=42,
                asset_loader=_get_cached_asset_market_data,
            )
    except MarketDataError as err:
        st.error(str(err), icon=":material/error:")
        st.info(
            "Revisa que el símbolo sea correcto. Ejemplos válidos: **VOO**, **BRK-B**, **NVDA**, **FUNO11.MX**, **MXN=X**.",
            icon=":material/info:",
        )
        return

    asset = analysis.asset
    risk_report = analysis.risk_report
    overlay_curve = analysis.overlay_curve
    period_rows = list(analysis.period_summary_rows)
    primary_sim = analysis.primary_simulation
    comparison_sim = analysis.comparison_simulation
    verdict = analysis.verdict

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
        horizon_label_es=human_horizon_label,
    )
    render_simulation_pro_expander(
        primary_sim=primary_sim,
        comparison_sim=comparison_sim,
        currency=asset.currency,
        expanded_default=show_pro_default,
    )

    # =========================================================================
    # EXPORTACIÓN EN EL CUERPO DE LA VISTA (PDF y Excel en memoria)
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

    st.divider()
    with st.container(key="simulator_export_panel"):
        exp_info_col, dl_col1, dl_col2 = st.columns([2.2, 1.0, 1.0], vertical_alignment="center")
        with exp_info_col:
            st.markdown("#### Descargar reporte")
            st.caption(
                "Uso estrictamente educativo y cuantitativo. No constituye asesoría financiera personalizada."
            )
        with dl_col1:
            st.download_button(
                label="PDF",
                icon=":material/picture_as_pdf:",
                data=pdf_bytes,
                file_name=build_report_filename(asset.ticker, "pdf"),
                mime="application/pdf",
                use_container_width=True,
                key="analyzer_download_pdf_btn",
            )
        with dl_col2:
            st.download_button(
                label="Excel",
                icon=":material/table_view:",
                data=excel_bytes,
                file_name=build_report_filename(asset.ticker, "xlsx"),
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                key="analyzer_download_excel_btn",
            )


render_analyzer_view()
