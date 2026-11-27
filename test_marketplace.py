
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

from config import MARKETPLACE_LOCATION, VEHICLE_CATEGORY_ID


BASE_URL = "https://www.facebook.com"
LOCATION = MARKETPLACE_LOCATION

MARKETPLACE_URL = (
    f"{BASE_URL}/marketplace/{LOCATION}/search"
    f"?query=Vehicles"
    f"&category_id={VEHICLE_CATEGORY_ID}"
    f"&exact=false"
)

AUTH_FILE = Path("auth_state.json")


def main():
    print("=" * 60)
    print("CARHUNTER - PRUEBA SEGURA DE MARKETPLACE")
    print("=" * 60)
    print(f"Ubicación configurada: {LOCATION}")
    print(f"URL: {MARKETPLACE_URL}")
    print()

    if not AUTH_FILE.exists():
        print("No se encontró auth_state.json.")
        print("Primero ejecuta create_session.py para iniciar sesión.")
        return

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False)

        context = browser.new_context(
            storage_state=str(AUTH_FILE),
            locale="en-US",
            timezone_id="America/Denver",
        )

        page = context.new_page()

        try:
            print("Abriendo Marketplace...")
            page.goto(
                MARKETPLACE_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            try:
                page.wait_for_load_state("networkidle", timeout=15000)
            except PlaywrightTimeoutError:
                print("La página sigue cargando; continuamos con la revisión.")

            page.wait_for_timeout(5000)

            current_url = page.url
            print()
            print(f"URL final: {current_url}")

            parsed_url = urlparse(current_url)

            if "facebook.com" not in parsed_url.netloc:
                print("ERROR: Facebook redirigió a un sitio inesperado.")
                return

            if "/marketplace/" not in current_url:
                print("AVISO: La página final no parece ser Marketplace.")
                print("Revisa la ventana del navegador.")
                return

            print("Marketplace abrió correctamente.")

            item_links = page.locator(
                'a[href*="/marketplace/item/"]'
            )

            try:
                item_links.first.wait_for(
                    state="attached",
                    timeout=20000,
                )
            except PlaywrightTimeoutError:
                print("No detectamos anuncios todavía.")
                print("Puede que Facebook requiera revisar la sesión o la página.")

            count = item_links.count()

            print()
            print(f"Anuncios detectados en la página: {count}")

            if count > 0:
                print()
                print("Ejemplos de anuncios detectados:")

                for index in range(min(count, 5)):
                    href = item_links.nth(index).get_attribute("href")
                    print(f"{index + 1}. {href}")

            print()
            print("PRUEBA TERMINADA.")
            print("No se guardaron anuncios en la base de datos.")

            input("Presiona Enter para cerrar el navegador...")

        except Exception as error:
            print()
            print(f"Error durante la prueba: {error}")
            input("Presiona Enter para cerrar el navegador...")

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
