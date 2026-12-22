"""
Capa 2 de Revelación Progresiva: Proyección de escenarios y metas (`ui/projection_view.py`).

Regla arquitectónica:
    100% presentacional. Construye el abanico interactivo en Plotly adaptado al tema activo
    y resume las probabilidades de alcanzar la meta o tocar el límite sin cálculos financieros.
"""

from __future__ import annotations

import plotly.graph_objects as go
import streamlit as st

from engine.simulation import SimulationReport
from ui.styles import get_active_theme_mode, get_plotly_theme


def _build_fan_chart_figure(
    simulation: SimulationReport,
    currency: str,
    theme_mode: str | None = None,
) -> go.Figure:
    """Construye la gráfica de abanico P10 / P25 / P50 / P75 / P90 adaptada al tema activo."""
    pt = get_plotly_theme(theme_mode if theme_mode is not None else get_active_theme_mode())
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
            line=dict(color=pt["accent_line_outer"], width=1, dash="dot"),
            fill="tonexty",
            fillcolor=pt["accent_band_outer"],
            name="Rango amplio (P10 – P90)",
            hovertemplate="Día %{x}<br>Pesimista (P10): $%{y:,.2f} " + currency + "<extra></extra>",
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
            fillcolor=pt["accent_band_inner"],
            name="Rango central (P25 – P75)",
            hoverinfo="skip",
        )
    )

    # Curva P90 para lectura de tooltip
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p90_money,
            mode="lines",
            line=dict(color=pt["accent_line_p90"], width=1, dash="dot"),
            name="Optimista (P90)",
            hovertemplate="Día %{x}<br>Optimista (P90): $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Mediana P50
    fig.add_trace(
        go.Scatter(
            x=days,
            y=fan.p50_money,
            mode="lines",
            line=dict(color=pt["accent"], width=2.5),
            name="Escenario esperado (P50)",
            hovertemplate="Día %{x}<br>Esperado (P50): $%{y:,.2f} " + currency + "<extra></extra>",
        )
    )

    # Líneas horizontales: Capital inicial, Meta y Límite
    fig.add_hline(
        y=simulation.investment_amount,
        line_dash="solid",
        line_width=1.1,
        line_color=pt["init_line"],
        annotation_text=f"Tu inversión inicial (${simulation.investment_amount:,.0f})",
        annotation_position="bottom left",
        annotation_yshift=-14,
        annotation_font=dict(size=11, color=pt["text_secondary"]),
    )
    fig.add_hline(
        y=st_m.target_gain_money,
        line_dash="dash",
        line_width=1.5,
        line_color=pt["positive"],
        annotation_text=f"Meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f})",
        annotation_position="top right",
        annotation_font=dict(size=11, color=pt["positive_text"]),
    )
    fig.add_hline(
        y=st_m.stop_loss_money,
        line_dash="dash",
        line_width=1.5,
        line_color=pt["negative"],
        annotation_text=f"Límite ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f})",
        annotation_position="bottom right",
        annotation_font=dict(size=11, color=pt["negative_text"]),
    )

    fig.update_layout(
        template=pt["template"],
        paper_bgcolor=pt["paper_bgcolor"],
        plot_bgcolor=pt["plot_bgcolor"],
        font=dict(color=pt["text"]),
        height=430,
        margin=dict(l=16, r=16, t=20, b=84),
        hovermode="x unified",
        hoverlabel=dict(
            bgcolor=pt["hover_bg"],
            bordercolor=pt["hover_border"],
            font=dict(color=pt["text"]),
        ),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.20,
            xanchor="left",
            x=0,
            font=dict(size=11, color=pt["axis_tick"]),
        ),
        xaxis=dict(
            title=dict(text="Plazo simulado (días hábiles)", font=dict(color=pt["axis_title"], size=12)),
            showgrid=False,
            zeroline=False,
            color=pt["axis_tick"],
            tickfont=dict(color=pt["axis_tick"], size=11),
            title_font=dict(color=pt["axis_title"], size=12),
        ),
        yaxis=dict(
            title=dict(text=f"Valor estimado ({currency})", font=dict(color=pt["axis_title"], size=12)),
            tickprefix="$",
            tickformat=",.0f",
            gridcolor=pt["grid"],
            color=pt["axis_tick"],
            tickfont=dict(color=pt["axis_tick"], size=11),
            title_font=dict(color=pt["axis_title"], size=12),
        ),
    )
    return fig


def render_projection_view(
    simulation: SimulationReport,
    currency: str,
    horizon_label_es: str | None = None,
) -> None:
    """Renderiza la Capa 2: escenarios posibles y probabilidad de alcanzar la meta."""
    st.markdown("### Escenarios posibles para tu inversión")
    if horizon_label_es and "día" not in horizon_label_es.lower():
        horizon_phrase = f"un plazo de **{horizon_label_es}** (**{simulation.horizon_days:,} días hábiles**)"
    else:
        horizon_phrase = f"**{simulation.horizon_days:,} días hábiles**"
    st.caption(
        f"Simulamos **{simulation.n_simulations:,} caminos posibles** a {horizon_phrase} "
        f"comenzando con **${simulation.investment_amount:,.2f} {currency}**."
    )

    fig = _build_fan_chart_figure(simulation, currency, get_active_theme_mode())
    st.plotly_chart(fig, use_container_width=True)

    p10_end = float(simulation.fan_chart.p10_money[-1])
    p50_end = float(simulation.fan_chart.p50_money[-1])
    p90_end = float(simulation.fan_chart.p90_money[-1])
    init_amt = simulation.investment_amount

    c_p10, c_p50, c_p90 = st.columns(3)
    with c_p10:
        diff_10 = p10_end - init_amt
        st.metric(
            label="Escenario pesimista",
            value=f"${p10_end:,.2f} {currency}",
            delta=f"{diff_10:+,.2f} {currency}",
            help="Si el periodo es difícil, 9 de cada 10 escenarios terminan por arriba de este monto (P10).",
        )
    with c_p50:
        diff_50 = p50_end - init_amt
        st.metric(
            label="Escenario esperado",
            value=f"${p50_end:,.2f} {currency}",
            delta=f"{diff_50:+,.2f} {currency}",
            help="Resultado intermedio al final del plazo: la mitad de los escenarios queda arriba y la otra mitad abajo (P50).",
        )
    with c_p90:
        diff_90 = p90_end - init_amt
        st.metric(
            label="Escenario optimista",
            value=f"${p90_end:,.2f} {currency}",
            delta=f"{diff_90:+,.2f} {currency}",
            help="Si el mercado tiene un muy buen periodo, 1 de cada 10 escenarios supera este monto (P90).",
        )

    st_m = simulation.stopping_time
    st.markdown("#### Qué tan probable es alcanzar tu meta")

    col_g, col_l, col_race = st.columns(3)
    with col_g:
        st.metric(
            label=f"Alcanzar tu meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f})",
            value=f"{st_m.prob_hit_gain_anytime * 100:.1f}%",
            help="Porcentaje de escenarios que alcanzan o superan tu meta en algún momento del plazo.",
        )
    with col_l:
        st.metric(
            label=f"Tocar tu límite de pérdida ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f})",
            value=f"{st_m.prob_hit_loss_anytime * 100:.1f}%",
            help="Porcentaje de escenarios que caen hasta tu límite de pérdida en algún punto del plazo.",
        )
    with col_race:
        st.metric(
            label="Alcanzar tu meta antes que tu límite",
            value=f"{st_m.prob_gain_before_loss * 100:.1f}%",
            help="Probabilidad de llegar primero a tu meta de ganancia antes de tocar tu límite de pérdida.",
        )
