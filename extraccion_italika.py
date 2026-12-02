"""
Extracción de motos Italika (nombre, precio y características).

Los datos vienen dentro del HTML de la ficha de cada moto, en dos lugares:
  1) Un bloque JSON-LD (<script type="application/ld+json">) con nombre,
     código, marca, precio y moneda.
  2) Un JSON dentro de un atributo HTML con más datos (precio de lista,
     semanas de crédito, suspensión, frenos, etc.).

Uso:
    pip install requests beautifulsoup4 pandas
    python extraccion_italika.py
"""
import json
import time

import pandas as pd
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (proyecto escolar de analisis de datos)"}

# Más adelante aquí irán las ligas de todas las motos
URLS_FICHAS = [
    "https://www.italika.mx/motos/trabajo/ft-125-ts",
]


def descargar_html(url: str, espera: float = 1.5) -> BeautifulSoup | None:
    """Descarga una página y la devuelve como objeto BeautifulSoup."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"Error al descargar {url}: {e}")
        return None
    time.sleep(espera)  # pausa para no saturar el sitio
    return BeautifulSoup(resp.text, "html.parser")


def extraer_json_ld(soup: BeautifulSoup) -> dict | None:
    """Devuelve el bloque JSON-LD que describe la moto (el que trae 'offers')."""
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
    """Busca un JSON que tenga la clave "price" dentro de atributos HTML
    (por ejemplo data-algo="{...}") o de scripts normales."""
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
    """Deja solo valores simples (texto y números); anida con prefijo."""
    plano = {}
    for clave, valor in d.items():
        if isinstance(valor, dict):
            plano.update(aplanar(valor, f"{prefijo}{clave}_"))
        elif valor is None or isinstance(valor, (str, int, float, bool)):
            plano[f"{prefijo}{clave}"] = valor
    return plano


def extraer_moto(url: str) -> dict | None:
    """Extrae los datos de una ficha de moto."""
    soup = descargar_html(url)
    if soup is None:
        return None
    ld = extraer_json_ld(soup)
    embebido = extraer_json_embebido(soup)
    if ld is None and embebido is None:
        print(f"Sin datos de moto en {url} (¿redirigió a otra página?)")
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


if __name__ == "__main__":
    filas = [extraer_moto(u) for u in URLS_FICHAS]
    df = pd.DataFrame([f for f in filas if f])
    pd.set_option("display.max_colwidth", 90)
    pd.set_option("display.max_rows", 200)
    print(df.T)  # una columna por moto, para ver todos los campos
    df.to_csv("italika_prueba.csv", index=False, encoding="utf-8-sig")
