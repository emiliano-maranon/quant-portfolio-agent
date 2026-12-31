"""
Servicio de coordinación de `Mi Portafolio` y `Mi lista` (`services/portfolio_service.py`).

Diseño arquitectónico:
    - 100% libre de `streamlit`.
    - Orquesta valuación multi-divisa, operaciones CRUD de posiciones, carga de cartera
      de ejemplo, importación/exportación CSV/Excel y gestión de `Mi lista` (watchlist)
      sobre cualquier implementación de `UserStateStore` (`SessionStateStore` hoy,
      base de datos en la siguiente fase).
    - Permite inyectar un `quotes_provider` desde la interfaz para conservar el caché
      de 5 minutos (`ttl=300`) sin depender de `@st.cache_data` dentro de `services/`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from data.fx import (
    FEATURED_CURRENCY_CODES,
    ISO_CURRENCY_CATALOG,
    ISO_CURRENCY_CODES,
    CurrencySpec,
    FxConversionResult,
    FxHistoryObservation,
    FxRateQuote,
    FxRateUnavailableError,
    SubunitNormalization,
    compute_triangulated_fx_rate,
    convert_amount_triangulated,
    format_currency_option_label,
    get_currency_catalog,
    get_currency_spec,
    get_primary_fx_symbols_for_currencies,
    normalize_subunit_amount,
    resolve_currency_and_subunit,
    resolve_usd_rate_for_currency,
    search_currencies,
)
from data.market_data import MarketDataError, normalize_ticker
from data.market_overview import RawSymbolMetrics
from data.portfolio_service import (
    CANONICAL_PORTFOLIO_COLUMNS,
    FALLBACK_USD_RATES,
    SUPPORTED_CURRENCIES,
    PortfolioPosition,
    PortfolioValidationError,
    PortfolioValuationSnapshot,
    SupportedCurrency,
    ValuedPosition,
    _download_symbols_batch,
    build_position,
    consolidate_positions,
    export_portfolio_csv,
    export_portfolio_excel,
    generate_portfolio_template_csv,
    generate_portfolio_template_excel,
    get_sample_portfolio,
    import_portfolio_file,
    infer_default_currency_for_ticker,
    normalize_currency,
    remove_position_by_ticker,
    upsert_position,
    valuate_portfolio,
)
from services.storage import UserStateStore

PortfolioQuotesProvider = Callable[[tuple[str, ...]], Mapping[str, RawSymbolMetrics]]

__all__ = [
    "CANONICAL_PORTFOLIO_COLUMNS",
    "CurrencySpec",
    "FALLBACK_USD_RATES",
    "FEATURED_CURRENCY_CODES",
    "FxConversionResult",
    "FxHistoryObservation",
    "FxRateQuote",
    "FxRateUnavailableError",
    "ISO_CURRENCY_CATALOG",
    "ISO_CURRENCY_CODES",
    "MarketDataError",
    "PortfolioPosition",
    "PortfolioQuotesProvider",
    "PortfolioValidationError",
    "PortfolioValuationSnapshot",
    "RawSymbolMetrics",
    "SUPPORTED_CURRENCIES",
    "SubunitNormalization",
    "SupportedCurrency",
    "ValuedPosition",
    "add_or_accumulate_position",
    "add_watchlist_ticker",
    "build_position",
    "clear_stored_portfolio",
    "clear_watchlist",
    "compute_triangulated_fx_rate",
    "consolidate_positions",
    "convert_amount_triangulated",
    "delete_stored_position",
    "export_stored_portfolio_csv",
    "export_stored_portfolio_excel",
    "fetch_portfolio_quotes",
    "format_currency_option_label",
    "get_currency_catalog",
    "get_currency_spec",
    "get_portfolio_template_csv",
    "get_portfolio_template_excel",
    "get_primary_fx_symbols_for_currencies",
    "get_sample_portfolio",
    "import_portfolio_into_store",
    "infer_default_currency_for_ticker",
    "is_ticker_in_watchlist",
    "list_watchlist_tickers",
    "load_sample_portfolio_into_store",
    "normalize_currency",
    "normalize_subunit_amount",
    "normalize_ticker",
    "remove_watchlist_ticker",
    "replace_stored_position",
    "resolve_currency_and_subunit",
    "resolve_portfolio_quote_symbols",
    "resolve_usd_rate_for_currency",
    "search_currencies",
    "valuate_portfolio_positions",
    "valuate_stored_portfolio",
]


# =============================================================================
# Cotizaciones y valuación desacoplada
# =============================================================================


def resolve_portfolio_quote_symbols(
    positions: Sequence[PortfolioPosition],
    base_currency: str = "MXN",
) -> tuple[str, ...]:
    """
    Determina la tupla ordenada y sin duplicados de símbolos (activos + pares FX)
    requeridos para valuar `positions` en `base_currency`.
    """
    norm_base = normalize_currency(base_currency)
    clean_positions = consolidate_positions(positions)
    if not clean_positions:
        return ()

    involved_iso_ordered: list[SupportedCurrency] = []
    for raw_ccy in (norm_base, *(p.currency for p in clean_positions)):
        iso_ccy, _, _, _ = resolve_currency_and_subunit(raw_ccy)
        if iso_ccy not in involved_iso_ordered:
            involved_iso_ordered.append(iso_ccy)

    required_fx_currencies: list[SupportedCurrency] = []
    if len(involved_iso_ordered) > 1:
        required_fx_currencies = [ccy for ccy in involved_iso_ordered if ccy != "USD"]

    required_fx_symbols = get_primary_fx_symbols_for_currencies(required_fx_currencies)
    asset_symbols = tuple(dict.fromkeys(p.ticker for p in clean_positions))
    return tuple(dict.fromkeys((*asset_symbols, *required_fx_symbols)))


def fetch_portfolio_quotes(symbols: tuple[str, ...]) -> dict[str, RawSymbolMetrics]:
    """Descarga un lote deduplicado de cotizaciones sin depender de decoradores de Streamlit."""
    return _download_symbols_batch(symbols)


def valuate_portfolio_positions(
    positions: Sequence[PortfolioPosition],
    *,
    base_currency: str = "MXN",
    quotes_provider: PortfolioQuotesProvider | None = None,
    quotes_override: Mapping[str, RawSymbolMetrics] | None = None,
) -> PortfolioValuationSnapshot:
    """
    Valúa una secuencia de `PortfolioPosition` en `base_currency` sin acoplarse a `streamlit`.

    Prioridad de cotizaciones:
        1. `quotes_override` explícito (pruebas deterministas o simulaciones).
        2. `quotes_provider` inyectado (ej. adaptador `@st.cache_data(ttl=300)` en UI).
        3. Descarga directa sin caché de Streamlit (`use_cache=False`).
    """
    norm_base = normalize_currency(base_currency)
    clean_positions = consolidate_positions(positions)

    if not clean_positions:
        return valuate_portfolio(
            (),
            base_currency=norm_base,
            use_cache=False,
        )

    if quotes_override is not None:
        return valuate_portfolio(
            clean_positions,
            base_currency=norm_base,
            quotes_override=quotes_override,
            use_cache=False,
        )

    if quotes_provider is not None:
        all_symbols = resolve_portfolio_quote_symbols(clean_positions, base_currency=norm_base)
        quotes_map = quotes_provider(all_symbols)
        return valuate_portfolio(
            clean_positions,
            base_currency=norm_base,
            quotes_override=quotes_map,
            use_cache=False,
        )

    return valuate_portfolio(
        clean_positions,
        base_currency=norm_base,
        use_cache=False,
    )


def valuate_stored_portfolio(
    store: UserStateStore,
    *,
    base_currency: str | None = None,
    quotes_provider: PortfolioQuotesProvider | None = None,
    quotes_override: Mapping[str, RawSymbolMetrics] | None = None,
) -> PortfolioValuationSnapshot:
    """Valúa las posiciones persistidas en `store` usando su moneda base o `base_currency`."""
    effective_ccy = (
        store.set_base_currency(base_currency)
        if base_currency is not None
        else store.get_base_currency()
    )
    positions = store.list_positions()
    return valuate_portfolio_positions(
        positions,
        base_currency=effective_ccy,
        quotes_provider=quotes_provider,
        quotes_override=quotes_override,
    )


# =============================================================================
# Operaciones CRUD, cartera de ejemplo e importación/exportación
# =============================================================================


def add_or_accumulate_position(
    store: UserStateStore,
    *,
    ticker: object,
    shares: object,
    avg_cost: object,
    currency: object,
) -> tuple[PortfolioPosition, list[PortfolioPosition]]:
    """
    Construye y valida una compra manual; si el `(ticker, currency)` ya existe en `store`,
    acumula los títulos y recalcula el costo promedio ponderado.
    """
    new_pos = build_position(
        ticker=ticker,
        shares=shares,
        avg_cost=avg_cost,
        currency=currency,
    )
    updated = upsert_position(store.list_positions(), new_pos, mode="accumulate")
    saved = store.save_positions(updated)
    return new_pos, saved


def replace_stored_position(
    store: UserStateStore,
    *,
    ticker: object,
    shares: object,
    avg_cost: object,
    currency: object,
) -> tuple[PortfolioPosition, list[PortfolioPosition]]:
    """Reemplaza los parámetros de un activo existente en `store` y persiste el resultado."""
    replacement = build_position(
        ticker=ticker,
        shares=shares,
        avg_cost=avg_cost,
        currency=currency,
    )
    updated = upsert_position(store.list_positions(), replacement, mode="replace")
    saved = store.save_positions(updated)
    return replacement, saved


def delete_stored_position(
    store: UserStateStore,
    ticker: str,
) -> list[PortfolioPosition]:
    """Elimina todas las ocurrencias de `ticker` en `store` y devuelve la cartera restante."""
    remaining = remove_position_by_ticker(store.list_positions(), ticker)
    return store.save_positions(remaining)


def load_sample_portfolio_into_store(store: UserStateStore) -> list[PortfolioPosition]:
    """Carga la cartera multi-divisa de ejemplo dentro de `store`."""
    return store.save_positions(get_sample_portfolio())


def clear_stored_portfolio(store: UserStateStore) -> None:
    """Vacía todas las posiciones de `Mi Portafolio` en `store`."""
    store.clear_positions()


def import_portfolio_into_store(
    store: UserStateStore,
    *,
    filename: str,
    content: bytes,
    accumulate: bool = False,
) -> tuple[int, list[PortfolioPosition]]:
    """
    Importa un archivo `.csv` o `.xlsx` hacia `store`.

    Parámetros:
        accumulate: Si es `True`, suma y consolida con las posiciones actuales;
            si es `False`, reemplaza la cartera actual por las posiciones importadas.

    Retorna:
        `(cantidad_posiciones_importadas, posiciones_guardadas)`.
    """
    imported_positions = import_portfolio_file(filename, content)
    if accumulate:
        merged = consolidate_positions([*store.list_positions(), *imported_positions])
    else:
        merged = imported_positions
    saved = store.save_positions(merged)
    return len(imported_positions), saved


def export_stored_portfolio_csv(positions: Sequence[PortfolioPosition]) -> bytes:
    """Genera el respaldo CSV en UTF-8 para las posiciones indicadas."""
    return export_portfolio_csv(positions)


def export_stored_portfolio_excel(
    positions: Sequence[PortfolioPosition],
    valuation: PortfolioValuationSnapshot | None = None,
) -> bytes:
    """Genera el respaldo Excel (`.xlsx`) con hoja canónica y valuación opcional."""
    return export_portfolio_excel(positions, valuation=valuation)


def get_portfolio_template_csv() -> bytes:
    """Devuelve la plantilla CSV vacía con encabezados canónicos."""
    return generate_portfolio_template_csv()


def get_portfolio_template_excel() -> bytes:
    """Devuelve la plantilla Excel (`.xlsx`) vacía con hoja de instrucciones."""
    return generate_portfolio_template_excel()


# =============================================================================
# Operaciones limpias de Mi lista (Watchlist)
# =============================================================================


def list_watchlist_tickers(store: UserStateStore) -> list[str]:
    """Lista los símbolos guardados en `Mi lista` del usuario."""
    return store.list_watchlist()


def add_watchlist_ticker(store: UserStateStore, ticker: str) -> list[str]:
    """Normaliza y agrega un símbolo a `Mi lista` sin generar duplicados."""
    return store.add_to_watchlist(ticker)


def remove_watchlist_ticker(store: UserStateStore, ticker: str) -> list[str]:
    """Elimina un símbolo de `Mi lista`."""
    return store.remove_from_watchlist(ticker)


def is_ticker_in_watchlist(store: UserStateStore, ticker: str) -> bool:
    """Verifica si `ticker` (normalizado) se encuentra en `Mi lista`."""
    return store.is_in_watchlist(ticker)


def clear_watchlist(store: UserStateStore) -> None:
    """Elimina todos los símbolos de `Mi lista`."""
    store.clear_watchlist()
