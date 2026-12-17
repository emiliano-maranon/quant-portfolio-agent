"""
[STUB ARQUITECTÓNICO — Fase v0.2: Motor de Decisión Fundamental]

Propósito:
    Extraer múltiplos de valuación, crecimiento, rentabilidad, apalancamiento
    y caída desde máximos históricos (drawdown from ATH) para combinar la salud
    financiera intrínseca de la empresa con el perfil de riesgo estadístico
    calculado en `engine/risk.py`.

Contratos previstos para v0.2 (aún sin implementar):
    - `FundamentalMetrics` (dataclass frozen):
        * `ticker: str`
        * `trailing_pe: float | None`
        * `forward_pe: float | None`
        * `revenue_growth_yoy: float | None`
        * `operating_margin: float | None`
        * `debt_to_equity: float | None`
        * `drawdown_from_ath: float`  # <= 0, caída porcentual respecto al máximo histórico
        * `is_etf_or_index: bool`     # Permite degradar con elegancia métricas corporativas en ETFs
    - `FundamentalAssessment` (dataclass frozen):
        * `fundamental_score: float`  # Escala normalizada [0.0, 100.0]
        * `health_tier: Literal["STRONG", "NEUTRAL", "WEAK", "NOT_APPLICABLE"]`
        * `summary_flags_es: list[str]`
        * `metrics: FundamentalMetrics`
    - `evaluate_fundamentals(ticker: str, raw_info: dict, prices: pd.Series) -> FundamentalAssessment`

Punto de integración:
    Se inyectará en `engine.verdict.evaluate_verdict(risk, simulation, fundamentals=...)`
    activando `VerdictReport.includes_fundamentals = True`.
"""
