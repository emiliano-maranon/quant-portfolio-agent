"""
Capa 3 de Revelación Progresiva: Acordeones técnicos Modo Pro (`ui/pro_details.py`).

Regla arquitectónica:
    - Vive exclusivamente dentro de `st.expander("Ver más detalles (Modo Pro)")` debajo
      de cada bloque principal, cerrado por defecto salvo que el usuario active el
      interruptor maestro `"Mostrar detalles técnicos por defecto"`.
    - Cero cálculos financieros o estadísticos dentro de este archivo: todos los valores,
      densidades y tablas provienen precalculados desde `engine/`.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from engine.risk import (
    DistributionOverlayCurve,
    PeriodReturnSummaryRow,
    RiskReport,
    TailRiskMetric,
)
from engine.simulation import SimulationReport


def _build_return_distribution_figure(
    daily_log_returns: pd.Series,
    risk: RiskReport,
    overlay: DistributionOverlayCurve,
) -> go.Figure:
    """Construye el histograma empírico de rendimientos diarios con curvas de cola y VaR/CVaR."""
    fig = go.Figure()

    fig.add_trace(
        go.Histogram(
            x=daily_log_returns.values,
            histnorm="probability density",
            nbinsx=75,
            name="Densidad empírica (log-rendimientos)",
            marker_color="rgba(148, 163, 184, 0.35)",
            marker_line=dict(color="rgba(148, 163, 184, 0.5)", width=0.5),
        )
    )

    fig.add_trace(
        go.Scatter(
            x=overlay.x_grid,
            y=overlay.normal_pdf,
            mode="lines",
            line=dict(color="#94A3B8", width=1.6, dash="dot"),
            name="Ajuste Normal",
        )
    )

    if overlay.student_t_pdf is not None:
        fig.add_trace(
            go.Scatter(
                x=overlay.x_grid,
                y=overlay.student_t_pdf,
                mode="lines",
                line=dict(color="#38BDF8", width=2.2),
                name=f"Ajuste t-Student MLE (ν={risk.t_fit.df:.2f})",
            )
        )

    primary = risk.primary_metric
    conf_pct = int(round(risk.confidence_level * 100))

    fig.add_vline(
        x=primary.var_log_return,
        line_dash="dash",
        line_width=2,
        line_color="#FBBF24",
        annotation_text=f"VaR {conf_pct}% ({primary.var_log_return * 100:.2f}%)",
        annotation_position="top left",
        annotation_font=dict(size=11, color="#FCD34D"),
    )
    fig.add_vline(
        x=primary.cvar_log_return,
        line_dash="solid",
        line_width=2.2,
        line_color="#F87171",
        annotation_text=f"CVaR {conf_pct}% ({primary.cvar_log_return * 100:.2f}%)",
        annotation_position="bottom left",
        annotation_font=dict(size=11, color="#FCA5A5"),
    )

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=370,
        margin=dict(l=16, r=16, t=24, b=76),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.22,
            xanchor="left",
            x=0,
            font=dict(size=12, color="#CBD5E1"),
        ),
        xaxis=dict(
            title="Rendimiento logarítmico diario (r)",
            tickformat=".1%",
            zeroline=True,
            zerolinecolor="rgba(148, 163, 184, 0.35)",
            color="#CBD5E1",
        ),
        yaxis=dict(
            title="Densidad",
            gridcolor="rgba(148, 163, 184, 0.14)",
            color="#CBD5E1",
        ),
    )
    return fig


def _metric_row_dict(
    label: str,
    metric: TailRiskMetric,
    primary_method: str,
    currency: str,
) -> dict[str, str]:
    """Formatea una fila comparativa de VaR y CVaR para la tabla técnica."""
    active_tag = " ★ (Primario)" if metric.method == primary_method else ""
    return {
        "Método": f"{label}{active_tag}",
        "VaR Log Diario": f"{metric.var_log_return * 100:.3f}%",
        "CVaR Log Diario": f"{metric.cvar_log_return * 100:.3f}%",
        "VaR Discreto (%)": f"{metric.var_simple_return * 100:.2f}%",
        "CVaR Discreto (%)": f"{metric.cvar_simple_return * 100:.2f}%",
        f"VaR Monetario ({currency})": f"{metric.var_money_change:,.2f}",
        f"CVaR Monetario ({currency})": f"{metric.cvar_money_change:,.2f}",
    }


def render_risk_pro_expander(
    risk: RiskReport,
    daily_log_returns: pd.Series,
    overlay: DistributionOverlayCurve,
    period_summary_rows: list[PeriodReturnSummaryRow],
    currency: str,
    expanded_default: bool,
) -> None:
    """Acordeón técnico del bloque 1: comparativa VaR/CVaR, momentos, MLE y multi-periodo."""
    with st.expander(
        "Ver más detalles (Modo Pro) — Riesgo Estadístico, Ajuste MLE y Colas",
        expanded=expanded_default,
    ):
        if risk.used_empirical_fallback and risk.fallback_reason_es:
            st.info(risk.fallback_reason_es)

        st.markdown("##### Controles Técnicos de Riesgo")
        ctrl_c1, ctrl_c2 = st.columns(2)
        with ctrl_c1:
            st.radio(
                "Nivel de confianza sobre cola izquierda (1 - α)",
                options=[0.95, 0.99],
                format_func=lambda x: f"{int(round(x * 100))}% (cuantil izquierdo p = {1.0 - x:.2f})",
                horizontal=True,
                key="pro_confidence_level",
            )
        with ctrl_c2:
            st.selectbox(
                "Ventana histórica de calibración",
                options=["3y", "5y", "10y"],
                format_func=lambda p: {"3y": "3 años", "5y": "5 años (estándar)", "10y": "10 años"}[p],
                key="pro_history_period",
            )

        st.markdown("##### Comparativa de Métodos VaR y CVaR (Cola Izquierda Estricta: `CVaR ≤ VaR`)")
        comp_df = pd.DataFrame(
            [
                _metric_row_dict("Normal (Gaussiano)", risk.normal, risk.primary_metric.method, currency),
                _metric_row_dict("t-Student (MLE)", risk.t_student, risk.primary_metric.method, currency),
                _metric_row_dict("Empírico (Histórico)", risk.empirical, risk.primary_metric.method, currency),
            ]
        )
        st.dataframe(comp_df, use_container_width=True, hide_index=True)

        st.markdown("##### Parámetros Estimados y Momentos de Orden Superior")
        d = risk.descriptive
        tf = risk.t_fit
        nu_text = f"{tf.df:.2f}" if (tf.converged and pd.notna(tf.df)) else "No convergió"

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Media log anual (μ)", f"{d.annualized_return_log * 100:.2f}%")
        m2.metric("Volatilidad anual (σ)", f"{d.annualized_volatility * 100:.2f}%")
        m3.metric("Grados libertad (ν MLE)", nu_text)
        m4.metric("Asimetría (Skewness)", f"{d.skewness:+.3f}")
        m5.metric(
            "Curtosis Total (Pearson)",
            f"{d.total_kurtosis:.2f}",
            delta=f"Exceso Fisher: {d.excess_kurtosis:+.2f}",
            delta_color="off",
            help="Convención de Pearson donde Normal = 3.00. La alerta de cola izquierda pesada se activa si Asimetría < -0.50 y Curtosis Total > 5.00.",
        )

        st.plotly_chart(
            _build_return_distribution_figure(daily_log_returns, risk, overlay),
            use_container_width=True,
        )

        st.markdown("##### Rendimientos Históricos Multi-Periodo (Logarítmicos vs. Discretos)")
        period_table = []
        for row in period_summary_rows:
            period_table.append(
                {
                    "Frecuencia": row.horizon_label_es,
                    "Observaciones": str(row.n_periods),
                    "Media Log": f"{row.mean_log * 100:.3f}%" if row.mean_log is not None else "N/D",
                    "Media Discreta": f"{row.mean_simple * 100:.3f}%" if row.mean_simple is not None else "N/D",
                    "Desv. Est. Discreta": f"{row.std_simple * 100:.2f}%" if row.std_simple is not None else "N/D",
                    "Peor Periodo": f"{row.worst_simple * 100:.2f}%" if row.worst_simple is not None else "N/D",
                    "Mejor Periodo": f"{row.best_simple * 100:.2f}%" if row.best_simple is not None else "N/D",
                }
            )
        st.dataframe(pd.DataFrame(period_table), use_container_width=True, hide_index=True)


def render_simulation_pro_expander(
    primary_sim: SimulationReport,
    comparison_sim: SimulationReport,
    currency: str,
    expanded_default: bool,
) -> None:
    """Acordeón técnico del bloque 2: controles de Monte Carlo/Bootstrap y tiempos de paro."""
    with st.expander(
        "Ver más detalles (Modo Pro) — Simuladores Vectorizados y Tiempos de Paro",
        expanded=expanded_default,
    ):
        st.markdown("##### Controles Avanzados de Simulación")
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            st.selectbox(
                "Motor de simulación activo en gráfica",
                options=["block_bootstrap", "gbm"],
                format_func=lambda m: (
                    "Bootstrap Empírico por Bloques" if m == "block_bootstrap" else "Movimiento Browniano Geométrico (MBG)"
                ),
                key="pro_sim_method",
            )
        with sc2:
            st.select_slider(
                "Número de trayectorias vectorizadas",
                options=[2000, 3000, 4000, 5000],
                key="pro_n_simulations",
            )
        with sc3:
            st.slider(
                "Tamaño de bloque consecutivo (h días)",
                min_value=5,
                max_value=60,
                step=5,
                key="pro_block_size",
                help="Para horizontes cortos menores a h, el motor aplica automáticamente min(h, horizonte_días).",
            )

        if primary_sim.effective_block_size is not None:
            st.caption(
                f"Bloque consecutivo efectivo aplicado en Bootstrap: **{primary_sim.effective_block_size} días hábiles** "
                f"(`min(bloque_solicitado, horizonte={primary_sim.horizon_days})`)."
            )

        st.markdown("##### Estadísticos de Tiempo de Paro (First-Passage Times)")
        st_m = primary_sim.stopping_time
        med_gain_str = (
            f"{st_m.median_days_to_gain:.0f} días"
            if st_m.median_days_to_gain is not None
            else "Sin cruces"
        )
        med_loss_str = (
            f"{st_m.median_days_to_loss:.0f} días"
            if st_m.median_days_to_loss is not None
            else "Sin cruces"
        )

        t1, t2, t3 = st.columns(3)
        t1.metric("Mediana hasta Meta (días hábiles)", med_gain_str)
        t2.metric("Mediana hasta Límite (días hábiles)", med_loss_str)
        t3.metric(
            f"P(Cerrar > Capital al día {primary_sim.horizon_days})",
            f"{primary_sim.prob_positive_at_horizon * 100:.1f}%",
        )

        st.markdown(f"##### Comparativa de Motores ({currency}): Bootstrap por Bloques vs. MBG (Itô)")
        boot_sim = primary_sim if primary_sim.method == "block_bootstrap" else comparison_sim
        gbm_sim = primary_sim if primary_sim.method == "gbm" else comparison_sim

        sim_table = pd.DataFrame(
            [
                {
                    "Motor": "Bootstrap Bloques",
                    "P10": f"${boot_sim.fan_chart.p10_money[-1]:,.0f}",
                    "P50": f"${boot_sim.fan_chart.p50_money[-1]:,.0f}",
                    "P90": f"${boot_sim.fan_chart.p90_money[-1]:,.0f}",
                    "P(Meta)": f"{boot_sim.stopping_time.prob_hit_gain_anytime * 100:.1f}%",
                    "P(Límite)": f"{boot_sim.stopping_time.prob_hit_loss_anytime * 100:.1f}%",
                },
                {
                    "Motor": "MBG (Itô)",
                    "P10": f"${gbm_sim.fan_chart.p10_money[-1]:,.0f}",
                    "P50": f"${gbm_sim.fan_chart.p50_money[-1]:,.0f}",
                    "P90": f"${gbm_sim.fan_chart.p90_money[-1]:,.0f}",
                    "P(Meta)": f"{gbm_sim.stopping_time.prob_hit_gain_anytime * 100:.1f}%",
                    "P(Límite)": f"{gbm_sim.stopping_time.prob_hit_loss_anytime * 100:.1f}%",
                },
            ]
        )
        st.dataframe(sim_table, use_container_width=True, hide_index=True)
