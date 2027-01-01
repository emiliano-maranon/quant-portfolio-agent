# Plan de montaje: Beta v0.3

Plan unificado del repositorio [emiliano-maranon/quant-portfolio-agent](https://github.com/emiliano-maranon/quant-portfolio-agent). Las decisiones están cerradas con la diseñadora; no se reabren sin que el equipo lo pida.

## Usuario principal

**José Luis:** estudiante de ingeniería de último semestre, trabaja medio tiempo y tiene unos $2,000 MXN ahorrados. No teme a los números, pero tiene poco tiempo y nada de paciencia para pantallas saturadas. Necesita acciones concretas y honestas en MXN. Lo técnico es una capa opcional.

## Decisiones cerradas

1. Tres vistas: Mercado (portada), Mi Portafolio y Simulador, con Comparador adentro. Sin pestaña de Inicio; a lo mucho un aviso ligero de primera visita en móvil.
2. Sin interruptor Aprender/Pro en la barra. Aprender y Ayuda van en Ajustes de usuario, con un aviso inicial que abre Aprender en ventana. La IA para dudas queda para el futuro.
3. Modo Pro vive en el Simulador, en el desplegable "Ver datos técnicos y colas (Modo Pro)": colas, Monte Carlo avanzado y exportación PDF/Excel.
4. Mercado: encabezado estático, buscador centrado y contenido equilibrado. Flujo: Buscar, ficha, Simular o Agregar a Mi lista.
5. Simulador: monto, plazo y aportación semanal o mensual arriba. Gráfica limpia de línea o área con tooltip. Montos de ejemplo en MXN ($2,000 iniciales, $100 semanales).
6. Mi Portafolio conserva su concepto: corregir errores, pulir móvil, sumar Mi lista y Deshacer.
7. Beta con importar y exportar. `services/` queda preparado para sesión y guardado seguro en la siguiente fase.
8. Se puede crear o modificar en `engine/` si mejora el sistema y `pytest` sigue en verde.

## Reglas para todos los bloques

- Un bloque por rama y por sesión; se cierra antes de abrir otro.
- `export/` está protegido. `engine/` solo se toca en los bloques que lo indican.
- Cada bloque puede agregar o actualizar pruebas en `tests/` y debe anotar su avance en `PLAN.md`.
- `pytest` en verde, con mocks y sin red. No se borran ni se debilitan pruebas para que pasen.
- Sin emojis como íconos; contraste alto en claro y oscuro.
- Validación visual: capturas a 390 y 1440 px, en claro y oscuro.

## Orden de bloques

Cada número depende de los anteriores. El bloque 0 corre en paralelo y debe estar aprobado antes del 5 y del 7.

### 0. Diseño

- **Objetivo:** wireframes a 390 y 1440 px de Mercado, ficha y Simulador; `DESIGN.md`; lista de errores actuales de Mi Portafolio.
- **Archivos:** `DESIGN.md`. Protegido todo el código.
- **pytest:** no aplica.
- **Visual:** aprobación de la diseñadora.

### 1. Base

- **Objetivo:** fijar la versión de Streamlit, hora de Ciudad de México, quitar "tiempo real", alertas legibles y `st.toast`.
- **Archivos:** `requirements.txt`, `data/market_overview.py`, `ui/styles.py`, `ui/views/`. Protegidos `engine/`, `export/`.
- **pytest:** prueba de zona horaria con reloj simulado.
- **Visual:** hora y alertas correctas.

### 2. Servicios

- **Objetivo:** crear `services/` sin Streamlit: orquestación, estado del portafolio y de Mi lista, e interfaz de guardado (hoy en sesión, después base de datos).
- **Archivos:** `services/`, `app.py`, `ui/views/`. Protegidos `engine/`, `export/`.
- **pytest:** mismas cifras antes y después; contrato de guardado y aislamiento entre sesiones.
- **Visual:** sin cambios.

### 3. Navegación

- **Objetivo:** barra superior, cero `st.sidebar`, moneda visible y Ajustes con tema. Los controles laterales pasan al cuerpo de cada vista. "Trading" pasa a "Simulador".
- **Archivos:** `app.py`, `ui/`. Protegidos `engine/`, `export/`, `data/`.
- **pytest:** rutas y tema; ningún control perdido.
- **Visual:** ningún panel lateral aparece en móvil ni en escritorio.

### 4. Catálogo y divisas

- **Objetivo:** catálogo local por nombre y símbolo; cualquier divisa ISO que Yahoo cubra, con triangulación vía USD, subunidades y último dato con fecha. El selector de moneda debe funcionar como buscador con escritura libre más una lista amplia de divisas ISO más usadas como sugerencias (`MXN`, `USD`, `EUR`, `BRL`, `GBP`, `COP`, etc.).
- **Archivos:** `data/`, `services/`, selector de moneda en `ui/`. Protegidos `engine/`, `export/`.
- **pytest:** par directo, triangulado, ausente, vencido y subunidades.
- **Visual:** selector usable y aviso claro cuando no hay dato.

### 5. Mercado y ficha

- **Objetivo:** encabezado estático y buscador centrado; retirar cinta e imagen de portada; ficha con Simular y Agregar a Mi lista.
- **Archivos:** `ui/views/market.py`, `ui/styles.py`, `services/`, `assets/`. Protegidos `engine/`, `export/`.
- **pytest:** flujo buscar, ficha y ambas acciones; sustituir las pruebas de la cinta.
- **Visual:** comparación contra el wireframe.

### 6. Matemática de aportaciones

- **Objetivo:** aportación semanal o mensual, Modo Meta y comparación contra $0, de 1 a 30 años, sin interfaz. Definir cómo se trata el tipo de cambio al simular en MXN un activo en otra divisa.
- **Archivos:** `engine/`, `services/`. Protegidos `export/`, `ui/`.
- **pytest:** semilla fija; con aportación 0 coincide con el cálculo actual; total aportado correcto en ambas frecuencias.
- **Visual:** no aplica.

### 7. Simulador

- **Objetivo:** controles arriba, gráfica limpia, veredicto en español y Modo Pro desplegable. Separar "escenarios del plazo" de "riesgo de un día" (VaR/CVaR). Aclarar que se simula por monto, aunque no alcance para un título completo. Optimización móvil de gráficas Plotly a 390 px (márgenes/etiquetas que no choquen y/o contenedor deslizable horizontal cuando la densidad lo requiera para que nunca se aplasten).
- **Archivos:** `ui/`, `services/`. Protegidos `engine/`, `export/`.
- **pytest:** valores iniciales en MXN, ambas frecuencias, Pro cerrado por defecto y descargas disponibles.
- **Visual:** la primera vista a 390 px muestra controles y resultado sin saturarse.

### 8. Comparador

- **Objetivo:** comparar dos instrumentos dentro del Simulador, con el mismo monto, plazo y aportación.
- **Archivos:** `ui/`, `services/`. Protegidos `engine/`, `export/`.
- **pytest:** dos activos con datos simulados y manejo de datos insuficientes.
- **Visual:** comparación legible a 390 px.

### 9. Mi Portafolio

- **Objetivo:** corregir los errores listados en el bloque 0, pulir móvil, mostrar Mi lista y agregar Deshacer. Optimización móvil de gráficas Plotly a 390 px (márgenes/etiquetas que no choquen y/o contenedor deslizable horizontal cuando la densidad lo requiera para que nunca se aplasten).
- **Archivos:** `ui/views/portfolio.py`, `ui/styles.py`, `services/`, `data/portfolio_service.py`. Protegidos `engine/`, `export/`.
- **pytest:** deshacer cada acción; importar y exportar sin pérdida.
- **Visual:** tabla y acciones usables a 390 px.

### 10. Aprender y primera visita

- **Objetivo:** aviso inicial, ventana de Aprender con contenido guiado, y Ayuda, desde Ajustes.
- **Archivos:** `app.py`, `ui/`. Protegidos `engine/`, `export/`, `data/`.
- **pytest:** el aviso sale una vez por sesión; Aprender abre desde ambos puntos.
- **Visual:** ventana legible y fácil de cerrar en móvil.

### 11. Cierre de la Beta

- **Objetivo:** recorrido completo como José Luis, correcciones menores, `README.md` y `ARCHITECTURE.md`.
- **Archivos:** documentación y correcciones acordadas. Protegidos `engine/`, `export/`.
- **pytest:** suite completa.
- **Visual:** capturas finales de las tres vistas.

## Después de la Beta

- **Cuentas:** inicio de sesión con un proveedor externo (sin guardar contraseñas), base de datos sobre la interfaz del bloque 2, aislamiento por usuario, borrado de datos y aviso de privacidad.
- **v0.4:** `diagnostics.py`, `timeseries.py`, `survival.py` y `options.py` en `engine/`, según `ARCHITECTURE.md`.

## Avance

### Bloque 1 — Base (`feat/v0.3-b1-base`)

- **Archivos modificados:** `requirements.txt`, `data/market_overview.py`, `ui/styles.py`, `ui/views/market.py`, `ui/views/portfolio.py`, `tests/test_block1_v03_base.py`, `PLAN.md`.
- **Resumen:**
  - Se fijó `streamlit==1.68.0` y se agregó `tzdata>=2024.1` en `requirements.txt`.
  - Se incorporó zona horaria `America/Mexico_City` con funciones puras (`format_cdmx_time`, `format_cdmx_updated_label`) e inyección de reloj (`now`) en `build_market_overview`, mostrando hora explícita `CDMX` en `Mercado`.
  - Se eliminaron las menciones engañosas de "tiempo real" en `ui/views/market.py` y `ui/views/portfolio.py` por "precios de mercado actualizados".
  - Se corrigió el CSS de alertas (`[data-testid="stAlert"]` / `[data-testid="stAlertContainer"]`) y `[data-testid="stToast"]` en `ui/styles.py` con alto contraste en Claro y Oscuro, y se migraron confirmaciones transitorias a `st.toast` (con íconos Material, sin emojis).
  - Se añadieron pruebas unitarias de zona horaria con reloj simulado, copia sin "tiempo real", CSS de alertas/toasts y flujo UI sin red.
- **pytest:** `38 passed, 57 warnings in 18.25s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).

### Bloque 2 — Servicios (`feat/v0.3-b2-services`)

- **Archivos creados:** `services/__init__.py`, `services/storage.py`, `services/analysis_service.py`, `services/market_service.py`, `services/portfolio_service.py`, `tests/test_block2_v03_services.py`.
- **Archivos modificados:** `app.py`, `ui/views/analyzer.py`, `ui/views/market.py`, `ui/views/portfolio.py`, `PLAN.md`.
- **Resumen:**
  - Se creó la capa `services/` 100 % desacoplada de `streamlit` y de `ui/` como único punto de coordinación entre `app.py` / `ui/views/` y las capas de dominio (`data/` y `engine/`).
  - Se definió el protocolo `UserStateStore` y el adaptador `SessionStateStore` respaldado en `MutableMapping[str, Any]` (`services/storage.py`), aislando por sesión las posiciones de `Mi Portafolio`, la moneda base y las operaciones de `Mi lista` (listar, agregar normalizado sin duplicados, eliminar y verificar pertenencia), preparado para futura persistencia en base de datos por `user_id`.
  - Se centralizó la orquestación determinista de análisis/simulación (`services/analysis_service.py`), panorama/catálogo de mercado (`services/market_service.py`) y valuación/CRUD/importación-exportación de portafolio (`services/portfolio_service.py`), inyectando los adaptadores de caché `@st.cache_data` (TTL de 5 min en Mercado y Portafolio; 1 h en Trading) desde la capa `ui/views/` con cero cambios visuales.
  - Se agregaron pruebas estructurales de AST (cero `import streamlit` en `services/` y cero acceso directo de vistas a `data/` o `engine/`), paridad numérica exacta frente a `data/` + `engine/`, contrato CRUD de almacenamiento/sustitución tipo BD y aislamiento estricto entre sesiones.
- **pytest:** `45 passed, 63 warnings in 19.37s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).

