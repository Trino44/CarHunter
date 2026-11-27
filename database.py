"""
database.py - Acceso a PostgreSQL para CarHunter.

Funciones publicas (usadas por main.py y scraper.py):
    get_connection()          -> conexion psycopg2 nueva
    create_tables()           -> crea la tabla listings si no existe
    upsert_listing(cursor, l) -> inserta/actualiza UN anuncio (sin commit)
    save_listing(listing)     -> guarda UN anuncio (con commit)
    save_listings(listings)   -> guarda una lista de anuncios, devuelve cuantos se guardaron

Las credenciales vienen de config.py, que a su vez las lee del archivo .env.
"""

import psycopg2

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
# Base de datos nueva: no hay migraciones heredadas del proyecto original.
# Si en el futuro cambiamos el esquema, agregaremos migraciones explicitas.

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

CREATE INDEX IF NOT EXISTS idx_listings_price       ON listings (price);
CREATE INDEX IF NOT EXISTS idx_listings_brand_model ON listings (brand, model);
CREATE INDEX IF NOT EXISTS idx_listings_last_seen   ON listings (last_seen_at);
"""


# INSERT o UPDATE segun facebook_item_id.
# COALESCE(EXCLUDED.x, listings.x): si el dato nuevo viene vacio (NULL),
# se conserva el que ya estaba guardado.
# first_seen_at nunca se toca en un UPDATE; last_seen_at se actualiza siempre.
UPSERT_SQL = """
INSERT INTO listings (
    facebook_item_id, url,
    title, price, location, description,
    year, brand, model, trim_level, mileage, transmission, fuel_type,
    title_status, condition,
    detail_text
)
VALUES (
    %(facebook_item_id)s, %(url)s,
    %(title)s, %(price)s, %(location)s, %(description)s,
    %(year)s, %(brand)s, %(model)s, %(trim_level)s, %(mileage)s, %(transmission)s, %(fuel_type)s,
    %(title_status)s, %(condition)s,
    %(detail_text)s
)
ON CONFLICT (facebook_item_id) DO UPDATE SET
    url          = EXCLUDED.url,
    title        = COALESCE(EXCLUDED.title,        listings.title),
    price        = COALESCE(EXCLUDED.price,        listings.price),
    location     = COALESCE(EXCLUDED.location,     listings.location),
    description  = COALESCE(EXCLUDED.description,  listings.description),
    year         = COALESCE(EXCLUDED.year,         listings.year),
    brand        = COALESCE(EXCLUDED.brand,        listings.brand),
    model        = COALESCE(EXCLUDED.model,        listings.model),
    trim_level   = COALESCE(EXCLUDED.trim_level,   listings.trim_level),
    mileage      = COALESCE(EXCLUDED.mileage,      listings.mileage),
    transmission = COALESCE(EXCLUDED.transmission, listings.transmission),
    fuel_type    = COALESCE(EXCLUDED.fuel_type,    listings.fuel_type),
    title_status = COALESCE(EXCLUDED.title_status, listings.title_status),
    condition    = COALESCE(EXCLUDED.condition,    listings.condition),
    detail_text  = COALESCE(EXCLUDED.detail_text,  listings.detail_text),
    last_seen_at = NOW();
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
    """Crea la tabla listings y sus indices si no existen.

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
    corresponde al normalizer. Aqui solo aceptamos valores ya limpios.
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