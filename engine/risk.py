"""
Motor estadístico de riesgo de mercado de cola izquierda (`engine/risk.py`).

Principios matemáticos y financieros:
    1. Cola izquierda estricta: El Valor en Riesgo (VaR) y el Valor en Riesgo
       Condicional (CVaR / Expected Shortfall) a un nivel de confianza `alpha`
       (ej. 0.95 o 0.99) se evalúan SIEMPRE sobre el cuantil inferior `p = 1 - alpha`
       de la distribución de rendimientos logarítmicos diarios.
    2. Coherencia del riesgo: Por definición condicional `CVaR = E[r | r <= VaR]`,
       se garantiza matemáticamente que `CVaR <= VaR` (pérdida esperada en eventos
       extremos al menos tan severa como el umbral de entrada a la cola).
    3. Conversión exacta a dinero real: Si `r` es un rendimiento logarítmico diario,
       la variación monetaria exacta sobre un capital `M_0` es `M_0 * (exp(r) - 1)`.
    4. Guardrail de MLE t-Student: Si la estimación por máxima verosimilitud no converge
       o arroja `nu <= 2.1` (donde la varianza teórica `nu / (nu - 2)` diverge o es
       inestable), el reporte conmuta automáticamente al VaR/CVaR Empírico como
       métrica primaria de la Capa 1 y documenta la razón para el Modo Pro.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal
import numpy as np
from scipy import stats

RiskMethod = Literal["normal", "t_student", "empirical"]

TRADING_DAYS_PER_YEAR: int = 252
MIN_RELIABLE_STUDENT_T_DF: float = 2.1
MIN_ANALYTICAL_CVAR_DF: float = 1.05

# Umbrales calibrados para alerta de cola izquierda pesada sin falsos positivos en ETFs amplios
HEAVY_TAIL_SKEW_THRESHOLD: float = -0.5
HEAVY_TAIL_PEARSON_KURTOSIS_THRESHOLD: float = 5.0


@dataclass(frozen=True)
class DescriptiveStats:
    """
    Momentos estadísticos descriptivos sobre rendimientos logarítmicos diarios.

    Nota sobre curtosis:
        `total_kurtosis` utiliza la definición total de Pearson (donde una distribución
        Normal estándar vale exactamente 3.0). También se expone `excess_kurtosis`
        (`total_kurtosis - 3.0`, convención de Fisher) para transparencia absoluta.
    """

    mean_daily_log: float
    std_daily_log: float
    annualized_return_log: float
    annualized_volatility: float
    skewness: float
    total_kurtosis: float
    excess_kurtosis: float
    min_daily_log: float
    max_daily_log: float
    n_obs: int


@dataclass(frozen=True)
class StudentTFit:
    """Parámetros de localización-escala estimados por máxima verosimilitud (MLE)."""

    df: float
    loc: float
    scale: float
    converged: bool
    is_reliable_for_primary_var: bool


@dataclass(frozen=True)
class TailRiskMetric:
    """
    Resultado homogéneo de VaR y CVaR sobre la cola izquierda para un método dado.

    Convención de signos:
        Los rendimientos y variaciones monetarias conservan su signo real en la cola
        izquierda (valores negativos representan pérdidas, ej. `-0.021` o `-$207.80`),
        cumpliendo siempre `cvar_log_return <= var_log_return` y
        `cvar_money_change <= var_money_change`.
    """

    method: RiskMethod
    confidence_level: float
    var_log_return: float
    cvar_log_return: float
    var_simple_return: float
    cvar_simple_return: float
    var_money_change: float
    cvar_money_change: float


@dataclass(frozen=True)
class RiskReport:
    """Reporte consolidado de riesgo estadístico para un activo individual."""

    investment_amount: float
    confidence_level: float
    descriptive: DescriptiveStats
    t_fit: StudentTFit
    normal: TailRiskMetric
    t_student: TailRiskMetric
    empirical: TailRiskMetric
    primary_metric: TailRiskMetric
    used_empirical_fallback: bool
    fallback_reason_es: str | None
    has_heavy_left_tail: bool


def _validate_inputs(
    log_returns: np.ndarray,
    investment_amount: float = 10_000.0,
    confidence_level: float = 0.95,
) -> np.ndarray:
    """Valida dimensiones, finitud, capital positivo y nivel de confianza válido."""
    arr = np.asarray(log_returns, dtype=np.float64).ravel()
    arr = arr[np.isfinite(arr)]

    if arr.size < 20:
        raise ValueError(
            f"Se requieren al menos 20 rendimientos diarios válidos para estimar riesgo (recibidos: {arr.size})."
        )
    if investment_amount <= 0 or not np.isfinite(investment_amount):
        raise ValueError("El monto a invertir debe ser un número positivo mayor a cero.")
    if not (0.50 <= confidence_level < 1.0):
        raise ValueError("El nivel de confianza debe ubicarse en el intervalo [0.50, 1.0), ej. 0.95 o 0.99.")
    if float(np.std(arr, ddof=1)) <= 0.0:
        raise ValueError("La serie de rendimientos tiene varianza cero (precios constantes).")

    return arr


def log_return_to_money_change(log_return: float, investment_amount: float) -> float:
    """
    Traduce un rendimiento logarítmico `r` a ganancia/pérdida en moneda real.

    Por qué `M_0 * (exp(r) - 1)` y no `M_0 * r`:
        El rendimiento logarítmico `r = ln(V_1 / V_0)` implica `V_1 = V_0 * exp(r)`.
        En caídas grandes (ej. `r = -0.25`), aproximar linealmente `M_0 * r` exagera la
        pérdida y hasta podría implicar pérdidas mayores al 100% si `r < -1`. La exponencial
        respeta exactamente la cota inferior de responsabilidad limitada del capital.
    """
    if investment_amount <= 0:
        raise ValueError("El monto a invertir debe ser estrictamente positivo.")
    return float(investment_amount * (np.exp(log_return) - 1.0))


def _build_tail_metric(
    method: RiskMethod,
    confidence_level: float,
    var_log: float,
    cvar_log: float,
    investment_amount: float,
) -> TailRiskMetric:
    """Construye `TailRiskMetric` verificando el invariante matemático `CVaR <= VaR`."""
    # Tolerancia únicamente para redondeo numérico de punto flotante (~1e-14)
    if cvar_log > var_log + 1e-12:
        raise RuntimeError(
            f"Violación matemática en método '{method}': CVaR ({cvar_log:.8f}) > VaR ({var_log:.8f})."
        )
    cvar_log_clean = min(float(cvar_log), float(var_log))
    var_log_clean = float(var_log)

    var_simple = float(np.expm1(var_log_clean))
    cvar_simple = float(np.expm1(cvar_log_clean))

    var_money = log_return_to_money_change(var_log_clean, investment_amount)
    cvar_money = log_return_to_money_change(cvar_log_clean, investment_amount)

    return TailRiskMetric(
        method=method,
        confidence_level=float(confidence_level),
        var_log_return=var_log_clean,
        cvar_log_return=cvar_log_clean,
        var_simple_return=var_simple,
        cvar_simple_return=cvar_simple,
        var_money_change=var_money,
        cvar_money_change=cvar_money,
    )


def compute_descriptive_stats(log_returns: np.ndarray) -> DescriptiveStats:
    """Calcula estadísticos descriptivos diarios, anualizados y de forma (asimetría/curtosis)."""
    arr = _validate_inputs(log_returns)

    mean_d = float(np.mean(arr))
    std_d = float(np.std(arr, ddof=1))

    # En rendimientos logarítmicos independientes, la media escala con T y la desviación con sqrt(T)
    ann_ret = float(mean_d * TRADING_DAYS_PER_YEAR)
    ann_vol = float(std_d * np.sqrt(TRADING_DAYS_PER_YEAR))

    skew_val = float(stats.skew(arr, bias=False))
    # fisher=False devuelve Curtosis Total de Pearson (Normal = 3.0)
    pearson_kurt = float(stats.kurtosis(arr, fisher=False, bias=False))
    fisher_kurt = float(pearson_kurt - 3.0)

    return DescriptiveStats(
        mean_daily_log=mean_d,
        std_daily_log=std_d,
        annualized_return_log=ann_ret,
        annualized_volatility=ann_vol,
        skewness=skew_val,
        total_kurtosis=pearson_kurt,
        excess_kurtosis=fisher_kurt,
        min_daily_log=float(np.min(arr)),
        max_daily_log=float(np.max(arr)),
        n_obs=int(arr.size),
    )


def fit_student_t_mle(log_returns: np.ndarray) -> StudentTFit:
    """
    Ajusta una distribución t-Student de localización-escala por Máxima Verosimilitud (MLE).

    Guardrail cuantitativo:
        En series financieras reales, `nu` suele ubicarse entre 3 y 8 (colas más gruesas
        que la Normal). Sin embargo, si `nu <= 2.1` o el optimizador no converge, la
        varianza teórica de la t-Student se vuelve infinita o hipersensible a un solo dato
        atípico; marcamos `is_reliable_for_primary_var = False` para activar el respaldo
        empírico automático en la Capa 1.
    """
    arr = _validate_inputs(log_returns)

    try:
        df_hat, loc_hat, scale_hat = stats.t.fit(arr)
        converged = bool(
            np.isfinite(df_hat)
            and np.isfinite(loc_hat)
            and np.isfinite(scale_hat)
            and scale_hat > 1e-12
            and df_hat > 0.0
            and df_hat < 1e6
        )
    except Exception:
        df_hat = float("nan")
        loc_hat = float(np.mean(arr))
        scale_hat = float(np.std(arr, ddof=1))
        converged = False

    is_reliable = bool(converged and df_hat > MIN_RELIABLE_STUDENT_T_DF)

    return StudentTFit(
        df=float(df_hat) if np.isfinite(df_hat) else float("nan"),
        loc=float(loc_hat),
        scale=float(scale_hat),
        converged=converged,
        is_reliable_for_primary_var=is_reliable,
    )


def compute_var_cvar_normal(
    log_returns: np.ndarray,
    investment_amount: float,
    confidence_level: float = 0.95,
) -> TailRiskMetric:
    """
    VaR y CVaR paramétricos bajo supuesto Gaussiano sobre la cola izquierda `p = 1 - alpha`.

    Limitación didáctica:
        Suele subestimar pérdidas extremas (99%) porque asume caída exponencial cuadrática
        en las colas (curtosis total fija en 3.0). Se incluye como línea base de comparación.
    """
    arr = _validate_inputs(log_returns, investment_amount, confidence_level)
    p = 1.0 - confidence_level

    mu = float(np.mean(arr))
    sigma = float(np.std(arr, ddof=1))

    z_p = float(stats.norm.ppf(p))  # Negativo para p < 0.5
    var_log = mu + sigma * z_p
    # Esperanza truncada exacta en la cola izquierda de una Normal: E[Z | Z <= z_p] = -phi(z_p) / p
    cvar_log = mu - sigma * (float(stats.norm.pdf(z_p)) / p)

    return _build_tail_metric("normal", confidence_level, var_log, cvar_log, investment_amount)


def compute_var_cvar_empirical(
    log_returns: np.ndarray,
    investment_amount: float,
    confidence_level: float = 0.95,
) -> TailRiskMetric:
    """
    VaR y CVaR históricos no paramétricos directamente de las pérdidas observadas.

    Ventaja financiera:
        No impone simetría ni forma funcional; captura exactamente los desplomes y la
        asimetría ocurridos dentro de la ventana muestral.
    """
    arr = _validate_inputs(log_returns, investment_amount, confidence_level)
    p = 1.0 - confidence_level

    var_log = float(np.quantile(arr, p, method="linear"))
    tail_losses = arr[arr <= var_log]
    cvar_log = float(np.mean(tail_losses)) if tail_losses.size > 0 else var_log

    return _build_tail_metric("empirical", confidence_level, var_log, cvar_log, investment_amount)


def compute_var_cvar_t_student(
    t_fit: StudentTFit,
    investment_amount: float,
    confidence_level: float = 0.95,
    fallback_returns: np.ndarray | None = None,
) -> TailRiskMetric:
    """
    VaR y CVaR paramétricos bajo distribución t-Student sobre la cola izquierda `p = 1 - alpha`.

    Fórmula cerrada de cola izquierda (`nu > 1`):
        `VaR = loc + scale * q_p`
        `CVaR = loc - scale * [f_nu(q_p) / p] * [(nu + q_p^2) / (nu - 1)]`
        donde `q_p = t_nu^{-1}(1 - alpha) < 0` y `f_nu` es la densidad t-Student estándar.

    Salvaguarda numérica:
        Si `t_fit` no convergió o `df <= 1.05` (donde la integral de esperanza condicional
        diverge), utiliza cota segura o respaldo empírico para mantener un objeto válido,
        mientras `build_risk_report` activa el fallback oficial hacia `empirical`.
    """
    if investment_amount <= 0 or not np.isfinite(investment_amount):
        raise ValueError("El monto a invertir debe ser estrictamente positivo.")
    if not (0.50 <= confidence_level < 1.0):
        raise ValueError("El nivel de confianza debe ubicarse en [0.50, 1.0).")

    if (not t_fit.converged or not np.isfinite(t_fit.df) or t_fit.scale <= 0) and fallback_returns is not None:
        emp = compute_var_cvar_empirical(fallback_returns, investment_amount, confidence_level)
        return _build_tail_metric(
            "t_student",
            confidence_level,
            emp.var_log_return,
            emp.cvar_log_return,
            investment_amount,
        )

    p = 1.0 - confidence_level
    # Se acota nu >= 1.05 solo para garantizar finitud algebraica de (nu - 1) en denominador
    nu_calc = max(float(t_fit.df), MIN_ANALYTICAL_CVAR_DF)
    q_p = float(stats.t.ppf(p, df=nu_calc))
    pdf_q = float(stats.t.pdf(q_p, df=nu_calc))

    var_log = t_fit.loc + t_fit.scale * q_p
    tail_factor = (pdf_q / p) * ((nu_calc + q_p**2) / (nu_calc - 1.0))
    cvar_log = t_fit.loc - t_fit.scale * tail_factor

    return _build_tail_metric("t_student", confidence_level, var_log, cvar_log, investment_amount)


def build_risk_report(
    log_returns: np.ndarray,
    investment_amount: float,
    confidence_level: float = 0.95,
) -> RiskReport:
    """
    Ejecuta el análisis completo de riesgo y selecciona la métrica primaria con guardrail MLE.
    """
    arr = _validate_inputs(log_returns, investment_amount, confidence_level)

    descriptive = compute_descriptive_stats(arr)
    t_fit = fit_student_t_mle(arr)

    normal_metric = compute_var_cvar_normal(arr, investment_amount, confidence_level)
    empirical_metric = compute_var_cvar_empirical(arr, investment_amount, confidence_level)
    t_metric = compute_var_cvar_t_student(
        t_fit=t_fit,
        investment_amount=investment_amount,
        confidence_level=confidence_level,
        fallback_returns=arr,
    )

    # Guardrail aprobado: usar t-Student como primaria salvo que nu <= 2.1 o no converja MLE
    if t_fit.is_reliable_for_primary_var:
        primary_metric = t_metric
        used_fallback = False
        fallback_reason = None
    else:
        primary_metric = empirical_metric
        used_fallback = True
        if not t_fit.converged or not np.isfinite(t_fit.df):
            fallback_reason = (
                "Nota técnica: El ajuste t-Student por máxima verosimilitud no convergió de forma "
                "estable en esta serie; la tarjeta principal usa automáticamente VaR/CVaR Empírico."
            )
        else:
            fallback_reason = (
                f"Nota técnica: El ajuste t-Student estimó ν = {t_fit.df:.2f} ≤ {MIN_RELIABLE_STUDENT_T_DF:.1f} "
                "(colas ultra-pesadas con varianza teórica inestable); la tarjeta principal usa "
                "automáticamente VaR/CVaR Empírico como respaldo."
            )

    has_heavy_left_tail = bool(
        descriptive.skewness < HEAVY_TAIL_SKEW_THRESHOLD
        and descriptive.total_kurtosis > HEAVY_TAIL_PEARSON_KURTOSIS_THRESHOLD
    )

    return RiskReport(
        investment_amount=float(investment_amount),
        confidence_level=float(confidence_level),
        descriptive=descriptive,
        t_fit=t_fit,
        normal=normal_metric,
        t_student=t_metric,
        empirical=empirical_metric,
        primary_metric=primary_metric,
        used_empirical_fallback=used_fallback,
        fallback_reason_es=fallback_reason,
        has_heavy_left_tail=has_heavy_left_tail,
    )


@dataclass(frozen=True)
class DistributionOverlayCurve:
    """Puntos precalculados para graficar densidades teóricas en UI sin lógica estadística en `ui/`."""

    x_grid: np.ndarray
    normal_pdf: np.ndarray
    student_t_pdf: np.ndarray | None


@dataclass(frozen=True)
class PeriodReturnSummaryRow:
    """Resumen descriptivo por frecuencia listo para renderizar en tablas del Modo Pro."""

    horizon_label_es: str
    n_periods: int
    mean_log: float | None
    mean_simple: float | None
    std_simple: float | None
    worst_simple: float | None
    best_simple: float | None


def compute_distribution_overlay(
    log_returns: np.ndarray,
    t_fit: StudentTFit,
    n_points: int = 240,
) -> DistributionOverlayCurve:
    """Genera curvas de densidad Normal y t-Student ajustadas sobre el soporte observado."""
    arr = _validate_inputs(log_returns)
    x_min = float(np.min(arr))
    x_max = float(np.max(arr))
    pad = 0.08 * (x_max - x_min)
    x_grid = np.linspace(x_min - pad, x_max + pad, n_points)

    mu = float(np.mean(arr))
    sigma = float(np.std(arr, ddof=1))
    normal_pdf = stats.norm.pdf(x_grid, loc=mu, scale=sigma)

    t_pdf: np.ndarray | None = None
    if t_fit.converged and np.isfinite(t_fit.df) and t_fit.df > 0.5 and t_fit.scale > 0:
        t_pdf = stats.t.pdf(x_grid, df=t_fit.df, loc=t_fit.loc, scale=t_fit.scale)

    return DistributionOverlayCurve(
        x_grid=x_grid,
        normal_pdf=normal_pdf,
        student_t_pdf=t_pdf,
    )


def summarize_period_returns(
    period_pairs: list[tuple[str, np.ndarray, np.ndarray]],
) -> list[PeriodReturnSummaryRow]:
    """
    Resume pares `(etiqueta, log_returns, simple_returns)` por frecuencia temporal
    para mantener 0% de cálculos estadísticos dentro del paquete `ui/`.
    """
    rows: list[PeriodReturnSummaryRow] = []
    for label, log_arr_raw, simple_arr_raw in period_pairs:
        log_arr = np.asarray(log_arr_raw, dtype=np.float64).ravel()
        simple_arr = np.asarray(simple_arr_raw, dtype=np.float64).ravel()
        log_arr = log_arr[np.isfinite(log_arr)]
        simple_arr = simple_arr[np.isfinite(simple_arr)]

        n = int(simple_arr.size)
        if n == 0:
            rows.append(
                PeriodReturnSummaryRow(
                    horizon_label_es=label,
                    n_periods=0,
                    mean_log=None,
                    mean_simple=None,
                    std_simple=None,
                    worst_simple=None,
                    best_simple=None,
                )
            )
        else:
            rows.append(
                PeriodReturnSummaryRow(
                    horizon_label_es=label,
                    n_periods=n,
                    mean_log=float(np.mean(log_arr)) if log_arr.size > 0 else None,
                    mean_simple=float(np.mean(simple_arr)),
                    std_simple=float(np.std(simple_arr, ddof=1)) if n > 1 else 0.0,
                    worst_simple=float(np.min(simple_arr)),
                    best_simple=float(np.max(simple_arr)),
                )
            )
    return rows

