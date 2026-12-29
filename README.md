# Quant Portfolio Agent (v0.2)

Aplicación web multipágina en **Python + Streamlit** diseñada como analista cuantitativo de riesgo, explorador de mercado y gestor de portafolio multi-divisa conectado a datos reales de mercado (`yfinance`). Combina una interfaz fintech clara —pensada para cualquier persona que quiera explorar instrumentos y entender su riesgo en dinero real— con un motor estadístico riguroso y modular listo para escalar hacia análisis fundamental, optimización multi-activo y econometría financiera avanzada.

> **Aviso Importante (Uso Educativo — No es Asesoría Financiera):**  
> Este software tiene fines estrictamente educativos, académicos y de análisis cuantitativo. Ningún resultado, semáforo, métrica de riesgo (VaR/CVaR), valuación de cartera ni simulación estocástica constituye una recomendación personalizada de compra, venta o retención de valores financieros. El desempeño histórico no garantiza rendimientos futuros.

---

## Novedades y Funcionalidades (v0.2)

### Experiencia Multipágina y Tema Dual
- **Navegación superior unificada (`st.navigation`):** tres vistas coordinadas (`Mercado`, `Mi Portafolio` y `Trading`) que comparten estado en sesión (`selected_ticker`, horizonte y tema activo).
- **Tema dual Claro / Oscuro (`ui/styles.py`):** alternancia instantánea desde la barra lateral con paleta centralizada, tablas temáticas, controles segmentados, tarjetas con tipografía tabular (`tabular-nums`) y gráficas Plotly sincronizadas mediante `get_plotly_theme()`.

### 1. Vista `Mercado` (`ui/views/market.py` + `data/market_overview.py`)
- **Portada editorial adaptativa:** banner hero con imagen local optimizada y codificada en base64 en memoria (`assets/market_hero.jpg`), desenfoque sutil, velo degradado adaptable a Claro/Oscuro, crédito discreto a Pixabay y respaldo automático en SVG si la imagen no está presente.
- **Doble cinta bursátil en vivo:** marquesina continua en direcciones opuestas con índices, acciones, ETFs, FIBRAs y divisas deduplicados.
- **4 referencias principales:** `S&P 500 (^GSPC)`, `NASDAQ 100 (^NDX)`, `IPC México (^MXX)` y tipo de cambio `USD/MXN (MXN=X)`.
- **Catálogo curado de 18 instrumentos en 4 categorías:** ETFs, Acciones, FIBRAs y Divisas, con caché de 5 minutos (`@st.cache_data(ttl=300)`), aislamiento de fallos por símbolo, guía educativa colapsable y buscador libre para enviar cualquier símbolo de Yahoo Finance directo a `Trading`.

### 2. Vista `Mi Portafolio` (`ui/views/portfolio.py` + `data/portfolio_service.py`)
- **Estado aislado por sesión:** cada usuario mantiene sus posiciones en `st.session_state["portfolio_positions"]`, listo para múltiples visitantes simultáneos en Streamlit Cloud sin sobrescribirse entre sí.
- **Valuación en vivo multi-divisa (`MXN`, `USD`, `COP`):** conversión automática triangulada mediante tipos de cambio en vivo (`MXN=X`, `COP=X`) con caché de 5 minutos y respaldos seguros ante fallos individuales de precio o divisa.
- **Inicio en 1 clic:** tarjeta de bienvenida con botón **"Cargar cartera de ejemplo"** (`VOO`, `NVDA`, `IVVPESO.MX`, `FUNO11.MX`) para explorar la vista al instante.
- **Resumen ejecutivo y visualización interactiva:** tarjeta protagonista (*Total invertido*) + 3 métricas secundarias (*Lo que aportaste*, *Ganancia o pérdida* con delta `%` y *Activos en tu cartera*), acompañadas de dos gráficas Plotly duales Claro/Oscuro (dona de distribución porcentual y barras horizontales de P&L por activo).
- **Detalle y gestión completa:** tabla temática con envío rápido de cualquier activo a `Trading`, alta/edición/eliminación manual con consolidación por costo promedio ponderado e importación/exportación validada en **CSV** y **Excel (`.xlsx`)** (incluyendo respaldo y plantilla vacía).

### 3. Vista `Trading` (`ui/views/analyzer.py` + `engine/` + `export/`)
- **Horizonte de simulación flexible (`ui/horizon.py`):** selección intuitiva en **Días**, **Meses** o **Años** convertida automáticamente a días hábiles bursátiles (`1 mes = 21`, `1 año = 252`, rango `[5, 1260]`).
- **Motor de riesgo de cola izquierda (`engine/risk.py`):**
  - Estadísticos descriptivos anualizados, asimetría (*skewness*) y curtosis total de Pearson (referencia Normal = `3.0`).
  - Estimación por máxima verosimilitud (MLE) de distribución **$t$-Student** con respaldo automático (*fallback*) al método empírico cuando $\nu \le 2.1$ o ante falta de convergencia.
  - Cálculo estricto sobre la cola izquierda de **VaR** y **CVaR (*Expected Shortfall*)** por tres métodos (Normal, $t$-Student MLE y Empírico), garantizando matemáticamente $\text{CVaR} \le \text{VaR}$ y traduciendo pérdidas a dinero real mediante $\Delta V = M_0(\exp(r) - 1)$.
