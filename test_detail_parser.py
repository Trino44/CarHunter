"""
test_detail_parser.py - Prueba OFFLINE del parser de la pagina de detalle
y de las alertas. Usa el texto real de 3 anuncios de El Paso
(nombres de vendedores, telefonos, direcciones y VIN reemplazados).
No abre navegador ni toca la base de datos.
"""

from detail_parser import parse_detail_text
from alerts import compute_alerts

FIXTURES = ['\xa0\nMarketplace\nEditar configuración de Marketplace\nExplorar todo\nNotificaciones\nBandeja de entrada\nEstado de Marketplace\nCompra\nVenta\nCrear publicación\nUbicación\nEl Paso\nGrupos de compraventa\n2016 Ford explorer\n$3,800\nPublicado hace 2 días en Canutillo, TX\nEnviar mensaje\nInformación sobre este vehículo\n144,000 millas\nTransmisión automática\nColor del exterior: Black · Color del interior: Black\nTipo de combustible: Gasolina\nEstado: Malo\nTítulo limpio\n\nEste vehículo no tiene ningún daño ni problema importante.\n\nDescripción del vendedor\n2016 Ford Explorer XLT FWD dr **** Water pump needs replacement —****** will not turn on ****\n***** Requiere remplazo de bomba de agua ***** No enciende **\n***As IT IS ***\nPlease contact me for any questions about this vehicle:\nMotor 3.5 V-6 **** Water Pump Issue *****  *** Problemas con la bomba de agua ***\n$3,800 USD *OBO*\nFord Explorer XLT FWD dr\nMake / Year : Ford 2016\nModel : Explorer\nMileage : 143k MI\nExterior color : Black \nInterior color : Black Leather 3rd row\nClean Title\nVIN #  XXXXXXXXXXXXXXXXX\nMotor 3.5 V-6 **** Water Pump Issue *****\nReverse camera, XM Radio, GPS\n Ver más\nCanutillo, TX · La ubicación es aproximada\nInformación del vendedor\nDetalles del vendedor\nVendedor Uno\n(6)\nSe unió a Facebook en 2008\nPublicidad\ninDrive\nConfía en conductores 100% verificados\nEnvía un mensaje al vendedor\nEnviar\nSugerencias de hoy\nEl Paso · 40 mi\n$15,900\n2019 Kia sorento SX Sport Utility 4D\nEl Paso, TX\n$4,000\n2020 Buick enclave Avenir Sport Utility 4D\nEl Paso, TX', '\xa0\nMarketplace\nEditar configuración de Marketplace\nExplorar todo\nNotificaciones\nBandeja de entrada\nEstado de Marketplace\nCompra\nVenta\nCrear publicación\nUbicación\nEl Paso\nGrupos de compraventa\n2019 Ford f150 king ranch\n$18,990\nPublicado hace un día en El Paso, TX\nEnviar mensaje\nInformación sobre este vehículo\n110,300 millas\nTransmisión automática\nColor del exterior: Black · Color del interior: Tan\nTipo de combustible: Gasolina\nEstado: Muy bueno\nDescripción del vendedor\n2019 Ford F-150 King Ranch 4x4 – $18,990\n✅ 5.0L Coyote V8 Engine\n✅ 4x4 with 10-Speed Automatic\n✅ 110,000 Miles\n✅ King Ranch Saddle Tan Leather Interior\n✅ Heated & Ventilated Front Seats\n✅ Touchscreen with Apple CarPlay & Android Auto\n✅ Backup Camera & Bluetooth\n✅ Push-Button Start\n✅ Power Front Seats\n✅ Premium Alloy Wheels\n✅ Cold A/C\n✅ Texas Rebuilt Title.\n🔧 Mechanic and Third-Party Inspections Welcome\n💳 Fast Approvals\n📍 Dealer Ejemplo LLC\n0000 Calle Ejemplo, El Paso, TX\n📞 Call or Text: [hidden information]\n🌐 dealer-ejemplo.com\nFeel free to message us with any questions or to schedule a test drive!\n Ver más\nEl Paso, TX · La ubicación es aproximada\nInformación del vendedor\nDetalles del vendedor\nVendedor Dos\n(7)\nCalificación alta en Marketplace\nSe unió a Facebook en 2010\nPublicidad\ninDrive\nConfía en conductores 100% verificados\nEnvía un mensaje al vendedor\nEnviar\nSugerencias de hoy\nEl Paso · 40 mi\n$6,500\n2009 Jeep wrangler Unlimited Sahara Sport Utility 4D\nEl Paso, TX\n$15,900\n2019 Kia sorento SX Sport Utility 4D\nEl Paso, TX', '\xa0\nMarketplace\nEditar configuración de Marketplace\nExplorar todo\nNotificaciones\nBandeja de entrada\nEstado de Marketplace\nCompra\nVenta\nCrear publicación\nUbicación\nEl Paso\nGrupos de compraventa\n2019 GMC terrain SLT Sport Utility 4D\n$11,490\nPublicado hace 2 días en El Paso, TX\nEnviar mensaje\nInformación sobre este vehículo\n175,000 millas\nTransmisión automática\nColor del exterior: Silver · Color del interior: Black\nCalificación general de seguridad de la NHTSA: 5/5\nTipo de combustible: Gasolina\n26.0 MPG en ciudad · 30.0 MPG en carretera · 28.0 MPG combinado\n2 propietarios\nTítulo limpio\n\nEste vehículo no tiene ningún daño ni problema importante.\n\nDescripción del vendedor\n🚘2019 GMC Terrain SLT🚘\n       Financing Available!\nBeautiful SUV, spacious interior, comfortable ride, and perfect for everyday driving or family trips. \nCome check it out in person and take it for a test drive. Feel free to message me for more details or to set up a time!\n                 📍0000 Calle Ejemplo\n                            El Paso, TX 79932\n                            ¡Se habla español!\n                               (000)000-0000\n Ver más\nEl Paso, TX · La ubicación es aproximada\nInformación del vendedor\nDetalles del vendedor\nVendedor Tres\nSe unió a Facebook en 2015\nPublicidad\ninDrive\nConfía en conductores 100% verificados\nEnvía un mensaje al vendedor\nEnviar\nSugerencias de hoy\nEl Paso · 40 mi\n$6,500\n2009 Jeep wrangler Unlimited Sahara Sport Utility 4D\nEl Paso, TX\n$15,900\n2019 Kia sorento SX Sport Utility 4D\nEl Paso, TX\n$5,500\n2015 Nissan altima REBUILT TITLE no arranca\nEl Paso, TX']

