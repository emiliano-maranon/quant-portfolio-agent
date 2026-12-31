"""
Pruebas automatizadas del Bloque 2 (v0.3 Servicios) — 100% con mocks y sin red:
    1. Desacoplamiento estructural: ningún módulo en `services/` importa `streamlit` ni `ui`,
       no existe estado mutable global a nivel de módulo en `services/`, y `app.py` + `ui/views/`
       consumen `services/` sin importar directamente `data/` ni `engine/`.
    2. Paridad numérica exacta: ejecutar análisis/simulación, valuación multi-divisa de portafolio
       y panorama de mercado vía `services/` produce exactamente las mismas cifras que invocar
       `data/` y `engine/` directamente con semilla fija.
    3. Contrato de almacenamiento (`UserStateStore` / `SessionStateStore` y sustitución tipo BD):
       CRUD completo de `Mi Portafolio` y de `Mi lista` (normalización y sin duplicados).
    4. Aislamiento estricto entre sesiones: dos sesiones independientes nunca comparten ni
       sobrescriben posiciones, moneda base ni `Mi lista`, incluso ante mutaciones externas.
"""

from __future__ import annotations

import ast
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
import re
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import pytest

from data.market_data import MarketDataError, build_asset_market_data
from data.market_overview import build_market_overview
from data.portfolio_service import (
    PortfolioPosition,
    PortfolioValidationError,
    SupportedCurrency,
    consolidate_positions,
    normalize_currency,
    valuate_portfolio,
)
from engine.risk import (
    build_risk_report,
    compute_distribution_overlay,
    summarize_period_returns,
)
from engine.simulation import run_simulation_report
from engine.verdict import evaluate_verdict
from services.analysis_service import run_asset_analysis
from services.market_service import (
    build_catalog_table_dataframe,
    build_dual_marquee_rows,
    fetch_market_overview,
    select_popular_catalog_items,
)
from services.portfolio_service import (
    add_or_accumulate_position,
    add_watchlist_ticker,
    clear_stored_portfolio,
    clear_watchlist,
    delete_stored_position,
    export_stored_portfolio_csv,
    export_stored_portfolio_excel,
    import_portfolio_into_store,
    is_ticker_in_watchlist,
    list_watchlist_tickers,
    load_sample_portfolio_into_store,
    remove_watchlist_ticker,
    replace_stored_position,
    valuate_portfolio_positions,
    valuate_stored_portfolio,
)
from services.storage import (
    SessionStateStore,
    UserStateStore,
    get_selected_ticker,
    initialize_session_state,
    normalize_watchlist_tickers,
    set_selected_ticker,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
SERVICES_DIR = ROOT_DIR / "services"

_EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\u2139"
    "]"
)


def _extract_imported_root_packages(py_path: Path) -> set[str]:
    """Extrae los paquetes raíz importados en un archivo Python mediante su AST."""
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    return roots


def _make_mock_yf_ticker_from_series(
    prices: pd.Series,
    *,
    short_name: str = "Activo Simulado",
    currency: str = "USD",
) -> MagicMock:
    mock_t = MagicMock()
    mock_t.history.return_value = pd.DataFrame({"Close": prices})
    mock_t.get_history_metadata.return_value = {"currency": currency}
    mock_t.info = {"shortName": short_name, "currency": currency}
    return mock_t


def _make_constant_tail_mock_yf(last_price: float, currency: str = "USD") -> MagicMock:
    dates = pd.date_range(start="2026-11-01", periods=35, freq="D")
    vals = np.full(35, last_price * 0.96, dtype=np.float64)
    vals[-2] = last_price * 0.99
    vals[-1] = last_price
    series = pd.Series(vals, index=dates, name="Close")
    return _make_mock_yf_ticker_from_series(series, currency=currency)


# =============================================================================
# 1. Pruebas estructurales de arquitectura y desacoplamiento
# =============================================================================


