"""
Extracción completa del catálogo de motos Italika.

Paso 1: la API interna que usa la propia página
        (rest/categories/Modelos/children) devuelve todas las categorías con
        sus modelos, precios y ligas.
Paso 2: se visita la ficha de cada modelo para sacar la hoja técnica
        (cilindrada, potencia, peso, suspensión, etc.).

Respeta el robots.txt del sitio: esas rutas no están bloqueadas y se espera
10 segundos entre páginas (Crawl-delay).

Uso:
    pip install requests beautifulsoup4 pandas
    python extraccion_italika_completa.py
Primero corre con LIMITE = 3 (prueba rápida). Cuando todo se vea bien,
cambien LIMITE a None para bajar el catálogo completo.

Genera:
    italika_crudo.csv   todos los campos tal como vienen del sitio
    italika_motos.csv   tabla limpia (números sin unidades, columnas ordenadas)
"""
import json
import re
import time
from datetime import date

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE = "https://www.italika.mx"
URL_CATALOGO = f"{BASE}/rest/categories/Modelos/children"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (proyecto escolar de analisis de datos)",
    "Accept": "application/json, text/html",
}
ESPERA = 10     # segundos entre páginas (Crawl-delay del robots.txt)
LIMITE = 3      # modelos a procesar en la prueba; poner None para todos


