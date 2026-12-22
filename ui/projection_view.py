"""
Capa 2 de Revelación Progresiva: Proyección de escenarios y tiempos de paro (`ui/projection_view.py`).

Regla arquitectónica:
    100% presentacional. Construye el abanico interactivo en Plotly y resume las
    probabilidades de primer cruce a partir de `SimulationReport` sin cálculos financieros.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from engine.simulation import SimulationReport
from ui.styles import PALETTE


def _build_fan_chart_figure(
    simulation: SimulationReport,
    currency: str,
) -> go.Figure:
    """Construye la gráfica de abanico P10 / P25 / P50 / P75 / P90 con paleta sobria."""
    fan = simulation.fan_chart
    st_m = simulation.stopping_time
    days = fan.days

    fig = go.Figure()

    # Banda exterior P10 - P90 (80% central)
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
            line=dict(color="rgba(88, 166, 255, 0.38)", width=1, dash="dot"),
            fill="tonexty",
            fillcolor=PALETTE["accent_band_outer"],
            name="Banda P10 – P90",
            hovertemplate="Día %{x}<br>P10: $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Banda interior P25 - P75 (50% central)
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
            fillcolor=PALETTE["accent_band_inner"],
            name="Banda P25 – P75",
            hoverinfo="skip",
        )
    )

    # Curva P90 para lectura de tooltip
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p90_money,
            mode="lines",
            line=dict(color="rgba(88, 166, 255, 0.55)", width=1, dash="dot"),
            name="Percentil 90 (P90)",
            hovertemplate="Día %{x}<br>P90: $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Mediana P50
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p50_money,
            mode="lines",
            line=dict(color=PALETTE["accent_neutral"], width=2.3),
            name="Mediana (P50)",
            hovertemplate="Día %{x}<br>P50: $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Líneas horizontales: Capital inicial (neutro), Meta (verde) y Límite (rojo)
    fig.add_hline(
        y=simulation.investment_amount,
        line_dash="solid",
        line_width=1.0,
        line_color="rgba(139, 148, 158, 0.65)",
        annotation_text=f"Capital inicial (${simulation.investment_amount:,.0f})",
        annotation_position="bottom left",
        annotation_yshift=-14,
        annotation_font=dict(size=11, color=PALETTE["text_secondary"]),
    )
    fig.add_hline(
        y=st_m.target_gain_money,
        line_dash="dash",
        line_width=1.4,
        line_color=PALETTE["positive"],
        annotation_text=f"Meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f})",
        annotation_position="top right",
        annotation_font=dict(size=11, color=PALETTE["positive_text"]),
    )
    fig.add_hline(
        y=st_m.stop_loss_money,
        line_dash="dash",
        line_width=1.4,
        line_color=PALETTE["negative"],
        annotation_text=f"Límite ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f})",
        annotation_position="bottom right",
        annotation_font=dict(size=11, color=PALETTE["negative_text"]),
    )

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        height=430,
        margin=dict(l=16, r=16, t=20, b=84),
        hovermode="x unified",
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.20,
            xanchor="left",
            x=0,
            font=dict(size=11, color=PALETTE["text_muted"]),
        ),
        xaxis=dict(
            title="Horizonte proyectado (días hábiles)",
            showgrid=False,
            zeroline=False,
            color=PALETTE["text_muted"],
        ),
        yaxis=dict(
            title=f"Valor proyectado ({currency})",
            tickprefix="$",
            tickformat=",.0f",
            gridcolor=PALETTE["grid_subtle"],
            color=PALETTE["text_muted"],
        ),
    )
    return fig


def render_projection_view(
    simulation: SimulationReport,
    currency: str,
) -> None:
    """Renderiza la Capa 2: abanico de escenarios y probabilidades de primer cruce."""
    st.markdown("### Proyección de Escenarios")
    st.caption(
        f"Simulación de **{simulation.n_simulations:,} trayectorias** a **{simulation.horizon_days} días hábiles** "
        f"sobre un capital inicial de **${simulation.investment_amount:,.2f} {currency}**."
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
            label="Escenario Pesimista (P10)",
            value=f"${p10_end:,.2f} {currency}",
            delta=f"{diff_10:+,.2f} {currency}",
            help="Cuantil 10% del valor terminal al concluir el horizonte seleccionado.",
        )
    with c_p50:
        diff_50 = p50_end - init_amt
        st.metric(
            label="Escenario Mediano (P50)",
            value=f"${p50_end:,.2f} {currency}",
            delta=f"{diff_50:+,.2f} {currency}",
            help="Mediana (cuantil 50%) de la distribución de valores al cierre del horizonte.",
        )
    with c_p90:
        diff_90 = p90_end - init_amt
        st.metric(
            label="Escenario Optimista (P90)",
            value=f"${p90_end:,.2f} {currency}",
            delta=f"{diff_90:+,.2f} {currency}",
            help="Cuantil 90% del valor terminal al concluir el horizonte seleccionado.",
        )

    st_m = simulation.stopping_time
    st.markdown("#### Probabilidad de Cruce de Umbrales (Tiempos de Paro)")

    col_g, col_l, col_race = st.columns(3)
    with col_g:
        st.metric(
            label=f"Alcanzar meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f})",
            value=f"{st_m.prob_hit_gain_anytime * 100:.1f}%",
            help="Proporción de trayectorias que alcanzan o superan la meta en algún punto del horizonte.",
        )
    with col_l:
        st.metric(
            label=f"Tocar límite ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f})",
            value=f"{st_m.prob_hit_loss_anytime * 100:.1f}%",
            help="Proporción de trayectorias que tocan o perforan el límite de pérdida durante el horizonte.",
        )
    with col_race:
        st.metric(
            label="Alcanzar meta antes que límite",
            value=f"{st_m.prob_gain_before_loss * 100:.1f}%",
            help="Probabilidad de primer cruce por la barrera superior antes de tocar la barrera inferior.",
        )
