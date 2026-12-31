"""
Servicio de valuación multi-divisa e importación/exportación de cartera (`data/portfolio_service.py`).

Responsabilidades:
    - Definir contratos inmutables para posiciones de usuario (`PortfolioPosition`) y
      resultados de valuación consolidada (`ValuedPosition`, `PortfolioValuationSnapshot`).
    - Consultar precios recientes y tipos de cambio (`MXN=X`, `COP=X`) mediante `yfinance`
      con caché de 5 minutos (`@st.cache_data(ttl=300, show_spinner=False)`).
    - Aislar fallos por activo y por par cambiario con respaldos deterministas sin romper la UI.
    - Proveer funciones puras en memoria para importar/exportar carteras en CSV y Excel (`.xlsx`),
      plantillas vacías y una cartera de ejemplo realista (`get_sample_portfolio()`).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
import io
import math
from pathlib import Path
import unicodedata
from typing import Literal

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
import pandas as pd
import streamlit as st
import yfinance as yf

from data.catalog import LOCAL_INSTRUMENT_CATALOG, get_catalog_instrument_by_symbol
from data.fx import (
    FALLBACK_USD_RATES_BY_ISO,
    ISO_CURRENCY_CODES,
    compute_triangulated_fx_rate,
    get_primary_fx_symbols_for_currencies,
    resolve_currency_and_subunit,
    resolve_usd_rate_for_currency,
)
from data.market_data import MarketDataError, normalize_ticker
from data.market_overview import (
    CURATED_CATALOG_SPEC,
    RawSymbolMetrics,
    _extract_clean_close_series,
    _extract_valid_iso_currency,
    compute_price_changes_from_series,
)

SupportedCurrency = str

SUPPORTED_CURRENCIES: tuple[SupportedCurrency, ...] = ISO_CURRENCY_CODES

CANONICAL_PORTFOLIO_COLUMNS: tuple[str, ...] = ("ticker", "shares", "avg_cost", "currency")

# Tasas de referencia por 1.00 USD usadas únicamente cuando el par cambiario en vivo falla
FALLBACK_USD_RATES: dict[SupportedCurrency, float] = dict(FALLBACK_USD_RATES_BY_ISO)

_CATALOG_NAME_BY_TICKER: dict[str, str] = {
    **{item.symbol: item.name for item in LOCAL_INSTRUMENT_CATALOG},
    **{item.ticker: item.name for item in CURATED_CATALOG_SPEC},
}
_CATALOG_CURRENCY_BY_TICKER: dict[str, str] = {
    **{item.symbol: item.currency for item in LOCAL_INSTRUMENT_CATALOG},
    **{item.ticker: item.default_currency for item in CURATED_CATALOG_SPEC},
}

_COLUMN_ALIASES: dict[str, set[str]] = {
    "ticker": {"ticker", "activo", "simbolo", "symbol", "instrumento", "emisora"},
    "shares": {"shares", "titulos", "acciones", "cantidad", "unidades", "participaciones", "qty", "quantity"},
    "avg_cost": {
        "avg_cost",
        "precio_promedio",
        "costo_promedio",
        "precio_compra",
        "costo_unitario",
        "precio",
        "average_cost",
        "cost",
    },
    "currency": {"currency", "divisa", "moneda", "ccy"},
}

_REQUIRED_COLUMN_LABELS_ES: dict[str, str] = {
    "ticker": "ticker (o activo)",
    "shares": "shares (o títulos)",
    "avg_cost": "avg_cost (o precio_promedio)",
    "currency": "currency (o divisa)",
}


class PortfolioValidationError(ValueError):
    """Error de validación con mensaje claro en español para entradas manuales o archivos CSV/Excel."""


@dataclass(frozen=True)
class PortfolioPosition:
    """Contrato inmutable de una posición registrada en la cartera del usuario."""

    ticker: str
    shares: float
    avg_cost: float
    currency: SupportedCurrency


@dataclass(frozen=True)
class ValuedPosition:
    """Posición valuada en vivo y convertida a la moneda base elegida por el usuario."""

    ticker: str
    name: str
    shares: float
    currency: SupportedCurrency
    avg_cost_native: float
    current_price_native: float | None
    effective_price_native: float
    fx_rate_to_base: float
    cost_basis_base: float
    market_value_base: float
    pnl_money_base: float
    pnl_pct: float
    weight_pct: float
    is_live_price: bool


@dataclass(frozen=True)
class PortfolioValuationSnapshot:
    """Instantánea consolidada de la cartera expresada en `base_currency`."""

    base_currency: SupportedCurrency
    positions: tuple[ValuedPosition, ...]
    total_value_base: float
    total_cost_base: float
    total_pnl_base: float
    total_pnl_pct: float
    asset_count: int
    usd_rates: dict[SupportedCurrency, float]
    fetched_at_hms: str
    any_live_data: bool
    has_price_fallbacks: bool
    fallback_tickers: tuple[str, ...]
    used_fx_fallback: bool


def _row_prefix(row_num: int | None) -> str:
    return f"Fila {row_num}: " if row_num is not None else ""


def normalize_currency(
    raw_currency: object,
    row_num: int | None = None,
    *,
    allow_subunits: bool = False,
) -> SupportedCurrency:
    """
    Valida y estandariza un código de divisa contra el catálogo ISO 4217 soportado.

    Si `allow_subunits=True` (para posiciones bursátiles), preserva subunidades
    sensibles a mayúsculas como `'GBp'`, `'GBX'`, `'ZAc'` o `'ILA'`.
    """
    prefix = _row_prefix(row_num)
    if raw_currency is None or (isinstance(raw_currency, float) and math.isnan(raw_currency)):
        raise PortfolioValidationError(
            f"{prefix}Debes indicar una divisa ISO válida (ej. MXN, USD, EUR, BRL, GBP, COP)."
        )
    try:
        iso_code, _, is_sub, canonical_raw = resolve_currency_and_subunit(raw_currency)
    except ValueError as exc:
        raise PortfolioValidationError(
            f"{prefix}La divisa '{raw_currency}' no es compatible. "
            "Usa un código ISO válido (ej. MXN, USD, EUR, BRL, GBP, COP)."
        ) from exc

    if is_sub and not allow_subunits:
        raise PortfolioValidationError(
            f"{prefix}La divisa '{raw_currency}' es una subunidad; usa '{iso_code}' como moneda base."
        )
    return canonical_raw if (is_sub and allow_subunits) else iso_code


def parse_positive_float(
    raw_value: object,
    field_label_es: str,
    row_num: int | None = None,
) -> float:
    """Convierte un valor numérico positivo limpiando símbolos monetarios y comas de miles."""
    prefix = _row_prefix(row_num)
    if isinstance(raw_value, bool) or raw_value is None:
        raise PortfolioValidationError(
            f"{prefix}El campo '{field_label_es}' debe ser un número mayor a cero."
        )

    if isinstance(raw_value, (int, float)):
        numeric = float(raw_value)
    else:
        txt = str(raw_value).strip().replace("$", "").replace(" ", "").replace(",", "")
        if not txt:
            raise PortfolioValidationError(
                f"{prefix}El campo '{field_label_es}' no puede estar vacío."
            )
        try:
            numeric = float(txt)
        except ValueError as exc:
            raise PortfolioValidationError(
                f"{prefix}El valor '{raw_value}' en '{field_label_es}' no es un número válido."
            ) from exc

    if not math.isfinite(numeric) or numeric <= 0.0:
        raise PortfolioValidationError(
            f"{prefix}El campo '{field_label_es}' debe ser mayor a cero (recibido: {raw_value})."
        )
    return numeric


def build_position(
    ticker: object,
    shares: object,
    avg_cost: object,
    currency: object,
    row_num: int | None = None,
) -> PortfolioPosition:
    """Construye y valida estrictamente un objeto `PortfolioPosition`."""
    prefix = _row_prefix(row_num)
    if ticker is None or (isinstance(ticker, float) and math.isnan(ticker)):
        raise PortfolioValidationError(f"{prefix}El símbolo (ticker) no puede estar vacío.")
    try:
        clean_ticker = normalize_ticker(str(ticker))
    except MarketDataError as err:
        raise PortfolioValidationError(f"{prefix}{err}") from err

    clean_shares = parse_positive_float(shares, "títulos (shares)", row_num=row_num)
    clean_avg_cost = parse_positive_float(avg_cost, "precio promedio (avg_cost)", row_num=row_num)
    clean_currency = normalize_currency(currency, row_num=row_num, allow_subunits=True)

    return PortfolioPosition(
        ticker=clean_ticker,
        shares=clean_shares,
        avg_cost=clean_avg_cost,
        currency=clean_currency,
    )


_EXCHANGE_SUFFIX_TO_ISO: tuple[tuple[str, str], ...] = (
    (".MX", "MXN"),
    (".CO", "COP"),
    (".SA", "BRL"),
    (".L", "GBP"),
    (".DE", "EUR"),
    (".PA", "EUR"),
    (".MC", "EUR"),
    (".AS", "EUR"),
    (".MI", "EUR"),
    (".TO", "CAD"),
    (".T", "JPY"),
    (".SW", "CHF"),
    (".AX", "AUD"),
    (".HK", "HKD"),
    (".SN", "CLP"),
    (".BA", "ARS"),
)


def infer_default_currency_for_ticker(raw_ticker: str) -> SupportedCurrency:
    """Sugiere la divisa ISO natural de un símbolo según el catálogo local o su sufijo bursátil."""
    cleaned = raw_ticker.strip().upper()
    cat_entry = get_catalog_instrument_by_symbol(cleaned)
    if cat_entry is not None:
        iso_ccy, _, _, _ = resolve_currency_and_subunit(cat_entry.currency)
        return iso_ccy

    for suffix, iso_ccy in _EXCHANGE_SUFFIX_TO_ISO:
        if cleaned.endswith(suffix):
            return iso_ccy

    if cleaned.endswith("=X") and len(cleaned) == 5:
        maybe_ccy = cleaned[:3]
        if maybe_ccy in SUPPORTED_CURRENCIES:
            return maybe_ccy

    cat_curr = _CATALOG_CURRENCY_BY_TICKER.get(cleaned)
    if cat_curr is not None:
        try:
            iso_ccy, _, _, _ = resolve_currency_and_subunit(cat_curr)
            return iso_ccy
        except ValueError:
            pass
    return "USD"


def consolidate_positions(positions: Sequence[PortfolioPosition]) -> list[PortfolioPosition]:
    """
    Consolida entradas repetidas con el mismo `(ticker, currency)` calculando
    su costo promedio ponderado y preservando el orden original de aparición.
    """
    grouped: dict[tuple[str, SupportedCurrency], tuple[float, float]] = {}
    order: list[tuple[str, SupportedCurrency]] = []

    for pos in positions:
        validated = build_position(pos.ticker, pos.shares, pos.avg_cost, pos.currency)
        key = (validated.ticker, validated.currency)
        if key not in grouped:
            order.append(key)
            grouped[key] = (validated.shares, validated.shares * validated.avg_cost)
        else:
            prev_shares, prev_cost = grouped[key]
            new_shares = prev_shares + validated.shares
            new_total_cost = prev_cost + (validated.shares * validated.avg_cost)
            grouped[key] = (new_shares, new_total_cost)

    result: list[PortfolioPosition] = []
    for key in order:
        tot_shares, tot_cost = grouped[key]
        result.append(
            PortfolioPosition(
                ticker=key[0],
                shares=tot_shares,
                avg_cost=tot_cost / tot_shares,
                currency=key[1],
            )
        )
    return result


def upsert_position(
    existing: Sequence[PortfolioPosition],
    new_position: PortfolioPosition,
    mode: Literal["accumulate", "replace"] = "accumulate",
) -> list[PortfolioPosition]:
    """
    Agrega o actualiza una posición en la lista actual:
        - `'accumulate'`: si el mismo `(ticker, currency)` ya existe, acumula títulos y pondera costo.
        - `'replace'`: reemplaza cualquier entrada previa del mismo `ticker` por `new_position`.
    """
    validated = build_position(
        new_position.ticker,
        new_position.shares,
        new_position.avg_cost,
        new_position.currency,
    )
    current = list(existing)
    if mode == "replace":
        replaced = False
        updated: list[PortfolioPosition] = []
        for item in current:
            if item.ticker == validated.ticker:
                if not replaced:
                    updated.append(validated)
                    replaced = True
            else:
                updated.append(item)
        if not replaced:
            updated.append(validated)
        return updated

    current.append(validated)
    return consolidate_positions(current)


def remove_position_by_ticker(
    existing: Sequence[PortfolioPosition],
    ticker: str,
) -> list[PortfolioPosition]:
    """Elimina todas las ocurrencias de `ticker` devolviendo una nueva lista limpia."""
    clean_target = normalize_ticker(ticker)
    return [pos for pos in existing if pos.ticker != clean_target]


def get_sample_portfolio() -> list[PortfolioPosition]:
    """
    Devuelve una cartera de ejemplo realista y multi-divisa (ETFs, acciones y FIBRA)
    para explorar `Mi Portafolio` con un solo clic.
    """
    return [
        PortfolioPosition(ticker="VOO", shares=6.0, avg_cost=485.00, currency="USD"),
        PortfolioPosition(ticker="NVDA", shares=12.0, avg_cost=118.50, currency="USD"),
        PortfolioPosition(ticker="IVVPESO.MX", shares=180.0, avg_cost=96.40, currency="MXN"),
        PortfolioPosition(ticker="FUNO11.MX", shares=450.0, avg_cost=21.20, currency="MXN"),
    ]


def compute_fx_rate(
    from_currency: SupportedCurrency,
    to_currency: SupportedCurrency,
    usd_rates: Mapping[SupportedCurrency, float],
) -> float:
    """
    Calcula el factor de conversión `from_currency -> to_currency` normalizando
    subunidades (`GBp`, `ZAc`, `ILA`) y triangulando vía `USD`.
    """
    try:
        return compute_triangulated_fx_rate(from_currency, to_currency, usd_rates)
    except (ValueError, KeyError) as exc:
        raise PortfolioValidationError(str(exc)) from exc


def convert_currency_amount(
    amount: float,
    from_currency: SupportedCurrency,
    to_currency: SupportedCurrency,
    usd_rates: Mapping[SupportedCurrency, float],
) -> float:
    """Convierte un monto monetario de `from_currency` hacia `to_currency`."""
    return float(amount) * compute_fx_rate(from_currency, to_currency, usd_rates)


def _fetch_symbol_quote_safe(symbol: str, period: str = "1mo") -> RawSymbolMetrics:
    """Consulta el último cierre disponible de `symbol` con aislamiento total de errores."""
    try:
        yf_ticker = yf.Ticker(symbol)
        hist = yf_ticker.history(period=period, interval="1d", auto_adjust=True)
        prices = _extract_clean_close_series(hist)
        last_price, change_1d, change_30d = compute_price_changes_from_series(prices)
        if last_price is None or not math.isfinite(last_price) or last_price <= 0.0:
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
            last_price=float(last_price),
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


def _download_symbols_batch(
    symbols: tuple[str, ...],
    max_workers: int = 6,
) -> dict[str, RawSymbolMetrics]:
    """Descarga un conjunto deduplicado de símbolos (paralelo en vivo, secuencial bajo mocks)."""
    unique_ordered = tuple(dict.fromkeys(symbols))
    if not unique_ordered:
        return {}

    use_threads = (
        isinstance(getattr(yf, "Ticker", None), type)
        and max_workers > 1
        and len(unique_ordered) > 1
    )
    quotes: dict[str, RawSymbolMetrics] = {}
    if use_threads:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_ordered))) as pool:
            for item in pool.map(_fetch_symbol_quote_safe, unique_ordered):
                quotes[item.symbol] = item
    else:
        for sym in unique_ordered:
            quotes[sym] = _fetch_symbol_quote_safe(sym)
    return quotes


@st.cache_data(ttl=300, show_spinner=False)
def fetch_portfolio_quotes_cached(symbols: tuple[str, ...]) -> dict[str, RawSymbolMetrics]:
    """Envoltorio cacheado por 5 minutos (`ttl=300`) para cotizaciones de cartera y tipos de cambio."""
    return _download_symbols_batch(symbols)


def clear_portfolio_quotes_cache() -> None:
    """Limpia explícitamente la caché de 5 minutos de cotizaciones de cartera."""
    fetch_portfolio_quotes_cached.clear()


def valuate_portfolio(
    positions: Sequence[PortfolioPosition],
    base_currency: str = "MXN",
    quotes_override: Mapping[str, RawSymbolMetrics] | None = None,
    use_cache: bool = True,
) -> PortfolioValuationSnapshot:
    """
    Valúa la cartera completa en `base_currency` (`MXN`, `USD` o `COP`).

    Reglas de resiliencia:
        - Si la cartera está vacía, retorna totales en cero sin consultar red.
        - Si un activo falla al descargar cotización, utiliza su `avg_cost` como precio de respaldo
          (`is_live_price=False`) para no distorsionar el patrimonio con ceros artificiales.
        - Si `MXN=X` o `COP=X` fallan cuando son requeridos, aplica `FALLBACK_USD_RATES` y marca
          `used_fx_fallback=True`.
    """
    norm_base = normalize_currency(base_currency)
    fetched_hms = datetime.now().strftime("%H:%M")
    clean_positions = consolidate_positions(positions)

    if not clean_positions:
        return PortfolioValuationSnapshot(
            base_currency=norm_base,
            positions=(),
            total_value_base=0.0,
            total_cost_base=0.0,
            total_pnl_base=0.0,
            total_pnl_pct=0.0,
            asset_count=0,
            usd_rates=dict(FALLBACK_USD_RATES),
            fetched_at_hms=fetched_hms,
            any_live_data=False,
            has_price_fallbacks=False,
            fallback_tickers=(),
            used_fx_fallback=False,
        )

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
    all_symbols = tuple(dict.fromkeys((*asset_symbols, *required_fx_symbols)))

    if quotes_override is not None:
        quotes_map = dict(quotes_override)
    elif use_cache:
        quotes_map = fetch_portfolio_quotes_cached(all_symbols)
    else:
        quotes_map = _download_symbols_batch(all_symbols)

    usd_rates: dict[SupportedCurrency, float] = dict(FALLBACK_USD_RATES)
    used_fx_fallback = False
    any_live_fx = False

    for fx_ccy in required_fx_currencies:
        fx_quote = resolve_usd_rate_for_currency(
            fx_ccy,
            quotes_by_symbol=quotes_map,
            allow_fallback=False,
        )
        if fx_quote.is_available and fx_quote.units_per_usd is not None and fx_quote.units_per_usd > 0.0:
            usd_rates[fx_ccy] = float(fx_quote.units_per_usd)
            any_live_fx = True
        else:
            usd_rates[fx_ccy] = FALLBACK_USD_RATES[fx_ccy]
            used_fx_fallback = True

    prelim_items: list[dict[str, object]] = []
    fallback_tickers: list[str] = []
    any_live_asset = False

    for pos in clean_positions:
        metric = quotes_map.get(pos.ticker)
        is_live = bool(
            metric is not None
            and metric.is_available
            and metric.last_price is not None
            and metric.last_price > 0.0
        )
        if is_live and metric is not None and metric.last_price is not None:
            live_price: float | None = float(metric.last_price)
            effective_price = live_price
            any_live_asset = True
        else:
            live_price = None
            effective_price = pos.avg_cost
            fallback_tickers.append(pos.ticker)

        fx_to_base = compute_fx_rate(pos.currency, norm_base, usd_rates)
        cost_native = pos.shares * pos.avg_cost
        value_native = pos.shares * effective_price

        cost_base = cost_native * fx_to_base
        value_base = value_native * fx_to_base
        pnl_base = value_base - cost_base
        pnl_pct = (pnl_base / cost_base) if cost_base > 0.0 else 0.0

        prelim_items.append(
            {
                "ticker": pos.ticker,
                "name": _CATALOG_NAME_BY_TICKER.get(pos.ticker, pos.ticker),
                "shares": pos.shares,
                "currency": pos.currency,
                "avg_cost_native": pos.avg_cost,
                "current_price_native": live_price,
                "effective_price_native": effective_price,
                "fx_rate_to_base": fx_to_base,
                "cost_basis_base": cost_base,
                "market_value_base": value_base,
                "pnl_money_base": pnl_base,
                "pnl_pct": pnl_pct,
                "is_live_price": is_live,
            }
        )

    total_value_base = float(sum(float(item["market_value_base"]) for item in prelim_items))  # type: ignore[arg-type]
    total_cost_base = float(sum(float(item["cost_basis_base"]) for item in prelim_items))  # type: ignore[arg-type]
    total_pnl_base = total_value_base - total_cost_base
    total_pnl_pct = (total_pnl_base / total_cost_base) if total_cost_base > 0.0 else 0.0

    valued_positions: list[ValuedPosition] = []
    for item in prelim_items:
        mkt_val = float(item["market_value_base"])  # type: ignore[arg-type]
        weight_pct = (mkt_val / total_value_base * 100.0) if total_value_base > 0.0 else 0.0
        valued_positions.append(
            ValuedPosition(
                ticker=str(item["ticker"]),
                name=str(item["name"]),
                shares=float(item["shares"]),  # type: ignore[arg-type]
                currency=item["currency"],  # type: ignore[arg-type]
                avg_cost_native=float(item["avg_cost_native"]),  # type: ignore[arg-type]
                current_price_native=(
                    float(item["current_price_native"])  # type: ignore[arg-type]
                    if item["current_price_native"] is not None
                    else None
                ),
                effective_price_native=float(item["effective_price_native"]),  # type: ignore[arg-type]
                fx_rate_to_base=float(item["fx_rate_to_base"]),  # type: ignore[arg-type]
                cost_basis_base=float(item["cost_basis_base"]),  # type: ignore[arg-type]
                market_value_base=mkt_val,
                pnl_money_base=float(item["pnl_money_base"]),  # type: ignore[arg-type]
                pnl_pct=float(item["pnl_pct"]),  # type: ignore[arg-type]
                weight_pct=weight_pct,
                is_live_price=bool(item["is_live_price"]),
            )
        )

    return PortfolioValuationSnapshot(
        base_currency=norm_base,
        positions=tuple(valued_positions),
        total_value_base=total_value_base,
        total_cost_base=total_cost_base,
        total_pnl_base=total_pnl_base,
        total_pnl_pct=total_pnl_pct,
        asset_count=len(valued_positions),
        usd_rates=usd_rates,
        fetched_at_hms=fetched_hms,
        any_live_data=bool(any_live_asset or any_live_fx),
        has_price_fallbacks=bool(fallback_tickers),
        fallback_tickers=tuple(fallback_tickers),
        used_fx_fallback=used_fx_fallback,
    )


def _normalize_header_token(raw_col: object) -> str:
    """Estandariza un nombre de columna removiendo acentos, mayúsculas y separadores."""
    text = str(raw_col).strip().lower()
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = ascii_only.replace("-", "_").replace(" ", "_").replace("/", "_")
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_")


def parse_portfolio_dataframe(df: pd.DataFrame) -> list[PortfolioPosition]:
    """Valida un `DataFrame` tabular y devuelve su lista consolidada de `PortfolioPosition`."""
    if df is None or df.columns.empty:
        raise PortfolioValidationError(
            "El archivo está vacío o no incluye encabezados válidos. "
            "Se requieren las columnas: ticker, shares, avg_cost y currency."
        )

    resolved_col_map: dict[str, str] = {}
    for col in df.columns:
        token = _normalize_header_token(col)
        for canonical, aliases in _COLUMN_ALIASES.items():
            if token in aliases and canonical not in resolved_col_map:
                resolved_col_map[canonical] = str(col)

    missing = [
        _REQUIRED_COLUMN_LABELS_ES[col_key]
        for col_key in CANONICAL_PORTFOLIO_COLUMNS
        if col_key not in resolved_col_map
    ]
    if missing:
        raise PortfolioValidationError(
            f"Faltan columnas obligatorias en el archivo: {', '.join(missing)}."
        )

    subset_cols = [resolved_col_map[c] for c in CANONICAL_PORTFOLIO_COLUMNS]
    working = df[subset_cols].copy()

    # Ignorar filas completamente en blanco (comunes al final de hojas Excel)
    non_blank_mask = ~working.isna().all(axis=1)
    for col in subset_cols:
        if working[col].dtype == object:
            working[col] = working[col].map(
                lambda v: None if (isinstance(v, str) and not v.strip()) else v
            )
    non_blank_mask = ~working.isna().all(axis=1)
    working = working.loc[non_blank_mask]

    if working.empty:
        raise PortfolioValidationError(
            "El archivo no contiene posiciones registradas. "
            "Agrega al menos una fila con ticker, títulos, precio promedio y divisa."
        )

    parsed_positions: list[PortfolioPosition] = []
    for idx_pos, (orig_idx, row) in enumerate(working.iterrows()):
        row_num = int(orig_idx) + 2 if isinstance(orig_idx, int) else (idx_pos + 2)
        pos = build_position(
            ticker=row[resolved_col_map["ticker"]],
            shares=row[resolved_col_map["shares"]],
            avg_cost=row[resolved_col_map["avg_cost"]],
            currency=row[resolved_col_map["currency"]],
            row_num=row_num,
        )
        parsed_positions.append(pos)

    return consolidate_positions(parsed_positions)


def parse_portfolio_csv(content: bytes | str) -> list[PortfolioPosition]:
    """Importa y valida una cartera desde texto o bytes CSV (UTF-8 / UTF-8-BOM / Latin-1)."""
    if isinstance(content, bytes):
        if not content.strip():
            raise PortfolioValidationError("El archivo CSV está vacío.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("latin-1")
    else:
        text = content

    if not text or not text.strip():
        raise PortfolioValidationError("El archivo CSV está vacío.")

    first_line = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = ";" if (";" in first_line and "," not in first_line) else ","

    try:
        df = pd.read_csv(io.StringIO(text), sep=delimiter, dtype=object)
    except Exception as exc:
        raise PortfolioValidationError(
            "No fue posible leer el archivo CSV. Verifica que esté separado por comas y tenga encabezados."
        ) from exc

    return parse_portfolio_dataframe(df)


def parse_portfolio_excel(content: bytes) -> list[PortfolioPosition]:
    """Importa y valida una cartera desde bytes de un archivo Excel (`.xlsx`)."""
    if not content:
        raise PortfolioValidationError("El archivo Excel está vacío.")
    try:
        df = pd.read_excel(io.BytesIO(content), sheet_name=0, engine="openpyxl", dtype=object)
    except Exception as exc:
        raise PortfolioValidationError(
            "No fue posible abrir el archivo Excel (.xlsx). Verifica que sea un libro válido y no esté dañado."
        ) from exc

    return parse_portfolio_dataframe(df)


def import_portfolio_file(filename: str, content: bytes) -> list[PortfolioPosition]:
    """Despacha la importación según la extensión del archivo (`.csv` o `.xlsx`)."""
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".csv":
        return parse_portfolio_csv(content)
    if suffix == ".xlsx":
        return parse_portfolio_excel(content)
    raise PortfolioValidationError(
        f"Formato de archivo '{suffix or filename}' no soportado. Sube un archivo .csv o .xlsx."
    )


def export_portfolio_csv(positions: Sequence[PortfolioPosition]) -> bytes:
    """Exporta las posiciones de la cartera a CSV limpio en UTF-8."""
    clean = consolidate_positions(positions)
    rows = [
        {
            "ticker": pos.ticker,
            "shares": pos.shares,
            "avg_cost": round(pos.avg_cost, 6),
            "currency": pos.currency,
        }
        for pos in clean
    ]
    df = pd.DataFrame(rows, columns=list(CANONICAL_PORTFOLIO_COLUMNS))
    return df.to_csv(index=False).encode("utf-8")


def _style_excel_header(ws: openpyxl.worksheet.worksheet.Worksheet, col_count: int) -> None:
    header_fill = PatternFill(start_color="2F36D8", end_color="2F36D8", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    for col_idx in range(1, col_count + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")


def export_portfolio_excel(
    positions: Sequence[PortfolioPosition],
    valuation: PortfolioValuationSnapshot | None = None,
) -> bytes:
    """
    Exporta la cartera a un libro Excel (`.xlsx`) en memoria.
    La primera hoja `'Portafolio'` conserva las 4 columnas canónicas exactas para reimportación directa.
    """
    clean = consolidate_positions(positions)
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Portafolio"

    ws.append(list(CANONICAL_PORTFOLIO_COLUMNS))
    _style_excel_header(ws, len(CANONICAL_PORTFOLIO_COLUMNS))

    for row_idx, pos in enumerate(clean, start=2):
        ws.cell(row=row_idx, column=1, value=pos.ticker)
        c_shares = ws.cell(row=row_idx, column=2, value=float(pos.shares))
        c_shares.number_format = "#,##0.####"
        c_cost = ws.cell(row=row_idx, column=3, value=float(pos.avg_cost))
        c_cost.number_format = "#,##0.00"
        ws.cell(row=row_idx, column=4, value=pos.currency)

    for col_letter, width in (("A", 16), ("B", 14), ("C", 18), ("D", 12)):
        ws.column_dimensions[col_letter].width = width

    if valuation is not None and valuation.positions:
        ws_val = wb.create_sheet(title="Valuacion")
        base_ccy = valuation.base_currency
        val_headers = [
            "Ticker",
            "Instrumento",
            "Titulos",
            "Divisa origen",
            "Precio promedio",
            "Precio actual",
            f"Valor hoy ({base_ccy})",
            "Peso (%)",
            f"Ganancia o perdida ({base_ccy})",
            "Rendimiento (%)",
        ]
        ws_val.append(val_headers)
        _style_excel_header(ws_val, len(val_headers))

        for r_idx, vp in enumerate(valuation.positions, start=2):
            ws_val.cell(row=r_idx, column=1, value=vp.ticker)
            ws_val.cell(row=r_idx, column=2, value=vp.name)
            ws_val.cell(row=r_idx, column=3, value=vp.shares).number_format = "#,##0.####"
            ws_val.cell(row=r_idx, column=4, value=vp.currency)
            ws_val.cell(row=r_idx, column=5, value=vp.avg_cost_native).number_format = "#,##0.00"
            ws_val.cell(row=r_idx, column=6, value=vp.effective_price_native).number_format = "#,##0.00"
            ws_val.cell(row=r_idx, column=7, value=vp.market_value_base).number_format = "$#,##0.00"
            ws_val.cell(row=r_idx, column=8, value=vp.weight_pct / 100.0).number_format = "0.00%"
            ws_val.cell(row=r_idx, column=9, value=vp.pnl_money_base).number_format = "$#,##0.00"
            ws_val.cell(row=r_idx, column=10, value=vp.pnl_pct).number_format = "+0.00%;-0.00%;0.00%"

        for col_letter, width in (
            ("A", 15),
            ("B", 30),
            ("C", 13),
            ("D", 14),
            ("E", 16),
            ("F", 16),
            ("G", 20),
            ("H", 12),
            ("I", 24),
            ("J", 16),
        ):
            ws_val.column_dimensions[col_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_portfolio_template_csv() -> bytes:
    """Genera una plantilla CSV vacía con las 4 columnas canónicas lista para llenar."""
    return (",".join(CANONICAL_PORTFOLIO_COLUMNS) + "\n").encode("utf-8")


def generate_portfolio_template_excel() -> bytes:
    """Genera una plantilla Excel (`.xlsx`) vacía con hoja `'Portafolio'` y hoja `'Instrucciones'`."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Portafolio"

    ws.append(list(CANONICAL_PORTFOLIO_COLUMNS))
    _style_excel_header(ws, len(CANONICAL_PORTFOLIO_COLUMNS))
    for col_letter, width in (("A", 16), ("B", 14), ("C", 18), ("D", 12)):
        ws.column_dimensions[col_letter].width = width

    ws_help = wb.create_sheet(title="Instrucciones")
    ws_help.append(["Columna", "Descripcion", "Ejemplo"])
    _style_excel_header(ws_help, 3)
    guide_rows = [
        ("ticker", "Simbolo en Yahoo Finance (ej. VOO, NVDA, IVVPESO.MX, FUNO11.MX)", "VOO"),
        ("shares", "Cantidad de titulos comprados (mayor a 0, acepta decimales)", "6"),
        ("avg_cost", "Precio promedio de compra por titulo en su divisa", "485.00"),
        ("currency", "Divisa de compra: USD, MXN o COP", "USD"),
    ]
    for row in guide_rows:
        ws_help.append(list(row))
    ws_help.column_dimensions["A"].width = 16
    ws_help.column_dimensions["B"].width = 64
    ws_help.column_dimensions["C"].width = 16

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
