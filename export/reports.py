"""
Generadores de reportes ejecutivos en Excel (.xlsx) y PDF (.pdf) 100% en memoria.

Reglas arquitectónicas:
    - Completamente desacoplado de Streamlit (`import streamlit` prohibido aquí).
    - Opera exclusivamente en memoria mediante `io.BytesIO` y retorna `bytes`,
      sin escribir archivos temporales en disco.
    - Sin dependencias de sistema nativas (`openpyxl` + `fpdf2` en Python puro),
      garantizando despliegue limpio en Windows, macOS, Linux y Streamlit Community Cloud.
"""

from __future__ import annotations

from datetime import date
import io
import re
from typing import Literal

from fpdf import FPDF
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from data.market_data import AssetMarketData
from engine.risk import RiskReport, TailRiskMetric
from engine.simulation import SimulationReport
from engine.verdict import TrafficLight, VerdictReport

ExportExtension = Literal["pdf", "xlsx"]

_EDUCATIONAL_DISCLAIMER_ES = (
    "Aviso legal: Este reporte tiene fines estrictamente educativos y cuantitativos. "
    "No constituye asesoría financiera personalizada ni recomendación de compra o venta. "
    "El desempeño histórico no garantiza resultados futuros."
)

# =============================================================================
# Utilidades compartidas
# =============================================================================


def build_report_filename(
    ticker: str,
    extension: ExportExtension,
    report_date: date | None = None,
) -> str:
    """Construye un nombre de archivo limpio y predecible, ej. `reporte_VOO_2026-12-17.pdf`."""
    effective_date = report_date or date.today()
    safe_ticker = re.sub(r"[^A-Za-z0-9\-_]", "_", ticker.strip().upper())
    return f"reporte_{safe_ticker}_{effective_date.isoformat()}.{extension}"


def _pdf_safe_text(text: str) -> str:
    """
    Preserva todos los acentos y signos del español (ISO-8859-1 / Latin-1) mientras
    transcribe símbolos Unicode fuera de fuentes PDF estándar (`ν`, `≤`, `→`, `—`, `•`)
    para evitar errores de codificación sin depender de fuentes del sistema operativo.
    """
    replacements = {
        "ν": "nu",
        "μ": "mu",
        "σ": "sigma",
        "α": "alpha",
        "≤": "<=",
        "≥": ">=",
        "→": "->",
        "—": "-",
        "–": "-",
        "•": "-",
        "★": "*",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "…": "...",
    }
    cleaned = text
    for src, dst in replacements.items():
        cleaned = cleaned.replace(src, dst)
    return cleaned.encode("latin-1", errors="ignore").decode("latin-1")


def _method_label_es(method: str) -> str:
    mapping = {
        "normal": "Normal (Gaussiano)",
        "t_student": "t-Student (MLE)",
        "empirical": "Empírico (Histórico)",
        "block_bootstrap": "Bootstrap Empírico por Bloques",
        "gbm": "Movimiento Browniano Geométrico (MBG)",
    }
    return mapping.get(method, method)


# =============================================================================
# Generador de Excel (.xlsx) con openpyxl
# =============================================================================


def _auto_adjust_column_widths(ws, min_width: int = 12, max_width: int = 56) -> None:
    """Ajusta automáticamente el ancho de columnas según el contenido visible."""
    for col_cells in ws.columns:
        max_len = 0
        col_idx = col_cells[0].column
        for cell in col_cells:
            val = cell.value
            if val is None:
                continue
            text = str(val)
            # Evitamos que párrafos largos de explicación estiren toda una columna de métricas
            if len(text) > 75:
                continue
            max_len = max(max_len, len(text))
        adjusted = max(min_width, min(max_len + 4, max_width))
        ws.column_dimensions[get_column_letter(col_idx)].width = adjusted


def _style_header_row(ws, row_idx: int, col_start: int, col_end: int) -> None:
    """Aplica estilo corporativo oscuro con texto blanco en negrita a un encabezado."""
    fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    align = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_border = Border(
        bottom=Side(style="thin", color="334155"),
        top=Side(style="thin", color="0F172A"),
    )
    ws.row_dimensions[row_idx].height = 24
    for col in range(col_start, col_end + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = align
        cell.border = thin_border


def _style_section_banner(ws, row_idx: int, title: str, col_end: int) -> None:
    """Crea una banda de sección visualmente clara y sobria."""
    ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=col_end)
    cell = ws.cell(row=row_idx, column=1, value=title)
    cell.fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    cell.font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row_idx].height = 22


