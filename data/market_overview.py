"""
Panorama de mercado en vivo y catálogo curado (`data/market_overview.py`).

Diseño arquitectónico:
    - Consulta cotizaciones recientes con `yfinance` y las cachea por 5 minutos
      (`@st.cache_data(ttl=300, show_spinner=False)`).
    - Aísla errores por símbolo: si un ticker falla por red, falta de datos o
      mantenimiento del proveedor, el resto del tablero sigue operando sin lanzar
      excepciones hacia la interfaz.
    - Deduplica símbolos compartidos entre referencias e instrumentos (como `MXN=X`)
      tanto en la descarga como al construir los elementos de la cinta bursátil.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
import yfinance as yf

MarketCategory = Literal["ETFs", "Acciones", "FIBRAs", "Divisas"]
ReferenceUnitType = Literal["points", "currency"]

_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
CDMX_TIMEZONE = ZoneInfo("America/Mexico_City")


def format_cdmx_time(now: datetime | None = None) -> str:
    """
    Convierte un `datetime` (o la hora actual) a zona horaria `America/Mexico_City`
    y devuelve la hora en formato `'HH:MM CDMX'`.

    Si `now` es naive (sin `tzinfo`), se asume UTC para evitar ambigüedad con la hora
    local del servidor.
    """
    if now is None:
        dt_cdmx = datetime.now(CDMX_TIMEZONE)
    elif now.tzinfo is None:
        dt_cdmx = now.replace(tzinfo=timezone.utc).astimezone(CDMX_TIMEZONE)
    else:
        dt_cdmx = now.astimezone(CDMX_TIMEZONE)
    return f"{dt_cdmx.strftime('%H:%M')} CDMX"


def format_cdmx_updated_label(
    now: datetime | None = None,
    prefix: str = "Actualizado",
) -> str:
    """Devuelve una etiqueta legible con hora de Ciudad de México (ej. `'Actualizado 14:30 CDMX'`)."""
    return f"{prefix} {format_cdmx_time(now)}"


@dataclass(frozen=True)
class ReferenceIndexSpec:
    """Definición estática de un indicador de referencia global o cambiario."""

    symbol: str
    short_label: str
    name: str
    unit_type: ReferenceUnitType
    default_currency: str
    description_es: str


@dataclass(frozen=True)
class CatalogAssetSpec:
    """Definición estática de un instrumento dentro del catálogo curado."""

    ticker: str
    name: str
    category: MarketCategory
    default_currency: str
    description_es: str


@dataclass(frozen=True)
class RawSymbolMetrics:
    """Métricas crudas extraídas de la serie reciente de un símbolo."""

    symbol: str
    last_price: float | None
    change_1d_pct: float | None
    change_30d_pct: float | None
    detected_currency: str | None
    is_available: bool


@dataclass(frozen=True)
class ReferenceIndexQuote:
    """Cotización lista para presentar de una referencia principal."""

    symbol: str
    short_label: str
    name: str
    unit_type: ReferenceUnitType
    currency: str
    description_es: str
    last_price: float | None
    change_1d_pct: float | None
    is_available: bool


@dataclass(frozen=True)
class CatalogAssetQuote:
    """Cotización enriquecida de un activo del catálogo curado."""

    ticker: str
    name: str
    category: MarketCategory
    currency: str
    description_es: str
    last_price: float | None
    change_1d_pct: float | None
    change_30d_pct: float | None
    is_available: bool


@dataclass(frozen=True)
class MarqueeQuoteItem:
    """Elemento individual deduplicado para la cinta bursátil superior."""

    symbol: str
    display_label: str
    price_text: str
    change_1d_pct: float | None
    is_available: bool


@dataclass(frozen=True)
class MarketOverviewSnapshot:
    """Instantánea inmutable completa para poblar la vista `Mercado`."""

    indices: tuple[ReferenceIndexQuote, ...]
    catalog: tuple[CatalogAssetQuote, ...]
    fetched_at_hms: str
    any_live_data: bool
    has_partial_fallbacks: bool


REFERENCE_INDICES_SPEC: tuple[ReferenceIndexSpec, ...] = (
    ReferenceIndexSpec(
        symbol="^GSPC",
        short_label="S&P 500",
        name="S&P 500",
        unit_type="points",
        default_currency="USD",
        description_es="Las 500 empresas líderes cotizadas en EE.UU.",
    ),
    ReferenceIndexSpec(
        symbol="^NDX",
        short_label="NASDAQ 100",
        name="NASDAQ 100",
        unit_type="points",
        default_currency="USD",
        description_es="Las 100 grandes compañías tecnológicas y de innovación.",
    ),
    ReferenceIndexSpec(
        symbol="^MXX",
        short_label="IPC México",
        name="S&P/BMV IPC",
        unit_type="points",
        default_currency="MXN",
        description_es="Índice principal de la Bolsa Mexicana de Valores.",
    ),
    ReferenceIndexSpec(
        symbol="MXN=X",
        short_label="USD/MXN",
        name="USD/MXN",
        unit_type="currency",
        default_currency="MXN",
        description_es="Tipo de cambio del dólar estadounidense en pesos mexicanos.",
    ),
)

CURATED_CATALOG_SPEC: tuple[CatalogAssetSpec, ...] = (
    # --- ETFs (4) ---
    CatalogAssetSpec(
        ticker="VOO",
        name="Vanguard S&P 500 ETF",
        category="ETFs",
        default_currency="USD",
        description_es="Canasta con las 500 mayores empresas de EE.UU. en una sola compra.",
    ),
    CatalogAssetSpec(
        ticker="QQQ",
        name="Invesco QQQ Trust",
        category="ETFs",
        default_currency="USD",
        description_es="Agrupa a las 100 empresas tecnológicas líderes del Nasdaq.",
    ),
    CatalogAssetSpec(
        ticker="VT",
        name="Vanguard Total World Stock ETF",
        category="ETFs",
        default_currency="USD",
        description_es="Diversifica en miles de empresas de todo el mundo desarrollado y emergente.",
    ),
    CatalogAssetSpec(
        ticker="IVVPESO.MX",
        name="iShares S&P 500 Peso Hedged",
        category="ETFs",
        default_currency="MXN",
        description_es="Sigue al S&P 500 desde México en pesos con cobertura cambiaria.",
    ),
    # --- Acciones (7) ---
    CatalogAssetSpec(
        ticker="NVDA",
        name="NVIDIA Corporation",
        category="Acciones",
        default_currency="USD",
        description_es="Diseña chips y aceleradores clave para inteligencia artificial y centros de datos.",
    ),
    CatalogAssetSpec(
        ticker="AAPL",
        name="Apple Inc.",
        category="Acciones",
        default_currency="USD",
        description_es="Ecosistema global de dispositivos personales, software y servicios digitales.",
    ),
    CatalogAssetSpec(
        ticker="MSFT",
        name="Microsoft Corporation",
        category="Acciones",
        default_currency="USD",
        description_es="Plataforma global de nube empresarial, productividad e inteligencia artificial.",
    ),
    CatalogAssetSpec(
        ticker="AMZN",
        name="Amazon.com, Inc.",
        category="Acciones",
        default_currency="USD",
        description_es="Comercio electrónico global e infraestructura líder en la nube (AWS).",
    ),
    CatalogAssetSpec(
        ticker="BRK-B",
        name="Berkshire Hathaway Class B",
        category="Acciones",
        default_currency="USD",
        description_es="Conglomerado diversificado de seguros, energía e inversión de largo plazo.",
    ),
    CatalogAssetSpec(
        ticker="NU",
        name="Nu Holdings Ltd.",
        category="Acciones",
        default_currency="USD",
        description_es="Plataforma de banca digital y servicios financieros en América Latina.",
    ),
    CatalogAssetSpec(
        ticker="TBBB",
        name="BBB Foods Inc. (Tiendas 3B)",
        category="Acciones",
        default_currency="USD",
        description_es="Cadena mexicana de supermercados de descuento enfocada en consumo básico.",
    ),
    # --- FIBRAs / Renta MX (3) ---
    CatalogAssetSpec(
        ticker="FUNO11.MX",
        name="Fibra Uno",
        category="FIBRAs",
        default_currency="MXN",
        description_es="Fideicomiso de naves industriales, oficinas y comercios que reparte rentas.",
    ),
    CatalogAssetSpec(
        ticker="FMTY14.MX",
        name="Fibra Monterrey",
        category="FIBRAs",
        default_currency="MXN",
        description_es="Portafolio inmobiliario industrial y corporativo con pagos periódicos en pesos.",
    ),
    CatalogAssetSpec(
        ticker="FIBRAPL14.MX",
        name="Fibra Prologis",
        category="FIBRAs",
        default_currency="MXN",
        description_es="Bodegas logísticas e industriales para comercio electrónico y manufactura en México.",
    ),
    # --- Divisas (4) ---
    CatalogAssetSpec(
        ticker="MXN=X",
        name="USD/MXN — Peso mexicano",
        category="Divisas",
        default_currency="MXN",
        description_es="Cuántos pesos mexicanos cuesta un dólar estadounidense en el mercado cambiario.",
    ),
    CatalogAssetSpec(
        ticker="COP=X",
        name="USD/COP — Peso colombiano",
        category="Divisas",
        default_currency="COP",
        description_es="Tipo de cambio del dólar estadounidense expresado en pesos colombianos.",
    ),
    CatalogAssetSpec(
        ticker="EURUSD=X",
        name="EUR/USD — Euro frente al dólar",
        category="Divisas",
        default_currency="USD",
        description_es="Valor de un euro medido en dólares estadounidenses, par referencia mundial.",
    ),
    CatalogAssetSpec(
        ticker="BRL=X",
        name="USD/BRL — Real brasileño",
        category="Divisas",
        default_currency="BRL",
        description_es="Cotización del dólar estadounidense frente al real de Brasil.",
    ),
)


def _extract_clean_close_series(hist: pd.DataFrame | None) -> pd.Series:
    """Extrae y limpia defensivamente la columna `Close` de un DataFrame de `yfinance`."""
    if hist is None or not isinstance(hist, pd.DataFrame) or hist.empty:
        return pd.Series(dtype="float64")

    if isinstance(hist.columns, pd.MultiIndex):
        if "Close" in hist.columns.get_level_values(0):
            close_obj = hist["Close"]
        else:
            close_obj = hist.iloc[:, 0]
    else:
        if "Close" not in hist.columns:
            return pd.Series(dtype="float64")
        close_obj = hist["Close"]

    prices = close_obj.iloc[:, 0] if isinstance(close_obj, pd.DataFrame) else close_obj
    prices = pd.to_numeric(prices, errors="coerce").dropna()
    prices = prices[prices > 0].sort_index()
    if prices.empty:
        return pd.Series(dtype="float64")

    try:
        dt_index = pd.to_datetime(prices.index)
        if getattr(dt_index, "tz", None) is not None:
            dt_index = dt_index.tz_localize(None)
        prices.index = dt_index
    except Exception:
        pass

    return prices.astype("float64")


def compute_price_changes_from_series(
    prices: pd.Series,
) -> tuple[float | None, float | None, float | None]:
    """
    Calcula `(last_price, change_1d_pct, change_30d_pct)` en proporción decimal
    (ej. `0.0125` equivale a `+1.25%`) a partir de una serie ordenada de cierres.
    """
    if prices is None or prices.empty:
        return None, None, None

    clean = pd.to_numeric(prices, errors="coerce").dropna()
    clean = clean[clean > 0].sort_index()
    if clean.empty:
        return None, None, None

    last_price = float(clean.iloc[-1])

    change_1d: float | None = None
    if len(clean) >= 2:
        prev_1d = float(clean.iloc[-2])
        if prev_1d > 0:
            change_1d = (last_price / prev_1d) - 1.0

    change_30d: float | None = None
    if isinstance(clean.index, pd.DatetimeIndex) and len(clean) >= 2:
        end_dt = clean.index[-1]
        span_days = (end_dt - clean.index[0]).days
        if span_days >= 20:
            target_dt = end_dt - timedelta(days=30)
            window_upto = clean.loc[clean.index <= target_dt]
            ref_price = float(window_upto.iloc[-1]) if not window_upto.empty else float(clean.iloc[0])
            if ref_price > 0:
                change_30d = (last_price / ref_price) - 1.0
    elif len(clean) >= 22:
        ref_price = float(clean.iloc[-22])
        if ref_price > 0:
            change_30d = (last_price / ref_price) - 1.0

    return last_price, change_1d, change_30d


def _extract_valid_iso_currency(yf_ticker: object) -> str | None:
    """
    Intenta leer el código ISO de 3 letras ya presente en metadatos de `history()`
    sin disparar llamadas lentas a `.info` ni aceptar objetos `MagicMock`.
    """
    try:
        get_meta = getattr(yf_ticker, "get_history_metadata", None)
        if callable(get_meta):
            meta = get_meta()
            if isinstance(meta, dict):
                raw_curr = meta.get("currency")
                if isinstance(raw_curr, str):
                    candidate = raw_curr.strip().upper()
                    if _ISO_CURRENCY_RE.fullmatch(candidate):
                        return candidate
    except Exception:
        pass
    return None


def fetch_single_symbol_metrics(symbol: str, period: str = "3mo") -> RawSymbolMetrics:
    """Descarga y resume un símbolo individual con aislamiento total ante errores."""
    try:
        yf_ticker = yf.Ticker(symbol)
        hist = yf_ticker.history(period=period, interval="1d", auto_adjust=True)
        prices = _extract_clean_close_series(hist)
        last_price, change_1d, change_30d = compute_price_changes_from_series(prices)
        if last_price is None:
            return RawSymbolMetrics(
                symbol=symbol,
                last_price=None,
                change_1d_pct=None,
                change_30d_pct=None,
                detected_currency=None,
                is_available=False,
            )
        detected_curr = _extract_valid_iso_currency(yf_ticker)
        return RawSymbolMetrics(
            symbol=symbol,
            last_price=last_price,
            change_1d_pct=change_1d,
            change_30d_pct=change_30d,
            detected_currency=detected_curr,
            is_available=True,
        )
    except Exception:
        return RawSymbolMetrics(
            symbol=symbol,
            last_price=None,
            change_1d_pct=None,
            change_30d_pct=None,
            detected_currency=None,
            is_available=False,
        )


def format_reference_price(quote: ReferenceIndexQuote) -> str:
    """Formatea el nivel de un índice en puntos o par cambiario en su divisa."""
    if not quote.is_available or quote.last_price is None:
        return "—"
    if quote.unit_type == "points":
        return f"{quote.last_price:,.2f} pts"
    decimals = 4 if quote.last_price < 10.0 else 2
    return f"${quote.last_price:,.{decimals}f} {quote.currency}"


def format_catalog_price(quote: CatalogAssetQuote, include_currency: bool = False) -> str:
    """Formatea el precio de un activo o par de divisas con precisión adaptada."""
    if not quote.is_available or quote.last_price is None:
        return "—"
    decimals = 4 if (quote.category == "Divisas" and quote.last_price < 10.0) else 2
    base = f"${quote.last_price:,.{decimals}f}"
    return f"{base} {quote.currency}" if include_currency else base


def format_signed_pct(change_pct: float | None) -> str:
    """Formatea una variación proporcional (`0.0123` -> `'+1.23%'`) o `'—'` si no hay dato."""
    if change_pct is None or pd.isna(change_pct):
        return "—"
    return f"{change_pct * 100.0:+.2f}%"


def build_market_overview(
    period: str = "3mo",
    max_workers: int = 6,
    now: datetime | None = None,
) -> MarketOverviewSnapshot:
    """
    Construye el panorama completo de mercado sin acoplamiento al decorador de caché.
    Deduplica símbolos compartidos (`MXN=X`) para consultar cada uno una sola vez.
    """
    ordered_unique_symbols: list[str] = []
    seen: set[str] = set()
    for idx_spec in REFERENCE_INDICES_SPEC:
        if idx_spec.symbol not in seen:
            seen.add(idx_spec.symbol)
            ordered_unique_symbols.append(idx_spec.symbol)
    for cat_spec in CURATED_CATALOG_SPEC:
        if cat_spec.ticker not in seen:
            seen.add(cat_spec.ticker)
            ordered_unique_symbols.append(cat_spec.ticker)

    # Si `yf.Ticker` es la clase real, paralelizamos con hilos; si es un mock en pytest,
    # ejecutamos secuencialmente en el mismo hilo para determinismo total.
    use_threads = isinstance(getattr(yf, "Ticker", None), type) and max_workers > 1
    metrics_by_symbol: dict[str, RawSymbolMetrics] = {}

    if use_threads:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            results = pool.map(lambda s: fetch_single_symbol_metrics(s, period=period), ordered_unique_symbols)
            for item in results:
                metrics_by_symbol[item.symbol] = item
    else:
        for sym in ordered_unique_symbols:
            metrics_by_symbol[sym] = fetch_single_symbol_metrics(sym, period=period)

    indices_quotes: list[ReferenceIndexQuote] = []
    for idx_spec in REFERENCE_INDICES_SPEC:
        m = metrics_by_symbol[idx_spec.symbol]
        resolved_curr = (
            idx_spec.default_currency
            if idx_spec.symbol.endswith("=X") or idx_spec.symbol.endswith(".MX")
            else (m.detected_currency or idx_spec.default_currency)
        )
        indices_quotes.append(
            ReferenceIndexQuote(
                symbol=idx_spec.symbol,
                short_label=idx_spec.short_label,
                name=idx_spec.name,
                unit_type=idx_spec.unit_type,
                currency=resolved_curr,
                description_es=idx_spec.description_es,
                last_price=m.last_price,
                change_1d_pct=m.change_1d_pct,
                is_available=m.is_available,
            )
        )

    catalog_quotes: list[CatalogAssetQuote] = []
    for cat_spec in CURATED_CATALOG_SPEC:
        m = metrics_by_symbol[cat_spec.ticker]
        # Para divisas y activos `.MX` preservamos la divisa curada exacta si el proveedor
        # devuelve metadatos ambiguos; en el resto usamos la detectada con fallback seguro.
        if cat_spec.category == "Divisas" or cat_spec.ticker.endswith(".MX"):
            resolved_curr = cat_spec.default_currency
        else:
            resolved_curr = m.detected_currency or cat_spec.default_currency

        catalog_quotes.append(
            CatalogAssetQuote(
                ticker=cat_spec.ticker,
                name=cat_spec.name,
                category=cat_spec.category,
                currency=resolved_curr,
                description_es=cat_spec.description_es,
                last_price=m.last_price,
                change_1d_pct=m.change_1d_pct,
                change_30d_pct=m.change_30d_pct,
                is_available=m.is_available,
            )
        )

    avail_flags = [q.is_available for q in indices_quotes] + [q.is_available for q in catalog_quotes]
    any_live = any(avail_flags)
    has_fallbacks = not all(avail_flags)

    return MarketOverviewSnapshot(
        indices=tuple(indices_quotes),
        catalog=tuple(catalog_quotes),
        fetched_at_hms=format_cdmx_time(now),
        any_live_data=any_live,
        has_partial_fallbacks=has_fallbacks,
    )


def build_marquee_items(snapshot: MarketOverviewSnapshot) -> tuple[MarqueeQuoteItem, ...]:
    """
    Construye la secuencia para la cinta bursátil combinando referencias + catálogo
    sin duplicar símbolos (ej. `MXN=X` aparece una única vez).
    """
    items: list[MarqueeQuoteItem] = []
    seen_symbols: set[str] = set()

    for idx_q in snapshot.indices:
        if idx_q.symbol in seen_symbols:
            continue
        seen_symbols.add(idx_q.symbol)
        items.append(
            MarqueeQuoteItem(
                symbol=idx_q.symbol,
                display_label=idx_q.short_label,
                price_text=format_reference_price(idx_q),
                change_1d_pct=idx_q.change_1d_pct,
                is_available=idx_q.is_available,
            )
        )

    for cat_q in snapshot.catalog:
        if cat_q.ticker in seen_symbols:
            continue
        seen_symbols.add(cat_q.ticker)
        label = cat_q.name.split("—")[0].strip() if cat_q.category == "Divisas" else cat_q.ticker
        items.append(
            MarqueeQuoteItem(
                symbol=cat_q.ticker,
                display_label=label,
                price_text=format_catalog_price(cat_q, include_currency=True),
                change_1d_pct=cat_q.change_1d_pct,
                is_available=cat_q.is_available,
            )
        )

    return tuple(items)


@st.cache_data(ttl=300, show_spinner=False)
def get_market_overview() -> MarketOverviewSnapshot:
    """Punto de entrada cacheado (5 minutos) para la vista `Mercado`."""
    return build_market_overview()
