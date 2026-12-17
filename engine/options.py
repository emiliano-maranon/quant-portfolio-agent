"""
[STUB ARQUITECTÓNICO — Fase v0.4: Valuación Cuantitativa de Coberturas con Opciones]

Propósito:
    Estimar el costo justo y eficacia de coberturas protectoras (Protective Put) o
    estrategias de generación de ingreso (Covered Call) sobre la posición analizada,
    soportando ejercicio europeo y americano con rendimiento por dividendos continuo (`q`).

Motores previstos para v0.4 (aún sin implementar):
    1. **Black-Scholes-Merton (BSM)** cerrado para opciones europeas (Put y Call) con
       *dividend yield* continuo `q`.
    2. **Árbol Binomial de Cox-Ross-Rubinstein (CRR)** vectorizado por inducción hacia atrás
       para ejercicio europeo y americano.
    3. **Longstaff-Schwartz Monte Carlo (LSM) estrictamente fuera de muestra (Out-of-Sample):**
       - Separación explícita de trayectorias en lote de **entrenamiento (`train`)** para
         ajustar los coeficientes de regresión de valor de continuación (bases de Laguerre /
         polinomios) y lote independiente de **evaluación (`eval`)** para aplicar la regla de
         paro óptimo sin sesgo optimista (*foresight bias*).
       - Soporte completo y separado tanto para **Put Americana** como para **Call Americana**
         (relevante cuando `dividend_yield > 0`, donde el ejercicio anticipado de una Call
         puede ser óptimo).

Contratos previstos:
    - `OptionSpec` (dataclass frozen):
        * `option_type: Literal["put", "call"]`
        * `exercise_style: Literal["european", "american"]`
        * `spot_price: float`
        * `strike_price: float`
        * `maturity_years: float`
        * `risk_free_rate: float`
        * `dividend_yield: float`
        * `volatility: float`
    - `OptionValuationReport` (dataclass frozen):
        * `spec: OptionSpec`
        * `bsm_european_price: float`
        * `crr_price: float`
        * `lsm_oos_price: float | None`
        * `lsm_oos_std_error: float | None`
        * `early_exercise_premium: float`
        * `hedge_cost_of_position_pct: float`
    - `price_option_suite(spec: OptionSpec, crr_steps: int = 250, lsm_train_paths: int = 10000, lsm_eval_paths: int = 10000) -> OptionValuationReport`
"""
