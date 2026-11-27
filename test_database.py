"""
test_database.py - Prueba segura de database.py.

Que hace:
1. Ejecuta create_tables(): crea la tabla 'listings' VACIA (esto si queda).
2. Dentro de una transaccion:
   - inserta un anuncio FALSO,
   - lo actualiza con precio vacio para comprobar que COALESCE conserva el precio,
   - lo lee de vuelta.
3. Hace ROLLBACK: el anuncio falso NO queda guardado.
4. Verifica que la tabla sigue sin ese registro.

No abre Facebook ni usa auth_state.json.
"""

from database import create_tables, get_connection, upsert_listing

TEST_ID = "TEST-CARHUNTER-0001"

FAKE_LISTING = {
    "facebook_item_id": TEST_ID,
    "url": "https://www.facebook.com/marketplace/item/TEST-CARHUNTER-0001/",
    "title_clean": "2012 Honda Civic LX (PRUEBA)",
    "price": 5500,
    "location": "El Paso, TX",
    "year": 2012,
    "brand": "Honda",
    "model": "Civic",
    "trim": "LX",
    "mileage": 145000,
    "transmission": "Automatic",
    "fuel_type": "Gasoline",
    "title_status": "clean",
}


def main():
    print("=== Paso 1: create_tables() ===")
    create_tables()

    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            print("\n=== Paso 2: insertar anuncio falso (dentro de transaccion) ===")
            upsert_listing(cursor, FAKE_LISTING)

            print("=== Paso 3: actualizar con precio vacio (COALESCE debe conservar 5500) ===")
            update = dict(FAKE_LISTING, price=None, mileage=146000)
            upsert_listing(cursor, update)

            cursor.execute(
                "SELECT facebook_item_id, title, price, mileage, title_status "
                "FROM listings WHERE facebook_item_id = %s",
                (TEST_ID,),
            )
            row = cursor.fetchone()
            print(f"Leido de la BD: {row}")

            ok_price = row is not None and row[2] == 5500
            ok_mileage = row is not None and row[3] == 146000
            print(f"Precio conservado (5500): {'OK' if ok_price else 'FALLO'}")
            print(f"Millaje actualizado (146000): {'OK' if ok_mileage else 'FALLO'}")
    finally:
        print("\n=== Paso 4: ROLLBACK (no se guarda nada) ===")
        connection.rollback()
        connection.close()

    connection = get_connection()
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM listings WHERE facebook_item_id = %s",
                (TEST_ID,),
            )
            count = cursor.fetchone()[0]
            print(f"Registros de prueba despues del rollback: {count} "
                  f"({'OK' if count == 0 else 'FALLO'})")

            cursor.execute("SELECT COUNT(*) FROM listings")
            total = cursor.fetchone()[0]
            print(f"Total de registros en listings: {total}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()