# ---------------------------------------------------------------
# Paso 1: catálogo (API interna)
# ---------------------------------------------------------------
def obtener_catalogo() -> pd.DataFrame:
    """Lista de modelos con categoría, precio y liga de su ficha."""
    resp = requests.get(URL_CATALOGO, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    categorias = resp.json()
    filas = []
    for cat in categorias:
        for prod in cat.get("products") or []:
            detalle = prod.get("detailUrl")
            filas.append({
                "id_modelo": prod.get("id"),
                "api_nombre": prod.get("name"),
                "api_categoria": cat.get("name"),
                "api_categoria_codigo": cat.get("code"),
                "api_precio": prod.get("price"),
                "api_precio_lista": prod.get("listPrice"),
                "api_promocion": prod.get("promotionFlag"),
                "api_lanzamiento": prod.get("launchFlag"),
                "api_pago_semanal": prod.get("weeklyPayment"),
                "url_ficha": BASE + detalle if detalle else None,
            })
    df = pd.DataFrame(filas)
    if df.empty:
        raise RuntimeError("La API no devolvió modelos; revisen la respuesta.")
    print(f"Catálogo: {len(df)} modelos en {df['api_categoria'].nunique()} "
          f"categorías")
    print(df["api_categoria"].value_counts().to_string())
    return df.drop_duplicates(subset="id_modelo").reset_index(drop=True)


# ---------------------------------------------------------------
# Paso 2: ficha de cada moto (JSON-LD + JSON embebido en el HTML)
# ---------------------------------------------------------------
def descargar_html(url: str, espera: float = ESPERA,
                   intentos: int = 3) -> BeautifulSoup | None:
    """Descarga una página; si falla la conexión, reintenta (con pausa)."""
    for intento in range(1, intentos + 1):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            time.sleep(espera)
            return BeautifulSoup(resp.text, "html.parser")
        except requests.RequestException as e:
            print(f"  Intento {intento}/{intentos} falló: {type(e).__name__}")
            time.sleep(espera)
    print(f"  No se pudo descargar {url}")
    return None


def extraer_json_ld(soup: BeautifulSoup) -> dict | None:
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            datos = json.loads(script.string or "", strict=False)
        except json.JSONDecodeError:
            continue
        candidatos = datos if isinstance(datos, list) else [datos]
        for d in list(candidatos):
            if isinstance(d, dict) and "@graph" in d:
                candidatos += d["@graph"]
        for d in candidatos:
            if isinstance(d, dict) and "offers" in d:
                return d
    return None


def extraer_json_embebido(soup: BeautifulSoup) -> dict | None:
    textos = []
    for tag in soup.find_all(True):
        for valor in tag.attrs.values():
            if isinstance(valor, str):
                textos.append(valor)
        if tag.name == "script" and tag.get("type") != "application/ld+json":
            if tag.string:
                textos.append(tag.string)
    for texto in textos:
        texto = texto.strip()
        if texto.startswith("{") and '"price"' in texto:
            try:
                return json.loads(texto, strict=False)
            except json.JSONDecodeError:
                continue
    return None


def aplanar(d: dict, prefijo: str = "") -> dict:
    plano = {}
    for clave, valor in d.items():
        if isinstance(valor, dict):
            plano.update(aplanar(valor, f"{prefijo}{clave}_"))
        elif valor is None or isinstance(valor, (str, int, float, bool)):
            plano[f"{prefijo}{clave}"] = valor
    return plano


def extraer_moto(url: str) -> dict | None:
    soup = descargar_html(url)
    if soup is None:
        return None
    ld = extraer_json_ld(soup)
    embebido = extraer_json_embebido(soup)
    if ld is None and embebido is None:
        print(f"  Sin datos de moto en {url}")
        return None
    fila = {"url": url}
    if ld:
        oferta = ld.get("offers", {})
        if isinstance(oferta, list):
            oferta = oferta[0] if oferta else {}
        marca = ld.get("brand", {})
        fila.update({
            "nombre": ld.get("name"),
            "codigo": ld.get("sku") or ld.get("mpn"),
            "categoria": ld.get("category"),
            "marca": marca.get("name") if isinstance(marca, dict) else marca,
            "precio": oferta.get("price"),
            "moneda": oferta.get("priceCurrency"),
            "disponibilidad": oferta.get("availability"),
        })
    if embebido:
        for clave, valor in aplanar(embebido).items():
            fila[f"dato_{clave}"] = valor
    return fila


# ---------------------------------------------------------------
# Limpieza: separar números de sus unidades
# ---------------------------------------------------------------
def numeros(texto) -> list[float]:
    if texto is None:
        return []
    limpio = str(texto).replace(",", "")
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", limpio)]


def numero(texto) -> float | None:
    n = numeros(texto)
    return n[0] if n else None


def numero_y_rpm(texto) -> tuple[float | None, float | None]:
    """'10.7 @ 8500 rpm' -> (10.7, 8500.0)"""
    n = numeros(texto)
    return (n[0] if n else None, n[1] if len(n) > 1 else None)


def limpiar(c: dict) -> dict:
    t = "dato_TechnicalSheet_"
    potencia, potencia_rpm = numero_y_rpm(
        c.get(t + "Engine_MaxPower") or c.get("dato_power"))
    torque, torque_rpm = numero_y_rpm(c.get(t + "Engine_MaxTorque"))
    precio = c.get("precio") or c.get("api_precio")
    lista = c.get("dato_listPrice") or c.get("api_precio_lista")
    descuento = (round((lista - precio) / lista * 100, 1)
                 if precio and lista else None)
    return {
        "id_modelo": c.get("id_modelo"),
        "nombre": c.get("nombre") or c.get("api_nombre"),
        "nombre_comercial": c.get("dato_commercialName"),
        "categoria": c.get("api_categoria"),
        "marca": c.get("marca"),
        "precio": precio,
        "precio_lista": lista,
        "descuento_pct": descuento,
        "pago_semanal": c.get("dato_weeklyPayment") or c.get("api_pago_semanal"),
        "semanas_credito": numero(c.get("dato_weeks")),
        "enganche_pct": numero(c.get("dato_DownPaymentPercentage")),
        "promocion": c.get("api_promocion"),
        "lanzamiento": c.get("api_lanzamiento"),
        "cilindrada_cc": numero(c.get(t + "Engine_Displacement")
                                or c.get("dato_displacement")),
        "potencia": potencia,           # unidad por confirmar en la ficha
        "potencia_rpm": potencia_rpm,
        "torque_nm": torque,
        "torque_rpm": torque_rpm,
        "velocidad_max_kmh": numero(c.get(t + "Engine_MaxSpeed")
                                    or c.get("dato_maxSpeed")),
        "rendimiento_km_l": numero(c.get(t + "Engine_FuelConsumption")
                                   or c.get("dato_fuelEfficiency")),
        "tanque_l": numero(c.get(t + "Engine_FuelCapacity")),
        "autonomia_km": numero(c.get(t + "Engine_TankCapacity")),
        "peso_kg": numero(c.get(t + "Weight")),
        "carga_max_kg": numero(c.get(t + "loadingCapacity")),
        "altura_asiento_mm": numero(c.get(t + "seatHeight")),
        "largo_mm": numero(c.get(t + "totalLength")),
        "ancho_mm": numero(c.get(t + "totalWidth")),
        "alto_mm": numero(c.get(t + "totalHeight")),
        "distancia_ejes_mm": numero(c.get(t + "displacementBetweenAxis")),
        "tipo_motor": c.get(t + "Engine_EngineType"),
        "sistema_arranque": c.get(t + "Engine_StartSystem"),
        "suspension_delantera": c.get(t + "Chassis_FrontSuspension"),
        "suspension_trasera": c.get(t + "Chassis_RearSuspension"),
        "frenos_delanteros": c.get(t + "Chassis_FrontBrakes"),
        "frenos_traseros": c.get(t + "Chassis_RearBrakes"),
        "llanta_delantera": c.get(t + "Chassis_FrontTire"),
        "llanta_trasera": c.get(t + "Chassis_RearTire"),
        "url_ficha": c.get("url_ficha"),
        "fecha_captura": date.today().isoformat(),
    }


def main():
    catalogo = obtener_catalogo()
    time.sleep(ESPERA)
    if LIMITE:
        catalogo = catalogo.head(LIMITE)
    total = len(catalogo)
    crudas = []
    fallidas = []
    for i, fila in enumerate(catalogo.to_dict("records"), start=1):
        print(f"[{i}/{total}] {fila['api_nombre']}")
        try:
            ficha = extraer_moto(fila["url_ficha"])
        except Exception as e:  # un error en una moto no detiene el resto
            print(f"  Error inesperado: {e}")
            ficha = None
        if ficha:
            crudas.append({**fila, **ficha})
        else:
            fallidas.append(fila["api_nombre"])

    if not crudas:
        print("No se pudo extraer ninguna ficha.")
        return
    pd.DataFrame(crudas).to_csv("italika_crudo.csv", index=False,
                                encoding="utf-8-sig")
    limpio = pd.DataFrame([limpiar(c) for c in crudas])
    limpio.to_csv("italika_motos.csv", index=False, encoding="utf-8-sig")
    print(f"\nListo: {len(limpio)} motos guardadas en italika_motos.csv")
    if fallidas:
        print(f"No se pudieron bajar {len(fallidas)} modelos: {fallidas}")
        print("Vuelvan a correr el script para intentarlo otra vez.")
    pd.set_option("display.width", 200)
    pd.set_option("display.max_columns", 12)
    print(limpio[["nombre", "categoria", "precio", "precio_lista",
                  "cilindrada_cc", "peso_kg"]])


if __name__ == "__main__":
    main()