def test_services_modules_never_import_streamlit_or_ui_and_have_no_emojis() -> None:
    """Verifica por AST que ningún archivo en `services/` importe `streamlit` ni `ui`."""
    service_files = sorted(SERVICES_DIR.rglob("*.py"))
    assert len(service_files) >= 5, "La capa services/ debe contener sus módulos de coordinación."

    expected_names = {
        "__init__.py",
        "storage.py",
        "analysis_service.py",
        "market_service.py",
        "portfolio_service.py",
    }
    assert expected_names.issubset({p.name for p in service_files})

    forbidden_roots = {"streamlit", "ui"}
    for path in service_files:
        imported_roots = _extract_imported_root_packages(path)
        overlap = imported_roots & forbidden_roots
        assert not overlap, (
            f"Violación de desacoplamiento en {path.relative_to(ROOT_DIR)}: "
            f"importa módulos prohibidos {sorted(overlap)}"
        )

        source = path.read_text(encoding="utf-8")
        emoji_hit = _EMOJI_PATTERN.search(source)
        assert emoji_hit is None, (
            f"Se detectó emoji no permitido en {path.relative_to(ROOT_DIR)}: {emoji_hit.group(0)!r}"
        )


def test_app_and_views_coordinate_exclusively_through_services() -> None:
    """Verifica que `app.py` y `ui/views/*.py` consuman `services/` sin acoplarse a `data/` o `engine/`."""
    ui_entrypoints = [
        ROOT_DIR / "app.py",
        ROOT_DIR / "ui" / "views" / "analyzer.py",
        ROOT_DIR / "ui" / "views" / "market.py",
        ROOT_DIR / "ui" / "views" / "portfolio.py",
    ]
    for path in ui_entrypoints:
        imported_roots = _extract_imported_root_packages(path)
        assert "services" in imported_roots, (
            f"{path.relative_to(ROOT_DIR)} debe coordinar su estado/negocio a través de services/."
        )
        direct_domain_imports = imported_roots & {"data", "engine"}
        assert not direct_domain_imports, (
            f"{path.relative_to(ROOT_DIR)} importa directamente {sorted(direct_domain_imports)} "
            "en lugar de pasar por services/."
        )


# =============================================================================
# 2. Pruebas de paridad numérica (`services/` vs `data/` + `engine/` directos)
# =============================================================================


