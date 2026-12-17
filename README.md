# Quant Portfolio Agent (v0.1 Alpha)

Aplicación web en **Python + Streamlit** diseñada como analista cuantitativo de riesgo y asistente de proyección de inversiones conectado a datos reales de mercado (`yfinance`), bajo una arquitectura modular lista para escalar hacia análisis fundamental, carteras multi-activo y econometría financiera avanzada.

> **Aviso Importante (Uso Educativo — No es Asesoría Financiera):**  
> Este software tiene fines estrictamente educativos, académicos y de análisis cuantitativo. Ningún resultado, semáforo, métrica de riesgo (VaR/CVaR) ni simulación estocástica constituye una recomendación personalizada de compra, venta o retención de valores financieros. El desempeño histórico no garantiza rendimientos futuros.

---

## Características de la v0.1 (Alpha Individual)

- **Datos reales de mercado (`data/market_data.py`):** Descarga de precios ajustados vía `yfinance` con caché inteligente, normalización automática de símbolos (ej. `brk.b` → `BRK-B`) y cálculo de rendimientos logarítmicos y discretos en frecuencias diaria, semanal, mensual y anual.
- **Motor de riesgo de cola izquierda (`engine/risk.py`):**
  - Estadísticos descriptivos anualizados, asimetría (*skewness*) y curtosis total de Pearson (referencia Normal = `3.0`).
  - Estimación por máxima verosimilitud (MLE) de distribución **$t$-Student** con respaldo automático (*fallback*) al método empírico cuando $\nu \le 2.1$ o ante falta de convergencia.
  - Cálculo estricto sobre la cola izquierda de **VaR** y **CVaR (*Expected Shortfall*)** por tres métodos (Normal, $t$-Student MLE y Empírico), garantizando matemáticamente $\text{CVaR} \le \text{VaR}$ y traduciendo pérdidas a dinero real mediante $\Delta V = M_0(\exp(r) - 1)$.
- **Simuladores vectorizados en tiempo real (`engine/simulation.py`):**
  - **Bootstrap Empírico por Bloques** de $h$ días consecutivos (preserva rachas de volatilidad y colas reales sin supuestos paramétricos) con ajuste automático $\min(h, H)$ para horizontes cortos.
  - **Movimiento Browniano Geométrico (MBG)** 100% vectorizado en NumPy respetando la identidad de Itô.
  - **Tiempos de paro (*first-passage times*):** Probabilidad de alcanzar una meta de ganancia o tocar un límite de pérdida en cualquier punto antes del horizonte, más probabilidades de barreras competitivas.
- **UX de Revelación Progresiva (`ui/` + `app.py`):**
  - Una sola pantalla vertical limpia sin pestañas por perfil: tarjeta ejecutiva en español claro (Capa 1), abanico futuro `P10 / P50 / P90` en dinero real (Capa 2) y acordeones colapsables `"Ver más detalles (Modo Pro)"` (Capa 3).

---

## Estructura del Proyecto

```text
quant-portfolio-agent/
├── app.py                    # Orquestador Streamlit de pantalla única
├── ARCHITECTURE.md           # Diseño modular y hoja de ruta v0.1 -> v0.4
├── requirements.txt          # Dependencias compatibles con Python 3.10 - 3.12+
├── data/
│   └── market_data.py        # Ingesta yfinance, validaciones y rendimientos multi-periodo
├── engine/
│   ├── risk.py               # VaR/CVaR cola izquierda, t-Student MLE y momentos
│   ├── simulation.py         # Block Bootstrap, MBG vectorizado y tiempos de paro
│   ├── verdict.py            # Reglas transparentes del semáforo en español humano
│   ├── fundamentals.py       # [Stub v0.2] Contratos de múltiplos y salud financiera
│   ├── portfolio.py          # [Stub v0.3] Contratos multi-activo y Markowitz
│   ├── diagnostics.py        # [Stub v0.4] Contratos STL, ADF, Ljung-Box y ARCH-LM
│   ├── timeseries.py         # [Stub v0.4] Contratos GARCH(1,1)-t y ARIMA condicional
│   ├── survival.py           # [Stub v0.4] Contratos Kaplan-Meier sobre drawdowns
│   └── options.py            # [Stub v0.4] Contratos BSM, CRR y Longstaff-Schwartz OOS
├── ui/
│   ├── summary_card.py       # Capa 1: Semáforo y pérdida esperada en dinero real
│   ├── projection_view.py    # Capa 2: Abanico Plotly P10/P50/P90 y cruce de metas
│   └── pro_details.py        # Capa 3: Acordeones técnicos Modo Pro
└── tests/
    ├── test_risk.py          # Pruebas de invariantes CVaR <= VaR, signos y fallback MLE
    └── test_simulation.py    # Pruebas deterministas, tiempos de paro y benchmark < 2s
```

---

## Instalación y Uso Local

### 1. Crear y activar entorno virtual

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Ejecutar la aplicación web

```bash
streamlit run app.py
```

### 3. Ejecutar las pruebas unitarias

```bash
pytest -v
```
