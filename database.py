"""
database.py - Acceso a PostgreSQL para CarHunter.

Funciones publicas:
    get_connection()            -> conexion psycopg2 nueva
    create_tables()             -> crea/actualiza tablas (listings, scrape_runs)
    upsert_listing(cursor, l)   -> inserta/actualiza UN anuncio (sin commit)
    save_listing(listing)       -> guarda UN anuncio (con commit)
    save_listings(listings)     -> guarda una lista, devuelve cuantos se guardaron
    start_run(min_p, max_p)     -> registra el inicio de una busqueda
    finish_run(run_id, ...)     -> registra el final de una busqueda
    fetch_latest_run()          -> ultima busqueda terminada, o None
    fetch_run_listings(since)   -> anuncios vistos desde 'since'
    fetch_all_listings()        -> todos los anuncios
    fetch_ids_with_details(ids) -> cuales de esos ids ya tienen pagina de detalle

Las credenciales vienen de config.py, que a su vez las lee del archivo .env.
"""

import psycopg2
import psycopg2.extras

from config import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
)


# ---------------------------------------------------------------------------
# Esquema
# ---------------------------------------------------------------------------
# CREATE ... IF NOT EXISTS + ALTER ... ADD COLUMN IF NOT EXISTS:
# se puede ejecutar muchas veces sin perder datos.

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS listings (
    id                BIGSERIAL PRIMARY KEY,

    -- Identidad
    facebook_item_id  VARCHAR(100) UNIQUE NOT NULL,
    url               TEXT NOT NULL,

    -- Anuncio
    title             TEXT,
    price             INTEGER,
    location          TEXT,
    description       TEXT,

    -- Vehiculo
    year              SMALLINT,
    brand             TEXT,
    model             TEXT,
    trim_level        TEXT,
    mileage           INTEGER,
    transmission      TEXT,
    fuel_type         TEXT,

    -- Riesgo
    title_status      TEXT,
    condition         TEXT,

    -- Respaldo: texto completo de la pagina de detalle, para reprocesar sin re-scrapear
    detail_text       TEXT,

    -- Seguimiento
    first_seen_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Columnas agregadas para el reporte HTML (v2)
ALTER TABLE listings ADD COLUMN IF NOT EXISTS original_price INTEGER;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS image_url TEXT;

-- Ciudad (slug de Marketplace) en la que se encontro el anuncio (v3)
ALTER TABLE listings ADD COLUMN IF NOT EXISTS search_location TEXT;

-- Moneda del precio: "USD" o "MXN" (v4)
ALTER TABLE listings ADD COLUMN IF NOT EXISTS currency TEXT;

-- Seguimiento del anuncio (velocidad de venta) (v6)
-- status: active / pending / sold / unavailable / unknown
ALTER TABLE listings ADD COLUMN IF NOT EXISTS status TEXT;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS status_checked_at TIMESTAMPTZ;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS status_changed_at TIMESTAMPTZ;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS status_snippet TEXT;

CREATE INDEX IF NOT EXISTS idx_listings_price       ON listings (price);
CREATE INDEX IF NOT EXISTS idx_listings_brand_model ON listings (brand, model);
CREATE INDEX IF NOT EXISTS idx_listings_last_seen   ON listings (last_seen_at);

-- Historial de busquedas: permite saber que anuncios son nuevos
CREATE TABLE IF NOT EXISTS scrape_runs (
    id           BIGSERIAL PRIMARY KEY,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at  TIMESTAMPTZ,
    min_price    INTEGER,
    max_price    INTEGER,
    scraped      INTEGER,
    accepted     INTEGER,
    saved        INTEGER
);

-- Moneda del rango de precio de la busqueda (v4)
ALTER TABLE scrape_runs ADD COLUMN IF NOT EXISTS currency TEXT;

-- Ofertas de dealers (publicaciones de paginas de Facebook) (v5)
CREATE TABLE IF NOT EXISTS dealer_offers (
    id                  BIGSERIAL PRIMARY KEY,
    dealer_name         TEXT,
    dealer_url          TEXT NOT NULL,
    stock_number        TEXT NOT NULL,
    title               TEXT,
    year                SMALLINT,
    brand               TEXT,
    model               TEXT,
    price_usd           INTEGER,
    price_mxn           INTEGER,
    vu_nacional_mxn     INTEGER,
    vf_fronterizo_mxn   INTEGER,
    costo_nacional_mxn  INTEGER,
    title_status        TEXT,
    truncated           BOOLEAN NOT NULL DEFAULT FALSE,
    location            TEXT,
    post_text           TEXT,
    first_seen_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dealer_url, stock_number)
);
"""


# INSERT o UPDATE segun facebook_item_id.
# COALESCE(EXCLUDED.x, listings.x): si el dato nuevo viene vacio (NULL),
# se conserva el que ya estaba guardado.
# original_price NO usa COALESCE: si el vendedor quita la rebaja, debe desaparecer.
# first_seen_at nunca se toca en un UPDATE; last_seen_at se actualiza siempre.
UPSERT_SQL = """
INSERT INTO listings (
    facebook_item_id, url,
    title, price, original_price, location, description,
    year, brand, model, trim_level, mileage, transmission, fuel_type,
    title_status, condition,
    detail_text, image_url,
    search_location, currency
)
VALUES (
    %(facebook_item_id)s, %(url)s,
    %(title)s, %(price)s, %(original_price)s, %(location)s, %(description)s,
    %(year)s, %(brand)s, %(model)s, %(trim_level)s, %(mileage)s, %(transmission)s, %(fuel_type)s,
    %(title_status)s, %(condition)s,
    %(detail_text)s, %(image_url)s,
    %(search_location)s, %(currency)s
)
ON CONFLICT (facebook_item_id) DO UPDATE SET
    url            = EXCLUDED.url,
    title          = COALESCE(EXCLUDED.title,        listings.title),
    price          = COALESCE(EXCLUDED.price,        listings.price),
    original_price = EXCLUDED.original_price,
    location       = COALESCE(EXCLUDED.location,     listings.location),
    description    = COALESCE(EXCLUDED.description,  listings.description),
    year           = COALESCE(EXCLUDED.year,         listings.year),
    brand          = COALESCE(EXCLUDED.brand,        listings.brand),
    model          = COALESCE(EXCLUDED.model,        listings.model),
    trim_level     = COALESCE(EXCLUDED.trim_level,   listings.trim_level),
    mileage        = COALESCE(EXCLUDED.mileage,      listings.mileage),
    transmission   = COALESCE(EXCLUDED.transmission, listings.transmission),
    fuel_type      = COALESCE(EXCLUDED.fuel_type,    listings.fuel_type),
    title_status   = COALESCE(EXCLUDED.title_status, listings.title_status),
    condition      = COALESCE(EXCLUDED.condition,    listings.condition),
    detail_text    = COALESCE(EXCLUDED.detail_text,  listings.detail_text),
    image_url      = COALESCE(EXCLUDED.image_url,    listings.image_url),
    search_location = EXCLUDED.search_location,
    currency       = EXCLUDED.currency,
    last_seen_at   = NOW();
