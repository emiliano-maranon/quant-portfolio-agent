"""
Contrato de almacenamiento desacoplado y adaptador por sesión (`services/storage.py`).

Diseño arquitectónico:
    - 100% libre de `streamlit`: depende únicamente de la librería estándar y contratos
      de dominio (`data/`).
    - Define `UserStateStore` (`Protocol`) para persistir las posiciones de `Mi Portafolio`,
      los símbolos favoritos de `Mi lista` (watchlist) y la moneda base del usuario.
      Una implementación futura con base de datos (por ejemplo, Supabase filtrando por
      `user_id`) puede sustituir a `SessionStateStore` sin modificar vistas ni `engine/`.
    - Garantiza aislamiento estricto entre sesiones: cero estado mutable global a nivel de
      módulo y copias defensivas independientes en cada lectura y escritura.
"""

from __future__ import annotations

from collections.abc import MutableMapping, Sequence
from typing import Any, Protocol, runtime_checkable

from data.market_data import MarketDataError, normalize_ticker
from data.portfolio_service import (
    SUPPORTED_CURRENCIES,
    PortfolioPosition,
    SupportedCurrency,
    consolidate_positions,
    normalize_currency,
)

PORTFOLIO_POSITIONS_KEY: str = "portfolio_positions"
WATCHLIST_TICKERS_KEY: str = "watchlist_tickers"
PORTFOLIO_BASE_CURRENCY_KEY: str = "portfolio_base_currency"
SELECTED_TICKER_KEY: str = "selected_ticker"

# Tupla inmutable de valores por defecto compartidos entre vistas (cero dicts globales mutables)
DEFAULT_SHARED_SESSION_ENTRIES: tuple[tuple[str, object], ...] = (
    (SELECTED_TICKER_KEY, "VOO"),
    (PORTFOLIO_BASE_CURRENCY_KEY, "MXN"),
    ("horizon_unit", "Años"),
    ("horizon_value", 1),
    ("pro_confidence_level", 0.95),
    ("pro_history_period", "5y"),
    ("pro_sim_method", "block_bootstrap"),
    ("pro_n_simulations", 3000),
    ("pro_block_size", 20),
)


def normalize_watchlist_tickers(tickers: Sequence[str]) -> list[str]:
    """
    Normaliza una secuencia de símbolos bursátiles y elimina duplicados
    preservando el orden original de aparición.
    """
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in tickers:
        clean = normalize_ticker(str(raw))
        if clean not in seen:
            seen.add(clean)
            normalized.append(clean)
    return normalized


@runtime_checkable
class UserStateStore(Protocol):
    """
    Contrato abstracto de lectura/escritura del estado privado de un usuario.

    Preparado para respaldarse hoy en memoria de sesión (`SessionStateStore`) y en una
    fase posterior en base de datos relacional por `user_id` (ej. Supabase / PostgreSQL).
    """

    @property
    def user_id(self) -> str | None:
        """Identificador opcional del usuario autenticado (`None` en sesión anónima)."""

    def list_positions(self) -> list[PortfolioPosition]:
        """Devuelve una copia independiente de las posiciones actuales de `Mi Portafolio`."""

    def save_positions(self, positions: Sequence[PortfolioPosition]) -> list[PortfolioPosition]:
        """Valida, consolida y persiste la lista completa de posiciones del usuario."""

    def clear_positions(self) -> None:
        """Elimina todas las posiciones registradas en `Mi Portafolio`."""

    def get_base_currency(self) -> SupportedCurrency:
        """Obtiene la moneda base ISO preferida del usuario (ej. `MXN`, `USD`, `EUR`, `BRL`)."""

    def set_base_currency(self, currency: str) -> SupportedCurrency:
        """Valida y persiste la moneda base preferida del usuario."""

    def list_watchlist(self) -> list[str]:
        """Devuelve los símbolos normalizados y sin duplicados de `Mi lista`."""

    def save_watchlist(self, tickers: Sequence[str]) -> list[str]:
        """Normaliza, deduplica y persiste la colección completa de `Mi lista`."""

    def add_to_watchlist(self, ticker: str) -> list[str]:
        """Agrega un símbolo normalizado a `Mi lista` si aún no pertenece a ella."""

    def remove_from_watchlist(self, ticker: str) -> list[str]:
        """Elimina un símbolo de `Mi lista` (operación idempotente si no estaba)."""

    def is_in_watchlist(self, ticker: str) -> bool:
        """Indica si el símbolo (tras normalizarse) pertenece actualmente a `Mi lista`."""

    def clear_watchlist(self) -> None:
        """Vacía todos los símbolos guardados en `Mi lista`."""