### Bloque 3 — Navegación (`feat/v0.3-b3-navigation`)

- **Archivos creados:** `tests/test_block3_v03_navigation.py`.
- **Archivos modificados:** `app.py`, `ui/styles.py`, `ui/views/market.py`, `ui/views/portfolio.py`, `ui/views/analyzer.py`, `ui/horizon.py`, `ui/pro_details.py`, `tests/test_block2_market_and_horizons.py`, `tests/test_block3_portfolio_and_hero.py`, `PLAN.md`.
- **Resumen:**
  - Se eliminó por completo todo uso de `st.sidebar` en `app.py` y `ui/`, configurando `st.set_page_config(..., initial_sidebar_state="collapsed")` y agregando reglas CSS en `ui/styles.py` para ocultar cualquier contenedor o botón residual (`[data-testid="stSidebar"]`, `[data-testid="collapsedControl"]`, `[data-testid="stSidebarCollapsedControl"]`, `[data-testid="stExpandSidebarButton"]`) tanto a 390 px como a 1440 px.
  - Se consolidó **una única barra superior** (`qpa_topbar`) con `st.navigation(..., position="hidden")`, sin doble barra ni recorte superior bajo el header fijo de Streamlit (`padding-top: 4.5rem`): en escritorio (`> 768px`) usa un CSS Grid de 3 zonas (`1fr auto 1fr`) que centra exactamente `Mercado`, `Mi Portafolio` y `Simulador` y alinea a la derecha moneda + `Ajustes` con separación propia sin solapamiento; en móvil (`<= 768px`) se organiza en 2 filas explícitas (Fila 1 con los nombres completos `Mercado`, `Mi Portafolio` y `Simulador` sin truncar a iniciales; Fila 2 con selector de moneda y `Ajustes` lado a lado en proporción 46/54).
  - Se retiró el selector duplicado `Moneda base` del cuerpo de `Mi Portafolio` para que la divisa activa (`MXN`, `USD`, `COP`) se gobierne desde el selector único de la barra superior junto a `Ajustes` (`st.popover` con `:material/settings:` y cambio de tema **Claro / Oscuro**), puliendo el contraste en Modo Oscuro para `st.selectbox` (React Aria + BaseWeb), `st.toggle` apagado, íconos `?` (`stTooltipIcon` con `fill: none`) y textos secundarios (`#AAB4C8`).
  - Se habilitó soporte táctil móvil para todos los íconos de ayuda `?` (`[data-testid="stTooltipIcon"]`) mediante un puente ligero de foco táctil (`pointerdown` sobre `touch`/`pen`) y `z-index: 1000050`, evitando que el tooltip se cancele al levantar el dedo o altere toggles adyacentes.
  - Se creó `render_dismissible_warning` en `ui/styles.py` para alertas amarillas cerrables con botón `X` (`:material/close:`) en la misma fila superior incluso a 390 px (integrado en `Mercado` junto al botón limpio `"Simular"`), se migraron al 100 % los controles del antiguo sidebar al cuerpo de cada vista sin perder ninguno y se anotaron en los Bloques 4, 7 y 9 los acuerdos de buscador libre ISO y optimización móvil de gráficas Plotly.
