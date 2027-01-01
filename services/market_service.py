"""
Servicio de coordinación de panorama de mercado y catálogo curado (`services/market_service.py`).

Diseño arquitectónico:
    - 100% libre de `streamlit`.
    - Coordina `data/market_overview.py` y expone transformaciones deterministas para
      la doble cinta bursátil, selección de instrumentos destacados y filtrado del
      catálogo comparativo.
    - Acepta un `overview_provider` inyectable desde la interfaz para conservar el
      caché de 5 minutos (`ttl=300`) sin acoplar `services/` al runtime de Streamlit.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from data.catalog import (
    CATALOG_CATEGORIES,
    LOCAL_INSTRUMENT_CATALOG,
    CatalogCategory,
    CatalogInstrument,
    get_catalog_instrument_by_symbol,
    get_catalog_instruments,
    normalize_search_text,
    search_catalog,
)
from data.market_data import MarketDataError, normalize_ticker
from data.market_overview import (
    CDMX_TIMEZONE,
    CURATED_CATALOG_SPEC,
    REFERENCE_INDICES_SPEC,
    CatalogAssetQuote,
    CatalogAssetSpec,
    MarketCategory,
    MarketOverviewSnapshot,
    MarqueeQuoteItem,
    ReferenceIndexQuote,
    ReferenceIndexSpec,
    build_market_overview,
    build_marquee_items,
    format_catalog_price,
    format_cdmx_time,
    format_cdmx_updated_label,
    format_reference_price,
    format_signed_pct,
)
from data.portfolio_service import infer_default_currency_for_ticker

MarketOverviewProvider = Callable[[], MarketOverviewSnapshot]

MARKET_CATEGORIES: tuple[str, ...] = ("Todos", "ETFs", "Acciones", "FIBRAs", "Divisas")

POPULAR_LEADER_TICKERS: tuple[str, ...] = ("VOO", "NVDA", "FUNO11.MX", "MXN=X")

CATALOG_TABLE_COLUMNS: tuple[str, ...] = (
    "Ticker",
    "Instrumento",
    "Categoría",
    "Divisa",
    "Precio actual",
    "Cambio 1D",
    "Cambio 30D",
    "Descripción",
)

__all__ = [
    "CATALOG_CATEGORIES",
    "CATALOG_TABLE_COLUMNS",
    "CDMX_TIMEZONE",
    "CURATED_CATALOG_SPEC",
    "CatalogAssetQuote",
    "CatalogAssetSpec",
    "CatalogCategory",
    "CatalogInstrument",
    "DualMarqueeRows",
    "LOCAL_INSTRUMENT_CATALOG",
    "MARKET_CATEGORIES",
    "MarketAssetSheet",
    "MarketCategory",
    "MarketDataError",
    "MarketOverviewProvider",
    "MarketOverviewSnapshot",
    "MarketSearchResponse",
    "MarqueeQuoteItem",
    "POPULAR_LEADER_TICKERS",
    "REFERENCE_INDICES_SPEC",
    "ReferenceIndexQuote",
    "ReferenceIndexSpec",
    "build_catalog_table_dataframe",
    "build_dual_marquee_rows",
    "build_market_asset_sheet",
    "build_marquee_items",
    "build_watchlist_sheets",
    "fetch_market_overview",
    "filter_catalog_quotes",
    "format_catalog_price",
    "format_cdmx_time",
    "format_cdmx_updated_label",
    "format_reference_price",
    "format_signed_pct",
    "get_catalog_instrument_by_symbol",
    "get_catalog_instruments",
    "normalize_search_text",
    "normalize_ticker",
    "resolve_market_query_to_symbol",
    "search_catalog",
    "search_market_assets",
    "select_popular_catalog_items",
]


@dataclass(frozen=True)
class DualMarqueeRows:
    """Pistas deduplicadas conservadas por compatibilidad de contrato en `services/`."""

    primary_row: tuple[MarqueeQuoteItem, ...]
    reverse_row: tuple[MarqueeQuoteItem, ...]


@dataclass(frozen=True)
class MarketAssetSheet:
    """Ficha unificada y escaneable de un activo (catálogo local o símbolo libre de Yahoo Finance)."""

    symbol: str
    name: str
    category: str
    currency: str
    description_es: str
    price_text: str
    change_1d_pct: float | None
    change_30d_pct: float | None
    has_live_quote: bool
    is_catalog_instrument: bool


@dataclass(frozen=True)
class MarketSearchResponse:
    """Resultado determinista y sin red para el buscador de `Mercado`."""

    query: str
    catalog_matches: tuple[MarketAssetSheet, ...]
    free_symbol_sheet: MarketAssetSheet | None


def fetch_market_overview(
    *,
    period: str = "3mo",
    max_workers: int = 6,
    now: datetime | None = None,
    overview_provider: MarketOverviewProvider | None = None,
) -> MarketOverviewSnapshot:
    """
    Obtiene la instantánea completa de `Mercado`.

    Si `overview_provider` es inyectado desde la capa UI (con caché de 5 minutos),
    delega en dicho proveedor; en caso contrario construye la instantánea pura.
    """
    if overview_provider is not None:
        return overview_provider()
    return build_market_overview(period=period, max_workers=max_workers, now=now)


def build_dual_marquee_rows(snapshot: MarketOverviewSnapshot) -> DualMarqueeRows:
    """
    Separa y deduplica las cotizaciones de `snapshot` en las dos pistas de la cinta:
        - `primary_row`: índices principales (`^GSPC`, `^NDX`, `^MXX`) + `Acciones`.
        - `reverse_row`: `ETFs`, `FIBRAs` y `Divisas` (`MXN=X` aparece una única vez).
    """
    row1_items: list[MarqueeQuoteItem] = []
    row2_items: list[MarqueeQuoteItem] = []
    seen_symbols: set[str] = set()

    for idx_q in snapshot.indices:
        if idx_q.symbol == "MXN=X" or idx_q.symbol in seen_symbols:
            continue
        seen_symbols.add(idx_q.symbol)
        row1_items.append(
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
        mq_item = MarqueeQuoteItem(
            symbol=cat_q.ticker,
            display_label=label,
            price_text=format_catalog_price(cat_q, include_currency=True),
            change_1d_pct=cat_q.change_1d_pct,
            is_available=cat_q.is_available,
        )
        if cat_q.category == "Acciones":
            row1_items.append(mq_item)
        else:
            row2_items.append(mq_item)

    return DualMarqueeRows(
        primary_row=tuple(row1_items),
        reverse_row=tuple(row2_items),
    )


def select_popular_catalog_items(
    catalog: Sequence[CatalogAssetQuote],
    active_category: str = "Todos",
) -> list[CatalogAssetQuote]:
    """Selecciona hasta 4 instrumentos destacados equilibrando categorías en vista general."""
    if active_category == "Todos":
        by_ticker = {item.ticker: item for item in catalog}
        featured = [by_ticker[t] for t in POPULAR_LEADER_TICKERS if t in by_ticker]
        if len(featured) == len(POPULAR_LEADER_TICKERS):
            return featured
    return [
        item
        for item in catalog
        if active_category == "Todos" or item.category == active_category
    ][:4]


def filter_catalog_quotes(
    catalog: Sequence[CatalogAssetQuote],
    *,
    active_category: str = "Todos",
    query: str = "",
) -> list[CatalogAssetQuote]:
    """Filtra el catálogo por categoría activa y texto libre (ticker, nombre, divisa o descripción)."""
    q_norm = query.strip().lower()
    return [
        item
        for item in catalog
        if (active_category == "Todos" or item.category == active_category)
        and (
            not q_norm
            or q_norm in item.ticker.lower()
            or q_norm in item.name.lower()
            or q_norm in item.category.lower()
            or q_norm in item.currency.lower()
            or q_norm in item.description_es.lower()
        )
    ]


def build_catalog_table_dataframe(
    catalog: Sequence[CatalogAssetQuote],
    *,
    active_category: str = "Todos",
    query: str = "",
) -> pd.DataFrame:
    """Construye el `DataFrame` formateado para la tabla comparativa del catálogo."""
    filtered = filter_catalog_quotes(
        catalog,
        active_category=active_category,
        query=query,
    )
    rows = [
        {
            "Ticker": item.ticker,
            "Instrumento": item.name,
            "Categoría": item.category,
            "Divisa": item.currency,
            "Precio actual": format_catalog_price(item, include_currency=False),
            "Cambio 1D": format_signed_pct(item.change_1d_pct),
            "Cambio 30D": format_signed_pct(item.change_30d_pct),
            "Descripción": item.description_es,
        }
        for item in filtered
    ]
    cols = list(CATALOG_TABLE_COLUMNS)
    return pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)


# =============================================================================
# Buscador inteligente sin red, ficha de activo y enriquecimiento de Mi lista
# =============================================================================


def _find_exact_name_or_alias_symbol(raw_query: str) -> str | None:
    """
    Devuelve el símbolo del primer instrumento cuyo nombre o alias coincida de forma
    exacta (insensible a mayúsculas y acentos) con `raw_query`, o `None` si no existe.
    """
    q_norm = normalize_search_text(raw_query)
    if not q_norm:
        return None
    for item in LOCAL_INSTRUMENT_CATALOG:
        if q_norm == normalize_search_text(item.name):
            return item.symbol
        for alias in item.aliases:
            if q_norm == normalize_search_text(alias):
                return item.symbol
    return None


def resolve_market_query_to_symbol(raw_query: str) -> str:
    """
    Resuelve una consulta escrita en el buscador de `Mercado` a un símbolo bursátil canónico:
        1. Si está vacía, delega en `normalize_ticker` para lanzar `MarketDataError`.
        2. Si coincide exactamente con un símbolo del catálogo local (`VOO`, `brk.b`, `WALMEX.MX`),
           devuelve su símbolo canónico.
        3. Si coincide exactamente con el nombre común o un alias curado (`"apple"` -> `"AAPL"`,
           `"sp500"` / `"s&p 500"` -> `"VOO"`, `"nvidia"` -> `"NVDA"`, `"walmart"` -> `"WALMEX.MX"`),
           devuelve el símbolo del instrumento sin llamadas de red.
        4. Si es un símbolo libre válido de Yahoo Finance (`"PLTR"`, `"AMD"`, `"DIS"`, `"EURUSD=X"`),
           lo normaliza y devuelve directamente.
        5. Si contiene espacios o acentos que impiden ser un ticker literal (ej. `"fibra prologis"`,
           `"mercado libre"`), intenta resolver la mejor coincidencia del catálogo local; si no hay
           coincidencias, propaga el `MarketDataError` de validación.
    """
    if not isinstance(raw_query, str) or not raw_query.strip():
        return normalize_ticker(raw_query)

    exact_inst = get_catalog_instrument_by_symbol(raw_query)
    if exact_inst is not None:
        return exact_inst.symbol

    exact_alias_sym = _find_exact_name_or_alias_symbol(raw_query)
    if exact_alias_sym is not None:
        return exact_alias_sym

    try:
        return normalize_ticker(raw_query)
    except MarketDataError:
        hits = search_catalog(raw_query, limit=1)
        if hits:
            return hits[0].symbol
        raise


def build_market_asset_sheet(
    raw_symbol: str,
    snapshot: MarketOverviewSnapshot | None = None,
) -> MarketAssetSheet:
    """
    Construye la ficha unificada (`MarketAssetSheet`) de cualquier símbolo, combinando
    metadatos del catálogo local, cotizaciones disponibles en `snapshot` y respaldo limpio
    para símbolos libres de Yahoo Finance (cero llamadas de red).
    """
    clean_symbol = normalize_ticker(raw_symbol)
    catalog_entry = get_catalog_instrument_by_symbol(clean_symbol)

    live_cat: CatalogAssetQuote | None = None
    live_idx: ReferenceIndexQuote | None = None
    if snapshot is not None:
        for item in snapshot.catalog:
            if item.ticker.upper() == clean_symbol:
                live_cat = item
                break
        for idx_item in snapshot.indices:
            if idx_item.symbol.upper() == clean_symbol:
                live_idx = idx_item
                break

    if catalog_entry is not None:
        name = catalog_entry.name
        category = str(catalog_entry.category)
        currency = live_cat.currency if live_cat is not None else catalog_entry.currency
        description_es = catalog_entry.description_es
    elif live_cat is not None:
        name = live_cat.name
        category = str(live_cat.category)
        currency = live_cat.currency
        description_es = live_cat.description_es
    elif live_idx is not None:
        name = live_idx.name
        category = "Índices" if live_idx.unit_type == "points" else "Divisas"
        currency = live_idx.currency
        description_es = live_idx.description_es
    else:
        name = f"{clean_symbol} — Símbolo en Yahoo Finance"
        category = "Símbolo libre"
        currency = str(infer_default_currency_for_ticker(clean_symbol))
        description_es = (
            "Símbolo libre compatible con Yahoo Finance. Ábrelo en el Simulador para "
            "consultar su historial y evaluar escenarios de inversión."
        )

    if live_cat is not None and live_cat.is_available and live_cat.last_price is not None:
        price_text = format_catalog_price(live_cat, include_currency=True)
        change_1d = live_cat.change_1d_pct
        change_30d = live_cat.change_30d_pct
        has_live_quote = True
    elif live_idx is not None and live_idx.is_available and live_idx.last_price is not None:
        price_text = format_reference_price(live_idx)
        change_1d = live_idx.change_1d_pct
        change_30d = None
        has_live_quote = True
    else:
        price_text = "Cotización al simular"
        change_1d = None
        change_30d = None
        has_live_quote = False

    return MarketAssetSheet(
        symbol=clean_symbol,
        name=name,
        category=category,
        currency=currency,
        description_es=description_es,
        price_text=price_text,
        change_1d_pct=change_1d,
        change_30d_pct=change_30d,
        has_live_quote=has_live_quote,
        is_catalog_instrument=(
            catalog_entry is not None or live_cat is not None or live_idx is not None
        ),
    )


def search_market_assets(
    query: str,
    snapshot: MarketOverviewSnapshot | None = None,
    *,
    category: str | None = None,
    limit: int = 5,
) -> MarketSearchResponse:
    """
    Ejecuta la búsqueda local sin llamadas de red y construye las fichas coincidentes,
    incluyendo una ficha opcional de símbolo libre de Yahoo Finance cuando el texto
    escrito tiene formato válido de ticker y no está ya entre las coincidencias locales.
    """
    cleaned = query.strip() if isinstance(query, str) else ""
    if not normalize_search_text(cleaned):
        return MarketSearchResponse(query="", catalog_matches=(), free_symbol_sheet=None)

    hits = search_catalog(cleaned, category=category, limit=limit)
    catalog_sheets = tuple(build_market_asset_sheet(item.symbol, snapshot) for item in hits)
    matched_symbols = {sheet.symbol for sheet in catalog_sheets}

    free_sheet: MarketAssetSheet | None = None
    if _find_exact_name_or_alias_symbol(cleaned) is None:
        try:
            candidate_sym = normalize_ticker(cleaned)
        except MarketDataError:
            candidate_sym = ""
        if candidate_sym and candidate_sym not in matched_symbols:
            free_sheet = build_market_asset_sheet(candidate_sym, snapshot)

    return MarketSearchResponse(
        query=cleaned,
        catalog_matches=catalog_sheets,
        free_symbol_sheet=free_sheet,
    )


def build_watchlist_sheets(
    tickers: Sequence[str],
    snapshot: MarketOverviewSnapshot | None = None,
) -> list[MarketAssetSheet]:
    """Construye las fichas enriquecidas para los símbolos guardados en `Mi lista`."""
    sheets: list[MarketAssetSheet] = []
    seen: set[str] = set()
    for raw in tickers:
        try:
            sheet = build_market_asset_sheet(raw, snapshot)
        except MarketDataError:
            continue
        if sheet.symbol not in seen:
            seen.add(sheet.symbol)
            sheets.append(sheet)
    return sheets