class SessionStateStore:
    """
    Adaptador de `UserStateStore` respaldado en un `MutableMapping[str, Any]`.

    Compatible directamente con `st.session_state` en ejecución y con diccionarios
    estándar (`dict`) en pruebas automatizadas, sin compartir referencias entre sesiones.
    """

    def __init__(
        self,
        state: MutableMapping[str, Any],
        *,
        user_id: str | None = None,
        positions_key: str = PORTFOLIO_POSITIONS_KEY,
        watchlist_key: str = WATCHLIST_TICKERS_KEY,
        base_currency_key: str = PORTFOLIO_BASE_CURRENCY_KEY,
    ) -> None:
        self._state = state
        self._user_id = user_id
        self._positions_key = positions_key
        self._watchlist_key = watchlist_key
        self._base_currency_key = base_currency_key

    @property
    def user_id(self) -> str | None:
        return self._user_id

    # -------------------------------------------------------------------------
    # Mi Portafolio
    # -------------------------------------------------------------------------

    def list_positions(self) -> list[PortfolioPosition]:
        raw = self._state.get(self._positions_key)
        if not isinstance(raw, list):
            self._state[self._positions_key] = []
            return []
        clean = consolidate_positions(raw)
        self._state[self._positions_key] = list(clean)
        return list(clean)

    def save_positions(self, positions: Sequence[PortfolioPosition]) -> list[PortfolioPosition]:
        clean = consolidate_positions(positions)
        self._state[self._positions_key] = list(clean)
        return list(clean)

    def clear_positions(self) -> None:
        self._state[self._positions_key] = []

    def get_base_currency(self) -> SupportedCurrency:
        raw = str(self._state.get(self._base_currency_key, "MXN")).strip().upper()
        base_ccy: SupportedCurrency = (
            raw if raw in SUPPORTED_CURRENCIES else "MXN"  # type: ignore[assignment]
        )
        self._state[self._base_currency_key] = base_ccy
        return base_ccy

    def set_base_currency(self, currency: str) -> SupportedCurrency:
        clean_ccy = normalize_currency(currency)
        self._state[self._base_currency_key] = clean_ccy
        return clean_ccy

    # -------------------------------------------------------------------------
    # Mi lista (Watchlist)
    # -------------------------------------------------------------------------

    def list_watchlist(self) -> list[str]:
        raw = self._state.get(self._watchlist_key)
        if not isinstance(raw, list):
            self._state[self._watchlist_key] = []
            return []
        clean: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, str):
                continue
            try:
                norm = normalize_ticker(item)
            except MarketDataError:
                continue
            if norm not in seen:
                seen.add(norm)
                clean.append(norm)
        self._state[self._watchlist_key] = list(clean)
        return list(clean)

    def save_watchlist(self, tickers: Sequence[str]) -> list[str]:
        clean = normalize_watchlist_tickers(tickers)
        self._state[self._watchlist_key] = list(clean)
        return list(clean)

    def add_to_watchlist(self, ticker: str) -> list[str]:
        clean_symbol = normalize_ticker(ticker)
        current = self.list_watchlist()
        if clean_symbol not in current:
            current.append(clean_symbol)
        self._state[self._watchlist_key] = list(current)
        return list(current)

    def remove_from_watchlist(self, ticker: str) -> list[str]:
        clean_symbol = normalize_ticker(ticker)
        updated = [sym for sym in self.list_watchlist() if sym != clean_symbol]
        self._state[self._watchlist_key] = list(updated)
        return list(updated)

    def is_in_watchlist(self, ticker: str) -> bool:
        if not isinstance(ticker, str) or not ticker.strip():
            return False
        try:
            clean_symbol = normalize_ticker(ticker)
        except MarketDataError:
            return False
        return clean_symbol in self.list_watchlist()

    def clear_watchlist(self) -> None:
        self._state[self._watchlist_key] = []


def initialize_session_state(
    state: MutableMapping[str, Any],
    *,
    user_id: str | None = None,
) -> SessionStateStore:
    """
    Inicializa y reafirma las claves compartidas de una sesión de usuario sin compartir
    colecciones mutables entre sesiones concurrentes.
    """
    for key, default_val in DEFAULT_SHARED_SESSION_ENTRIES:
        if key not in state:
            state[key] = default_val
        else:
            # Reafirma la propiedad en el estado para evitar limpieza al desmontar widgets
            state[key] = state[key]

    store = SessionStateStore(state, user_id=user_id)
    _ = store.list_positions()
    _ = store.list_watchlist()
    _ = store.get_base_currency()
    return store


def get_selected_ticker(state: MutableMapping[str, Any], default: str = "VOO") -> str:
    """Lee el símbolo activo en la sesión aplicando limpieza básica de espacios y mayúsculas."""
    raw = str(state.get(SELECTED_TICKER_KEY, default)).strip().upper()
    return raw if raw else default


def set_selected_ticker(state: MutableMapping[str, Any], raw_ticker: str) -> str:
    """Valida y normaliza `raw_ticker` antes de fijarlo como símbolo activo de la sesión."""
    clean = normalize_ticker(raw_ticker)
    state[SELECTED_TICKER_KEY] = clean
    return clean