- **pytest:** `52 passed, 81 warnings in 32.43s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).


### Bloque 4 — Catálogo y divisas (`feat/v0.3-b4-catalog-fx`)

- **Archivos creados:** `data/catalog.py`, `data/fx.py`, `tests/test_block4_v03_catalog_fx.py`.
- **Archivos modificados:** `app.py`, `data/market_data.py`, `data/portfolio_service.py`, `services/__init__.py`, `services/market_service.py`, `services/portfolio_service.py`, `services/storage.py`, `ui/styles.py`, `ui/views/portfolio.py`, `tests/test_block2_v03_services.py`, `tests/test_block3_portfolio_and_hero.py`, `PLAN.md`.
- **Resumen:**
  - `data/catalog.py`: catálogo local curado (ETFs EE.UU./globales y BMV como `NAFTRAC.MX`, `CETETRC.MX`, `UDITRAC.MX`; acciones EE.UU., LATAM y BMV; FIBRAs; índices y oro; pares FX), cada entrada con `symbol`, `name`, `category`, `currency` y `aliases` sin acentos. `search_catalog(query, category=None, limit=20)` es pura, sin red, insensible a mayúsculas y acentos, y ordena: ticker exacto > raíz/prefijo de ticker > nombre/alias exacto > prefijo > subcadena/tokens. Expuesto vía `services/market_service.py` (sin tocar la vista `Mercado`).
  - `data/fx.py`: 30 divisas ISO (`code`, `name_es`, `symbol`, `aliases`, `is_featured`; destacadas `MXN, USD, EUR, BRL, GBP, COP, CAD, JPY, CHF, CLP, PEN`). Subunidades sensibles a mayúsculas antes de `.upper()`: `GBp`/`GBX` -> `GBP x 0.01`, `ZAc`/`ZAC` -> `ZAR x 0.01`, `ILA`/`ILX` -> `ILS x 0.01`; `GBP`, `ZAR` e `ILS` conservan factor `1.0`. Triangulación `A -> USD -> B` con candidatos ordenados por divisa (directos `USD{CCY}=X` / `{CCY}=X`, invertidos `EURUSD=X`, `GBPUSD=X`, `AUDUSD=X`, `NZDUSD=X`, `{CCY}USD=X`), fecha del último dato (`as_of_date`), detección de dato vencido (`is_stale`), respaldo opcional y estado trazable (`ok` / `stale` / `fallback` / `unavailable`) sin lanzar excepciones salvo `strict=True`.
  - `data/portfolio_service.py` y `services/`: aceptan cualquier divisa ISO del catálogo (se eliminó la restricción `MXN/USD/COP`); las posiciones admiten subunidades (`GBp`) y la moneda base solo ISO principal. Paridad intacta en `MXN`, `USD` y `COP`.
  - `qpa_topbar`: el selector cerrado se reemplazó por un popover compacto que muestra el código activo (ej. `MXN`), sugerencias rápidas en rejilla 3x3, búsqueda libre por nombre/país/código (`euro`, `brasil`, `libra`, `japon`, `BRL`) y catálogo ISO completo; al elegir se actualiza `SessionStateStore` y se refresca `Mi Portafolio`. Se conservan la fila única de 1440 px y las 2 filas de 390 px (46/54), con contraste en Claro y Oscuro.
  - Corrección encontrada en la auditoría: `normalize_ticker` convertía sufijos de bolsa de una letra en clase accionaria (`AZN.L` -> `AZN-L`); ahora preserva `.L` (Londres) y `.T` (Tokio), y se mantiene `brk.b` -> `BRK-B`.
  - Pruebas previas ajustadas (no debilitadas): las aserciones que esperaban que `EUR` fuera rechazado ahora verifican el rechazo de un código inválido (`XYZ`), porque `EUR` pasó a ser válido por requisito de este bloque.
- **pytest:** `59 passed, 81 warnings in 32.70s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).

