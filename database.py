from datetime import date
import psycopg2

from config import (
    DB_HOST,
    DB_PORT,
    DB_NAME,
    DB_USER,
    DB_PASSWORD,
)


def get_connection():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        database=DB_NAME,
        user=DB_USER,
        password=DB_PASSWORD,
    )


def create_tables():
    connection = get_connection()
    try:
        cursor = connection.cursor()

        # Create table if missing
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS listings (
                id BIGSERIAL PRIMARY KEY,
                facebook_item_id VARCHAR(100) UNIQUE NOT NULL,
                title TEXT,
                price INTEGER,
                url TEXT NOT NULL,
                date_extracted DATE NOT NULL DEFAULT CURRENT_DATE
            );
            """
        )

        # Migration alters for existing tables
        cursor.execute(
            """
            ALTER TABLE listings 
            ADD COLUMN IF NOT EXISTS date_extracted DATE NOT NULL DEFAULT CURRENT_DATE;
            """
        )
        
        cursor.execute(
            """
            ALTER TABLE listings 
            ALTER COLUMN price TYPE INTEGER USING NULLIF(regexp_replace(price, '\D', '', 'g'), '')::integer;
            """
        )

        connection.commit()
        print("Database schema verified and ready.")
    except Exception as exc:
        connection.rollback()
        print(f"Database setup note: {exc}")
    finally:
        cursor.close()
        connection.close()


def save_listing(listing):
    connection = get_connection()
    try:
        cursor = connection.cursor()

        title = listing.get("title_clean") or listing.get("title_raw") or listing.get("title")
        extraction_date = listing.get("date_extracted") or date.today().isoformat()
        
        # Ensure price is explicitly integer or None
        raw_price = listing.get("price")
        price_int = None
        if raw_price is not None:
            try:
                price_int = int(raw_price)
            except (ValueError, TypeError):
                price_int = None

        cursor.execute(
            """
            INSERT INTO listings (
                facebook_item_id,
                title,
                price,
                url,
                date_extracted
            )
            VALUES (
                %s,
                %s,
                %s,
                %s,
                %s
            )
            ON CONFLICT (facebook_item_id)
            DO UPDATE SET
                title = EXCLUDED.title,
                price = EXCLUDED.price,
                url = EXCLUDED.url,
                date_extracted = EXCLUDED.date_extracted;
            """,
            (
                listing.get("facebook_item_id"),
                title,
                price_int,
                listing.get("url"),
                extraction_date,
            ),
        )

        connection.commit()
    except Exception as exc:
        connection.rollback()
        raise exc
    finally:
        cursor.close()
        connection.close()


def save_listings(listings):
    saved = 0
    for listing in listings:
        try:
            save_listing(listing)
            saved += 1
        except Exception as exc:
            print(f"Database save error for item {listing.get('facebook_item_id')}: {exc}")

    return saved