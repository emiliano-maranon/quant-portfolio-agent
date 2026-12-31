"""
Motor multi-divisa ISO 4217 con triangulación vía USD y normalización de subunidades (`data/fx.py`).

Diseño arquitectónico:
    - 100% libre de `streamlit` y de componentes visuales (`ui/`).
    - Catálogo amplio de divisas ISO globales y latinoamericanas (30 divisas), con nombre en
      español, símbolo monetario, palabras clave de búsqueda (país, región, alias sin acentos)
      y bandera `is_featured` para priorizar sugerencias frecuentes.
    - Normalización estricta de subunidades sensible a mayúsculas/minúsculas antes de convertir:
        * `GBp` / `GBX` -> `GBP` (factor `0.01`; `GBP` en mayúsculas conserva factor `1.0`).
        * `ZAc` / `ZAC` -> `ZAR` (factor `0.01`; `ZAR` conserva factor `1.0`).
        * `ILA` / `ILX` -> `ILS` (factor `0.01`; `ILS` conserva factor `1.0`).
    - Triangulación determinista vía `USD` (`A -> USD -> B`):
        * Soporta pares directos (`USD{CCY}=X`, `{CCY}=X`: unidades de divisa por `1 USD`) y
          pares cotizados de forma invertida en Yahoo Finance (`EURUSD=X`, `GBPUSD=X`,
          `AUDUSD=X`, `NZDUSD=X`, `{CCY}USD=X`: dólares por `1` unidad de divisa).
        * Registra fecha del último cierre (`as_of_date`), detección de dato vencido (`is_stale`)
          y aislamiento limpio de errores sin interrumpir la aplicación.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
from typing import Literal

import pandas as pd
import yfinance as yf

from data.catalog import normalize_search_text

QuoteDirection = Literal["identity", "ccy_per_usd", "usd_per_ccy"]
FxQuoteStatus = Literal["ok", "stale", "fallback", "unavailable"]

DEFAULT_MAX_FX_AGE_DAYS: int = 5


class FxRateUnavailableError(ValueError):
    """Error trazable cuando no existe tasa de cambio disponible y no se permite respaldo."""


@dataclass(frozen=True)
class YahooFxCandidate:
    """Candidato ordenado de símbolo en Yahoo Finance y su convención de cotización."""

    symbol: str
    direction: QuoteDirection


@dataclass(frozen=True)
class CurrencySpec:
    """Definición inmutable de una divisa ISO 4217 soportada por el catálogo."""

    code: str
    name_es: str
    symbol: str
    aliases: tuple[str, ...]
    is_featured: bool
    primary_yahoo_symbol: str
    primary_direction: QuoteDirection
    yahoo_candidates: tuple[YahooFxCandidate, ...]
    fallback_per_usd: float


@dataclass(frozen=True)
class SubunitNormalization:
    """Resultado trazable de normalizar una divisa o subunidad bursátil a su código ISO 4217."""

    raw_code: str
    iso_code: str
    scale_factor: float
    is_subunit: bool
    normalized_amount: float


@dataclass(frozen=True)
class FxHistoryObservation:
    """Observación cruda extraída del historial diario de un par cambiario."""

    symbol: str
    last_price: float | None
    as_of_date: date | None
    is_available: bool


@dataclass(frozen=True)
class FxRateQuote:
    """Estado trazable de la tasa de cambio de una divisa ISO respecto a `1.00 USD`."""

    currency: str
    units_per_usd: float | None
    source_symbol: str | None
    raw_quote: float | None
    is_inverted_quote: bool
    as_of_date: date | None
    is_stale: bool
    is_available: bool
    used_fallback: bool
    status: FxQuoteStatus


@dataclass(frozen=True)
class FxConversionResult:
    """Resultado completo y auditado de una conversión `from_currency -> USD -> to_currency`."""

    original_amount: float
    from_currency_raw: str
    from_currency_iso: str
    from_subunit_factor: float
    normalized_source_amount: float
    to_currency_raw: str
    to_currency_iso: str
    to_subunit_factor: float
    effective_rate: float | None
    triangulated_rate_iso: float | None
    amount_usd: float | None
    converted_amount: float | None
    as_of_date: date | None
    is_stale: bool
    used_fallback: bool
    is_available: bool
    status: FxQuoteStatus
    error_message: str | None = None


FxHistoryFetcher = Callable[[str], FxHistoryObservation]


def _direct_candidates(
    code: str,
    *,
    prefer_short_symbol: bool = False,
) -> tuple[YahooFxCandidate, ...]:
    """Construye la cadena de candidatos para divisas cotizadas en unidades por `1 USD`."""
    short_sym = YahooFxCandidate(f"{code}=X", "ccy_per_usd")
    long_sym = YahooFxCandidate(f"USD{code}=X", "ccy_per_usd")
    inv_sym = YahooFxCandidate(f"{code}USD=X", "usd_per_ccy")
    if prefer_short_symbol:
        return (short_sym, long_sym, inv_sym)
    return (long_sym, short_sym, inv_sym)


def _inverted_candidates(code: str) -> tuple[YahooFxCandidate, ...]:
    """Construye la cadena de candidatos para divisas cotizadas en `USD` por `1` unidad."""
    return (
        YahooFxCandidate(f"{code}USD=X", "usd_per_ccy"),
        YahooFxCandidate(f"USD{code}=X", "ccy_per_usd"),
        YahooFxCandidate(f"{code}=X", "ccy_per_usd"),
    )


def _make_currency_spec(
    code: str,
    name_es: str,
    symbol: str,
    aliases: tuple[str, ...],
    *,
    is_featured: bool,
    fallback_per_usd: float,
    inverted_primary: bool = False,
    prefer_short_symbol: bool = False,
) -> CurrencySpec:
    if code == "USD":
        return CurrencySpec(
            code="USD",
            name_es=name_es,
            symbol=symbol,
            aliases=aliases,
            is_featured=is_featured,
            primary_yahoo_symbol="USD",
            primary_direction="identity",
            yahoo_candidates=(),
            fallback_per_usd=1.0,
        )
    if inverted_primary:
        cands = _inverted_candidates(code)
    else:
        cands = _direct_candidates(code, prefer_short_symbol=prefer_short_symbol)
    primary = cands[0]
    return CurrencySpec(
        code=code,
        name_es=name_es,
        symbol=symbol,
        aliases=aliases,
        is_featured=is_featured,
        primary_yahoo_symbol=primary.symbol,
        primary_direction=primary.direction,
        yahoo_candidates=cands,
        fallback_per_usd=fallback_per_usd,
    )


# =============================================================================
# Catálogo curado de 30 divisas ISO 4217 (sugerencias principales primero)
# =============================================================================

ISO_CURRENCY_CATALOG: tuple[CurrencySpec, ...] = (
    # --- Sugerencias destacadas (is_featured=True) ---
    _make_currency_spec(
        "MXN",
        "Peso mexicano",
        "$",
        ("mexico", "peso mexicano", "pesos mexicanos", "mx", "cdmx", "banxico"),
        is_featured=True,
        fallback_per_usd=20.00,
        prefer_short_symbol=True,
    ),
    _make_currency_spec(
        "USD",
        "Dólar estadounidense",
        "US$",
        ("dolar", "dolares", "dolar estadounidense", "estados unidos", "eeuu", "usa", "us dollar"),
        is_featured=True,
        fallback_per_usd=1.00,
    ),
    _make_currency_spec(
        "EUR",
        "Euro",
        "€",
        ("euro", "euros", "europa", "zona euro", "union europea", "espana", "alemania", "francia"),
        is_featured=True,
        fallback_per_usd=0.92,
        inverted_primary=True,
    ),
    _make_currency_spec(
        "BRL",
        "Real brasileño",
        "R$",
        ("brasil", "real", "reales", "real brasileno", "brazil", "b3"),
        is_featured=True,
        fallback_per_usd=5.75,
    ),
    _make_currency_spec(
        "GBP",
        "Libra esterlina",
        "£",
        ("libra", "libras", "libra esterlina", "reino unido", "gran bretana", "inglaterra", "londres", "uk", "pound"),
        is_featured=True,
        fallback_per_usd=0.79,
        inverted_primary=True,
    ),
    _make_currency_spec(
        "COP",
        "Peso colombiano",
        "$",
        ("colombia", "peso colombiano", "pesos colombianos", "bogota"),
        is_featured=True,
        fallback_per_usd=4200.00,
        prefer_short_symbol=True,
    ),
    _make_currency_spec(
        "CAD",
        "Dólar canadiense",
        "CA$",
        ("canada", "dolar canadiense", "loonie", "toronto"),
        is_featured=True,
        fallback_per_usd=1.40,
    ),
    _make_currency_spec(
        "JPY",
        "Yen japonés",
        "¥",
        ("japon", "yen", "yenes", "yen japones", "tokio", "japan"),
        is_featured=True,
        fallback_per_usd=152.00,
    ),
    _make_currency_spec(
        "CHF",
        "Franco suizo",
        "CHF",
        ("suiza", "franco", "franco suizo", "zurich", "swiss franc"),
        is_featured=True,
        fallback_per_usd=0.88,
    ),
    _make_currency_spec(
        "CLP",
        "Peso chileno",
        "$",
        ("chile", "peso chileno", "pesos chilenos", "santiago"),
        is_featured=True,
        fallback_per_usd=975.00,
    ),
    _make_currency_spec(
        "PEN",
        "Sol peruano",
        "S/",
        ("peru", "sol", "soles", "sol peruano", "nuevo sol", "lima"),
        is_featured=True,
        fallback_per_usd=3.75,
    ),
    # --- Divisas adicionales LATAM y globales (is_featured=False) ---
    _make_currency_spec(
        "ARS",
        "Peso argentino",
        "$",
        ("argentina", "peso argentino", "pesos argentinos", "buenos aires"),
        is_featured=False,
        fallback_per_usd=1050.00,
    ),
    _make_currency_spec(
        "UYU",
        "Peso uruguayo",
        "$U",
        ("uruguay", "peso uruguayo", "montevideo"),
        is_featured=False,
        fallback_per_usd=42.50,
    ),
    _make_currency_spec(
        "CRC",
        "Colón costarricense",
        "₡",
        ("costa rica", "colon", "colon costarricense"),
        is_featured=False,
        fallback_per_usd=515.00,
    ),
    _make_currency_spec(
        "DOP",
        "Peso dominicano",
        "RD$",
        ("republica dominicana", "dominicana", "peso dominicano"),
        is_featured=False,
        fallback_per_usd=60.50,
    ),
    _make_currency_spec(
        "GTQ",
        "Quetzal guatemalteco",
        "Q",
        ("guatemala", "quetzal", "quetzales"),
        is_featured=False,
        fallback_per_usd=7.75,
    ),
    _make_currency_spec(
        "AUD",
        "Dólar australiano",
        "A$",
        ("australia", "dolar australiano", "aussie", "sidney"),
        is_featured=False,
        fallback_per_usd=1.55,
        inverted_primary=True,
    ),
    _make_currency_spec(
        "NZD",
        "Dólar neozelandés",
        "NZ$",
        ("nueva zelanda", "dolar neozelandes", "kiwi"),
        is_featured=False,
        fallback_per_usd=1.70,
        inverted_primary=True,
    ),
    _make_currency_spec(
        "CNY",
        "Yuan chino",
        "¥",
        ("china", "yuan", "renminbi", "rmb", "shanghai"),
        is_featured=False,
        fallback_per_usd=7.25,
    ),
    _make_currency_spec(
        "HKD",
        "Dólar de Hong Kong",
        "HK$",
        ("hong kong", "dolar hong kong"),
        is_featured=False,
        fallback_per_usd=7.78,
    ),
    _make_currency_spec(
        "TWD",
        "Nuevo dólar taiwanés",
        "NT$",
        ("taiwan", "dolar taiwanes", "taipei"),
        is_featured=False,
        fallback_per_usd=32.50,
    ),
    _make_currency_spec(
        "KRW",
        "Won surcoreano",
        "₩",
        ("corea", "corea del sur", "won", "won surcoreano", "seul"),
        is_featured=False,
        fallback_per_usd=1400.00,
    ),
    _make_currency_spec(
        "INR",
        "Rupia india",
        "₹",
        ("india", "rupia", "rupia india", "mumbai"),
        is_featured=False,
        fallback_per_usd=84.50,
    ),
    _make_currency_spec(
        "SGD",
        "Dólar de Singapur",
        "S$",
        ("singapur", "dolar singapur", "singapore"),
        is_featured=False,
        fallback_per_usd=1.35,
    ),
    _make_currency_spec(
        "SEK",
        "Corona sueca",
        "kr",
        ("suecia", "corona sueca", "estocolmo"),
        is_featured=False,
        fallback_per_usd=10.85,
    ),
    _make_currency_spec(
        "NOK",
        "Corona noruega",
        "kr",
        ("noruega", "corona noruega", "oslo"),
        is_featured=False,
        fallback_per_usd=11.10,
    ),
    _make_currency_spec(
        "DKK",
        "Corona danesa",
        "kr",
        ("dinamarca", "corona danesa", "copenhague"),
        is_featured=False,
        fallback_per_usd=6.88,
    ),
    _make_currency_spec(
        "PLN",
        "Złoty polaco",
        "zł",
        ("polonia", "zloty", "zloty polaco", "varsovia"),
        is_featured=False,
        fallback_per_usd=4.05,
    ),
    _make_currency_spec(
        "ZAR",
        "Rand sudafricano",
        "R",
        ("sudafrica", "rand", "rand sudafricano", "johannesburgo"),
        is_featured=False,
        fallback_per_usd=18.20,
    ),
    _make_currency_spec(
        "TRY",
        "Lira turca",
        "₺",
        ("turquia", "lira", "lira turca", "estambul"),
        is_featured=False,
        fallback_per_usd=35.00,
    ),
    _make_currency_spec(
        "ILS",
        "Nuevo séquel israelí",
        "₪",
        ("israel", "sequel", "shekel", "nuevo sequel", "tel aviv"),
        is_featured=False,
        fallback_per_usd=3.70,
    ),
)

_ORDERED_CATALOG: tuple[CurrencySpec, ...] = tuple(
    sorted(ISO_CURRENCY_CATALOG, key=lambda c: (not c.is_featured))
)

ISO_CURRENCY_BY_CODE: dict[str, CurrencySpec] = {
    spec.code: spec for spec in _ORDERED_CATALOG
}

ISO_CURRENCY_CODES: tuple[str, ...] = tuple(spec.code for spec in _ORDERED_CATALOG)

FEATURED_CURRENCY_CODES: tuple[str, ...] = tuple(
    spec.code for spec in _ORDERED_CATALOG if spec.is_featured
)

FALLBACK_USD_RATES_BY_ISO: dict[str, float] = {
    spec.code: spec.fallback_per_usd for spec in _ORDERED_CATALOG
}

# =============================================================================
# Reglas de subunidades (sensibles a mayúsculas antes de aplicar .upper())
# =============================================================================

# Subunidades exactas sensibles a mayúsculas (ej. 'GBp' = peniques; 'GBP' = libras)
_CASE_SENSITIVE_SUBUNITS: dict[str, tuple[str, float, str]] = {
    "GBp": ("GBP", 0.01, "GBp"),
    "ZAc": ("ZAR", 0.01, "ZAc"),
    "ILa": ("ILS", 0.01, "ILA"),
}

# Códigos de subunidad no ambiguos frente a códigos ISO de 3 letras en cualquier capitalización
_CASE_INSENSITIVE_SUBUNITS: dict[str, tuple[str, float, str]] = {
    "GBX": ("GBP", 0.01, "GBX"),
    "ZAC": ("ZAR", 0.01, "ZAc"),
    "ILA": ("ILS", 0.01, "ILA"),
    "ILX": ("ILS", 0.01, "ILX"),
}


def resolve_currency_and_subunit(raw_currency: object) -> tuple[str, float, bool, str]:
    """
    Resuelve un código de divisa o subunidad bursátil respetando sensibilidad de mayúsculas/minúsculas.

    Retorna `(iso_code, scale_factor, is_subunit, canonical_raw_code)`:
        - `'GBp'` -> `('GBP', 0.01, True, 'GBp')`
        - `'GBX'` / `'gbx'` -> `('GBP', 0.01, True, 'GBX')`
        - `'GBP'` / `'gbp'` -> `('GBP', 1.0, False, 'GBP')`
        - `'ZAc'` / `'ZAC'` / `'zac'` -> `('ZAR', 0.01, True, 'ZAc')`
        - `'ZAR'` / `'zar'` -> `('ZAR', 1.0, False, 'ZAR')`
        - `'ILA'` / `'ILX'` -> `('ILS', 0.01, True, 'ILA' | 'ILX')`
        - `'ILS'` / `'ils'` -> `('ILS', 1.0, False, 'ILS')`

    Lanza `ValueError` si el código no corresponde a ninguna divisa ISO ni subunidad soportada.
    """
    if raw_currency is None or (isinstance(raw_currency, float) and math.isnan(raw_currency)):
        raise ValueError("El código de divisa no puede estar vacío.")

    stripped = str(raw_currency).strip()
    if not stripped:
        raise ValueError("El código de divisa no puede estar vacío.")

    # 1. Revisión exacta sensible a mayúsculas/minúsculas ANTES de .upper()
    if stripped in _CASE_SENSITIVE_SUBUNITS:
        iso_code, factor, canonical_sub = _CASE_SENSITIVE_SUBUNITS[stripped]
        return iso_code, factor, True, canonical_sub

    upper = stripped.upper()

    # 2. Subunidades cuyo código en mayúsculas es distinto de la divisa principal (GBX, ZAC, ILA, ILX)
    if upper in _CASE_INSENSITIVE_SUBUNITS:
        iso_code, factor, canonical_sub = _CASE_INSENSITIVE_SUBUNITS[upper]
        return iso_code, factor, True, canonical_sub

    # 3. Divisas principales ISO 4217 (ej. 'GBP', 'ZAR', 'ILS', 'MXN', 'USD', 'EUR', 'BRL', ...)
    if upper in ISO_CURRENCY_BY_CODE:
        return upper, 1.0, False, upper

    raise ValueError(f"La divisa '{raw_currency}' no es un código ISO compatible.")


def normalize_subunit_amount(amount: float, raw_currency: object) -> SubunitNormalization:
    """
    Normaliza un monto expresado potencialmente en subunidades (ej. `1000 GBp` -> `10.00 GBP`)
    antes de ejecutar cualquier conversión cambiaria.
    """
    numeric_amount = float(amount)
    iso_code, factor, is_sub, canonical_raw = resolve_currency_and_subunit(raw_currency)
    return SubunitNormalization(
        raw_code=canonical_raw,
        iso_code=iso_code,
        scale_factor=factor,
        is_subunit=is_sub,
        normalized_amount=numeric_amount * factor,
    )


# =============================================================================
# Acceso y búsqueda local en el catálogo de divisas ISO
# =============================================================================


def get_currency_catalog(*, featured_only: bool = False) -> tuple[CurrencySpec, ...]:
    """Devuelve el catálogo ordenado de divisas ISO (sugerencias principales primero)."""
    if featured_only:
        return tuple(spec for spec in _ORDERED_CATALOG if spec.is_featured)
    return _ORDERED_CATALOG


def get_currency_spec(raw_code: object) -> CurrencySpec | None:
    """Obtiene la especificación `CurrencySpec` para un código ISO o subunidad (ej. `'GBp'` -> `GBP`)."""
    try:
        iso_code, _, _, _ = resolve_currency_and_subunit(raw_code)
    except ValueError:
        return None
    return ISO_CURRENCY_BY_CODE.get(iso_code)


def format_currency_option_label(code: str) -> str:
    """Formatea una opción legible para selectores de UI (ej. `'MXN — Peso mexicano ($)'`)."""
    spec = ISO_CURRENCY_BY_CODE.get(str(code).strip().upper())
    if spec is None:
        return str(code).strip().upper()
    return f"{spec.code} — {spec.name_es} ({spec.symbol})"


def search_currencies(
    query: str = "",
    *,
    limit: int | None = None,
) -> list[CurrencySpec]:
    """
    Filtra y ordena divisas ISO por código, nombre en español, símbolo o país/alias
    (insensible a mayúsculas y acentos, ej. `'euro'`, `'brasil'`, `'libra'`, `'japon'`, `'BRL'`).

    Cuando `query` está vacío, devuelve primero todas las divisas destacadas (`is_featured=True`)
    seguidas del resto del catálogo ISO.
    """
    if limit is not None and limit <= 0:
        return []

    q_norm = normalize_search_text(query)
    if not q_norm:
        base_list = list(_ORDERED_CATALOG)
        return base_list[:limit] if limit is not None else base_list

    q_tokens = tuple(tok for tok in q_norm.split(" ") if tok)
    scored: list[tuple[int, int, CurrencySpec]] = []

    for idx, spec in enumerate(_ORDERED_CATALOG):
        code_norm = spec.code.lower()
        name_norm = normalize_search_text(spec.name_es)
        sym_norm = normalize_search_text(spec.symbol)
        alias_norms = tuple(normalize_search_text(a) for a in spec.aliases)

        rank: int | None = None
        if q_norm == code_norm:
            rank = 0
        elif code_norm.startswith(q_norm):
            rank = 1
        elif q_norm == name_norm or q_norm in alias_norms or q_norm == sym_norm:
            rank = 2
        elif name_norm.startswith(q_norm) or any(a.startswith(q_norm) for a in alias_norms):
            rank = 3
        elif q_norm in name_norm or any(q_norm in a for a in alias_norms):
            rank = 4
        else:
            haystack = f"{code_norm} {name_norm} {sym_norm} {' '.join(alias_norms)}"
            if q_tokens and all(tok in haystack for tok in q_tokens):
                rank = 5

        if rank is not None:
            featured_priority = 0 if spec.is_featured else 1
            scored.append((rank * 2 + featured_priority, idx, spec))

    scored.sort(key=lambda item: (item[0], item[1]))
    results = [item[2] for item in scored]
    return results[:limit] if limit is not None else results


# =============================================================================
# Triangulación vía USD, pares directos/invertidos, fechas y aislamiento de fallos
# =============================================================================


def _resolve_reference_date(reference_date: date | datetime | None) -> date:
    if reference_date is None:
        return datetime.now(timezone.utc).date()
    if isinstance(reference_date, datetime):
        return reference_date.date()
    return reference_date


def _check_is_stale(
    as_of_date: date | None,
    *,
    reference_date: date | datetime | None = None,
    max_age_days: int = DEFAULT_MAX_FX_AGE_DAYS,
) -> bool:
    if as_of_date is None:
        return False
    ref = _resolve_reference_date(reference_date)
    return (ref - as_of_date).days > max(0, int(max_age_days))


def _quote_to_units_per_usd(raw_price: float, direction: QuoteDirection) -> float:
    """Convierte una cotización de Yahoo Finance a unidades de divisa por `1.00 USD`."""
    price = float(raw_price)
    if not math.isfinite(price) or price <= 0.0:
        raise ValueError("La cotización cambiaria debe ser un número finito mayor a cero.")
    if direction == "identity":
        return 1.0
    if direction == "usd_per_ccy":
        return 1.0 / price
    return price


def fetch_yahoo_fx_observation(symbol: str, period: str = "1mo") -> FxHistoryObservation:
    """
    Descarga de forma aislada el último cierre válido y su fecha (`as_of_date`) para un par FX.
    Nunca propaga excepciones de red ni datos corruptos hacia las capas superiores.
    """
    try:
        yf_ticker = yf.Ticker(symbol)
        hist = yf_ticker.history(period=period, interval="1d", auto_adjust=True)
        if hist is None or not isinstance(hist, pd.DataFrame) or hist.empty:
            return FxHistoryObservation(symbol=symbol, last_price=None, as_of_date=None, is_available=False)

        if isinstance(hist.columns, pd.MultiIndex):
            close_obj = hist["Close"] if "Close" in hist.columns.get_level_values(0) else hist.iloc[:, 0]
        else:
            if "Close" not in hist.columns:
                return FxHistoryObservation(symbol=symbol, last_price=None, as_of_date=None, is_available=False)
            close_obj = hist["Close"]

        series = close_obj.iloc[:, 0] if isinstance(close_obj, pd.DataFrame) else close_obj
        series = pd.to_numeric(series, errors="coerce").dropna()
        series = series[series > 0].sort_index()
        if series.empty:
            return FxHistoryObservation(symbol=symbol, last_price=None, as_of_date=None, is_available=False)

        last_price = float(series.iloc[-1])
        if not math.isfinite(last_price) or last_price <= 0.0:
            return FxHistoryObservation(symbol=symbol, last_price=None, as_of_date=None, is_available=False)

        obs_date: date | None = None
        try:
            ts = pd.Timestamp(series.index[-1])
            if not pd.isna(ts):
                obs_date = ts.date()
        except Exception:
            obs_date = None

        return FxHistoryObservation(
            symbol=symbol,
            last_price=last_price,
            as_of_date=obs_date,
            is_available=True,
        )
    except Exception:
        return FxHistoryObservation(symbol=symbol, last_price=None, as_of_date=None, is_available=False)


def resolve_usd_rate_for_currency(
    raw_currency: object,
    *,
    quotes_by_symbol: Mapping[str, float | FxHistoryObservation | object] | None = None,
    fetcher: FxHistoryFetcher | None = None,
    allow_fallback: bool = False,
    reference_date: date | datetime | None = None,
    max_age_days: int = DEFAULT_MAX_FX_AGE_DAYS,
) -> FxRateQuote:
    """
    Obtiene la tasa `units_per_usd` (`1 USD = X CCY`) para una divisa ISO probando sus pares
    candidatos en orden (soportando pares directos `USD{CCY}=X` / `{CCY}=X` e invertidos `{CCY}USD=X`).

    Si `quotes_by_symbol` se provee, busca primero en dicho diccionario sin tocar red;
    si no, utiliza `fetcher` (o `fetch_yahoo_fx_observation`) con aislamiento por símbolo.
    """
    iso_code, _, _, _ = resolve_currency_and_subunit(raw_currency)
    spec = ISO_CURRENCY_BY_CODE[iso_code]
    ref_date = _resolve_reference_date(reference_date)

    if iso_code == "USD":
        return FxRateQuote(
            currency="USD",
            units_per_usd=1.0,
            source_symbol="USD",
            raw_quote=1.0,
            is_inverted_quote=False,
            as_of_date=ref_date,
            is_stale=False,
            is_available=True,
            used_fallback=False,
            status="ok",
        )

    for cand in spec.yahoo_candidates:
        obs_price: float | None = None
        obs_date: date | None = None

        if quotes_by_symbol is not None:
            if cand.symbol not in quotes_by_symbol:
                continue
            entry = quotes_by_symbol[cand.symbol]
            if isinstance(entry, FxHistoryObservation):
                if entry.is_available and entry.last_price is not None and entry.last_price > 0.0:
                    obs_price = float(entry.last_price)
                    obs_date = entry.as_of_date
            elif isinstance(entry, (int, float)) and not isinstance(entry, bool):
                val = float(entry)
                if math.isfinite(val) and val > 0.0:
                    obs_price = val
            else:
                # Compatible con RawSymbolMetrics de data/market_overview.py
                is_avail = bool(getattr(entry, "is_available", False))
                raw_lp = getattr(entry, "last_price", None)
                if is_avail and isinstance(raw_lp, (int, float)) and float(raw_lp) > 0.0:
                    obs_price = float(raw_lp)
                    maybe_date = getattr(entry, "as_of_date", None)
                    if isinstance(maybe_date, date):
                        obs_date = maybe_date
        else:
            active_fetcher = fetcher or fetch_yahoo_fx_observation
            obs = active_fetcher(cand.symbol)
            if obs.is_available and obs.last_price is not None and obs.last_price > 0.0:
                obs_price = float(obs.last_price)
                obs_date = obs.as_of_date

        if obs_price is not None:
            units_per_usd = _quote_to_units_per_usd(obs_price, cand.direction)
            stale = _check_is_stale(obs_date, reference_date=ref_date, max_age_days=max_age_days)
            return FxRateQuote(
                currency=iso_code,
                units_per_usd=units_per_usd,
                source_symbol=cand.symbol,
                raw_quote=obs_price,
                is_inverted_quote=(cand.direction == "usd_per_ccy"),
                as_of_date=obs_date,
                is_stale=stale,
                is_available=True,
                used_fallback=False,
                status="stale" if stale else "ok",
            )

    if allow_fallback:
        return FxRateQuote(
            currency=iso_code,
            units_per_usd=spec.fallback_per_usd,
            source_symbol=None,
            raw_quote=None,
            is_inverted_quote=False,
            as_of_date=None,
            is_stale=False,
            is_available=False,
            used_fallback=True,
            status="fallback",
        )

    return FxRateQuote(
        currency=iso_code,
        units_per_usd=None,
        source_symbol=None,
        raw_quote=None,
        is_inverted_quote=False,
        as_of_date=None,
        is_stale=False,
        is_available=False,
        used_fallback=False,
        status="unavailable",
    )


def compute_triangulated_fx_rate(
    from_currency: object,
    to_currency: object,
    usd_rates: Mapping[str, float],
) -> float:
    """
    Calcula la tasa efectiva `from_currency -> to_currency` normalizando primero subunidades
    y triangulando vía `USD` (`A -> USD -> B`), donde `usd_rates[CCY]` representa cuántas
    unidades de `CCY` equivalen a `1.00 USD` (`usd_rates['USD'] == 1.0`).
    """
    iso_from, from_scale, _, _ = resolve_currency_and_subunit(from_currency)
    iso_to, to_scale, _, _ = resolve_currency_and_subunit(to_currency)

    if iso_from == iso_to:
        return from_scale / to_scale

    src_per_usd = 1.0 if iso_from == "USD" else float(usd_rates[iso_from])
    dst_per_usd = 1.0 if iso_to == "USD" else float(usd_rates[iso_to])

    if not math.isfinite(src_per_usd) or not math.isfinite(dst_per_usd) or src_per_usd <= 0.0 or dst_per_usd <= 0.0:
        raise ValueError("Las tasas de tipo de cambio frente a USD deben ser mayores a cero.")

    iso_cross_rate = dst_per_usd / src_per_usd
    return (from_scale * iso_cross_rate) / to_scale


def convert_amount_triangulated(
    amount: float,
    from_currency: object,
    to_currency: object,
    *,
    usd_rates: Mapping[str, float] | None = None,
    quotes_by_symbol: Mapping[str, float | FxHistoryObservation | object] | None = None,
    fetcher: FxHistoryFetcher | None = None,
    allow_fallback: bool = False,
    strict: bool = False,
    reference_date: date | datetime | None = None,
    max_age_days: int = DEFAULT_MAX_FX_AGE_DAYS,
) -> FxConversionResult:
    """
    Convierte `amount` de `from_currency` a `to_currency` aplicando:
        1. Normalización de subunidades (`GBp`/`GBX`, `ZAc`/`ZAC`, `ILA`/`ILX`).
        2. Atajo exacto de identidad si `iso_from == iso_to` (tasa ISO `1.0`, sin consultar red).
        3. Triangulación determinista `iso_from -> USD -> iso_to`.
        4. Aislamiento limpio de tasas faltantes o vencidas (o excepción `FxRateUnavailableError`
           únicamente cuando `strict=True`).
    """
    numeric_amount = float(amount)
    if not math.isfinite(numeric_amount):
        raise ValueError("El monto a convertir debe ser un número finito.")

    sub_from = normalize_subunit_amount(numeric_amount, from_currency)
    iso_to, to_scale, _, canonical_to_raw = resolve_currency_and_subunit(to_currency)
    ref_date = _resolve_reference_date(reference_date)

    # Identidad ISO (ej. MXN -> MXN o GBp -> GBP): no requiere consultar ningún par USD
    if sub_from.iso_code == iso_to:
        eff_rate = sub_from.scale_factor / to_scale
        converted = numeric_amount * eff_rate
        return FxConversionResult(
            original_amount=numeric_amount,
            from_currency_raw=sub_from.raw_code,
            from_currency_iso=sub_from.iso_code,
            from_subunit_factor=sub_from.scale_factor,
            normalized_source_amount=sub_from.normalized_amount,
            to_currency_raw=canonical_to_raw,
            to_currency_iso=iso_to,
            to_subunit_factor=to_scale,
            effective_rate=eff_rate,
            triangulated_rate_iso=1.0,
            amount_usd=(sub_from.normalized_amount if iso_to == "USD" else None),
            converted_amount=converted,
            as_of_date=ref_date,
            is_stale=False,
            used_fallback=False,
            is_available=True,
            status="ok",
            error_message=None,
        )

    # Si se pasó un mapa directo de tasas por 1 USD (usd_rates), construimos FxRateQuotes sintéticas
    if usd_rates is not None:
        missing_codes: list[str] = []
        src_rate = 1.0 if sub_from.iso_code == "USD" else usd_rates.get(sub_from.iso_code)
        dst_rate = 1.0 if iso_to == "USD" else usd_rates.get(iso_to)
        if src_rate is None or float(src_rate) <= 0.0 or not math.isfinite(float(src_rate)):
            if allow_fallback:
                src_rate = FALLBACK_USD_RATES_BY_ISO[sub_from.iso_code]
            else:
                missing_codes.append(sub_from.iso_code)
        if dst_rate is None or float(dst_rate) <= 0.0 or not math.isfinite(float(dst_rate)):
            if allow_fallback:
                dst_rate = FALLBACK_USD_RATES_BY_ISO[iso_to]
            else:
                missing_codes.append(iso_to)

        if missing_codes:
            msg = f"Sin tipo de cambio disponible frente a USD para: {', '.join(missing_codes)}."
            if strict:
                raise FxRateUnavailableError(msg)
            return FxConversionResult(
                original_amount=numeric_amount,
                from_currency_raw=sub_from.raw_code,
                from_currency_iso=sub_from.iso_code,
                from_subunit_factor=sub_from.scale_factor,
                normalized_source_amount=sub_from.normalized_amount,
                to_currency_raw=canonical_to_raw,
                to_currency_iso=iso_to,
                to_subunit_factor=to_scale,
                effective_rate=None,
                triangulated_rate_iso=None,
                amount_usd=None,
                converted_amount=None,
                as_of_date=None,
                is_stale=False,
                used_fallback=False,
                is_available=False,
                status="unavailable",
                error_message=msg,
            )

        used_fb = bool(
            allow_fallback
            and (
                (sub_from.iso_code != "USD" and sub_from.iso_code not in usd_rates)
                or (iso_to != "USD" and iso_to not in usd_rates)
            )
        )
        src_val = float(src_rate)  # type: ignore[arg-type]
        dst_val = float(dst_rate)  # type: ignore[arg-type]
        amount_in_usd = sub_from.normalized_amount / src_val
        iso_cross = dst_val / src_val
        eff_rate = (sub_from.scale_factor * iso_cross) / to_scale
        converted = (amount_in_usd * dst_val) / to_scale

        return FxConversionResult(
            original_amount=numeric_amount,
            from_currency_raw=sub_from.raw_code,
            from_currency_iso=sub_from.iso_code,
            from_subunit_factor=sub_from.scale_factor,
            normalized_source_amount=sub_from.normalized_amount,
            to_currency_raw=canonical_to_raw,
            to_currency_iso=iso_to,
            to_subunit_factor=to_scale,
            effective_rate=eff_rate,
            triangulated_rate_iso=iso_cross,
            amount_usd=amount_in_usd,
            converted_amount=converted,
            as_of_date=ref_date if not used_fb else None,
            is_stale=False,
            used_fallback=used_fb,
            is_available=not used_fb,
            status="fallback" if used_fb else "ok",
            error_message=None,
        )

    # Resolución desde cotizaciones Yahoo (quotes_by_symbol o fetcher en vivo)
    src_quote = resolve_usd_rate_for_currency(
        sub_from.iso_code,
        quotes_by_symbol=quotes_by_symbol,
        fetcher=fetcher,
        allow_fallback=allow_fallback,
        reference_date=ref_date,
        max_age_days=max_age_days,
    )
    dst_quote = resolve_usd_rate_for_currency(
        iso_to,
        quotes_by_symbol=quotes_by_symbol,
        fetcher=fetcher,
        allow_fallback=allow_fallback,
        reference_date=ref_date,
        max_age_days=max_age_days,
    )

    if src_quote.units_per_usd is None or dst_quote.units_per_usd is None:
        missing = [
            q.currency
            for q in (src_quote, dst_quote)
            if q.units_per_usd is None
        ]
        msg = f"Sin tipo de cambio disponible frente a USD para: {', '.join(missing)}."
        if strict:
            raise FxRateUnavailableError(msg)
        return FxConversionResult(
            original_amount=numeric_amount,
            from_currency_raw=sub_from.raw_code,
            from_currency_iso=sub_from.iso_code,
            from_subunit_factor=sub_from.scale_factor,
            normalized_source_amount=sub_from.normalized_amount,
            to_currency_raw=canonical_to_raw,
            to_currency_iso=iso_to,
            to_subunit_factor=to_scale,
            effective_rate=None,
            triangulated_rate_iso=None,
            amount_usd=None,
            converted_amount=None,
            as_of_date=None,
            is_stale=False,
            used_fallback=False,
            is_available=False,
            status="unavailable",
            error_message=msg,
        )

    amount_in_usd = sub_from.normalized_amount / src_quote.units_per_usd
    iso_cross = dst_quote.units_per_usd / src_quote.units_per_usd
    eff_rate = (sub_from.scale_factor * iso_cross) / to_scale
    converted = (amount_in_usd * dst_quote.units_per_usd) / to_scale

    non_usd_dates = [
        q.as_of_date
        for q in (src_quote, dst_quote)
        if q.currency != "USD" and q.as_of_date is not None
    ]
    effective_as_of = min(non_usd_dates) if non_usd_dates else None
    is_stale = bool(src_quote.is_stale or dst_quote.is_stale)
    used_fb = bool(src_quote.used_fallback or dst_quote.used_fallback)
    is_avail = bool(src_quote.is_available and dst_quote.is_available)

    if used_fb:
        status: FxQuoteStatus = "fallback"
    elif is_stale:
        status = "stale"
    else:
        status = "ok"

    return FxConversionResult(
        original_amount=numeric_amount,
        from_currency_raw=sub_from.raw_code,
        from_currency_iso=sub_from.iso_code,
        from_subunit_factor=sub_from.scale_factor,
        normalized_source_amount=sub_from.normalized_amount,
        to_currency_raw=canonical_to_raw,
        to_currency_iso=iso_to,
        to_subunit_factor=to_scale,
        effective_rate=eff_rate,
        triangulated_rate_iso=iso_cross,
        amount_usd=amount_in_usd,
        converted_amount=converted,
        as_of_date=effective_as_of,
        is_stale=is_stale,
        used_fallback=used_fb,
        is_available=is_avail,
        status=status,
        error_message=None,
    )


def get_primary_fx_symbols_for_currencies(currencies: Sequence[object]) -> tuple[str, ...]:
    """
    Devuelve la tupla ordenada y sin duplicados de símbolos Yahoo Finance primarios
    necesarios para cotizar un conjunto de divisas/subunidades frente a `USD`.
    """
    symbols: list[str] = []
    seen: set[str] = set()
    for raw_ccy in currencies:
        iso_code, _, _, _ = resolve_currency_and_subunit(raw_ccy)
        if iso_code == "USD":
            continue
        primary_sym = ISO_CURRENCY_BY_CODE[iso_code].primary_yahoo_symbol
        if primary_sym not in seen:
            seen.add(primary_sym)
            symbols.append(primary_sym)
    return tuple(symbols)