### Bloque 5 — Mercado y ficha (`feat/v0.3-b5-market`)

- **Archivos creados:** `tests/test_block5_v03_market.py`.
- **Archivos modificados:** `services/__init__.py`, `services/market_service.py`, `ui/styles.py`, `ui/summary_card.py`, `ui/views/market.py`, `tests/test_block2_market_and_horizons.py`, `tests/test_block3_portfolio_and_hero.py`, `tests/test_block3_v03_navigation.py`, `PLAN.md`.
- **Archivos eliminados:** `assets/market_hero.jpg`.
- **Resumen:**
  - Se retiraron de `Mercado`, `ui/styles.py` y `assets/` el hero pesado con imagen de Pixabay (`assets/market_hero.jpg`, `.qpa-market-hero*`) y la doble cinta bursátil animada (`.qpa-marquee*`, `@keyframes qpa-marquee-scroll*`), reemplazándolos por un encabezado editorial estático (`qpa-market-header`) con insignia `Actualizado HH:MM CDMX` y botón compacto `Actualizar` (`:material/refresh:`, `st.toast`) alineados en la misma fila superior.
  - Se conectó el buscador centrado (`qpa_market_search_panel`) al catálogo local vía `services/market_service.py` (`MarketAssetSheet`, `MarketSearchResponse`, `resolve_market_query_to_symbol`, `search_market_assets`, `build_market_asset_sheet`, `build_watchlist_sheets`) para buscar por nombre común, alias o símbolo (`"apple"`, `"sp500"`, `"nvidia"`, `"walmart"`, `"VOO"`) sin llamadas de red, con proporciones amplias que muestran `Ficha`, `Mi lista` y `Simular` completos en 1440 px y 390 px, soporte directo para símbolos libres de Yahoo Finance (ej. `"PLTR"`) y alerta amarilla cerrable con `X`.
  - Se diseñó la **Ficha del activo** (`qpa_market_asset_sheet`) como una sola superficie sobria con borde fino de `1px` (sin cajas anidadas ni repetición de textos del encabezado): datos esenciales a la izquierda (símbolo, nombre, categoría/divisa discretas, precio, `1D` / `30D`, descripción breve) y las dos acciones limpias a la derecha (**Abrir en Simulador** y **Agregar / Quitar de Mi lista**).
  - Se eliminaron las barras laterales gruesas de color (`border-left: 4px solid ...`) en tarjetas de `ui/styles.py` y `ui/summary_card.py` en favor de bordes neutros de `1px`, reservando el color de estado para insignias compactas.
  - Se habilitó la sección dedicada de **Mi lista** en `Mercado` respaldada en `SessionStateStore` (estado vacío claro, prevención de duplicados, aislamiento por sesión, `Ficha`, `Quitar` y **Simular**), además del centrado exacto del texto en las 3 cápsulas móviles de `qpa_topbar` (`<= 768px`) y envoltura limpia de `stSegmentedControl` a 390 px.
  - Ajustes mínimos documentados en pruebas previas: las aserciones sobre clases retiradas (`.qpa-market-hero*`, `.qpa-marquee*`) y el subtítulo eliminado `#### Acceso rápido` se actualizaron en `test_block2_market_and_horizons.py`, `test_block3_portfolio_and_hero.py` y `test_block3_v03_navigation.py` sin debilitar pruebas de lógica, fallback ni portafolio.