def generate_excel_report(
    asset: AssetMarketData,
    risk: RiskReport,
    simulation: SimulationReport,
    verdict: VerdictReport,
    report_date: date | None = None,
) -> bytes:
    """
    Genera un libro Excel (.xlsx) estilizado de 3 hojas en memoria:
      1. `Resumen`: ficha del activo, veredicto, pérdida monetaria, comparativa VaR/CVaR y momentos.
      2. `Proyeccion`: tiempos de paro y tabla día a día de cuantiles P10, P25, P50, P75 y P90.
      3. `Rendimientos`: últimas 252 sesiones con precio ajustado, rendimiento logarítmico y discreto.
    """
    effective_date = report_date or date.today()
    wb = Workbook()

    money_fmt = "$#,##0.00"
    pct_fmt = "0.00%"
    pct_3_fmt = "0.000%"
    int_fmt = "#,##0"
    num_fmt = "0.000"

    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    label_font = Font(name="Calibri", size=10, bold=True, color="1E293B")
    body_font = Font(name="Calibri", size=10, color="0F172A")
    subtle_border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
    )

    status_fills: dict[TrafficLight, tuple[str, str]] = {
        "GREEN": ("DCFCE7", "166534"),
        "YELLOW": ("FEF3C7", "92400E"),
        "RED": ("FEE2E2", "991B1B"),
    }

    # =========================================================================
    # HOJA 1: Resumen
    # =========================================================================
    ws_res = wb.active
    ws_res.title = "Resumen"
    ws_res.views.sheetView[0].showGridLines = True

    ws_res.merge_cells("A1:G1")
    title_cell = ws_res["A1"]
    title_cell.value = f"QUANT PORTFOLIO AGENT (v0.1 Alpha) — Reporte Ejecutivo: {asset.short_name} ({asset.ticker})"
    title_cell.fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    title_cell.font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws_res.row_dimensions[1].height = 30

    # Ficha del activo
    _style_section_banner(ws_res, 3, "1. Ficha del Activo y Parámetros de Análisis", 7)
    info_rows = [
        ("Ticker", asset.ticker, None, "Fecha del reporte", effective_date.isoformat(), None),
        ("Nombre del instrumento", asset.short_name, None, "Divisa", asset.currency, None),
        ("Último cierre ajustado", asset.last_price, money_fmt, "Monto analizado", risk.investment_amount, money_fmt),
        (
            "Ventana histórica",
            f"{asset.start_date.strftime('%Y-%m-%d')} a {asset.end_date.strftime('%Y-%m-%d')}",
            None,
            "Sesiones analizadas",
            asset.n_observations,
            int_fmt,
        ),
        (
            "Nivel de confianza VaR/CVaR",
            risk.confidence_level,
            pct_fmt,
            "Método primario activo",
            _method_label_es(risk.primary_metric.method),
            None,
        ),
    ]
    row = 4
    for k1, v1, f1, k2, v2, f2 in info_rows:
        c_k1 = ws_res.cell(row=row, column=1, value=k1)
        c_v1 = ws_res.cell(row=row, column=2, value=v1)
        c_k2 = ws_res.cell(row=row, column=4, value=k2)
        c_v2 = ws_res.cell(row=row, column=5, value=v2)
        c_k1.font = label_font
        c_k2.font = label_font
        c_v1.font = body_font
        c_v2.font = body_font
        if f1:
            c_v1.number_format = f1
        if f2:
            c_v2.number_format = f2
        for col in range(1, 8):
            ws_res.cell(row=row, column=col).border = subtle_border
        row += 1

    # Veredicto del semáforo e impacto monetario diario
    row += 1
    _style_section_banner(ws_res, row, "2. Veredicto del Semáforo e Impacto Diario en Dinero Real", 7)
    row += 1

    bg_hex, fg_hex = status_fills[verdict.status]
    ws_res.cell(row=row, column=1, value="Estado del Semáforo").font = label_font
    ws_res.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
    badge = ws_res.cell(row=row, column=2, value=f"[{verdict.status}] {verdict.status_label_es}")
    badge.fill = PatternFill(start_color=bg_hex, end_color=bg_hex, fill_type="solid")
    badge.font = Font(name="Calibri", size=11, bold=True, color=fg_hex)
    row += 1

    ws_res.cell(row=row, column=1, value="Diagnóstico ejecutivo").font = label_font
    ws_res.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
    diag_cell = ws_res.cell(row=row, column=2, value=f"{verdict.headline_es}. {verdict.plain_explanation_es}")
    diag_cell.font = body_font
    diag_cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws_res.row_dimensions[row].height = 36
    row += 1

    impact_rows = [
        ("Pérdida estimada en un mal día (VaR primario)", -verdict.bad_day_loss_money, -verdict.bad_day_loss_pct),
        ("Pérdida promedio en un día extremo (CVaR primario)", -verdict.extreme_day_loss_money, -verdict.extreme_day_loss_pct),
    ]
    for label, money_val, pct_val in impact_rows:
        ws_res.cell(row=row, column=1, value=label).font = label_font
        cm = ws_res.cell(row=row, column=2, value=money_val)
        cp = ws_res.cell(row=row, column=3, value=pct_val)
        cm.font = Font(name="Calibri", size=10, bold=True, color="B91C1C")
        cp.font = Font(name="Calibri", size=10, color="B91C1C")
        cm.number_format = money_fmt
        cp.number_format = pct_fmt
        row += 1

    if verdict.risk_alerts_es:
        ws_res.cell(row=row, column=1, value="Alertas de comportamiento").font = label_font
        ws_res.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
        al_cell = ws_res.cell(row=row, column=2, value=" | ".join(verdict.risk_alerts_es))
        al_cell.font = body_font
        al_cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws_res.row_dimensions[row].height = 30
        row += 1

    if risk.used_empirical_fallback and risk.fallback_reason_es:
        ws_res.cell(row=row, column=1, value="Guardrail MLE").font = label_font
        ws_res.merge_cells(start_row=row, start_column=2, end_row=row, end_column=7)
        fb_cell = ws_res.cell(row=row, column=2, value=risk.fallback_reason_es)
        fb_cell.font = Font(name="Calibri", size=10, italic=True, color="92400E")
        fb_cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws_res.row_dimensions[row].height = 28
        row += 1

    # Comparativa de métodos VaR / CVaR
    row += 1
    _style_section_banner(ws_res, row, "3. Comparativa de VaR y CVaR en Cola Izquierda (CVaR <= VaR)", 7)
    row += 1
    var_headers = [
        "Método",
        "VaR Log Diario",
        "CVaR Log Diario",
        "VaR Discreto (%)",
        "CVaR Discreto (%)",
        f"VaR Monetario ({asset.currency})",
        f"CVaR Monetario ({asset.currency})",
    ]
    for col_i, h in enumerate(var_headers, start=1):
        ws_res.cell(row=row, column=col_i, value=h)
    _style_header_row(ws_res, row, 1, 7)
    row += 1

    methods: list[tuple[str, TailRiskMetric]] = [
        ("Normal (Gaussiano)", risk.normal),
        ("t-Student (MLE)", risk.t_student),
        ("Empírico (Histórico)", risk.empirical),
    ]
    for idx, (m_label, m_obj) in enumerate(methods):
        tag = " ★" if m_obj.method == risk.primary_metric.method else ""
        vals = [
            f"{m_label}{tag}",
            m_obj.var_log_return,
            m_obj.cvar_log_return,
            m_obj.var_simple_return,
            m_obj.cvar_simple_return,
            m_obj.var_money_change,
            m_obj.cvar_money_change,
        ]
        fmts = [None, pct_3_fmt, pct_3_fmt, pct_fmt, pct_fmt, money_fmt, money_fmt]
        for col_i, (v, fmt) in enumerate(zip(vals, fmts), start=1):
            c = ws_res.cell(row=row, column=col_i, value=v)
            c.font = label_font if col_i == 1 else body_font
            if fmt:
                c.number_format = fmt
            if idx % 2 == 1:
                c.fill = zebra_fill
            c.border = subtle_border
        row += 1

    # Momentos estadísticos y parámetros MLE
    row += 1
    _style_section_banner(ws_res, row, "4. Momentos Estadísticos y Parámetros Estimados", 7)
    row += 1
    for col_i, h in enumerate(["Indicador Estadístico", "Valor", "Referencia / Interpretación"], start=1):
        ws_res.cell(row=row, column=col_i, value=h)
    ws_res.merge_cells(start_row=row, start_column=3, end_row=row, end_column=7)
    _style_header_row(ws_res, row, 1, 7)
    row += 1

    d = risk.descriptive
    nu_display = round(risk.t_fit.df, 4) if risk.t_fit.converged else "No convergió"
    moment_rows = [
        ("Rendimiento logarítmico medio diario", d.mean_daily_log, pct_3_fmt, "Media diaria observada"),
        ("Rendimiento logarítmico anualizado (μ)", d.annualized_return_log, pct_fmt, "Media diaria × 252 días hábiles"),
        ("Volatilidad diaria (σ diaria)", d.std_daily_log, pct_3_fmt, "Desviación estándar muestral (ddof=1)"),
        ("Volatilidad anualizada (σ anual)", d.annualized_volatility, pct_fmt, "Desv. estándar diaria × sqrt(252)"),
        ("Grados de libertad t-Student (ν MLE)", nu_display, num_fmt if isinstance(nu_display, float) else None, "Menor ν implica colas más pesadas (guardrail ≤ 2.1)"),
        ("Asimetría (Skewness)", d.skewness, num_fmt, "Valores < -0.5 indican sesgo de caídas bruscas"),
        ("Curtosis Total (Pearson)", d.total_kurtosis, num_fmt, "Referencia Normal = 3.00 (alerta de cola pesada > 5.00)"),
        ("Curtosis en Exceso (Fisher)", d.excess_kurtosis, num_fmt, "Curtosis Total - 3.00 (Normal = 0.00)"),
    ]
    for idx, (m_name, m_val, m_fmt, m_note) in enumerate(moment_rows):
        ws_res.merge_cells(start_row=row, start_column=3, end_row=row, end_column=7)
        c1 = ws_res.cell(row=row, column=1, value=m_name)
        c2 = ws_res.cell(row=row, column=2, value=m_val)
        c3 = ws_res.cell(row=row, column=3, value=m_note)
        c1.font = label_font
        c2.font = body_font
        c3.font = body_font
        if m_fmt:
            c2.number_format = m_fmt
        if idx % 2 == 1:
            for col_i in range(1, 8):
                ws_res.cell(row=row, column=col_i).fill = zebra_fill
        for col_i in range(1, 8):
            ws_res.cell(row=row, column=col_i).border = subtle_border
        row += 1

    row += 1
    ws_res.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
    disc_cell = ws_res.cell(row=row, column=1, value=f"{verdict.scope_disclaimer_es} | {_EDUCATIONAL_DISCLAIMER_ES}")
    disc_cell.font = Font(name="Calibri", size=9, italic=True, color="475569")
    disc_cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws_res.row_dimensions[row].height = 28

    _auto_adjust_column_widths(ws_res)
    ws_res.column_dimensions["A"].width = 42

    # =========================================================================
    # HOJA 2: Proyeccion
    # =========================================================================
    ws_proj = wb.create_sheet(title="Proyeccion")
    ws_proj.views.sheetView[0].showGridLines = True

    _style_section_banner(ws_proj, 1, "1. Probabilidades de Cruce de Umbrales (Tiempos de Paro)", 6)
    for col_i, h in enumerate(["Métrica de Proyección / Tiempo de Paro", "Valor", "Detalle"], start=1):
        ws_proj.cell(row=2, column=col_i, value=h)
    ws_proj.merge_cells("C2:F2")
    _style_header_row(ws_proj, 2, 1, 6)

    st_m = simulation.stopping_time
    block_note = (
        f"Bloque efectivo: {simulation.effective_block_size} días hábiles"
        if simulation.effective_block_size is not None
        else "Modelo paramétrico continuo (Itô)"
    )
    stop_rows = [
        ("Motor de simulación", _method_label_es(simulation.method), None, f"{simulation.n_simulations:,} trayectorias • {block_note}"),
        ("Horizonte proyectado (días hábiles)", simulation.horizon_days, int_fmt, f"Capital inicial: ${simulation.investment_amount:,.2f} {asset.currency}"),
        ("Meta de ganancia objetivo", st_m.target_gain_money, money_fmt, f"Equivalente a +{st_m.target_gain_pct * 100:.0f}% sobre capital inicial"),
        ("Límite de pérdida tolerable", st_m.stop_loss_money, money_fmt, f"Equivalente a {st_m.stop_loss_pct * 100:.0f}% sobre capital inicial"),
        ("Probabilidad de tocar la meta en algún punto", st_m.prob_hit_gain_anytime, pct_fmt, "P(tau_meta <= Horizonte)"),
        ("Probabilidad de tocar el límite en algún punto", st_m.prob_hit_loss_anytime, pct_fmt, "P(tau_limite <= Horizonte)"),
        ("Probabilidad de tocar meta ANTES que el límite", st_m.prob_gain_before_loss, pct_fmt, "Carrera de barreras competitivas"),
        ("Probabilidad de tocar límite ANTES que la meta", st_m.prob_loss_before_gain, pct_fmt, "Carrera de barreras competitivas"),
        (
            "Mediana de días hasta tocar meta",
            st_m.median_days_to_gain if st_m.median_days_to_gain is not None else "Sin cruces",
            int_fmt if st_m.median_days_to_gain is not None else None,
            "Condicionado a trayectorias que alcanzan la meta",
        ),
        (
            "Mediana de días hasta tocar límite",
            st_m.median_days_to_loss if st_m.median_days_to_loss is not None else "Sin cruces",
            int_fmt if st_m.median_days_to_loss is not None else None,
            "Condicionado a trayectorias que tocan el límite",
        ),
        ("Probabilidad de cerrar en positivo al día final", simulation.prob_positive_at_horizon, pct_fmt, "P(Riqueza_H > Capital_inicial)"),
    ]

    p_row = 3
    for idx, (lbl, val, fmt, detail) in enumerate(stop_rows):
        ws_proj.merge_cells(start_row=p_row, start_column=3, end_row=p_row, end_column=6)
        c1 = ws_proj.cell(row=p_row, column=1, value=lbl)
        c2 = ws_proj.cell(row=p_row, column=2, value=val)
        c3 = ws_proj.cell(row=p_row, column=3, value=detail)
        c1.font = label_font
        c2.font = body_font
        c3.font = body_font
        if fmt:
            c2.number_format = fmt
        if idx % 2 == 1:
            for col_i in range(1, 7):
                ws_proj.cell(row=p_row, column=col_i).fill = zebra_fill
        for col_i in range(1, 7):
            ws_proj.cell(row=p_row, column=col_i).border = subtle_border
        p_row += 1

    # Tabla día a día P10..P90
    p_row += 1
    _style_section_banner(
        ws_proj,
        p_row,
        f"2. Abanico de Escenarios Proyectados en Dinero Real ({asset.currency})",
        6,
    )
    p_row += 1
    fan_headers = [
        "Día Hábil",
        "P10 (Pesimista)",
        "P25",
        "P50 (Mediano)",
        "P75",
        "P90 (Optimista)",
    ]
    for col_i, h in enumerate(fan_headers, start=1):
        ws_proj.cell(row=p_row, column=col_i, value=h)
    _style_header_row(ws_proj, p_row, 1, 6)
    p_row += 1

    fan = simulation.fan_chart
    for i in range(len(fan.days)):
        row_vals = [
            int(fan.days[i]),
            float(fan.p10_money[i]),
            float(fan.p25_money[i]),
            float(fan.p50_money[i]),
            float(fan.p75_money[i]),
            float(fan.p90_money[i]),
        ]
        for col_i, val in enumerate(row_vals, start=1):
            c = ws_proj.cell(row=p_row, column=col_i, value=val)
            c.font = body_font
            c.number_format = int_fmt if col_i == 1 else money_fmt
            if i % 2 == 1:
                c.fill = zebra_fill
        p_row += 1

    _auto_adjust_column_widths(ws_proj)
    ws_proj.column_dimensions["A"].width = 44

    # =========================================================================
    # HOJA 3: Rendimientos (últimas 252 sesiones)
    # =========================================================================
    ws_ret = wb.create_sheet(title="Rendimientos")
    ws_ret.views.sheetView[0].showGridLines = True

    ret_headers = [
        "Fecha",
        f"Precio Ajustado ({asset.currency})",
        "Rendimiento Logarítmico",
        "Rendimiento Discreto",
    ]
    for col_i, h in enumerate(ret_headers, start=1):
        ws_ret.cell(row=1, column=col_i, value=h)
    _style_header_row(ws_ret, 1, 1, 4)

    log_series = asset.returns.log_daily
    simple_series = asset.returns.simple_daily
    aligned_dates = log_series.index[-252:]

    for idx, dt in enumerate(aligned_dates):
        r_idx = idx + 2
        price_val = float(asset.prices.loc[dt])
        log_val = float(log_series.loc[dt])
        simple_val = float(simple_series.loc[dt])

        c_dt = ws_ret.cell(row=r_idx, column=1, value=dt.strftime("%Y-%m-%d"))
        c_pr = ws_ret.cell(row=r_idx, column=2, value=price_val)
        c_lg = ws_ret.cell(row=r_idx, column=3, value=log_val)
        c_sm = ws_ret.cell(row=r_idx, column=4, value=simple_val)

        c_dt.font = body_font
        c_dt.alignment = Alignment(horizontal="center")
        c_pr.font = body_font
        c_pr.number_format = money_fmt
        c_lg.font = body_font
        c_lg.number_format = pct_3_fmt
        c_sm.font = body_font
        c_sm.number_format = pct_3_fmt

        if idx % 2 == 1:
            for col_i in range(1, 5):
                ws_ret.cell(row=r_idx, column=col_i).fill = zebra_fill

    ws_ret.freeze_panes = "A2"
    _auto_adjust_column_widths(ws_ret)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