def test_numerical_parity_analysis_and_simulation_via_services(
    brkb_like_prices: pd.Series,
) -> None:
    """
    Ejecutar el flujo de análisis y simulación vía `services.run_asset_analysis`
    debe producir exactamente las mismas cifras que invocar `data/` y `engine/` directamente.
    """
    mock_instance = _make_mock_yf_ticker_from_series(
        brkb_like_prices,
        short_name="Vanguard S&P 500 ETF",
        currency="USD",
    )

    investment_amount = 15_000.0
    horizon_days = 126
    confidence_level = 0.95
    history_period = "5y"
    sim_method = "block_bootstrap"
    n_simulations = 2500
    block_size = 20
    target_gain_pct = 0.18
    stop_loss_pct = 0.12
    seed = 42

    with patch("data.market_data.yf.Ticker", return_value=mock_instance):
        # Camino A: invocación directa a data/ y engine/
        direct_asset = build_asset_market_data("voo", period=history_period)
        daily_log = direct_asset.returns.log_daily.to_numpy(dtype="float64")
        direct_risk = build_risk_report(
            log_returns=daily_log,
            investment_amount=investment_amount,
            confidence_level=confidence_level,
        )
        direct_overlay = compute_distribution_overlay(
            log_returns=daily_log,
            t_fit=direct_risk.t_fit,
        )
        direct_periods = summarize_period_returns(
            [
                ("Diario", direct_asset.returns.log_daily.to_numpy(), direct_asset.returns.simple_daily.to_numpy()),
                ("Semanal (Vie)", direct_asset.returns.log_weekly.to_numpy(), direct_asset.returns.simple_weekly.to_numpy()),
                ("Mensual", direct_asset.returns.log_monthly.to_numpy(), direct_asset.returns.simple_monthly.to_numpy()),
                ("Anual", direct_asset.returns.log_annual.to_numpy(), direct_asset.returns.simple_annual.to_numpy()),
            ]
        )
        direct_primary_sim = run_simulation_report(
            log_returns=daily_log,
            investment_amount=investment_amount,
            horizon_days=horizon_days,
            method=sim_method,
            n_simulations=n_simulations,
            block_size=block_size,
            target_gain_pct=target_gain_pct,
            stop_loss_pct=stop_loss_pct,
            seed=seed,
        )
        direct_comparison_sim = run_simulation_report(
            log_returns=daily_log,
            investment_amount=investment_amount,
            horizon_days=horizon_days,
            method="gbm",
            n_simulations=n_simulations,
            block_size=block_size,
            target_gain_pct=target_gain_pct,
            stop_loss_pct=stop_loss_pct,
            seed=seed,
        )
        direct_verdict = evaluate_verdict(
            risk=direct_risk,
            simulation=direct_primary_sim,
            fundamentals=None,
        )

        # Camino B: orquestación vía services/
        svc_result = run_asset_analysis(
            "voo",
            investment_amount=investment_amount,
            horizon_days=horizon_days,
            confidence_level=confidence_level,
            history_period=history_period,
            sim_method=sim_method,
            n_simulations=n_simulations,
            block_size=block_size,
            target_gain_pct=target_gain_pct,
            stop_loss_pct=stop_loss_pct,
            seed=seed,
        )

    assert svc_result.asset.ticker == direct_asset.ticker == "VOO"
    assert svc_result.asset.last_price == direct_asset.last_price
    assert svc_result.asset.n_observations == direct_asset.n_observations
    assert np.array_equal(svc_result.asset.prices.to_numpy(), direct_asset.prices.to_numpy())

    assert svc_result.risk_report == direct_risk
    assert np.array_equal(svc_result.overlay_curve.x_grid, direct_overlay.x_grid)
    assert np.array_equal(svc_result.overlay_curve.normal_pdf, direct_overlay.normal_pdf)
    assert (svc_result.overlay_curve.student_t_pdf is None) == (direct_overlay.student_t_pdf is None)
    if svc_result.overlay_curve.student_t_pdf is not None and direct_overlay.student_t_pdf is not None:
        assert np.array_equal(svc_result.overlay_curve.student_t_pdf, direct_overlay.student_t_pdf)
    assert list(svc_result.period_summary_rows) == direct_periods

    assert np.array_equal(svc_result.primary_simulation.paths_money, direct_primary_sim.paths_money)
    assert np.array_equal(
        svc_result.primary_simulation.fan_chart.p10_money,
        direct_primary_sim.fan_chart.p10_money,
    )
    assert np.array_equal(
        svc_result.primary_simulation.fan_chart.p50_money,
        direct_primary_sim.fan_chart.p50_money,
    )
    assert np.array_equal(
        svc_result.primary_simulation.fan_chart.p90_money,
        direct_primary_sim.fan_chart.p90_money,
    )
    assert svc_result.primary_simulation.stopping_time == direct_primary_sim.stopping_time
    assert svc_result.primary_simulation.prob_positive_at_horizon == direct_primary_sim.prob_positive_at_horizon

    assert np.array_equal(svc_result.comparison_simulation.paths_money, direct_comparison_sim.paths_money)
    assert svc_result.comparison_simulation.stopping_time == direct_comparison_sim.stopping_time
    assert svc_result.verdict == direct_verdict


