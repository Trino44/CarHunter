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
