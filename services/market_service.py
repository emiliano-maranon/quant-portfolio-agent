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
    "MarketCategory",
    "MarketDataError",
    "MarketOverviewProvider",
    "MarketOverviewSnapshot",
    "MarqueeQuoteItem",
    "POPULAR_LEADER_TICKERS",
    "REFERENCE_INDICES_SPEC",
    "ReferenceIndexQuote",
    "ReferenceIndexSpec",
    "build_catalog_table_dataframe",
    "build_dual_marquee_rows",
    "build_marquee_items",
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
    "search_catalog",
    "select_popular_catalog_items",
]


@dataclass(frozen=True)
class DualMarqueeRows:
    """Pistas deduplicadas para la doble cinta bursátil en direcciones opuestas."""

    primary_row: tuple[MarqueeQuoteItem, ...]
    reverse_row: tuple[MarqueeQuoteItem, ...]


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