"""


# Ofertas de dealers: INSERT o UPDATE segun (dealer_url, stock_number).
# COALESCE: un dato nuevo vacio no borra el guardado (una publicacion truncada
# no trae precios). post_text solo se reemplaza si el nuevo NO esta truncado o
# si el guardado tambien lo estaba; truncated queda en FALSE una vez completo.
# costo_nacional_mxn se recalcula con los valores resultantes (NULL si falta uno).
UPSERT_DEALER_SQL = """
INSERT INTO dealer_offers (
    dealer_name, dealer_url, stock_number, title, year, brand, model,
    price_usd, price_mxn, vu_nacional_mxn, vf_fronterizo_mxn, costo_nacional_mxn,
    title_status, truncated, location, post_text
)
VALUES (
    %(dealer_name)s, %(dealer_url)s, %(stock_number)s, %(title)s, %(year)s, %(brand)s, %(model)s,
    %(price_usd)s, %(price_mxn)s, %(vu_nacional_mxn)s, %(vf_fronterizo_mxn)s, %(costo_nacional_mxn)s,
    %(title_status)s, %(truncated)s, %(location)s, %(post_text)s
)
ON CONFLICT (dealer_url, stock_number) DO UPDATE SET
    dealer_name        = COALESCE(EXCLUDED.dealer_name,       dealer_offers.dealer_name),
    title              = COALESCE(EXCLUDED.title,             dealer_offers.title),
    year               = COALESCE(EXCLUDED.year,              dealer_offers.year),
    brand              = COALESCE(EXCLUDED.brand,             dealer_offers.brand),
    model              = COALESCE(EXCLUDED.model,             dealer_offers.model),
    price_usd          = COALESCE(EXCLUDED.price_usd,         dealer_offers.price_usd),
    price_mxn          = COALESCE(EXCLUDED.price_mxn,         dealer_offers.price_mxn),
    vu_nacional_mxn    = COALESCE(EXCLUDED.vu_nacional_mxn,   dealer_offers.vu_nacional_mxn),
    vf_fronterizo_mxn  = COALESCE(EXCLUDED.vf_fronterizo_mxn, dealer_offers.vf_fronterizo_mxn),
    costo_nacional_mxn = COALESCE(EXCLUDED.price_mxn,         dealer_offers.price_mxn)
                       + COALESCE(EXCLUDED.vu_nacional_mxn,   dealer_offers.vu_nacional_mxn),
    title_status       = COALESCE(EXCLUDED.title_status,      dealer_offers.title_status),
    truncated          = dealer_offers.truncated AND EXCLUDED.truncated,
    location           = COALESCE(EXCLUDED.location,          dealer_offers.location),
    post_text          = CASE
                             WHEN EXCLUDED.truncated AND NOT dealer_offers.truncated
                             THEN dealer_offers.post_text
                             ELSE COALESCE(EXCLUDED.post_text, dealer_offers.post_text)
                         END,
    last_seen_at       = NOW();
