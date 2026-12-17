"""
Capa 2 de Revelación Progresiva: Proyección y metas en dinero real (`ui/projection_view.py`).

Regla arquitectónica:
    100% presentacional. Construye el abanico interactivo en Plotly y resume las
    probabilidades de primer cruce a partir de `SimulationReport` sin cálculos financieros.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from engine.simulation import SimulationReport


def _build_fan_chart_figure(
    simulation: SimulationReport,
    currency: str,
) -> go.Figure:
    """Construye una gráfica limpia de abanico P10 / P25 / P50 / P75 / P90 en dinero real."""
    fan = simulation.fan_chart
    st_m = simulation.stopping_time
    days = fan.days

    fig = go.Figure()

    # Banda exterior P10 - P90 (rango amplio esperado del 80% central de escenarios)
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p90_money,
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p10_money,
            mode="lines",
            line=dict(color="rgba(96, 165, 250, 0.45)", width=1, dash="dot"),
            fill="tonexty",
            fillcolor="rgba(96, 165, 250, 0.20)",
            name="Rango amplio (P10 – P90)",
            hovertemplate="Día %{x}<br>Pesimista (P10): $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Banda interior P25 - P75 (50% central de escenarios)
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p75_money,
            mode="lines",
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p25_money,
            mode="lines",
            line=dict(width=0),
            fill="tonexty",
            fillcolor="rgba(59, 130, 246, 0.34)",
            name="Zona central (P25 – P75)",
            hoverinfo="skip",
        )
    )

    # Curva auxiliar para tooltip de P90 limpio
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p90_money,
            mode="lines",
            line=dict(color="rgba(147, 197, 253, 0.65)", width=1.1, dash="dot"),
            name="Escenario Optimista (P90)",
            hovertemplate="Día %{x}<br>Optimista (P90): $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Escenario mediano P50
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p50_money,
            mode="lines",
            line=dict(color="#38BDF8", width=2.8),
            name="Escenario Mediano (P50)",
            hovertemplate="Día %{x}<br>Mediano (P50): $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Líneas horizontales de referencia: Capital inicial, Meta de ganancia y Límite de pérdida
    fig.add_hline(
        y=simulation.investment_amount,
        line_dash="solid",
        line_width=1.1,
        line_color="rgba(148, 163, 184, 0.65)",
        annotation_text=f"Capital inicial (${simulation.investment_amount:,.0f})",
        annotation_position="bottom left",
        annotation_yshift=-14,
        annotation_font=dict(size=11, color="#CBD5E1"),
    )
    fig.add_hline(
        y=st_m.target_gain_money,
        line_dash="dash",
        line_width=1.6,
        line_color="#10B981",
        annotation_text=f"Meta (+{st_m.target_gain_pct * 100:.0f}% → ${st_m.target_gain_money:,.0f})",
        annotation_position="top right",
        annotation_font=dict(size=11, color="#34D399"),
    )
    fig.add_hline(
        y=st_m.stop_loss_money,
        line_dash="dash",
        line_width=1.6,
        line_color="#F87171",
        annotation_text=f"Límite ({st_m.stop_loss_pct * 100:.0f}% → ${st_m.stop_loss_money:,.0f})",
        annotation_position="bottom right",
        annotation_font=dict(size=11, color="#FCA5A5"),
    )

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=440,
        margin=dict(l=16, r=16, t=24, b=88),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.20,
            xanchor="left",
            x=0,
            font=dict(size=12, color="#CBD5E1"),
        ),
        xaxis=dict(
            title="Horizonte proyectado (días hábiles de mercado)",
            showgrid=False,
            zeroline=False,
            color="#CBD5E1",
        ),
        yaxis=dict(
            title=f"Valor estimado de tu inversión ({currency})",
            tickprefix="$",
            tickformat=",.0f",
            gridcolor="rgba(148, 163, 184, 0.14)",
            color="#CBD5E1",
        ),
    )
    return fig


def render_projection_view(
    simulation: SimulationReport,
    currency: str,
) -> None:
    """Renderiza la Capa 2: Abanico futuro en dinero real y probabilidades de cruce."""
    st.markdown("### Proyección de Escenarios y Probabilidad de Metas")
    st.caption(
        f"Simulación de **{simulation.n_simulations:,} escenarios posibles** a **{simulation.horizon_days} días hábiles** "
        f"sobre tu inversión inicial de **${simulation.investment_amount:,.2f} {currency}**."
    )

    fig = _build_fan_chart_figure(simulation, currency)
    st.plotly_chart(fig, use_container_width=True)

    p10_end = float(simulation.fan_chart.p10_money[-1])
    p50_end = float(simulation.fan_chart.p50_money[-1])
    p90_end = float(simulation.fan_chart.p90_money[-1])
    init_amt = simulation.investment_amount

    c_p10, c_p50, c_p90 = st.columns(3)
    with c_p10:
        diff_10 = p10_end - init_amt
        st.metric(
            label="Escenario Pesimista al final (P10)",
            value=f"${p10_end:,.2f} {currency}",
            delta=f"{diff_10:+,.2f} {currency}",
            help="Solo 1 de cada 10 escenarios simulados terminó por debajo de este monto al concluir el plazo.",
        )
    with c_p50:
        diff_50 = p50_end - init_amt
        st.metric(
            label="Escenario Central Mediano (P50)",
            value=f"${p50_end:,.2f} {currency}",
            delta=f"{diff_50:+,.2f} {currency}",
            help="Resultado típico a mitad de la distribución de escenarios al finalizar el horizonte.",
        )
    with c_p90:
        diff_90 = p90_end - init_amt
        st.metric(
            label="Escenario Optimista al final (P90)",
            value=f"${p90_end:,.2f} {currency}",
            delta=f"{diff_90:+,.2f} {currency}",
            help="1 de cada 10 escenarios favorables superó este valor al concluir el horizonte.",
        )

    st_m = simulation.stopping_time
    st.markdown("#### ¿Qué tan probable es tocar tu meta o tu límite en el camino?")

    col_g, col_l, col_race = st.columns(3)
    with col_g:
        st.metric(
            label=f"Tocar meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f})",
            value=f"{st_m.prob_hit_gain_anytime * 100:.1f}%",
            help="Porcentaje de trayectorias que alcanzan o superan tu objetivo en algún día antes de terminar el plazo.",
        )
    with col_l:
        st.metric(
            label=f"Tocar límite ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f})",
            value=f"{st_m.prob_hit_loss_anytime * 100:.1f}%",
            help="Porcentaje de trayectorias que caen hasta tu límite de pérdida tolerable en algún momento del camino.",
        )
    with col_race:
        st.metric(
            label="Alcanzar meta ANTES que el límite",
            value=f"{st_m.prob_gain_before_loss * 100:.1f}%",
            help="Si colocas órdenes automáticas de toma de ganancia y freno de pérdida al mismo tiempo, probabilidad de ganar primero.",
        )