# =============================================================================
# Generador de PDF (.pdf) con fpdf2 (sin dependencias del sistema)
# =============================================================================


class _ExecutiveReportPDF(FPDF):
    """Documento PDF con pie de página legal y numeración automática."""

    def __init__(self, ticker: str, date_str: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self._ticker = ticker
        self._date_str = date_str
        self.set_auto_page_break(auto=True, margin=18)

    def footer(self) -> None:
        self.set_y(-15)
        self.set_draw_color(203, 213, 225)
        self.line(12, self.get_y(), 198, self.get_y())
        self.ln(2)
        self.set_font("Helvetica", "I", 7.5)
        self.set_text_color(100, 116, 139)
        self.multi_cell(
            165,
            3.4,
            _pdf_safe_text(_EDUCATIONAL_DISCLAIMER_ES),
            align="L",
        )
        self.set_xy(175, -13)
        self.set_font("Helvetica", "B", 8)
        self.cell(23, 5, f"Pag. {self.page_no()}/{{nb}}", align="R")


def _pdf_section_title(pdf: FPDF, title: str) -> None:
    pdf.ln(3)
    pdf.set_fill_color(241, 245, 249)
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.cell(0, 7, _pdf_safe_text(f"  {title}"), fill=True, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)


def generate_pdf_report(
    asset: AssetMarketData,
    risk: RiskReport,
    simulation: SimulationReport,
    verdict: VerdictReport,
    report_date: date | None = None,
) -> bytes:
    """
    Genera un reporte ejecutivo limpio en PDF (1–2 páginas) con `fpdf2` en memoria.
    """
    effective_date = report_date or date.today()
    date_str = effective_date.isoformat()

    pdf = _ExecutiveReportPDF(ticker=asset.ticker, date_str=date_str)
    pdf.alias_nb_pages()
    pdf.set_margins(12, 12, 12)
    pdf.add_page()

    # =========================================================================
    # ENCABEZADO SUPERIOR
    # =========================================================================
    pdf.set_fill_color(15, 23, 42)
    pdf.rect(0, 0, 210, 30, style="F")

    pdf.set_xy(12, 6)
    pdf.set_font("Helvetica", "B", 8.5)
    pdf.set_text_color(148, 163, 184)
    pdf.cell(125, 4.5, "QUANT PORTFOLIO AGENT  |  REPORTE EJECUTIVO v0.1 ALPHA")
    pdf.cell(61, 4.5, f"Fecha: {date_str}", align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(12)
    pdf.set_font("Helvetica", "B", 15.5)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 8, _pdf_safe_text(f"{asset.short_name} ({asset.ticker})"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(12)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(203, 213, 225)
    header_meta = (
        f"Último cierre: ${asset.last_price:,.2f} {asset.currency}   |   "
        f"Monto analizado: ${risk.investment_amount:,.2f} {asset.currency}   |   "
        f"Horizonte: {simulation.horizon_days} días hábiles   |   "
        f"Historial: {asset.n_observations:,} sesiones"
    )
    pdf.cell(0, 5, _pdf_safe_text(header_meta))

    pdf.set_y(34)

    # =========================================================================
    # BLOQUE 1: VEREDICTO DEL SEMÁFORO
    # =========================================================================
    status_palette: dict[TrafficLight, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
        "GREEN": ((236, 253, 245), (16, 185, 129)),
        "YELLOW": ((255, 251, 235), (245, 158, 11)),
        "RED": ((254, 242, 242), (239, 68, 68)),
    }
    fill_rgb, accent_rgb = status_palette[verdict.status]

    box_y = pdf.get_y()
    pdf.set_fill_color(*fill_rgb)
    pdf.set_draw_color(*accent_rgb)

    # Calculamos contenido para dibujar el cuadro limpio con margen interior generoso
    pdf.set_xy(16, box_y + 2.5)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.set_text_color(*accent_rgb)
    pdf.cell(0, 5.5, _pdf_safe_text(f"[{verdict.status}]  {verdict.status_label_es}"), new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(16)
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_text_color(15, 23, 42)
    pdf.multi_cell(179, 5, _pdf_safe_text(verdict.headline_es))

    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(51, 65, 85)
    pdf.multi_cell(179, 4.4, _pdf_safe_text(verdict.plain_explanation_es))

    if verdict.risk_alerts_es:
        pdf.ln(1)
        for alert in verdict.risk_alerts_es:
            pdf.set_x(18)
            pdf.set_font("Helvetica", "", 8.5)
            pdf.set_text_color(71, 85, 105)
            pdf.multi_cell(177, 4.2, _pdf_safe_text(f"- {alert}"))

    pdf.ln(1)
    pdf.set_x(16)
    pdf.set_font("Helvetica", "I", 7.8)
    pdf.set_text_color(100, 116, 139)
    pdf.multi_cell(179, 3.8, _pdf_safe_text(verdict.scope_disclaimer_es))

    box_h = (pdf.get_y() - box_y) + 2.5
    # Barra lateral de acento semántico + contorno sutil
    pdf.set_draw_color(*accent_rgb)
    pdf.rect(12, box_y, 186, box_h, style="D")
    pdf.set_fill_color(*accent_rgb)
    pdf.rect(12, box_y, 2.2, box_h, style="F")
    pdf.set_y(box_y + box_h + 3)

    # =========================================================================
    # BLOQUE 2: IMPACTO DIARIO EN DINERO REAL
    # =========================================================================
    _pdf_section_title(pdf, "1. Riesgo Diario Traducido a Dinero Real")
    one_in_days = max(1, round(1.0 / max(1e-6, 1.0 - risk.confidence_level)))
    kpi_y = pdf.get_y()
    kpi_w = 90.5
    kpi_h = 20

    # Tarjeta izquierda: Mal día
    pdf.set_fill_color(248, 250, 252)
    pdf.set_draw_color(226, 232, 240)
    pdf.rect(12, kpi_y, kpi_w, kpi_h, style="DF")
    pdf.set_xy(15, kpi_y + 2.5)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(kpi_w - 6, 4.5, _pdf_safe_text(f"Mal día típico (aprox. 1 de cada {one_in_days} días)"))
    pdf.set_xy(15, kpi_y + 8)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(185, 28, 28)
    pdf.cell(kpi_w - 6, 6, _pdf_safe_text(f"-${verdict.bad_day_loss_money:,.2f} {asset.currency}"))
    pdf.set_xy(15, kpi_y + 14.2)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(kpi_w - 6, 4, _pdf_safe_text(f"Caída estimada: -{verdict.bad_day_loss_pct * 100:.2f}% (VaR {_method_label_es(risk.primary_metric.method)})"))

    # Tarjeta derecha: Día extremo
    rx = 12 + kpi_w + 5
    pdf.set_fill_color(248, 250, 252)
    pdf.set_draw_color(226, 232, 240)
    pdf.rect(rx, kpi_y, kpi_w, kpi_h, style="DF")
    pdf.set_xy(rx + 3, kpi_y + 2.5)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(71, 85, 105)
    pdf.cell(kpi_w - 6, 4.5, _pdf_safe_text("Día extremo de mercado (promedio de cola)"))
    pdf.set_xy(rx + 3, kpi_y + 8)
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(153, 27, 27)
    pdf.cell(kpi_w - 6, 6, _pdf_safe_text(f"-${verdict.extreme_day_loss_money:,.2f} {asset.currency}"))
    pdf.set_xy(rx + 3, kpi_y + 14.2)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(kpi_w - 6, 4, _pdf_safe_text(f"Caída promedio extrema: -{verdict.extreme_day_loss_pct * 100:.2f}% (CVaR)"))

    pdf.set_y(kpi_y + kpi_h + 3)

    # =========================================================================
    # BLOQUE 3: ESCENARIOS P10 / P50 / P90 Y TIEMPOS DE PARO
    # =========================================================================
    _pdf_section_title(
        pdf,
        f"2. Proyección de Escenarios ({simulation.horizon_days} días hábiles • {_method_label_es(simulation.method)})",
    )

    col_w = [58, 42, 43, 43]
    headers = ["Escenario al Final", f"Valor Final ({asset.currency})", f"Cambio Neto ({asset.currency})", "Cambio (%)"]
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.5)
    for w, h in zip(col_w, headers):
        pdf.cell(w, 6.5, _pdf_safe_text(h), border=0, align="C", fill=True)
    pdf.ln()

    init_amt = simulation.investment_amount
    fan = simulation.fan_chart
    scenarios = [
        ("Pesimista (Percentil 10)", float(fan.p10_money[-1])),
        ("Central Mediano (Percentil 50)", float(fan.p50_money[-1])),
        ("Optimista (Percentil 90)", float(fan.p90_money[-1])),
    ]
    pdf.set_font("Helvetica", "", 8.8)
    for idx, (s_name, end_val) in enumerate(scenarios):
        diff_val = end_val - init_amt
        diff_pct = (diff_val / init_amt) * 100.0
        pdf.set_fill_color(248, 250, 252) if idx % 2 == 1 else pdf.set_fill_color(255, 255, 255)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(col_w[0], 6, _pdf_safe_text(f"  {s_name}"), border="B", align="L", fill=True)
        pdf.cell(col_w[1], 6, _pdf_safe_text(f"${end_val:,.2f}"), border="B", align="R", fill=True)
        pdf.cell(col_w[2], 6, _pdf_safe_text(f"{diff_val:+,.2f}"), border="B", align="R", fill=True)
        pdf.cell(col_w[3], 6, _pdf_safe_text(f"{diff_pct:+.1f}%"), border="B", align="R", fill=True)
        pdf.ln()

    pdf.ln(2.5)
    st_m = simulation.stopping_time
    med_g = f"{st_m.median_days_to_gain:.0f} días" if st_m.median_days_to_gain is not None else "Sin cruces"
    med_l = f"{st_m.median_days_to_loss:.0f} días" if st_m.median_days_to_loss is not None else "Sin cruces"

    pdf.set_font("Helvetica", "B", 8.8)
    pdf.set_text_color(30, 41, 59)
    pdf.cell(0, 5, _pdf_safe_text("Probabilidades de Cruce de Umbrales (Tiempos de Paro):"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(51, 65, 85)
    stop_lines = [
        f"- Alcanzar meta (+{st_m.target_gain_pct * 100:.0f}% / ${st_m.target_gain_money:,.0f}) en algún punto: {st_m.prob_hit_gain_anytime * 100:.1f}%  (Mediana: {med_g})",
        f"- Tocar límite ({st_m.stop_loss_pct * 100:.0f}% / ${st_m.stop_loss_money:,.0f}) en algún punto: {st_m.prob_hit_loss_anytime * 100:.1f}%  (Mediana: {med_l})",
        f"- Tocar la meta ANTES que el límite de pérdida: {st_m.prob_gain_before_loss * 100:.1f}%   |   Cerrar por encima del capital inicial: {simulation.prob_positive_at_horizon * 100:.1f}%",
    ]
    for line in stop_lines:
        pdf.cell(0, 4.6, _pdf_safe_text(line), new_x="LMARGIN", new_y="NEXT")

    # =========================================================================
    # BLOQUE 4: TABLA COMPACTA MODO PRO (RIESGO ESTADÍSTICO)
    # =========================================================================
    _pdf_section_title(
        pdf,
        f"3. Detalle Técnico de Riesgo (Modo Pro • Confianza {int(round(risk.confidence_level * 100))}% • Cola Izquierda)",
    )

    p_cols = [50, 26, 26, 42, 42]
    p_headers = ["Método", "VaR (%)", "CVaR (%)", f"VaR ({asset.currency})", f"CVaR ({asset.currency})"]
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8.5)
    for w, h in zip(p_cols, p_headers):
        pdf.cell(w, 6.2, _pdf_safe_text(h), border=0, align="C", fill=True)
    pdf.ln()

    pro_methods: list[tuple[str, TailRiskMetric]] = [
        ("Normal (Gaussiano)", risk.normal),
        ("t-Student (MLE)", risk.t_student),
        ("Empírico (Histórico)", risk.empirical),
    ]
    pdf.set_font("Helvetica", "", 8.5)
    for idx, (m_label, m_obj) in enumerate(pro_methods):
        star = " *" if m_obj.method == risk.primary_metric.method else ""
        pdf.set_fill_color(248, 250, 252) if idx % 2 == 1 else pdf.set_fill_color(255, 255, 255)
        pdf.set_text_color(15, 23, 42)
        pdf.cell(p_cols[0], 5.8, _pdf_safe_text(f"  {m_label}{star}"), border="B", align="L", fill=True)
        pdf.cell(p_cols[1], 5.8, _pdf_safe_text(f"{m_obj.var_simple_return * 100:.2f}%"), border="B", align="R", fill=True)
        pdf.cell(p_cols[2], 5.8, _pdf_safe_text(f"{m_obj.cvar_simple_return * 100:.2f}%"), border="B", align="R", fill=True)
        pdf.cell(p_cols[3], 5.8, _pdf_safe_text(f"{m_obj.var_money_change:,.2f}"), border="B", align="R", fill=True)
        pdf.cell(p_cols[4], 5.8, _pdf_safe_text(f"{m_obj.cvar_money_change:,.2f}"), border="B", align="R", fill=True)
        pdf.ln()

    d = risk.descriptive
    nu_str = f"{risk.t_fit.df:.2f}" if risk.t_fit.converged else "No convergió"
    pdf.ln(2)
    pdf.set_font("Helvetica", "", 8.3)
    pdf.set_text_color(51, 65, 85)
    stats_line = (
        f"Parámetros (* método primario):  Media log anual = {d.annualized_return_log * 100:.2f}%  |  "
        f"Volatilidad anual = {d.annualized_volatility * 100:.2f}%  |  nu (MLE) = {nu_str}  |  "
        f"Asimetría = {d.skewness:+.3f}  |  Curtosis Total Pearson = {d.total_kurtosis:.2f} (Normal = 3.00)"
    )
    pdf.multi_cell(0, 4.4, _pdf_safe_text(stats_line))

    if risk.used_empirical_fallback and risk.fallback_reason_es:
        pdf.ln(1)
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(146, 64, 14)
        pdf.multi_cell(0, 4.2, _pdf_safe_text(risk.fallback_reason_es))

    raw_output = pdf.output()
    return bytes(raw_output)