EXPECTED = [
    {
        "mileage": 144000, "transmission": "automatic", "fuel_type": "gasoline",
        "condition": "poor", "title_status": "clean", "owners": None,
        "no_damage_declared": True, "posted_days_ago": 2,
    },
    {
        "mileage": 110300, "transmission": "automatic", "fuel_type": "gasoline",
        "condition": "very good", "title_status": "rebuilt", "owners": None,
        "no_damage_declared": False, "posted_days_ago": 1,
    },
    {
        "mileage": 175000, "transmission": "automatic", "fuel_type": "gasoline",
        "condition": None, "title_status": "clean", "owners": 2,
        "no_damage_declared": True, "posted_days_ago": 2,
    },
]

# (titulo, precio, ano) de cada anuncio y alertas esperadas (codes)
LISTINGS = [
    ("2016 Ford explorer", 3800, 2016, {"mechanical"}),
    ("2019 Ford f150 king ranch", 18990, 2019, {"title", "financing"}),
    ("2019 GMC terrain SLT Sport Utility 4D", 11490, 2019, {"financing"}),
]


def check(label, ok, detail=""):
    print(f"[{'OK' if ok else 'FALLO'}] {label}" + (f"  -> {detail}" if not ok else ""))
    return 0 if ok else 1


def main():
    failures = 0
    total = 0

    for number, (text, expected, (title, price, year, alert_codes)) in enumerate(
        zip(FIXTURES, EXPECTED, LISTINGS), start=1
    ):
        print(f"\n=== Anuncio {number}: {title} ===")
        result = parse_detail_text(text)

        for key, value in expected.items():
            total += 1
            failures += check(f"{key} = {value!r}", result.get(key) == value, repr(result.get(key)))

        total += 1
        failures += check(
            "descripcion encontrada",
            bool(result["description"]) and len(result["description"]) > 100,
        )

        detail_text = result["detail_text"] or ""
        total += 1
        failures += check(
            "detail_text sin datos del vendedor ni sugerencias",
            "Vendedor" not in detail_text and "Sugerencias de hoy" not in detail_text
            and "Nintendo" not in detail_text,
        )

        listing = dict(result, title=title, price=price, year=year)
        codes = {alert["code"] for alert in compute_alerts(listing, current_year=2026)}
        total += 1
        failures += check(f"alertas = {sorted(alert_codes)}", codes == alert_codes, sorted(codes))

    print(f"\nResultado: {total - failures}/{total} OK")


if __name__ == "__main__":
    main()
