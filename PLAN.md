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

- **Objetivo:** catálogo local por nombre y símbolo; cualquier divisa ISO que Yahoo cubra, con triangulación vía USD, subunidades y último dato con fecha.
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

- **Objetivo:** controles arriba, gráfica limpia, veredicto en español y Modo Pro desplegable. Separar "escenarios del plazo" de "riesgo de un día" (VaR/CVaR). Aclarar que se simula por monto, aunque no alcance para un título completo.
- **Archivos:** `ui/`, `services/`. Protegidos `engine/`, `export/`.
- **pytest:** valores iniciales en MXN, ambas frecuencias, Pro cerrado por defecto y descargas disponibles.
- **Visual:** la primera vista a 390 px muestra controles y resultado sin saturarse.

### 8. Comparador

- **Objetivo:** comparar dos instrumentos dentro del Simulador, con el mismo monto, plazo y aportación.
- **Archivos:** `ui/`, `services/`. Protegidos `engine/`, `export/`.
- **pytest:** dos activos con datos simulados y manejo de datos insuficientes.
- **Visual:** comparación legible a 390 px.

### 9. Mi Portafolio

- **Objetivo:** corregir los errores listados en el bloque 0, pulir móvil, mostrar Mi lista y agregar Deshacer.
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
