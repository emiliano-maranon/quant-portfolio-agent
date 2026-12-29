"""
Vista de Mi Portafolio (`ui/views/portfolio.py`) — Valuación multi-divisa en vivo y gestión CSV/Excel (v0.2).

Responsabilidades:
    - Mantener la cartera aislada por sesión en `st.session_state["portfolio_positions"]`.
    - Permitir elegir la moneda base (`MXN`, `USD`, `COP`) y cargar una cartera de ejemplo en 1 clic.
    - Conservar exactamente 4 widgets `st.metric` (Hero `Total invertido` + 3 métricas secundarias).
    - Renderizar 2 gráficas Plotly adaptadas a Claro y Oscuro (`get_plotly_theme`):
      distribución porcentual en dona y ganancia/pérdida por activo en barras horizontales.
    - Mostrar la tabla temática `Detalle de tus activos` con envío directo a `Trading` y
      controles ordenados para alta/edición manual e importación/exportación CSV y Excel.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from data.market_data import MarketDataError, normalize_ticker
from data.portfolio_service import (
    SUPPORTED_CURRENCIES,
    PortfolioPosition,
    PortfolioValidationError,
    PortfolioValuationSnapshot,
    SupportedCurrency,
    build_position,
    clear_portfolio_quotes_cache,
    consolidate_positions,
    export_portfolio_csv,
    export_portfolio_excel,
    generate_portfolio_template_excel,
    get_sample_portfolio,
    import_portfolio_file,
    infer_default_currency_for_ticker,
    remove_position_by_ticker,
    upsert_position,
    valuate_portfolio,
)
from ui.styles import (
    get_active_theme_mode,
    get_plotly_theme,
    render_themed_table,
    render_view_header,
)

_HOLDINGS_TABLE_COLUMNS: list[str] = [
    "Ticker",
    "Títulos",
    "Precio promedio",
    "Precio actual",
    "Valor hoy",
    "Peso (%)",
    "Ganancia o pérdida",
]

_DONUT_PALETTE_LIGHT: list[str] = [
    "#2F36D8",
    "#0EA5E9",
    "#16A34A",
    "#7C3AED",
    "#D97706",
    "#0D9488",
    "#E11D48",
    "#4F46E5",
]

_DONUT_PALETTE_DARK: list[str] = [
    "#6366F1",
    "#38BDF8",
    "#3FB950",
    "#A78BFA",
    "#E3B341",
    "#2DD4BF",
    "#FB7185",
    "#818CF8",
]


def _ensure_portfolio_session_state() -> tuple[list[PortfolioPosition], SupportedCurrency]:
    """Garantiza estado aislado y tipado por sesión de usuario."""
    raw_positions = st.session_state.get("portfolio_positions")
    if not isinstance(raw_positions, list):
        positions: list[PortfolioPosition] = []
        st.session_state["portfolio_positions"] = positions
    else:
        positions = list(raw_positions)
        st.session_state["portfolio_positions"] = positions

    raw_ccy = str(st.session_state.get("portfolio_base_currency", "MXN")).strip().upper()
    base_ccy: SupportedCurrency = raw_ccy if raw_ccy in SUPPORTED_CURRENCIES else "MXN"  # type: ignore[assignment]
    st.session_state["portfolio_base_currency"] = base_ccy
    return positions, base_ccy


def _format_shares(shares: float) -> str:
    """Formatea títulos mostrando enteros limpios o hasta 4 decimales significativos."""
    if abs(shares - round(shares)) < 1e-6:
        return f"{int(round(shares)):,}"
    return f"{shares:,.4f}".rstrip("0").rstrip(".")


def _format_signed_money(amount: float, currency: str) -> str:
    """Formatea un monto con signo explícito (`+$1,200.00 MXN`, `-$350.00 MXN` o `$0.00 MXN`)."""
    if amount > 0.005:
        return f"+${amount:,.2f} {currency}"
    if amount < -0.005:
        return f"-${abs(amount):,.2f} {currency}"
    return f"$0.00 {currency}"


def _format_pnl_pill_text(pnl_money: float, pnl_pct: float, currency: str) -> str:
    """Construye la etiqueta combinada de ganancia/pérdida compatible con `format_delta_pill_html`."""
    if pnl_money > 0.005:
        return f"+${pnl_money:,.2f} {currency} ({pnl_pct * 100.0:+.2f}%)"
    if pnl_money < -0.005:
        return f"-${abs(pnl_money):,.2f} {currency} ({pnl_pct * 100.0:+.2f}%)"
    return f"$0.00 {currency} (0.00%)"


def build_portfolio_allocation_figure(
    valuation: PortfolioValuationSnapshot,
    theme_mode: str | None = None,
) -> go.Figure:
    """Construye la gráfica de dona `Distribución de tu cartera (%)` adaptada a Claro/Oscuro."""
    pt = get_plotly_theme(theme_mode if theme_mode is not None else get_active_theme_mode())
    palette = _DONUT_PALETTE_DARK if pt["mode"] == "dark" else _DONUT_PALETTE_LIGHT
    ordered = sorted(valuation.positions, key=lambda p: p.market_value_base, reverse=True)

    labels = [vp.ticker for vp in ordered]
    values = [vp.market_value_base for vp in ordered]
    custom_rows = [[vp.name, vp.weight_pct] for vp in ordered]
    colors = [palette[idx % len(palette)] for idx in range(len(ordered))]

    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.60,
                sort=False,
                direction="clockwise",
                customdata=custom_rows,
                marker=dict(
                    colors=colors,
                    line=dict(color=pt["hover_bg"], width=2),
                ),
                textinfo="label+percent",
                textposition="inside",
                insidetextorientation="horizontal",
                textfont=dict(size=12, color="#FFFFFF"),
                hovertemplate=(
                    "<b>%{label}</b> — %{customdata[0]}<br>"
                    f"Valor hoy: $%{{value:,.2f}} {valuation.base_currency}<br>"
                    "Participación: %{customdata[1]:.2f}%<extra></extra>"
                ),
            )
        ]
    )

    center_label = (
        f"<b>{valuation.asset_count}</b><br>"
        f"<span style='font-size:11px'>{ 'activo' if valuation.asset_count == 1 else 'activos' } ({valuation.base_currency})</span>"
    )
    fig.update_layout(
        template=pt["template"],
        paper_bgcolor=pt["paper_bgcolor"],
        plot_bgcolor=pt["plot_bgcolor"],
        font=dict(color=pt["text"]),
        height=350,
        margin=dict(l=12, r=12, t=18, b=48),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.04,
            xanchor="center",
            x=0.5,
            font=dict(size=11, color=pt["axis_tick"]),
        ),
        hoverlabel=dict(
            bgcolor=pt["hover_bg"],
            bordercolor=pt["hover_border"],
            font=dict(color=pt["text"]),
        ),
        annotations=[
            dict(
                text=center_label,
                x=0.5,
                y=0.5,
                font=dict(size=16, color=pt["text"]),
                showarrow=False,
            )
        ],
    )
    return fig


def build_portfolio_pnl_bars_figure(
    valuation: PortfolioValuationSnapshot,
    theme_mode: str | None = None,
) -> go.Figure:
    """Construye la gráfica de barras horizontales `Ganancia o pérdida por activo` en Claro/Oscuro."""
    pt = get_plotly_theme(theme_mode if theme_mode is not None else get_active_theme_mode())
    ordered = sorted(valuation.positions, key=lambda p: p.pnl_money_base)

    tickers = [vp.ticker for vp in ordered]
    pnl_vals = [vp.pnl_money_base for vp in ordered]
    bar_colors = [pt["positive"] if val >= 0.0 else pt["negative"] for val in pnl_vals]
    bar_labels = [f"{vp.pnl_pct * 100.0:+.2f}%" for vp in ordered]
    custom_rows = [
        [vp.name, vp.pnl_pct * 100.0, vp.market_value_base, vp.cost_basis_base]
        for vp in ordered
    ]

    max_abs = max((abs(v) for v in pnl_vals), default=1.0)
    pad = max(max_abs * 0.34, 1.0)
    min_x = min(0.0, min(pnl_vals, default=0.0)) - pad
    max_x = max(0.0, max(pnl_vals, default=0.0)) + pad

    fig = go.Figure(
        data=[
            go.Bar(
                x=pnl_vals,
                y=tickers,
                orientation="h",
                marker=dict(color=bar_colors, cornerradius=6),
                text=bar_labels,
                textposition="outside",
                cliponaxis=False,
                textfont=dict(size=11, color=pt["text_secondary"]),
                customdata=custom_rows,
                hovertemplate=(
                    "<b>%{y}</b> — %{customdata[0]}<br>"
                    f"Ganancia/pérdida: $%{{x:+,.2f}} {valuation.base_currency} (%{{customdata[1]:+.2f}}%)<br>"
                    f"Valor hoy: $%{{customdata[2]:,.2f}} {valuation.base_currency}<br>"
                    f"Aportado: $%{{customdata[3]:,.2f}} {valuation.base_currency}<extra></extra>"
                ),
            )
        ]
    )

    fig.add_vline(
        x=0.0,
        line_width=1.4,
        line_color=pt["zero_line"],
    )

    fig.update_layout(
        template=pt["template"],
        paper_bgcolor=pt["paper_bgcolor"],
        plot_bgcolor=pt["plot_bgcolor"],
        font=dict(color=pt["text"]),
        height=350,
        margin=dict(l=12, r=24, t=18, b=42),
        showlegend=False,
        hoverlabel=dict(
            bgcolor=pt["hover_bg"],
            bordercolor=pt["hover_border"],
            font=dict(color=pt["text"]),
        ),
        xaxis=dict(
            title=dict(
                text=f"Resultado acumulado ({valuation.base_currency})",
                font=dict(color=pt["axis_title"], size=12),
            ),
            range=[min_x, max_x],
            tickprefix="$",
            tickformat=",.0f",
            gridcolor=pt["grid"],
            zeroline=False,
            color=pt["axis_tick"],
            tickfont=dict(color=pt["axis_tick"], size=11),
        ),
        yaxis=dict(
            title=dict(text=""),
            showgrid=False,
            color=pt["axis_tick"],
            tickfont=dict(color=pt["text"], size=12),
        ),
    )
    return fig


def _dispatch_to_trading(ticker: str) -> None:
    """Normaliza el símbolo seleccionado y navega directo a la vista `Trading`."""
    clean = normalize_ticker(ticker)
    st.session_state["selected_ticker"] = clean
    st.switch_page("ui/views/analyzer.py")


def _on_add_ticker_change() -> None:
    """Sugiere automáticamente la divisa natural cuando el usuario escribe un ticker (ej. `.MX`)."""
    raw = str(st.session_state.get("portfolio_add_ticker", "")).strip()
    if raw:
        st.session_state["portfolio_add_currency"] = infer_default_currency_for_ticker(raw)


def _queue_portfolio_toast(message: str, icon: str = ":material/check_circle:") -> None:
    """Encola un aviso transitorio (`st.toast`) para mostrarse tras el siguiente `st.rerun()`."""
    st.session_state["_portfolio_toast_payload"] = (message, icon)


def _flush_pending_portfolio_toast() -> None:
    """Muestra y limpia cualquier confirmación transitoria pendiente en Mi Portafolio."""
    pending = st.session_state.pop("_portfolio_toast_payload", None)
    if isinstance(pending, tuple) and len(pending) == 2:
        msg, icon = pending
        st.toast(str(msg), icon=str(icon))


def render_portfolio_view() -> None:
    """Renderiza la vista `Mi Portafolio` conectada a `data/portfolio_service.py`."""
    _flush_pending_portfolio_toast()
    positions, persisted_base_ccy = _ensure_portfolio_session_state()
    active_ticker = str(st.session_state.get("selected_ticker", "VOO")).strip().upper() or "VOO"

    if (
        "portfolio_base_ccy_control" not in st.session_state
        or st.session_state["portfolio_base_ccy_control"] not in SUPPORTED_CURRENCIES
    ):
        st.session_state["portfolio_base_ccy_control"] = persisted_base_ccy

    # 1. Cabecera limpia con selector de Moneda base (MXN, USD, COP) y refresco de caché
    hdr_col, ccy_col, ref_col = st.columns([3.0, 1.35, 0.95], vertical_alignment="center")
    with hdr_col:
        render_view_header(
            title="Mi Portafolio",
            subtitle="Consulta cuánto tienes invertido, tus aportes y el desempeño en vivo de tu cartera.",
        )
    with ccy_col:
        st.caption("Moneda base")
        selected_ccy_raw = st.segmented_control(
            "Moneda base",
            options=list(SUPPORTED_CURRENCIES),
            selection_mode="single",
            key="portfolio_base_ccy_control",
            label_visibility="collapsed",
        )
        base_currency: SupportedCurrency = (
            selected_ccy_raw  # type: ignore[assignment]
            if selected_ccy_raw in SUPPORTED_CURRENCIES
            else persisted_base_ccy
        )
        st.session_state["portfolio_base_currency"] = base_currency
    with ref_col:
        st.caption("Cotizaciones")
        if st.button(
            "Actualizar",
            icon=":material/refresh:",
            type="secondary",
            use_container_width=True,
            key="portfolio_refresh_btn",
            help="Limpia la caché de 5 minutos y consulta precios y tipos de cambio recientes.",
        ):
            clear_portfolio_quotes_cache()
            _queue_portfolio_toast("Cotizaciones de tu cartera actualizadas.", ":material/refresh:")
            st.rerun()

    # Valuación en vivo (si la cartera está vacía retorna instantáneamente sin llamar a red)
    if positions:
        with st.spinner("Valuando posiciones y tipos de cambio..."):
            valuation = valuate_portfolio(positions, base_currency=base_currency)
    else:
        valuation = valuate_portfolio(positions, base_currency=base_currency)

    # Barra lateral rápida hacia Trading
    with st.sidebar:
        st.markdown("#### Ir a Trading")
        target_ticker = st.text_input(
            "Buscar símbolo",
            value=active_ticker,
            placeholder="Ej. VOO, BRK-B, MSFT",
            key="portfolio_quick_ticker",
        )
        if st.button(
            "Abrir en Trading",
            icon=":material/query_stats:",
            type="primary",
            use_container_width=True,
            key="portfolio_to_analyzer_btn",
        ):
            try:
                _dispatch_to_trading(target_ticker)
            except MarketDataError as err:
                st.warning(str(err), icon=":material/warning:")
        st.divider()
        st.caption(
            f"Moneda base activa: `{base_currency}` • Cartera privada en tu sesión actual."
        )

    # Tarjeta de bienvenida amigable cuando la cartera está vacía
    if not positions:
        welcome_col, cta_col = st.columns([3.2, 1.3], vertical_alignment="center")
        with welcome_col:
            welcome_html = (
                '<div class="qpa-card" style="margin-bottom:0.65rem;">'
                '<span class="qpa-pill-tag">Sesión privada • Multi-divisa</span>'
                '<div style="font-size:1.05rem; font-weight:700; color:var(--qpa-text); margin-bottom:0.3rem;">'
                "Consulta tu cartera con precios de mercado actualizados o prueba con un portafolio de muestra"
                "</div>"
                '<div style="font-size:0.9rem; color:var(--qpa-text-secondary); line-height:1.5;">'
                "Registra tus ETFs, acciones o FIBRAs abajo, sube tu archivo CSV/Excel o carga una cartera "
                "diversificada de ejemplo con un clic para ver las gráficas y métricas vivas al instante."
                "</div>"
                "</div>"
            )
            st.markdown(welcome_html, unsafe_allow_html=True)
        with cta_col:
            if st.button(
                "Cargar cartera de ejemplo",
                icon=":material/auto_awesome:",
                type="primary",
                use_container_width=True,
                key="portfolio_load_sample_btn",
            ):
                st.session_state["portfolio_positions"] = get_sample_portfolio()
                _queue_portfolio_toast("Cartera de ejemplo cargada.", ":material/auto_awesome:")
                st.rerun()

    # 2. Exactamente 4 widgets st.metric: Hero arriba + 3 secundarias debajo
    with st.container():
        st.markdown('<div class="qpa-hero-anchor"></div>', unsafe_allow_html=True)
        st.metric(
            label="Total invertido",
            value=f"${valuation.total_value_base:,.2f} {base_currency}",
            help=f"Valor actual estimado de toda tu cartera convertido a {base_currency}.",
        )

    is_flat_pnl = valuation.asset_count == 0 or abs(valuation.total_pnl_base) < 0.005
    total_pnl_value_str = (
        f"$0.00 {base_currency}"
        if is_flat_pnl
        else _format_signed_money(valuation.total_pnl_base, base_currency)
    )
    total_pnl_delta_str = "0.00%" if is_flat_pnl else f"{valuation.total_pnl_pct * 100.0:+.2f}%"

    with st.container():
        st.markdown('<div class="qpa-secondary-anchor"></div>', unsafe_allow_html=True)
        c1, c2, c3 = st.columns(3)
        c1.metric(
            label="Lo que aportaste",
            value=f"${valuation.total_cost_base:,.2f} {base_currency}",
            help=f"Costo base total de tus posiciones convertido a {base_currency}.",
        )
        c2.metric(
            label="Ganancia o pérdida",
            value=total_pnl_value_str,
            delta=total_pnl_delta_str,
            delta_color="off" if is_flat_pnl else "normal",
            help="Diferencia monetaria y porcentual entre el valor actual y lo que aportaste.",
        )
        c3.metric(
            label="Activos en tu cartera",
            value=str(valuation.asset_count),
            help="Cantidad de instrumentos distintos registrados actualmente en tu sesión.",
        )

    if valuation.used_fx_fallback:
        st.caption(
            ":material/currency_exchange: Algunos tipos de cambio en vivo no estuvieron disponibles temporalmente; "
            "se aplicó una tasa de referencia de respaldo para mantener la valuación operativa."
        )
    if valuation.has_price_fallbacks:
        joined_fb = ", ".join(valuation.fallback_tickers)
        st.caption(
            f":material/cloud_off: Sin cotización reciente para `{joined_fb}`; "
            "se utilizó su precio promedio de compra como valor de respaldo."
        )

    st.divider()

    # 3. Sección visual interactiva (2 columnas con Plotly dual Claro/Oscuro)
    if valuation.positions:
        theme_mode = get_active_theme_mode()
        chart_c1, chart_c2 = st.columns(2)
        with chart_c1:
            st.markdown(
                '<div class="qpa-section-label">Distribución de tu cartera (%)</div>',
                unsafe_allow_html=True,
            )
            donut_fig = build_portfolio_allocation_figure(valuation, theme_mode=theme_mode)
            st.plotly_chart(donut_fig, use_container_width=True, key="portfolio_donut_chart")
        with chart_c2:
            st.markdown(
                '<div class="qpa-section-label">Ganancia o pérdida por activo</div>',
                unsafe_allow_html=True,
            )
            bars_fig = build_portfolio_pnl_bars_figure(valuation, theme_mode=theme_mode)
            st.plotly_chart(bars_fig, use_container_width=True, key="portfolio_pnl_bars_chart")

        st.divider()

    # 4. Tabla temática Detalle de tus activos + selector rápido para Trading
    st.markdown('<div class="qpa-section-label">Detalle de tus activos</div>', unsafe_allow_html=True)
    ordered_holdings = sorted(
        valuation.positions,
        key=lambda item: item.market_value_base,
        reverse=True,
    )
    table_rows = [
        {
            "Ticker": vp.ticker,
            "Títulos": _format_shares(vp.shares),
            "Precio promedio": f"${vp.avg_cost_native:,.2f} {vp.currency}",
            "Precio actual": (
                f"${vp.current_price_native:,.2f} {vp.currency}"
                if (vp.is_live_price and vp.current_price_native is not None)
                else f"${vp.effective_price_native:,.2f} {vp.currency} (respaldo)"
            ),
            "Valor hoy": f"${vp.market_value_base:,.2f} {base_currency}",
            "Peso (%)": f"{vp.weight_pct:.2f}%",
            "Ganancia o pérdida": _format_pnl_pill_text(
                vp.pnl_money_base,
                vp.pnl_pct,
                base_currency,
            ),
        }
        for vp in ordered_holdings
    ]
    holdings_df = (
        pd.DataFrame(table_rows, columns=_HOLDINGS_TABLE_COLUMNS)
        if table_rows
        else pd.DataFrame(columns=_HOLDINGS_TABLE_COLUMNS)
    )
    render_themed_table(
        holdings_df,
        empty_message="Todavía no tienes activos registrados en tu cartera.",
        delta_columns=("Ganancia o pérdida",),
    )

    if ordered_holdings:
        holding_tickers = [vp.ticker for vp in ordered_holdings]
        default_idx = holding_tickers.index(active_ticker) if active_ticker in holding_tickers else 0
        disp_c1, disp_c2 = st.columns([2.7, 1.3], vertical_alignment="bottom")
        with disp_c1:
            chosen_holding = st.selectbox(
                "Simular riesgo de uno de tus activos en Trading",
                options=holding_tickers,
                index=default_idx,
                key="portfolio_holding_dispatch_select",
            )
        with disp_c2:
            if st.button(
                f"Abrir {chosen_holding} en Trading",
                icon=":material/query_stats:",
                type="primary",
                use_container_width=True,
                key="portfolio_holding_dispatch_btn",
            ):
                _dispatch_to_trading(chosen_holding)

    st.divider()

    # 5. Gestión de cartera limpia en 2 desplegables ordenados
    st.markdown('<div class="qpa-section-label">Administrar tu cartera</div>', unsafe_allow_html=True)

    with st.expander(
        "Agregar, editar o eliminar posiciones",
        expanded=False,
        icon=":material/edit_note:",
    ):
        st.markdown("**Registrar compra manual**")
        st.caption(
            "Si registras un símbolo que ya existe con la misma divisa, tus títulos se suman y se recalcula el precio promedio ponderado."
        )
        f_c1, f_c2, f_c3, f_c4 = st.columns([1.5, 1.1, 1.2, 1.0])
        with f_c1:
            add_ticker_raw = st.text_input(
                "Ticker",
                value="",
                placeholder="Ej. VOO, NVDA, FUNO11.MX",
                key="portfolio_add_ticker",
                on_change=_on_add_ticker_change,
            )
        with f_c2:
            add_shares_val = st.number_input(
                "Títulos",
                min_value=0.0001,
                max_value=100_000_000.0,
                value=1.0,
                step=1.0,
                format="%.4f",
                key="portfolio_add_shares",
            )
        with f_c3:
            add_cost_val = st.number_input(
                "Precio promedio",
                min_value=0.01,
                max_value=100_000_000.0,
                value=100.0,
                step=10.0,
                format="%.2f",
                key="portfolio_add_avg_cost",
            )
        with f_c4:
            if "portfolio_add_currency" not in st.session_state:
                st.session_state["portfolio_add_currency"] = "USD"
            add_ccy_val = st.selectbox(
                "Divisa",
                options=["USD", "MXN", "COP"],
                key="portfolio_add_currency",
            )

        btn_add_col, btn_sample_col, btn_clear_col = st.columns([1.5, 1.4, 1.2])
        with btn_add_col:
            if st.button(
                "Agregar posición",
                icon=":material/add_circle:",
                type="primary",
                use_container_width=True,
                key="portfolio_add_btn",
            ):
                try:
                    new_pos = build_position(
                        ticker=add_ticker_raw,
                        shares=add_shares_val,
                        avg_cost=add_cost_val,
                        currency=add_ccy_val,
                    )
                    st.session_state["portfolio_positions"] = upsert_position(
                        positions,
                        new_pos,
                        mode="accumulate",
                    )
                    _queue_portfolio_toast(
                        f"Posición {new_pos.ticker} agregada a tu cartera.",
                        ":material/check_circle:",
                    )
                    st.rerun()
                except PortfolioValidationError as err:
                    st.warning(str(err), icon=":material/warning:")
        with btn_sample_col:
            if st.button(
                "Cargar ejemplo",
                icon=":material/auto_awesome:",
                type="secondary",
                use_container_width=True,
                key="portfolio_expander_sample_btn",
            ):
                st.session_state["portfolio_positions"] = get_sample_portfolio()
                _queue_portfolio_toast("Cartera de ejemplo cargada.", ":material/auto_awesome:")
                st.rerun()
        with btn_clear_col:
            if st.button(
                "Limpiar cartera",
                icon=":material/delete_sweep:",
                type="secondary",
                use_container_width=True,
                disabled=not bool(positions),
                key="portfolio_clear_btn",
            ):
                st.session_state["portfolio_positions"] = []
                _queue_portfolio_toast("Cartera vaciada.", ":material/delete_sweep:")
                st.rerun()

        if positions:
            st.divider()
            st.markdown("**Editar o eliminar un activo existente**")
            pos_by_ticker = {p.ticker: p for p in consolidate_positions(positions)}
            existing_tickers = list(pos_by_ticker.keys())
            selected_edit_ticker = st.selectbox(
                "Activo a modificar",
                options=existing_tickers,
                key="portfolio_edit_ticker_select",
            )
            current_pos = pos_by_ticker[selected_edit_ticker]

            ed_c1, ed_c2, ed_c3 = st.columns(3)
            with ed_c1:
                edit_shares = st.number_input(
                    "Nuevos títulos",
                    min_value=0.0001,
                    max_value=100_000_000.0,
                    value=float(current_pos.shares),
                    step=1.0,
                    format="%.4f",
                    key=f"portfolio_edit_shares_{selected_edit_ticker}",
                )
            with ed_c2:
                edit_cost = st.number_input(
                    "Nuevo precio promedio",
                    min_value=0.01,
                    max_value=100_000_000.0,
                    value=float(current_pos.avg_cost),
                    step=10.0,
                    format="%.2f",
                    key=f"portfolio_edit_cost_{selected_edit_ticker}",
                )
            with ed_c3:
                ccy_opts = ["USD", "MXN", "COP"]
                edit_ccy = st.selectbox(
                    "Divisa del activo",
                    options=ccy_opts,
                    index=ccy_opts.index(current_pos.currency),
                    key=f"portfolio_edit_ccy_{selected_edit_ticker}",
                )

            up_col, rm_col = st.columns(2)
            with up_col:
                if st.button(
                    f"Guardar cambios en {selected_edit_ticker}",
                    icon=":material/save:",
                    type="secondary",
                    use_container_width=True,
                    key="portfolio_update_btn",
                ):
                    try:
                        replacement = build_position(
                            ticker=selected_edit_ticker,
                            shares=edit_shares,
                            avg_cost=edit_cost,
                            currency=edit_ccy,
                        )
                        st.session_state["portfolio_positions"] = upsert_position(
                            positions,
                            replacement,
                            mode="replace",
                        )
                        _queue_portfolio_toast(
                            f"Cambios guardados en {selected_edit_ticker}.",
                            ":material/save:",
                        )
                        st.rerun()
                    except PortfolioValidationError as err:
                        st.warning(str(err), icon=":material/warning:")
            with rm_col:
                if st.button(
                    f"Eliminar {selected_edit_ticker}",
                    icon=":material/delete:",
                    type="secondary",
                    use_container_width=True,
                    key="portfolio_remove_btn",
                ):
                    st.session_state["portfolio_positions"] = remove_position_by_ticker(
                        positions,
                        selected_edit_ticker,
                    )
                    _queue_portfolio_toast(
                        f"{selected_edit_ticker} eliminado de tu cartera.",
                        ":material/delete:",
                    )
                    st.rerun()

    with st.expander(
        "Importar o descargar respaldo (CSV y Excel)",
        expanded=False,
        icon=":material/upload_file:",
    ):
        st.caption(
            "Columnas requeridas: `ticker`, `shares` (títulos), `avg_cost` (precio promedio) y `currency` (`USD`, `MXN` o `COP`)."
        )
        uploaded_file = st.file_uploader(
            "Subir cartera desde CSV o Excel (.xlsx)",
            type=["csv", "xlsx"],
            key="portfolio_file_uploader",
        )
        imp_mode_col, imp_btn_col = st.columns([2.2, 1.3], vertical_alignment="bottom")
        with imp_mode_col:
            import_mode_label = st.selectbox(
                "Modo de importación",
                options=["Reemplazar cartera actual", "Sumar a posiciones actuales"],
                key="portfolio_import_mode",
            )
        with imp_btn_col:
            if st.button(
                "Importar archivo",
                icon=":material/file_open:",
                type="primary",
                use_container_width=True,
                disabled=uploaded_file is None,
                key="portfolio_import_apply_btn",
            ):
                if uploaded_file is not None:
                    try:
                        imported_positions = import_portfolio_file(
                            uploaded_file.name,
                            uploaded_file.getvalue(),
                        )
                        if import_mode_label == "Sumar a posiciones actuales":
                            merged = consolidate_positions([*positions, *imported_positions])
                        else:
                            merged = imported_positions
                        st.session_state["portfolio_positions"] = merged
                        _queue_portfolio_toast(
                            f"Se importaron {len(imported_positions)} posiciones.",
                            ":material/file_open:",
                        )
                        st.rerun()
                    except PortfolioValidationError as err:
                        st.error(str(err), icon=":material/error:")

        st.divider()
        st.markdown("**Descargar respaldo o plantilla**")
        csv_bytes = export_portfolio_csv(positions)
        xlsx_bytes = export_portfolio_excel(positions, valuation=valuation if positions else None)
        template_bytes = generate_portfolio_template_excel()

        dl_c1, dl_c2, dl_c3 = st.columns(3)
        with dl_c1:
            st.download_button(
                label="Respaldo CSV",
                icon=":material/download:",
                data=csv_bytes,
                file_name="mi_portafolio.csv",
                mime="text/csv",
                use_container_width=True,
                key="portfolio_dl_csv_btn",
            )
        with dl_c2:
            st.download_button(
                label="Respaldo Excel",
                icon=":material/table_view:",
                data=xlsx_bytes,
                file_name="mi_portafolio.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                key="portfolio_dl_xlsx_btn",
            )
        with dl_c3:
            st.download_button(
                label="Plantilla vacía",
                icon=":material/description:",
                data=template_bytes,
                file_name="plantilla_portafolio.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                key="portfolio_dl_template_btn",
            )


from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

if get_script_run_ctx(suppress_warning=True) is not None:
    render_portfolio_view()
