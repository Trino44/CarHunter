
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


MARKETPLACE_URL = (
    "https://www.facebook.com/marketplace/elpaso/search"
    "?query=Vehicles"
    "&category_id=546583916084032"
    "&exact=false"
)

AUTH_FILE = Path("auth_state.json")
MAX_LISTINGS_TO_TEST = 3


def main():
    print("=" * 65)
    print("CARHUNTER - PRUEBA DE EXTRACCION DE ANUNCIOS")
    print("Modo seguro: no guarda datos en la base de datos")
    print("=" * 65)

    if not AUTH_FILE.exists():
        print("ERROR: No se encontró auth_state.json.")
        print("Ejecuta primero: python create_session.py")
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
            print("\nAbriendo resultados de Marketplace...")
            page.goto(
                MARKETPLACE_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            page.wait_for_timeout(5000)

            links = page.locator(
                'a[href*="/marketplace/item/"]'
            )

            try:
                links.first.wait_for(
                    state="attached",
                    timeout=20000,
                )
            except PlaywrightTimeoutError:
                print("No se detectaron enlaces de anuncios.")
                return

            listing_urls = links.evaluate_all(
                """
                elements => [...new Set(
                    elements.map(element => element.href)
                )]
                """
            )

            listing_urls = listing_urls[:MAX_LISTINGS_TO_TEST]

            print(f"Anuncios seleccionados para revisar: {len(listing_urls)}")

            if not listing_urls:
                print("No hay anuncios para probar.")
                return

            for index, listing_url in enumerate(listing_urls, start=1):
                listing_url = urljoin(
                    "https://www.facebook.com",
                    listing_url,
                )

                print("\n" + "=" * 65)
                print(f"ANUNCIO {index}")
                print("=" * 65)
                print(f"URL: {listing_url}")

                detail_page = context.new_page()

                try:
                    detail_page.goto(
                        listing_url,
                        wait_until="domcontentloaded",
                        timeout=60000,
                    )

                    try:
                        detail_page.wait_for_load_state(
                            "networkidle",
                            timeout=12000,
                        )
                    except PlaywrightTimeoutError:
                        pass

                    detail_page.wait_for_timeout(4000)

                    title = ""

                    for selector in [
                        "h1",
                        '[role="main"] h1',
                    ]:
                        heading = detail_page.locator(selector).first

                        if heading.count() > 0:
                            try:
                                title = heading.inner_text(timeout=3000).strip()
                                if title:
                                    break
                            except Exception:
                                pass

                    print(f"\nTítulo detectado: {title or 'No detectado'}")

                    try:
                        body_text = detail_page.locator("body").inner_text(
                            timeout=10000
                        )
                    except Exception as error:
                        print(f"No se pudo leer el contenido: {error}")
                        continue

                    print("\nTexto de la publicación:")
                    print("-" * 65)

                    if body_text.strip():
                        print(body_text[:5000])
                    else:
                        print("Facebook no entregó texto visible.")

                    print("-" * 65)

                except Exception as error:
                    print(f"Error al abrir el anuncio: {error}")

                finally:
                    detail_page.close()

            print("\nPRUEBA TERMINADA.")
            print("No se guardaron anuncios en la base de datos.")

            input("Presiona Enter para cerrar el navegador...")

        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