"""

DEALER_OFFER_FIELDS = (
    "dealer_name", "dealer_url", "stock_number", "title", "year", "brand", "model",
    "price_usd", "price_mxn", "vu_nacional_mxn", "vf_fronterizo_mxn", "costo_nacional_mxn",
    "title_status", "truncated", "location", "post_text",
)


# Columnas que se leen para el reporte.
LISTING_COLUMNS = """
    facebook_item_id, url,
    title, price, original_price, location, description,
    year, brand, model, trim_level, mileage, transmission, fuel_type,
    title_status, condition, detail_text, image_url,
    search_location, currency,
    first_seen_at, last_seen_at
"""


# ---------------------------------------------------------------------------
# Conexion
# ---------------------------------------------------------------------------

def get_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )


def create_tables():
    """Crea o actualiza las tablas. Es seguro ejecutarlo muchas veces.

    Si algo falla, lanza la excepcion (no la oculta), para que el problema
    sea visible en lugar de que el programa siga sin poder guardar.
    """
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(SCHEMA_SQL)
        connection.commit()
        print("Database schema verified and ready.")
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Conversion de datos
# ---------------------------------------------------------------------------

def _to_int(value):
    """Convierte a int de forma estricta. Devuelve None si no es un numero limpio.

    No intenta interpretar textos como "$6,700" o "123K miles": eso le
    corresponde al scraper/normalizer. Aqui solo aceptamos valores ya limpios.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if text.isdigit():
            return int(text)
    return None


def _clean_text(value):
    """Devuelve el texto sin espacios sobrantes, o None si esta vacio."""
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _first_image(listing):
    """Primera imagen del anuncio: image_url o el primer elemento de image_urls."""
    image = listing.get("image_url")

    if not image:
        images = listing.get("image_urls") or []
        image = images[0] if images else None

    image = _clean_text(image)

    if image and image.startswith("https://"):
        return image

    return None


def _build_params(listing):
    """Traduce el dict del scraper/normalizer a los parametros del UPSERT."""
    facebook_item_id = _clean_text(listing.get("facebook_item_id"))
    url = _clean_text(listing.get("url"))

    if not facebook_item_id:
        raise ValueError("Listing sin facebook_item_id")
    if not url:
        raise ValueError(f"Listing {facebook_item_id} sin url")

    title = (
        listing.get("title_clean")
        or listing.get("title_raw")
        or listing.get("title")
    )

    return {
        "facebook_item_id": facebook_item_id,
        "url": url,
        "title": _clean_text(title),
        "price": _to_int(listing.get("price")),
        "original_price": _to_int(listing.get("original_price")),
        "location": _clean_text(listing.get("location")),
        "description": _clean_text(listing.get("description")),
        "year": _to_int(listing.get("year")),
        "brand": _clean_text(listing.get("brand")),
        "model": _clean_text(listing.get("model")),
        "trim_level": _clean_text(listing.get("trim")),
        "mileage": _to_int(listing.get("mileage")),
        "transmission": _clean_text(listing.get("transmission")),
        "fuel_type": _clean_text(listing.get("fuel_type")),
        "title_status": _clean_text(listing.get("title_status")),
        "condition": _clean_text(listing.get("condition")),
        "detail_text": _clean_text(listing.get("detail_text")),
        "image_url": _first_image(listing),
        "search_location": _clean_text(listing.get("search_location")),
        "currency": _clean_text(listing.get("currency")),
    }


# ---------------------------------------------------------------------------
# Guardado
# ---------------------------------------------------------------------------