- **pytest:** `64 passed, 90 warnings in 28.62s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).

### Bloque 6 — Matemática de aportaciones (`feat/v0.3-b6-contributions`)

- **Archivos creados:** `engine/contributions.py`, `engine/currency.py`, `tests/test_block6_v03_contributions.py`.
- **Archivos modificados:** `engine/simulation.py`, `services/analysis_service.py`, `services/__init__.py`, `PLAN.md`.
- **Resumen:**
  - `engine/contributions.py`: calendario determinista en base de `252` días hábiles/año hasta `30` años (`7,560` días hábiles) para `"none"`, `"weekly"` (`t_k = 5k`), `"biweekly"` (`t_k = floor(21k / 2)`, 24 quincenas/año) y `"monthly"` (`t_k = 21k`, 12/año) más alias en español. Cada depósito ocurre al cierre de `t_k` bajo la recurrencia `V_t = V_{t-1} * exp(r_t) + a_t` y `C_t = C_{t-1} + a_t`, vectorizada por segmentos sobre `N` trayectorias. Permite `initial_investment == 0.0` siempre que exista al menos un depósito dentro del horizonte.
  - `engine/simulation.py`: extensión retrocompatible de `simulate_gbm_paths`, `simulate_block_bootstrap_paths`, `compute_stopping_times` y `run_simulation_report` con **paridad bit a bit** cuando `periodic_contribution == 0` o `contribution_frequency == "none"`. Regla de *stopping times* con DCA evaluada contra `C_t` solo en días con `C_t > 0` (`V_t >= C_t * (1 + g)` y `V_t <= C_t * (1 - l)`), evitando disparos falsos por depósitos o divisiones por cero.
  - Contrato de salida enriquecido en `SimulationReport`: `initial_investment`, `periodic_contribution`, `contribution_frequency`, `num_contributions`, `total_contributed`, `contributed_path`, `contribution_outcome` (percentiles P10/P50/P90 de `V_T` y ganancia neta `V_T - C_T`, `P(V_T > C_T)`), `baseline_comparison` (comparación pareada contra aportación `$0` con la misma semilla) y **Modo Meta** (`GoalMetrics` vía `goal_amount` y `solve_contribution_for_goal` para resolver la aportación mínima con probabilidad objetivo).
  - `engine/currency.py` y `services/analysis_service.py`: convención explícita de tipo de cambio al simular en la divisa del inversionista (`P^inv_t = P_t * X_t`, alineación *as-of* con `ffill` y `r^inv_t = r_t + ln(X_t / X_{t-1})`), propagación completa en `services/` (`preview_contribution_plan`, `resolve_simulation_log_returns`, `solve_goal_contribution`, `risk_reference_amount` usando la primera aportación cuando `initial_investment == 0`), manteniendo `0` importaciones de `streamlit`/`ui` y `0` cambios en `ui/`, `app.py`, `data/` y `export/`.
- **pytest:** `104 passed, 165 warnings in 32.26s` (`C:\quant-portfolio-agent\.venv\Scripts\python.exe -m pytest -v`).
