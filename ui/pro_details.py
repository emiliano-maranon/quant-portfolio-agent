"""
Capa 3 de Revelación Progresiva: Acordeones técnicos Modo Pro (`ui/pro_details.py`).

Regla arquitectónica:
    - Vive exclusivamente dentro de `st.expander` con etiqueta `"Modo Pro"` debajo de
      cada bloque principal, cerrado por defecto salvo activación del toggle de Modo Pro.
    - Mantiene intacto el rigor técnico (`VaR`, `CVaR`, `t-Student MLE`, `Bootstrap`, `MBG`).
    - Cero cálculos financieros o estadísticos dentro de este módulo.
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
from ui.styles import get_active_theme_mode, get_plotly_theme, render_themed_table


def _build_return_distribution_figure(
    daily_log_returns: pd.Series,
    risk: RiskReport,
    overlay: DistributionOverlayCurve,
    theme_mode: str | None = None,
) -> go.Figure:
    """Construye el histograma empírico de rendimientos diarios con ajuste MLE y umbrales VaR/CVaR."""
    pt = get_plotly_theme(theme_mode if theme_mode is not None else get_active_theme_mode())
    fig = go.Figure()

    fig.add_trace(
        go.Histogram(
            x=daily_log_returns.values,
            histnorm="probability density",
            nbinsx=75,
            name="Densidad empírica (log-rendimientos)",
            marker_color=pt["hist_fill"],
            marker_line=dict(color=pt["hist_line"], width=0.5),
        )
    )

    fig.add_trace(
        go.Scatter(
            x=overlay.x_grid,
            y=overlay.normal_pdf,
            mode="lines",
            line=dict(color=pt["muted"], width=1.6, dash="dot"),
            name="Ajuste Normal",
        )
    )

    if overlay.student_t_pdf is not None:
        fig.add_trace(
            go.Scatter(
                x=overlay.x_grid,
                y=overlay.student_t_pdf,
                mode="lines",
                line=dict(color=pt["accent"], width=2.2),
                name=f"Ajuste t-Student MLE (ν={risk.t_fit.df:.2f})",
            )
        )

    primary = risk.primary_metric
    conf_pct = int(round(risk.confidence_level * 100))

    fig.add_vline(
        x=primary.var_log_return,
        line_dash="dash",
        line_width=1.8,
        line_color=pt["warning"],
        annotation_text=f"VaR {conf_pct}% ({primary.var_log_return * 100:.2f}%)",
        annotation_position="top left",
        annotation_font=dict(size=11, color=pt["warning_text"]),
    )
    fig.add_vline(
        x=primary.cvar_log_return,
        line_dash="solid",
        line_width=2.0,
        line_color=pt["negative"],
        annotation_text=f"CVaR {conf_pct}% ({primary.cvar_log_return * 100:.2f}%)",
        annotation_position="bottom left",
        annotation_font=dict(size=11, color=pt["negative_text"]),
    )

    fig.update_layout(
        template=pt["template"],
        paper_bgcolor=pt["paper_bgcolor"],
        plot_bgcolor=pt["plot_bgcolor"],
        font=dict(color=pt["text"]),
        height=360,
        margin=dict(l=16, r=16, t=20, b=76),
        hoverlabel=dict(
            bgcolor=pt["hover_bg"],
            bordercolor=pt["hover_border"],
            font=dict(color=pt["text"]),
        ),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.22,
            xanchor="left",
            x=0,
            font=dict(size=11, color=pt["axis_tick"]),
        ),
        xaxis=dict(
            title=dict(text="Rendimiento logarítmico diario (r)", font=dict(color=pt["axis_title"], size=12)),
            tickformat=".1%",
            zeroline=True,
            zerolinecolor=pt["zero_line"],
            color=pt["axis_tick"],
            tickfont=dict(color=pt["axis_tick"], size=11),
            title_font=dict(color=pt["axis_title"], size=12),
        ),
        yaxis=dict(
            title=dict(text="Densidad", font=dict(color=pt["axis_title"], size=12)),
            gridcolor=pt["grid"],
            color=pt["axis_tick"],
            tickfont=dict(color=pt["axis_tick"], size=11),
            title_font=dict(color=pt["axis_title"], size=12),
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
    active_tag = " [Primario]" if metric.method == primary_method else ""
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
        "Modo Pro — Riesgo Estadístico, Ajuste MLE y Colas",
        expanded=expanded_default,
        icon=":material/analytics:",
    ):
        if risk.used_empirical_fallback and risk.fallback_reason_es:
            st.info(risk.fallback_reason_es, icon=":material/info:")

        st.markdown("##### Controles Técnicos de Riesgo")
        ctrl_c1, ctrl_c2 = st.columns(2)
        with ctrl_c1:
            st.radio(
                "Nivel de confianza sobre cola izquierda (1 - α)",
                options=[0.95, 0.99],
                format_func=lambda x: f"{int(round(x * 100))}% (cuantil p = {1.0 - x:.2f})",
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

        st.markdown("##### Comparativa VaR y CVaR (Cola Izquierda Estricta: `CVaR <= VaR`)")
        comp_df = pd.DataFrame(
            [
                _metric_row_dict("Normal (Gaussiano)", risk.normal, risk.primary_metric.method, currency),
                _metric_row_dict("t-Student (MLE)", risk.t_student, risk.primary_metric.method, currency),
                _metric_row_dict("Empírico (Histórico)", risk.empirical, risk.primary_metric.method, currency),
            ]
        )
        render_themed_table(comp_df)

        st.markdown("##### Parámetros Estimados y Momentos Superiores")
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
            help="Convención de Pearson (Normal = 3.00). Alerta de cola pesada si Asimetría < -0.50 y Curtosis Total > 5.00.",
        )

        st.plotly_chart(
            _build_return_distribution_figure(
                daily_log_returns,
                risk,
                overlay,
                get_active_theme_mode(),
            ),
            use_container_width=True,
        )

        st.markdown("##### Rendimientos Históricos Multi-Periodo (Log vs. Discreto)")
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
        render_themed_table(pd.DataFrame(period_table))


def render_simulation_pro_expander(
    primary_sim: SimulationReport,
    comparison_sim: SimulationReport,
    currency: str,
    expanded_default: bool,
) -> None:
    """Acordeón técnico del bloque 2: controles de Monte Carlo/Bootstrap y tiempos de paro."""
    with st.expander(
        "Modo Pro — Simuladores Vectorizados y Tiempos de Paro",
        expanded=expanded_default,
        icon=":material/tune:",
    ):
        st.markdown("##### Controles de Simulación")
        sc1, sc2, sc3 = st.columns(3)
        with sc1:
            st.selectbox(
                "Motor activo en gráfica",
                options=["block_bootstrap", "gbm"],
                format_func=lambda m: (
                    "Bootstrap Empírico por Bloques" if m == "block_bootstrap" else "Movimiento Browniano Geométrico (MBG)"
                ),
                key="pro_sim_method",
            )
        with sc2:
            st.select_slider(
                "Trayectorias vectorizadas",
                options=[2000, 3000, 4000, 5000],
                key="pro_n_simulations",
            )
        with sc3:
            st.slider(
                "Tamaño de bloque (h días)",
                min_value=5,
                max_value=60,
                step=5,
                key="pro_block_size",
                help="Para horizontes menores a h, el motor aplica automáticamente min(h, horizonte_días).",
            )

        if primary_sim.effective_block_size is not None:
            st.caption(
                f"Bloque efectivo en Bootstrap: **{primary_sim.effective_block_size} días hábiles** "
                f"(`min(h, horizonte={primary_sim.horizon_days})`)."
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
        t1.metric("Mediana hasta Meta", med_gain_str)
        t2.metric("Mediana hasta Límite", med_loss_str)
        t3.metric(
            f"P(Cerrar > Capital al día {primary_sim.horizon_days})",
            f"{primary_sim.prob_positive_at_horizon * 100:.1f}%",
        )

        st.markdown(f"##### Comparativa de Motores ({currency}): Bootstrap Bloques vs. MBG (Itô)")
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
        render_themed_table(sim_table)
