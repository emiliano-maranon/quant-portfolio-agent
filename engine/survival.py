"""
[STUB ARQUITECTÓNICO — Fase v0.4: Modelos de Supervivencia sobre Drawdowns]

Propósito:
    Aplicar análisis de supervivencia no paramétrico (estimador tipo Kaplan-Meier)
    sobre episodios históricos de caída (*drawdowns*) para estimar:
      1. Distribución del tiempo de recuperación tras caídas severas (ej. >= 10% o >= 20%),
         tratando correctamente el drawdown activo actual como observación censurada a la derecha.
      2. Probabilidad de sobrevivir un horizonte de tenencia sin perforar un umbral crítico.

Contratos previstos para v0.4 (aún sin implementar):
    - `DrawdownEpisode` (dataclass frozen):
        * `peak_date: pd.Timestamp`
        * `trough_date: pd.Timestamp`
        * `recovery_date: pd.Timestamp | None`
        * `max_depth_pct: float`
        * `duration_trading_days: int`
        * `recovered: bool`                 # False -> evento censurado a la derecha
    - `SurvivalAnalysisReport` (dataclass frozen):
        * `depth_threshold_pct: float`
        * `n_episodes: int`
        * `n_censored: int`
        * `timeline_days: np.ndarray`
        * `kaplan_meier_survival_prob: np.ndarray`  # P(T_recuperacion > t)
        * `median_recovery_days: float | None`
        * `prob_recover_within_horizon: float`
    - `estimate_drawdown_survival(prices: pd.Series, depth_threshold_pct: float = 0.10, ...) -> SurvivalAnalysisReport`
"""