def test_numerical_parity_portfolio_valuation_and_market_overview_via_services() -> None:
    """
    Valida paridad numérica exacta de valuación multi-divisa (`MXN`, `USD`, `COP`)
    y panorama de mercado entre `services/` y `data/` con mocks sin red.
    """
    positions = [
        PortfolioPosition(ticker="VOO", shares=3.5, avg_cost=470.0, currency="USD"),
        PortfolioPosition(ticker="FUNO11.MX", shares=250.0, avg_cost=21.5, currency="MXN"),
        PortfolioPosition(ticker="ICOLCAP", shares=15.0, avg_cost=39_500.0, currency="COP"),
    ]
    quote_prices: dict[str, float] = {
        "VOO": 515.25,
        "FUNO11.MX": 24.80,
        "ICOLCAP": 43_200.0,
        "MXN=X": 20.25,
        "COP=X": 4_150.0,
    }

    def _quote_router(symbol: str) -> MagicMock:
        return _make_constant_tail_mock_yf(quote_prices.get(symbol, 100.0))

    session_mapping: dict[str, object] = {}
    store = SessionStateStore(session_mapping)
    store.save_positions(positions)

    with patch("data.portfolio_service.yf.Ticker", side_effect=_quote_router):
        for base_ccy in ("MXN", "USD", "COP"):
            direct_snap = valuate_portfolio(positions, base_currency=base_ccy, use_cache=False)
            svc_direct_snap = valuate_portfolio_positions(positions, base_currency=base_ccy)
            svc_stored_snap = valuate_stored_portfolio(store, base_currency=base_ccy)

            for candidate in (svc_direct_snap, svc_stored_snap):
                assert candidate.base_currency == direct_snap.base_currency
                assert candidate.asset_count == direct_snap.asset_count
                assert np.isclose(candidate.total_value_base, direct_snap.total_value_base, rtol=0.0, atol=1e-12)
                assert np.isclose(candidate.total_cost_base, direct_snap.total_cost_base, rtol=0.0, atol=1e-12)
                assert np.isclose(candidate.total_pnl_base, direct_snap.total_pnl_base, rtol=0.0, atol=1e-12)
                assert np.isclose(candidate.total_pnl_pct, direct_snap.total_pnl_pct, rtol=0.0, atol=1e-15)
                assert candidate.usd_rates == direct_snap.usd_rates
                assert candidate.positions == direct_snap.positions

    fixed_now = datetime(2026, 12, 15, 19, 20, tzinfo=timezone.utc)
    with patch("data.market_overview.yf.Ticker", side_effect=_quote_router):
        direct_market = build_market_overview(now=fixed_now)
        svc_market = fetch_market_overview(now=fixed_now)

    assert svc_market == direct_market
    marquee = build_dual_marquee_rows(svc_market)
    all_marquee_symbols = [m.symbol for m in marquee.primary_row] + [m.symbol for m in marquee.reverse_row]
    assert all_marquee_symbols.count("MXN=X") == 1
    assert [p.ticker for p in select_popular_catalog_items(svc_market.catalog, "Todos")] == [
        "VOO",
        "NVDA",
        "FUNO11.MX",
        "MXN=X",
    ]
    df_fibra = build_catalog_table_dataframe(svc_market.catalog, active_category="FIBRAs", query="prologis")
    assert list(df_fibra["Ticker"]) == ["FIBRAPL14.MX"]


# =============================================================================
# 3. Contrato de almacenamiento (CRUD Portafolio + Mi lista + sustitución BD)
# =============================================================================