def upsert_listing(cursor, listing):
    """Inserta o actualiza UN anuncio usando un cursor existente. No hace commit."""
    cursor.execute(UPSERT_SQL, _build_params(listing))


def save_listing(listing):
    """Guarda UN anuncio con su propia conexion y commit."""
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            upsert_listing(cursor, listing)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_listings(listings):
    """Guarda una lista de anuncios usando UNA sola conexion.

    Cada anuncio se confirma por separado: si uno falla, se descarta solo
    ese y los demas se siguen guardando. Devuelve cuantos se guardaron.
    """
    if not listings:
        return 0

    saved = 0
    connection = get_connection()
    try:
        for listing in listings:
            try:
                with connection.cursor() as cursor:
                    upsert_listing(cursor, listing)
                connection.commit()
                saved += 1
            except Exception as exc:
                connection.rollback()
                print(
                    f"Database save error for item "
                    f"{listing.get('facebook_item_id')}: {exc}"
                )
    finally:
        connection.close()

    return saved


# ---------------------------------------------------------------------------
# Historial de busquedas
# ---------------------------------------------------------------------------

def start_run(min_price, max_price, currency="USD"):
    """Registra el inicio de una busqueda.

    Devuelve (run_id, started_at). started_at es la hora del servidor de
    PostgreSQL: los anuncios con first_seen_at >= started_at son nuevos.
    """
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO scrape_runs (min_price, max_price, currency)
                VALUES (%s, %s, %s)
                RETURNING id, started_at;
                """,
                (min_price, max_price, currency),
            )
            run_id, started_at = cursor.fetchone()
        connection.commit()
        return run_id, started_at
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def finish_run(run_id, scraped, accepted, saved):
    """Registra el final de una busqueda con sus conteos."""
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE scrape_runs
                SET finished_at = NOW(),
                    scraped = %s,
                    accepted = %s,
                    saved = %s
                WHERE id = %s;
                """,
                (scraped, accepted, saved, run_id),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _fetch_dicts(sql, params=None):
    connection = get_connection()
    try:
        with connection.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cursor:
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]
    finally:
        connection.close()


def fetch_latest_run():
    """Ultima busqueda terminada (dict), o None si no hay ninguna."""
    rows = _fetch_dicts(
        """
        SELECT id, started_at, finished_at, min_price, max_price,
               scraped, accepted, saved, currency
        FROM scrape_runs
        WHERE finished_at IS NOT NULL
        ORDER BY started_at DESC
        LIMIT 1;
        """
    )
    return rows[0] if rows else None


def fetch_run_listings(since):
    """Anuncios vistos (insertados o actualizados) desde 'since'."""
    return _fetch_dicts(
        f"""
        SELECT {LISTING_COLUMNS}
        FROM listings
        WHERE last_seen_at >= %s
        ORDER BY price ASC NULLS LAST;
        """,
        (since,),
    )


def fetch_all_listings():
    """Todos los anuncios guardados."""
    return _fetch_dicts(
        f"""
        SELECT {LISTING_COLUMNS}
        FROM listings
        ORDER BY price ASC NULLS LAST;
        """
    )