- **Simuladores Monte Carlo vectorizados (`engine/simulation.py`):**
  - **Bootstrap Empírico por Bloques** de $h$ días consecutivos (preserva rachas de volatilidad y colas reales sin supuestos paramétricos) con ajuste automático $\min(h, H)$ para horizontes cortos.
  - **Movimiento Browniano Geométrico (MBG)** 100% vectorizado en NumPy respetando la identidad de Itô.
  - **Tiempos de paro (*first-passage times*):** probabilidad de alcanzar una meta de ganancia o tocar un límite de pérdida antes del horizonte y probabilidades de barreras competitivas.
- **Revelación progresiva y reportes en memoria (`export/reports.py`):** semáforo ejecutivo en español claro (Capa 1), abanico futuro `P10 / P50 / P90` en dinero real (Capa 2), acordeones técnicos **Modo Pro** (Capa 3) y descarga directa de reportes en **PDF** y **Excel (`.xlsx`)**.

---

## Estructura del Proyecto

```text
quant-portfolio-agent/
├── app.py                              # Entrypoint multipágina, estado compartido y tema dual
├── ARCHITECTURE.md                     # Diseño modular y hoja de ruta v0.1 -> v0.4
├── README.md                           # Documentación principal del repositorio (v0.2)
├── requirements.txt                    # Dependencias compatibles con Python 3.10 - 3.12+
├── .streamlit/
│   └── config.toml                     # Configuración base del tema claro en Streamlit
├── assets/
│   └── market_hero.jpg                 # Ilustración editorial del hero de Mercado (vía Pixabay)
├── data/
│   ├── market_data.py                  # Ingesta yfinance, normalización y rendimientos multi-periodo
│   ├── market_overview.py              # Panorama de mercado, 4 referencias y catálogo de 18 activos
│   └── portfolio_service.py            # Valuación multi-divisa (MXN/USD/COP), ejemplo e I/O CSV/XLSX
├── engine/
│   ├── risk.py                         # VaR/CVaR cola izquierda, t-Student MLE y momentos
│   ├── simulation.py                   # Block Bootstrap, MBG vectorizado y tiempos de paro
│   ├── verdict.py                      # Reglas transparentes del semáforo en español humano
│   ├── fundamentals.py                 # [Stub] Contratos de múltiplos y salud financiera
│   ├── portfolio.py                    # [Stub v0.3] Contratos multi-activo y Markowitz
│   ├── diagnostics.py                  # [Stub v0.4] Contratos STL, ADF, Ljung-Box y ARCH-LM
│   ├── timeseries.py                   # [Stub v0.4] Contratos GARCH(1,1)-t y ARIMA condicional
│   ├── survival.py                     # [Stub v0.4] Contratos Kaplan-Meier sobre drawdowns
│   └── options.py                      # [Stub v0.4] Contratos BSM, CRR y Longstaff-Schwartz OOS
├── export/
│   └── reports.py                      # Generación en memoria de reportes ejecutivos PDF y Excel
├── ui/
│   ├── styles.py                       # Sistema visual fintech Claro/Oscuro, CSS y tema Plotly
│   ├── horizon.py                      # Conversión de horizontes Días / Meses / Años a días hábiles
│   ├── summary_card.py                 # Capa 1: Semáforo y pérdida esperada en dinero real
│   ├── projection_view.py              # Capa 2: Abanico Plotly P10/P50/P90 y cruce de metas
│   ├── pro_details.py                  # Capa 3: Acordeones técnicos Modo Pro
│   └── views/
│       ├── market.py                   # Vista Mercado: hero base64, doble cinta y catálogo
│       ├── portfolio.py                # Vista Mi Portafolio: métricas, Plotly y CRUD CSV/XLSX
│       └── analyzer.py                 # Vista Trading: flujo data/ -> engine/ -> ui/ y exportación
└── tests/
    ├── conftest.py                     # Fixtures deterministas con semilla fija
    ├── test_risk.py                    # Invariantes CVaR <= VaR, signos y fallback MLE
    ├── test_simulation.py              # Reproducibilidad, tiempos de paro y benchmark < 2s
    ├── test_export.py                  # Validación de reportes PDF y libros Excel en memoria
    ├── test_ui_smoke.py                # Pruebas de humo multipágina con AppTest y cero emojis
    ├── test_block2_market_and_horizons.py  # Catálogo, marquee, horizontes y CSS oscuro
    └── test_block3_portfolio_and_hero.py   # Hero base64/SVG, multi-divisa, CSV/XLSX y Mi Portafolio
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
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Ejecutar la aplicación web

```bash
streamlit run app.py
```

---

## Pruebas Automatizadas

La suite cuenta con **32 pruebas automatizadas en verde** que cubren los motores cuantitativos, la exportación PDF/Excel, el panorama de mercado, el hero base64/SVG, la valuación multi-divisa, la importación/exportación CSV/XLSX y la navegación multipágina con `streamlit.testing.v1.AppTest`. Todas las pruebas corren **100% con mocks y sin dependencia de red**:

```bash
pytest -v
```

---

## Créditos

- **Imagen de portada (`assets/market_hero.jpg`):** [Ilustración vía Pixabay](https://pixabay.com/illustrations/ai-generated-hands-digital-8915025/).
- **Datos de mercado:** cotizaciones históricas y recientes obtenidas mediante `yfinance` con fines exclusivamente educativos.