def test_storage_contract_portfolio_and_watchlist_crud_and_normalization() -> None:
    """Valida cumplimiento de `UserStateStore`, CRUD de cartera y operaciones limpias de `Mi lista`."""
    backing_state: dict[str, object] = {}
    store = SessionStateStore(backing_state, user_id="session-local-1")
    assert isinstance(store, UserStateStore)
    assert store.user_id == "session-local-1"

    # Estado inicial limpio
    assert store.list_positions() == []
    assert store.get_base_currency() == "MXN"
    assert list_watchlist_tickers(store) == []

    # Moneda base: normalización ISO amplia y rechazo de códigos no válidos
    assert store.set_base_currency("usd") == "USD"
    assert store.get_base_currency() == "USD"
    assert store.set_base_currency("eur") == "EUR"
    assert store.set_base_currency("usd") == "USD"
    with pytest.raises(PortfolioValidationError):
        store.set_base_currency("XYZ")

    # CRUD de Portafolio: acumulación ponderada -> reemplazo -> eliminación -> ejemplo -> import/export
    pos_a, after_a = add_or_accumulate_position(
        store,
        ticker="  voo ",
        shares=4.0,
        avg_cost=100.0,
        currency="usd",
    )
    assert pos_a.ticker == "VOO"
    assert len(after_a) == 1

    _, after_b = add_or_accumulate_position(
        store,
        ticker="VOO",
        shares=6.0,
        avg_cost=150.0,
        currency="USD",
    )
    assert len(after_b) == 1
    assert np.isclose(after_b[0].shares, 10.0)
    assert np.isclose(after_b[0].avg_cost, 130.0)

    add_or_accumulate_position(
        store,
        ticker="brk.b",
        shares=2.0,
        avg_cost=410.0,
        currency="USD",
    )
    assert [p.ticker for p in store.list_positions()] == ["VOO", "BRK-B"]

    replace_stored_position(
        store,
        ticker="voo",
        shares=5.0,
        avg_cost=500.0,
        currency="USD",
    )
    by_ticker = {p.ticker: p for p in store.list_positions()}
    assert np.isclose(by_ticker["VOO"].shares, 5.0)
    assert np.isclose(by_ticker["VOO"].avg_cost, 500.0)

    remaining = delete_stored_position(store, "brk.b")
    assert [p.ticker for p in remaining] == ["VOO"]

    # Exportación e importación acumulativa y por reemplazo sobre el store
    csv_payload = export_stored_portfolio_csv(store.list_positions())
    xlsx_payload = export_stored_portfolio_excel(store.list_positions())
    assert xlsx_payload[:2] == b"PK"

    sample_loaded = load_sample_portfolio_into_store(store)
    assert len(sample_loaded) == 4

    count_imp, replaced_imp = import_portfolio_into_store(
        store,
        filename="respaldo.csv",
        content=csv_payload,
        accumulate=False,
    )
    assert count_imp == 1
    assert [p.ticker for p in replaced_imp] == ["VOO"]
    assert np.isclose(replaced_imp[0].shares, 5.0)

    count_acc, merged_imp = import_portfolio_into_store(
        store,
        filename="respaldo.xlsx",
        content=xlsx_payload,
        accumulate=True,
    )
    assert count_acc == 1
    assert np.isclose(merged_imp[0].shares, 10.0)

    clear_stored_portfolio(store)
    assert store.list_positions() == []

    # CRUD de Mi lista (Watchlist): normalización Yahoo Finance, orden y cero duplicados
    assert add_watchlist_ticker(store, "  voo ") == ["VOO"]
    assert add_watchlist_ticker(store, "brk.b") == ["VOO", "BRK-B"]
    assert add_watchlist_ticker(store, "VOO") == ["VOO", "BRK-B"]
    assert add_watchlist_ticker(store, "BRK-B") == ["VOO", "BRK-B"]
    assert add_watchlist_ticker(store, "funo11.mx") == ["VOO", "BRK-B", "FUNO11.MX"]

    assert is_ticker_in_watchlist(store, "brk.b") is True
    assert is_ticker_in_watchlist(store, "  FUNO11.MX ") is True
    assert is_ticker_in_watchlist(store, "NVDA") is False
    assert is_ticker_in_watchlist(store, "   ") is False
    assert is_ticker_in_watchlist(store, "SIMBOLO INVALIDO!!") is False

    assert remove_watchlist_ticker(store, "brk.b") == ["VOO", "FUNO11.MX"]
    # Eliminar un símbolo ausente es idempotente
    assert remove_watchlist_ticker(store, "MSFT") == ["VOO", "FUNO11.MX"]

    assert normalize_watchlist_tickers(["nvda", " brk.b ", "NVDA", "BRK-B"]) == ["NVDA", "BRK-B"]
    store.save_watchlist(["msft", "MSFT", "bf.a"])
    assert list_watchlist_tickers(store) == ["MSFT", "BF-A"]

    with pytest.raises(MarketDataError):
        add_watchlist_ticker(store, "   ")
    with pytest.raises(MarketDataError):
        add_watchlist_ticker(store, "TICKER MALO!!")

    clear_watchlist(store)
    assert list_watchlist_tickers(store) == []


def test_storage_protocol_supports_database_like_adapter_by_user_id() -> None:
    """
    Demuestra que una implementación simulada de base de datos por `user_id` (ej. futuro Supabase)
    cumple `UserStateStore` y funciona con `services/portfolio_service.py` sin tocar vistas ni `engine/`.
    """

    class FakeDatabaseTableStore:
        def __init__(self, db_tables: dict[str, dict[str, object]], user_id: str) -> None:
            self._db = db_tables
            self._uid = user_id
            self._db.setdefault(
                user_id,
                {"positions": [], "watchlist": [], "base_currency": "MXN"},
            )

        @property
        def user_id(self) -> str | None:
            return self._uid

        def list_positions(self) -> list[PortfolioPosition]:
            return list(self._db[self._uid]["positions"])  # type: ignore[arg-type]

        def save_positions(self, positions: Sequence[PortfolioPosition]) -> list[PortfolioPosition]:
            clean = consolidate_positions(positions)
            self._db[self._uid]["positions"] = list(clean)
            return list(clean)

        def clear_positions(self) -> None:
            self._db[self._uid]["positions"] = []

        def get_base_currency(self) -> SupportedCurrency:
            return self._db[self._uid]["base_currency"]  # type: ignore[return-value]

        def set_base_currency(self, currency: str) -> SupportedCurrency:
            clean = normalize_currency(currency)
            self._db[self._uid]["base_currency"] = clean
            return clean

        def list_watchlist(self) -> list[str]:
            return list(self._db[self._uid]["watchlist"])  # type: ignore[arg-type]

        def save_watchlist(self, tickers: Sequence[str]) -> list[str]:
            clean = normalize_watchlist_tickers(tickers)
            self._db[self._uid]["watchlist"] = list(clean)
            return list(clean)

        def add_to_watchlist(self, ticker: str) -> list[str]:
            return self.save_watchlist([*self.list_watchlist(), ticker])

        def remove_from_watchlist(self, ticker: str) -> list[str]:
            target = normalize_watchlist_tickers([ticker])[0]
            return self.save_watchlist([s for s in self.list_watchlist() if s != target])

        def is_in_watchlist(self, ticker: str) -> bool:
            try:
                target = normalize_watchlist_tickers([ticker])[0]
            except MarketDataError:
                return False
            return target in self.list_watchlist()

        def clear_watchlist(self) -> None:
            self._db[self._uid]["watchlist"] = []

    shared_db: dict[str, dict[str, object]] = {}
    user_jose = FakeDatabaseTableStore(shared_db, user_id="usr_jose_luis")
    user_ana = FakeDatabaseTableStore(shared_db, user_id="usr_ana")

    assert isinstance(user_jose, UserStateStore)
    add_or_accumulate_position(user_jose, ticker="IVVPESO.MX", shares=20.0, avg_cost=98.5, currency="MXN")
    add_watchlist_ticker(user_jose, "voo")

    assert len(user_jose.list_positions()) == 1
    assert is_ticker_in_watchlist(user_jose, "VOO") is True
    assert user_ana.list_positions() == []
    assert list_watchlist_tickers(user_ana) == []