def fetch_ids_with_details(facebook_item_ids):
    """De la lista de ids, devuelve el conjunto de los que YA tienen detalle
    guardado (detail_text no vacio). Sirve para no volver a visitarlos."""
    ids = [str(item_id) for item_id in facebook_item_ids if item_id]

    if not ids:
        return set()

    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT facebook_item_id
                FROM listings
                WHERE facebook_item_id = ANY(%s)
                  AND detail_text IS NOT NULL;
                """,
                (ids,),
            )
            return {row[0] for row in cursor.fetchall()}
    finally:
        connection.close()


# ---------------------------------------------------------------------------
# Ofertas de dealers
# ---------------------------------------------------------------------------

def save_dealer_offers(offers):
    """Guarda ofertas de dealers (UPSERT). Cada una se confirma por separado.

    Las ofertas sin dealer_url o stock_number se omiten. Devuelve cuantas se guardaron.
    """
    if not offers:
        return 0

    saved = 0
    connection = get_connection()
    try:
        for offer in offers:
            if not offer.get("dealer_url") or not offer.get("stock_number"):
                continue
            params = {field: offer.get(field) for field in DEALER_OFFER_FIELDS}
            params["truncated"] = bool(params["truncated"])
            try:
                with connection.cursor() as cursor:
                    cursor.execute(UPSERT_DEALER_SQL, params)
                connection.commit()
                saved += 1
            except Exception as exc:
                connection.rollback()
                print(f"Database save error for dealer offer #{offer.get('stock_number')}: {exc}")
    finally:
        connection.close()

    return saved


def fetch_dealer_offers():
    """Todas las ofertas de dealers guardadas."""
    return _fetch_dicts(
        """
        SELECT id, dealer_name, dealer_url, stock_number, title, year, brand, model,
               price_usd, price_mxn, vu_nacional_mxn, vf_fronterizo_mxn, costo_nacional_mxn,
               title_status, truncated, location, post_text, first_seen_at, last_seen_at
        FROM dealer_offers
        ORDER BY costo_nacional_mxn ASC NULLS LAST, price_mxn ASC NULLS LAST;
        """
    )


# ---------------------------------------------------------------------------
# Seguimiento de anuncios (velocidad de venta)
# ---------------------------------------------------------------------------

FINAL_STATUSES = ("sold", "unavailable")
RECHECK_STATUSES = ("active", "pending", "unknown")

# Anuncios de una ciudad que NO aparecieron en la ultima busqueda terminada
# que incluyo esa ciudad. Esa busqueda es la ultima scrape_run iniciada antes
# (o igual) del last_seen_at mas reciente de la ciudad.
LISTINGS_TO_CHECK_SQL = f"""
WITH city_last_seen AS (
    SELECT MAX(last_seen_at) AS seen
    FROM listings
    WHERE search_location = %(city)s
),
last_run AS (
    SELECT MAX(started_at) AS started
    FROM scrape_runs
    WHERE finished_at IS NOT NULL
      AND started_at <= (SELECT seen FROM city_last_seen)
)
SELECT {LISTING_COLUMNS}, status, status_checked_at, status_changed_at
FROM listings
WHERE search_location = %(city)s
  AND currency = 'MXN'
  AND last_seen_at < (SELECT started FROM last_run)
  AND first_seen_at <= NOW() - INTERVAL '1 day'
  AND (status IS NULL OR status IN %(recheck)s)
  AND (status_checked_at IS NULL OR status_checked_at < NOW() - INTERVAL '20 hours')
ORDER BY last_seen_at ASC;
"""


def fetch_listings_to_check(city, limit, allowed_map=None):
    """Anuncios de 'city' por revisar (ver LISTINGS_TO_CHECK_SQL), dentro de su zona.

    allowed_map: {slug: [sufijos]} de zones.allowed_locations_map; si es None
    se lee de locations.json. Devuelve como maximo 'limit' anuncios.
    """
    from zones import allowed_locations_map, filter_by_zone

    if allowed_map is None:
        import json
        with open("locations.json", "r", encoding="utf-8") as file:
            allowed_map = allowed_locations_map(json.load(file))

    rows = _fetch_dicts(
        LISTINGS_TO_CHECK_SQL,
        {"city": city, "recheck": tuple(RECHECK_STATUSES)},
    )
    in_zone, _ = filter_by_zone(rows, allowed_map)
    return in_zone[:max(0, int(limit))]


def update_listing_status(facebook_item_id, status, snippet):
    """Guarda el estado revisado. status_checked_at = NOW() siempre;
    status_changed_at = NOW() solo si el estado cambia. Los anuncios que ya
    estan en un estado final ('sold', 'unavailable') no se modifican.
    Devuelve True si se actualizo la fila.
    """
    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE listings
                SET status_changed_at = CASE
                        WHEN status IS DISTINCT FROM %(status)s THEN NOW()
                        ELSE status_changed_at
                    END,
                    status = %(status)s,
                    status_snippet = %(snippet)s,
                    status_checked_at = NOW()
                WHERE facebook_item_id = %(id)s
                  AND (status IS NULL OR status NOT IN %(final)s);
                """,
                {"status": status, "snippet": snippet, "id": str(facebook_item_id),
                 "final": tuple(FINAL_STATUSES)},
            )
            updated = cursor.rowcount == 1
        connection.commit()
        return updated
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def fetch_listing_statuses():
    """{facebook_item_id: {status, status_changed_at}} de los anuncios ya revisados.

    Si las columnas de seguimiento aun no existen (create_tables no se ha
    ejecutado desde la v6), devuelve {} en lugar de fallar.
    """
    import psycopg2.errors

    try:
        rows = _fetch_dicts(
            """
            SELECT facebook_item_id, status, status_changed_at
            FROM listings
            WHERE status IS NOT NULL;
            """
        )
    except psycopg2.errors.UndefinedColumn:
        return {}
    return {
        row["facebook_item_id"]: {
            "status": row["status"],
            "status_changed_at": row["status_changed_at"],
        }
        for row in rows
    }
