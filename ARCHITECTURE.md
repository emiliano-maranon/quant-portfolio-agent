# Arquitectura Técnica — Quant Portfolio Agent

Documento de arquitectura y evolución modular del repositorio desde **v0.1 (Alpha Individual)** hasta **v0.4 (Módulos Cuantitativos Guiados por Diagnóstico)**.

---

## 1. Principios de Ingeniería

1. **Separación Estricta de Capas (`data/` → `engine/` → `ui/`):**
   - `data/` encapsula llamadas externas (`yfinance`), limpieza de series ajustadas y caché.
   - `engine/` contiene exclusivamente matemáticas financieras, estadística y reglas deterministas en Python/NumPy/SciPy puro (`import streamlit` está prohibido en `engine/`).
   - `ui/` traduce objetos inmutables (`@dataclass(frozen=True)`) a componentes visuales y gráficas Plotly sin ejecutar cálculos financieros.
   - `app.py` actúa únicamente como orquestador de estado e interfaz.

2. **Revelación Progresiva (UX de Pantalla Única):**
   - Cero pestañas separadas por nivel de usuario.
   - **Capa 1 (Vista inmediata):** Veredicto del semáforo en español humano y riesgo traducido a dinero real (`$`).
   - **Capa 2 (Proyección y metas):** Abanico interactivo `P10 / P50 / P90` en dinero real y probabilidades de primer cruce (*tiempos de paro*).
   - **Capa 3 (Modo Pro):** Acordeones colapsables `st.expander("Ver más detalles (Modo Pro)")` debajo de cada bloque con comparativas VaR/CVaR (Normal vs. $t$-Student MLE vs. Empírico), momentos superiores, histograma de colas y controles de simulación.

3. **Guardrails Matemáticos Innegociables:**
   - **Cola izquierda estricta:** $\text{VaR}_\alpha$ y $\text{CVaR}_\alpha$ se calculan siempre sobre el cuantil de pérdidas $p = 1 - \alpha$ garantizando $\text{CVaR}_\alpha \le \text{VaR}_\alpha$.
   - **Traducción exacta a moneda:** $\Delta V = M_0 \cdot (\exp(r) - 1)$ sobre rendimientos logarítmicos.
   - **Respaldo ante colas ultra-pesadas:** Si el ajuste MLE de $t$-Student no converge o estima $\nu \le 2.1$ (varianza teórica inestable/infinita), el motor conmuta automáticamente al estimador **Empírico** para la Capa 1 y documenta el evento en el Modo Pro.
   - **Vectorización en tiempo real:** Simulaciones de Monte Carlo (MBG) y Bootstrap Empírico por Bloques operan mediante tensores 2D/3D de NumPy para responder en `< 2` segundos.

---

## 2. Flujo de Datos

```
[Controles UI / Sidebar]
        │
        ▼
data/market_data.py ──► AssetMarketData (Precios ajustados + MultiPeriodReturns)
        │
        ├──────────────────────────────┐
        ▼                              ▼
engine/risk.py                 engine/simulation.py
  └─► RiskReport                 └─► SimulationReport
        │                              │
        └──────────────┬───────────────┘
                       ▼
               engine/verdict.py ◄── [v0.2] engine/fundamentals.py
                 └─► VerdictReport
                       │
                       ▼
   ui/summary_card.py  +  ui/projection_view.py  +  ui/pro_details.py
```

---

## 3. Hoja de Ruta Modular (v0.1 – v0.4)

| Fase | Estado | Módulos Principales | Capacidades Clave |
| :--- | :--- | :--- | :--- |
| **v0.1** | **Implementado** | `data/market_data.py`, `engine/risk.py`, `engine/simulation.py`, `engine/verdict.py`, `ui/*` | Descarga `yfinance`, rendimientos multi-periodo, VaR/CVaR (Normal, $t$-Student MLE, Empírico), MBG y Block Bootstrap vectorizados, tiempos de paro y pantalla única con revelación progresiva. |
| **v0.2** | Stub listo | `engine/fundamentals.py` | Extracción de P/E, crecimiento de ingresos, márgenes operativos, deuda/capital y caída desde máximos históricos (ATH) integrados al semáforo de `verdict.py`. |
| **v0.3** | Stub listo | `engine/portfolio.py` | Cartera multi-activo con pesos reales, matriz de covarianzas/correlaciones, VaR conjunto, simulador de aportes periódicos/irregulares (5–15 años) y optimización Markowitz / máximo Sharpe. |
| **v0.4** | Stubs listos | `engine/diagnostics.py`, `engine/timeseries.py`, `engine/survival.py`, `engine/options.py` | Diagnóstico previo obligatorio (STL/`seasonal_decompose`, ADF, Ljung-Box y ARCH-LM), volatilidad condicional **GARCH(1,1)-$t$ reescalada** (acoplando ARIMA/SARIMA solo con evidencia diagnóstica), curvas Kaplan-Meier de recuperación tras *drawdowns* y valuación de opciones europeas/americanas (BSM, CRR y Longstaff-Schwartz fuera de muestra con *dividend yield*). |

---

## 4. Dependencias Futuras Previstas (v0.3 – v0.4)

Para mantener ligera la instalación de v0.1, las siguientes librerías se añadirán en sus versiones respectivas:
- **v0.3:** `scipy.optimize` (ya incluido vía `scipy`) para frontera eficiente con restricciones.
- **v0.4:** `statsmodels>=0.14.2` (STL, `seasonal_decompose`, ADF, Ljung-Box, ARCH-LM) y `arch>=7.0.0` (GARCH(1,1) con distribución $t$-Student estandarizada).
