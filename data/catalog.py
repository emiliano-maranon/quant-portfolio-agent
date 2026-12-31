"""
Catálogo local curado de instrumentos financieros y motor de búsqueda pura (`data/catalog.py`).

Diseño arquitectónico:
    - 100% libre de llamadas de red, `yfinance` y `streamlit`.
    - Cubre ETFs globales/EE.UU. y listados en México (BMV/SIC), acciones líderes de EE.UU.
      y México, FIBRAs inmobiliarias mexicanas, índices/referencias (incluyendo oro y deuda
      gubernamental vía ETF de CETES) y pares cambiarios clave.
    - Provee búsqueda local determinista insensible a mayúsculas, acentos y puntuación menor,
      ordenando por relevancia:
        1. Coincidencia exacta de símbolo (`symbol`).
        2. Prefijo de símbolo (`symbol.startswith(...)`).
        3. Coincidencia exacta o de prefijo en nombre / alias.
        4. Coincidencia por palabras clave en nombre, alias, categoría o descripción.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal
import unicodedata

CatalogCategory = Literal["ETFs", "Acciones", "FIBRAs", "Índices", "Divisas"]

CATALOG_CATEGORIES: tuple[CatalogCategory, ...] = (
    "ETFs",
    "Acciones",
    "FIBRAs",
    "Índices",
    "Divisas",
)

_WHITESPACE_RE = re.compile(r"\s+")
_SHARE_CLASS_DOT_RE = re.compile(r"\.([a-km-su-z])$")


def normalize_search_text(raw_text: object) -> str:
    """
    Normaliza texto para búsquedas locales:
        - Convierte a minúsculas.
        - Elimina acentos y diacríticos Unicode (NFKD).
        - Colapsa espacios múltiples.
    """
    if raw_text is None:
        return ""
    lowered = str(raw_text).strip().lower()
    if not lowered:
        return ""
    decomposed = unicodedata.normalize("NFKD", lowered)
    without_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _WHITESPACE_RE.sub(" ", without_accents).strip()


def _normalize_symbol_candidate(query_norm: str) -> str:
    """Convierte variantes como `'brk.b'` a `'brk-b'` sin alterar sufijos de bolsa (`.mx`)."""
    compact = query_norm.replace(" ", "")
    return _SHARE_CLASS_DOT_RE.sub(r"-\1", compact)


@dataclass(frozen=True)
class CatalogInstrument:
    """Entrada inmutable del catálogo local de instrumentos."""

    symbol: str
    name: str
    category: CatalogCategory
    currency: str
    aliases: tuple[str, ...]
    description_es: str

    @property
    def ticker(self) -> str:
        """Alias compatible con contratos que leen `.ticker`."""
        return self.symbol

    @property
    def native_currency(self) -> str:
        """Alias explícito de la moneda nativa esperada del instrumento."""
        return self.currency


LOCAL_INSTRUMENT_CATALOG: tuple[CatalogInstrument, ...] = (
    # =========================================================================
    # ETFs — Globales / EE.UU. y México (BMV / SIC)
    # =========================================================================
    CatalogInstrument(
        symbol="VOO",
        name="Vanguard S&P 500 ETF",
        category="ETFs",
        currency="USD",
        aliases=("s&p 500", "sp500", "sp 500", "vanguard", "estados unidos", "usa", "etf sp500"),
        description_es="Canasta con las 500 mayores empresas de EE.UU. con comisión ultra baja.",
    ),
    CatalogInstrument(
        symbol="SPY",
        name="SPDR S&P 500 ETF Trust",
        category="ETFs",
        currency="USD",
        aliases=("s&p 500", "sp500", "sp 500", "spdr", "wall street", "indice americano"),
        description_es="El ETF más líquido del mundo para seguir al índice S&P 500.",
    ),
    CatalogInstrument(
        symbol="IVVPESO.MX",
        name="iShares S&P 500 Peso Hedged TRAC",
        category="ETFs",
        currency="MXN",
        aliases=(
            "ivvpeso",
            "s&p 500",
            "sp500",
            "sp500 pesos",
            "ishares mexico",
            "cobertura cambiaria",
            "bmv",
        ),
        description_es="Sigue al S&P 500 desde la Bolsa Mexicana en pesos con cobertura cambiaria.",
    ),
    CatalogInstrument(
        symbol="QQQ",
        name="Invesco QQQ Trust",
        category="ETFs",
        currency="USD",
        aliases=("nasdaq", "nasdaq 100", "tecnologia", "tech", "invesco", "inteligencia artificial"),
        description_es="Agrupa a las 100 grandes empresas tecnológicas y de innovación del Nasdaq.",
    ),
    CatalogInstrument(
        symbol="VT",
        name="Vanguard Total World Stock ETF",
        category="ETFs",
        currency="USD",
        aliases=("mundo", "global", "mundial", "total world", "vanguard global", "internacional"),
        description_es="Diversifica en miles de acciones de mercados desarrollados y emergentes.",
    ),
    CatalogInstrument(
        symbol="VXUS",
        name="Vanguard Total International Stock ETF",
        category="ETFs",
        currency="USD",
        aliases=("internacional", "fuera de eeuu", "europa asia", "emergentes", "ex us"),
        description_es="Acciones globales excluyendo Estados Unidos para diversificación geográfica.",
    ),
    CatalogInstrument(
        symbol="SCHD",
        name="Schwab U.S. Dividend Equity ETF",
        category="ETFs",
        currency="USD",
        aliases=("dividendos", "schwab", "ingresos", "rentas acciones", "dividend"),
        description_es="Empresas estadounidenses sólidas con historial consistente de pago de dividendos.",
    ),
    CatalogInstrument(
        symbol="NAFTRAC.MX",
        name="iShares NAFTRAC (S&P/BMV IPC)",
        category="ETFs",
        currency="MXN",
        aliases=("naftrac", "ipc", "ipc mexico", "bolsa mexicana", "bmv", "acciones mexicanas"),
        description_es="Replica el índice S&P/BMV IPC con las 35 emisoras líderes de México.",
    ),
    CatalogInstrument(
        symbol="CETETRC.MX",
        name="iShares México CETES TRAC",
        category="ETFs",
        currency="MXN",
        aliases=(
            "cetes",
            "cetetrc",
            "bonos mexico",
            "deuda gubernamental",
            "renta fija",
            "tasa banxico",
            "ahorro pesos",
        ),
        description_es="ETF en pesos que invierte en CETES de corto plazo del Gobierno de México.",
    ),
    CatalogInstrument(
        symbol="UDITRAC.MX",
        name="iShares México UDIBONOS TRAC",
        category="ETFs",
        currency="MXN",
        aliases=("udibonos", "udis", "inflacion", "uditrac", "bonos reales", "deuda mexico"),
        description_es="Sigue bonos gubernamentales mexicanos ligados a la inflación (UDIs).",
    ),
    CatalogInstrument(
        symbol="VMEX19.MX",
        name="Vanguard FTSE BIVA Mexico Equity ETF",
        category="ETFs",
        currency="MXN",
        aliases=("vmex", "biva", "vanguard mexico", "bolsa mexicana", "renta variable mx"),
        description_es="Canasta diversificada de empresas mexicanas cotizadas en BIVA y BMV.",
    ),
    CatalogInstrument(
        symbol="GLD",
        name="SPDR Gold Shares",
        category="ETFs",
        currency="USD",
        aliases=("oro", "gold", "metales preciosos", "refugio", "lingotes", "materias primas"),
        description_es="ETF respaldado físicamente por lingotes de oro como activo de refugio.",
    ),
    CatalogInstrument(
        symbol="SLV",
        name="iShares Silver Trust",
        category="ETFs",
        currency="USD",
        aliases=("plata", "silver", "metales", "materias primas", "ishares silver"),
        description_es="Replica el comportamiento del precio internacional de la plata física.",
    ),
    CatalogInstrument(
        symbol="SHY",
        name="iShares 1-3 Year Treasury Bond ETF",
        category="ETFs",
        currency="USD",
        aliases=("tesoros", "treasuries", "bonos eeuu", "corto plazo usd", "renta fija dolares"),
        description_es="Bonos del Tesoro de EE.UU. de 1 a 3 años con baja volatilidad en dólares.",
    ),
    CatalogInstrument(
        symbol="TLT",
        name="iShares 20+ Year Treasury Bond ETF",
        category="ETFs",
        currency="USD",
        aliases=("bonos largo plazo", "treasury 20", "tasas eeuu", "bonos tesoro"),
        description_es="Bonos del Tesoro de EE.UU. de más de 20 años sensibles a tasas de interés.",
    ),
    # =========================================================================
    # Acciones — EE.UU., Latinoamérica y Bolsa Mexicana de Valores (BMV)
    # =========================================================================
    CatalogInstrument(
        symbol="NVDA",
        name="NVIDIA Corporation",
        category="Acciones",
        currency="USD",
        aliases=("nvidia", "chips", "gpu", "semiconductores", "ia", "inteligencia artificial"),
        description_es="Líder global en chips aceleradores para inteligencia artificial y centros de datos.",
    ),
    CatalogInstrument(
        symbol="AAPL",
        name="Apple Inc.",
        category="Acciones",
        currency="USD",
        aliases=("apple", "iphone", "mac", "ipad", "tecnologia consumo"),
        description_es="Ecosistema global de dispositivos personales, software y servicios digitales.",
    ),
    CatalogInstrument(
        symbol="MSFT",
        name="Microsoft Corporation",
        category="Acciones",
        currency="USD",
        aliases=("microsoft", "azure", "windows", "office", "nube", "cloud"),
        description_es="Plataforma global de nube empresarial, software de productividad e IA.",
    ),
    CatalogInstrument(
        symbol="AMZN",
        name="Amazon.com, Inc.",
        category="Acciones",
        currency="USD",
        aliases=("amazon", "aws", "ecommerce", "comercio electronico", "nube"),
        description_es="Comercio electrónico global e infraestructura líder en la nube (AWS).",
    ),
    CatalogInstrument(
        symbol="GOOGL",
        name="Alphabet Inc. (Google)",
        category="Acciones",
        currency="USD",
        aliases=("google", "alphabet", "youtube", "buscador", "android", "gemini"),
        description_es="Matriz de Google, YouTube y Google Cloud en publicidad digital e IA.",
    ),
    CatalogInstrument(
        symbol="META",
        name="Meta Platforms, Inc.",
        category="Acciones",
        currency="USD",
        aliases=("meta", "facebook", "instagram", "whatsapp", "redes sociales"),
        description_es="Ecosistema global de redes sociales, mensajería y publicidad digital.",
    ),
    CatalogInstrument(
        symbol="TSLA",
        name="Tesla, Inc.",
        category="Acciones",
        currency="USD",
        aliases=("tesla", "autos electricos", "vehiculos electricos", "energia", "baterias"),
        description_es="Fabricante de vehículos eléctricos, almacenamiento energético y autonomía.",
    ),
    CatalogInstrument(
        symbol="BRK-B",
        name="Berkshire Hathaway Inc. Class B",
        category="Acciones",
        currency="USD",
        aliases=("berkshire", "warren buffett", "buffett", "brk.b", "brkb", "seguros"),
        description_es="Conglomerado diversificado de seguros, energía, ferrocarriles e inversión.",
    ),
    CatalogInstrument(
        symbol="COST",
        name="Costco Wholesale Corporation",
        category="Acciones",
        currency="USD",
        aliases=("costco", "mayorista", "supermercados", "consumo", "retail"),
        description_es="Cadena internacional de clubes de precios por membresía de alta rotación.",
    ),
    CatalogInstrument(
        symbol="NU",
        name="Nu Holdings Ltd. (Nubank)",
        category="Acciones",
        currency="USD",
        aliases=("nu", "nubank", "cuenta nu", "fintech", "banca digital", "latam", "brasil"),
        description_es="Plataforma líder de banca digital y servicios financieros en América Latina.",
    ),
    CatalogInstrument(
        symbol="MELI",
        name="MercadoLibre, Inc.",
        category="Acciones",
        currency="USD",
        aliases=("mercado libre", "mercadolibre", "mercado pago", "ecommerce latam", "fintech"),
        description_es="Ecosistema líder de comercio electrónico y pagos digitales en Latinoamérica.",
    ),
    CatalogInstrument(
        symbol="TBBB",
        name="BBB Foods Inc. (Tiendas 3B)",
        category="Acciones",
        currency="USD",
        aliases=("tiendas 3b", "3b", "hard discount", "supermercados mexico", "consumo basico"),
        description_es="Cadena mexicana de supermercados de descuento enfocada en consumo básico.",
    ),
    CatalogInstrument(
        symbol="WALMEX.MX",
        name="Walmart de México y Centroamérica",
        category="Acciones",
        currency="MXN",
        aliases=(
            "walmart mexico",
            "walmex",
            "walmart",
            "bodega aurrera",
            "sams club",
            "supermercados",
            "bmv",
        ),
        description_es="Mayor cadena minorista y de autoservicio en México y Centroamérica.",
    ),
    CatalogInstrument(
        symbol="FEMSAUBD.MX",
        name="Fomento Económico Mexicano (FEMSA)",
        category="Acciones",
        currency="MXN",
        aliases=("femsa", "oxxo", "coca cola femsa", "comercio mexico", "bmv"),
        description_es="Operadora de tiendas OXXO, salud, servicios digitales y Coca-Cola FEMSA.",
    ),
    CatalogInstrument(
        symbol="GFNORTEO.MX",
        name="Grupo Financiero Banorte",
        category="Acciones",
        currency="MXN",
        aliases=("banorte", "gfnorte", "bancos mexico", "grupo financiero", "bmv"),
        description_es="Uno de los mayores grupos bancarios y financieros de capital mexicano.",
    ),
    CatalogInstrument(
        symbol="AMXB.MX",
        name="América Móvil, S.A.B. de C.V.",
        category="Acciones",
        currency="MXN",
        aliases=("america movil", "telcel", "telmex", "claro", "telecomunicaciones", "bmv"),
        description_es="Operador líder de telecomunicaciones móviles y fijas en América Latina.",
    ),
    CatalogInstrument(
        symbol="GMEXICOB.MX",
        name="Grupo México, S.A.B. de C.V.",
        category="Acciones",
        currency="MXN",
        aliases=("grupo mexico", "gmexico", "cobre", "mineria", "ferrocarriles", "bmv"),
        description_es="Productor global de cobre con divisiones de transporte ferroviario e infraestructura.",
    ),
    CatalogInstrument(
        symbol="BIMBOA.MX",
        name="Grupo Bimbo, S.A.B. de C.V.",
        category="Acciones",
        currency="MXN",
        aliases=("bimbo", "grupo bimbo", "panificacion", "alimentos", "consumo", "bmv"),
        description_es="Empresa mexicana líder mundial en panificación y alimentos empaquetados.",
    ),
    CatalogInstrument(
        symbol="CEMEXCPO.MX",
        name="CEMEX, S.A.B. de C.V.",
        category="Acciones",
        currency="MXN",
        aliases=("cemex", "cemento", "construccion", "materiales", "bmv"),
        description_es="Compañía global de materiales para la construcción, cemento y concreto.",
    ),
    CatalogInstrument(
        symbol="AZN.L",
        name="AstraZeneca PLC (Londres)",
        category="Acciones",
        currency="GBp",
        aliases=("astrazeneca", "londres", "uk", "farmaceutica", "salud", "ftse"),
        description_es="Farmacéutica global cotizada en la Bolsa de Londres en peniques esterlinos (GBp).",
    ),
    # =========================================================================
    # FIBRAs — Fideicomisos de Infraestructura y Bienes Raíces (BMV)
    # =========================================================================
    CatalogInstrument(
        symbol="FUNO11.MX",
        name="Fibra Uno",
        category="FIBRAs",
        currency="MXN",
        aliases=("funo", "fibra uno", "fibras", "fibra", "bienes raices", "inmobiliario", "rentas"),
        description_es="El mayor fideicomiso inmobiliario industrial, comercial y de oficinas en México.",
    ),
    CatalogInstrument(
        symbol="FMTY14.MX",
        name="Fibra Monterrey",
        category="FIBRAs",
        currency="MXN",
        aliases=(
            "fmty",
            "fibra monterrey",
            "fibras",
            "fibra",
            "distribuciones mensuales",
            "rentas pesos",
        ),
        description_es="Portafolio inmobiliario industrial y corporativo con distribuciones mensuales.",
    ),
    CatalogInstrument(
        symbol="FIBRAPL14.MX",
        name="Fibra Prologis",
        category="FIBRAs",
        currency="MXN",
        aliases=("fibrapl", "prologis", "fibra prologis", "fibras", "naves industriales", "nearshoring"),
        description_es="Naves logísticas e industriales enfocadas en comercio electrónico y manufactura.",
    ),
    CatalogInstrument(
        symbol="FIBRAMQ12.MX",
        name="FIBRA Macquarie México",
        category="FIBRAs",
        currency="MXN",
        aliases=("fibramq", "macquarie", "fibra macquarie", "fibras", "parques industriales", "nearshoring"),
        description_es="Propiedades industriales y comerciales concentradas en corredores manufactureros.",
    ),
    CatalogInstrument(
        symbol="DANHOS13.MX",
        name="Fibra Danhos",
        category="FIBRAs",
        currency="MXN",
        aliases=("danhos", "fibra danhos", "fibras", "centros comerciales", "oficinas cdmx"),
        description_es="Desarrollos comerciales, oficinas y usos mixtos premier en la zona metropolitana.",
    ),
    CatalogInstrument(
        symbol="TERRA13.MX",
        name="Fibra Terrafina",
        category="FIBRAs",
        currency="MXN",
        aliases=("terrafina", "terra", "fibra terrafina", "fibras", "bodegas industriales"),
        description_es="Portafolio de propiedades industriales de manufactura ligera y logística en México.",
    ),
    # =========================================================================
    # Índices y referencias globales / materias primas
    # =========================================================================
    CatalogInstrument(
        symbol="^GSPC",
        name="Índice S&P 500",
        category="Índices",
        currency="USD",
        aliases=("s&p 500", "sp500", "indice sp500", "referencia eeuu", "wall street"),
        description_es="Indicador de referencia de las 500 mayores empresas listadas en EE.UU.",
    ),
    CatalogInstrument(
        symbol="^NDX",
        name="Índice NASDAQ 100",
        category="Índices",
        currency="USD",
        aliases=("nasdaq 100", "nasdaq", "indice tecnologico", "ndx"),
        description_es="Índice de las 100 mayores empresas no financieras del mercado Nasdaq.",
    ),
    CatalogInstrument(
        symbol="^MXX",
        name="Índice S&P/BMV IPC México",
        category="Índices",
        currency="MXN",
        aliases=("ipc", "ipc mexico", "bolsa mexicana", "indice bmv", "mxx"),
        description_es="Índice principal de referencia de la Bolsa Mexicana de Valores.",
    ),
    CatalogInstrument(
        symbol="^DJI",
        name="Índice Dow Jones Industrial Average",
        category="Índices",
        currency="USD",
        aliases=("dow jones", "dow", "industriales eeuu", "dji"),
        description_es="Índice clásico de 30 grandes corporaciones industriales y financieras de EE.UU.",
    ),
    CatalogInstrument(
        symbol="GC=F",
        name="Futuros del Oro (Referencia Internacional)",
        category="Índices",
        currency="USD",
        aliases=("oro", "gold", "onza oro", "futuros oro", "metales"),
        description_es="Cotización internacional de referencia por onza troy de oro en dólares.",
    ),
    # =========================================================================
    # Divisas — Pares cambiarios en Yahoo Finance
    # =========================================================================
    CatalogInstrument(
        symbol="MXN=X",
        name="USD/MXN — Dólar a Peso mexicano",
        category="Divisas",
        currency="MXN",
        aliases=("dolar", "peso mexicano", "usd mxn", "tipo de cambio", "dolar peso", "mexico"),
        description_es="Cuántos pesos mexicanos cuesta un dólar estadounidense en el mercado cambiario.",
    ),
    CatalogInstrument(
        symbol="EURUSD=X",
        name="EUR/USD — Euro frente al dólar",
        category="Divisas",
        currency="USD",
        aliases=("euro", "eur usd", "euro dolar", "europa", "zona euro"),
        description_es="Valor de un euro expresado en dólares estadounidenses.",
    ),
    CatalogInstrument(
        symbol="BRL=X",
        name="USD/BRL — Dólar a Real brasileño",
        category="Divisas",
        currency="BRL",
        aliases=("real", "real brasileno", "brasil", "usd brl"),
        description_es="Cotización del dólar estadounidense expresada en reales de Brasil.",
    ),
    CatalogInstrument(
        symbol="GBPUSD=X",
        name="GBP/USD — Libra esterlina frente al dólar",
        category="Divisas",
        currency="USD",
        aliases=("libra", "libra esterlina", "reino unido", "gbp usd", "uk"),
        description_es="Valor de una libra esterlina británica medida en dólares estadounidenses.",
    ),
    CatalogInstrument(
        symbol="COP=X",
        name="USD/COP — Dólar a Peso colombiano",
        category="Divisas",
        currency="COP",
        aliases=("peso colombiano", "colombia", "usd cop", "dolar colombia"),
        description_es="Tipo de cambio del dólar estadounidense en pesos colombianos.",
    ),
    CatalogInstrument(
        symbol="JPY=X",
        name="USD/JPY — Dólar a Yen japonés",
        category="Divisas",
        currency="JPY",
        aliases=("yen", "yen japones", "japon", "usd jpy"),
        description_es="Unidades de yen japonés por cada dólar estadounidense.",
    ),
    CatalogInstrument(
        symbol="CAD=X",
        name="USD/CAD — Dólar a Dólar canadiense",
        category="Divisas",
        currency="CAD",
        aliases=("dolar canadiense", "canada", "usd cad"),
        description_es="Cotización del dólar estadounidense frente al dólar de Canadá.",
    ),
    CatalogInstrument(
        symbol="CHF=X",
        name="USD/CHF — Dólar a Franco suizo",
        category="Divisas",
        currency="CHF",
        aliases=("franco suizo", "suiza", "usd chf"),
        description_es="Cotización del dólar estadounidense frente al franco suizo.",
    ),
)

_INSTRUMENT_BY_SYMBOL: dict[str, CatalogInstrument] = {
    item.symbol.upper(): item for item in LOCAL_INSTRUMENT_CATALOG
}


def get_catalog_instruments(category: str | None = None) -> tuple[CatalogInstrument, ...]:
    """
    Devuelve las entradas del catálogo local, opcionalmente filtradas por categoría
    (insensible a mayúsculas y acentos; `'Todos'` o `None` retorna todo el catálogo).
    """
    if category is None:
        return LOCAL_INSTRUMENT_CATALOG
    cat_norm = normalize_search_text(category)
    if not cat_norm or cat_norm == "todos":
        return LOCAL_INSTRUMENT_CATALOG
    return tuple(
        item
        for item in LOCAL_INSTRUMENT_CATALOG
        if normalize_search_text(item.category) == cat_norm
    )


def get_catalog_instrument_by_symbol(raw_symbol: str) -> CatalogInstrument | None:
    """Busca una entrada exacta del catálogo local por símbolo (aceptando `'brk.b'` -> `'BRK-B'`)."""
    if not raw_symbol or not str(raw_symbol).strip():
        return None
    norm = _normalize_symbol_candidate(normalize_search_text(raw_symbol)).upper()
    return _INSTRUMENT_BY_SYMBOL.get(norm)


def _score_catalog_match(
    item: CatalogInstrument,
    q_norm: str,
    q_sym_candidate: str,
    q_tokens: tuple[str, ...],
) -> int | None:
    """
    Calcula el nivel de prioridad de coincidencia (menor valor = mayor relevancia)
    o retorna `None` si el instrumento no coincide con la consulta:
        0: Coincidencia exacta de ticker completo (`VOO`, `BRK-B`, `WALMEX.MX`).
        1: Coincidencia exacta de raíz de ticker sin sufijo/prefijo (`WALMEX` -> `WALMEX.MX`, `GSPC` -> `^GSPC`).
        2: Prefijo directo de ticker (`FUNO` -> `FUNO11.MX`, `NV` -> `NVDA`).
        3: Coincidencia exacta en nombre o alias (`"apple"`, `"s&p 500"`, `"sp500"`, `"cetes"`, `"oro"`).
        4: Prefijo de nombre o alias (`"walmart"`, `"fibra monterrey"`).
        5: Subcadena directa o todos los tokens presentes en nombre/alias/categoría/descripción.
    """
    sym_norm = normalize_search_text(item.symbol)
    sym_base = sym_norm.lstrip("^")
    for suffix in (".mx", ".l", "=x", "=f"):
        if sym_base.endswith(suffix) and len(sym_base) > len(suffix):
            sym_base = sym_base[: -len(suffix)]
            break

    # 0. Coincidencia exacta de ticker completo
    if q_sym_candidate == sym_norm or q_norm == sym_norm:
        return 0

    # 1. Coincidencia exacta de raíz del ticker (ej. "walmex" -> "WALMEX.MX")
    if q_sym_candidate == sym_base:
        return 1

    # 2. Prefijo de ticker
    if sym_norm.startswith(q_sym_candidate) or sym_base.startswith(q_sym_candidate):
        return 2

    name_norm = normalize_search_text(item.name)
    alias_norms = tuple(normalize_search_text(a) for a in item.aliases)
    cat_norm = normalize_search_text(item.category)
    desc_norm = normalize_search_text(item.description_es)

    # 3. Coincidencia exacta en nombre o alias
    if q_norm == name_norm or q_norm in alias_norms:
        return 3

    # 4. Prefijo de nombre o de algún alias
    if name_norm.startswith(q_norm) or any(a.startswith(q_norm) for a in alias_norms):
        return 4

    # 5. Subcadena directa en nombre/alias o coincidencia completa de tokens
    if q_norm in name_norm or any(q_norm in a for a in alias_norms):
        return 5

    haystack = f"{sym_norm} {name_norm} {' '.join(alias_norms)} {cat_norm} {desc_norm}"
    if q_tokens and all(tok in haystack for tok in q_tokens):
        return 6

    return None


def search_catalog(
    query: str = "",
    category: str | None = None,
    limit: int = 20,
) -> list[CatalogInstrument]:
    """
    Busca instrumentos en el catálogo local sin red, de forma insensible a mayúsculas y acentos.

    Orden de relevancia garantizado:
        1. Coincidencia exacta de símbolo (`symbol`).
        2. Raíz / prefijo de símbolo.
        3. Coincidencias exactas, de prefijo o por palabras clave en `name`, `aliases`,
           `category` o `description_es`.
    """
    if limit <= 0:
        return []

    candidates = get_catalog_instruments(category=category)
    q_norm = normalize_search_text(query)
    if not q_norm:
        return list(candidates[:limit])

    q_sym_candidate = _normalize_symbol_candidate(q_norm)
    q_tokens = tuple(tok for tok in q_norm.split(" ") if tok)

    scored: list[tuple[int, int, CatalogInstrument]] = []
    for idx, item in enumerate(candidates):
        rank = _score_catalog_match(item, q_norm, q_sym_candidate, q_tokens)
        if rank is not None:
            scored.append((rank, idx, item))

    scored.sort(key=lambda entry: (entry[0], entry[1]))
    return [entry[2] for entry in scored[:limit]]