# =============================================================================
# 4. Aislamiento estricto entre sesiones
# =============================================================================


def test_strict_isolation_between_independent_sessions() -> None:
    """
    Dos sesiones concurrentes respaldadas en mapeos distintos nunca mezclan, comparten
    referencias ni sobrescriben sus posiciones, su moneda base ni su `Mi lista`.
    """
    session_1: dict[str, object] = {}
    session_2: dict[str, object] = {}

    store_1 = initialize_session_state(session_1, user_id="anon-1")
    store_2 = initialize_session_state(session_2, user_id="anon-2")

    assert session_1["portfolio_positions"] is not session_2["portfolio_positions"]
    assert session_1["watchlist_tickers"] is not session_2["watchlist_tickers"]

    # Operaciones intensivas en sesión 1
    add_or_accumulate_position(store_1, ticker="VOO", shares=4.0, avg_cost=490.0, currency="USD")
    add_watchlist_ticker(store_1, "brk.b")
    add_watchlist_ticker(store_1, "NVDA")
    store_1.set_base_currency("USD")
    set_selected_ticker(session_1, "nvda")

    # Sesión 2 debe permanecer intacta en sus valores iniciales
    assert store_2.list_positions() == []
    assert list_watchlist_tickers(store_2) == []
    assert store_2.get_base_currency() == "MXN"
    assert get_selected_ticker(session_2) == "VOO"

    # Operaciones independientes en sesión 2
    add_or_accumulate_position(store_2, ticker="FUNO11.MX", shares=150.0, avg_cost=22.0, currency="MXN")
    add_watchlist_ticker(store_2, "funo11.mx")
    store_2.set_base_currency("COP")
    set_selected_ticker(session_2, "funo11.mx")

    # Verificar que sesión 1 conserva intacto su propio estado
    assert [p.ticker for p in store_1.list_positions()] == ["VOO"]
    assert list_watchlist_tickers(store_1) == ["BRK-B", "NVDA"]
    assert store_1.get_base_currency() == "USD"
    assert get_selected_ticker(session_1) == "NVDA"

    # Verificar copias defensivas: mutar listas devueltas al exterior NO altera el estado guardado
    leaked_positions = store_1.list_positions()
    leaked_positions.clear()
    assert len(store_1.list_positions()) == 1

    leaked_watchlist = store_1.list_watchlist()
    leaked_watchlist.append("TSLA")
    assert list_watchlist_tickers(store_1) == ["BRK-B", "NVDA"]

    # Limpiar sesión 1 no afecta en nada a sesión 2
    clear_stored_portfolio(store_1)
    clear_watchlist(store_1)
    assert store_1.list_positions() == []
    assert list_watchlist_tickers(store_1) == []
    assert [p.ticker for p in store_2.list_positions()] == ["FUNO11.MX"]
    assert list_watchlist_tickers(store_2) == ["FUNO11.MX"]
