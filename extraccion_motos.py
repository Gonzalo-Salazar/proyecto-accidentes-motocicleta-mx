"""
Extracción de datos para el proyecto de motociclistas.
Librerías: requests, beautifulsoup4, pandas, numpy.

IMPORTANTE: los selectores CSS de SELECTORES son EJEMPLOS. Abran la página
elegida en el navegador (clic derecho > Inspeccionar) y ajústenlos a su HTML.
Revisen también el robots.txt y los términos de uso del sitio.
"""
import re
import time

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

HEADERS = {"User-Agent": "Mozilla/5.0 (proyecto escolar de analisis de datos)"}

# ---------------------------------------------------------------
# 1. PRECIOS DE MOTOS (web scraping)
# ---------------------------------------------------------------
SELECTORES = {                      # <-- AJUSTAR a la página real
    "tarjeta": "div.producto",      # contenedor de cada moto
    "modelo": "h2.titulo",
    "precio": "span.precio",
    "link": "a",
}


def descargar_html(url: str, espera: float = 1.5) -> BeautifulSoup | None:
    """Descarga una página y la devuelve como objeto BeautifulSoup."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"Error al descargar {url}: {e}")
        return None
    time.sleep(espera)              # pausa para no saturar el sitio
    return BeautifulSoup(resp.text, "html.parser")


def limpiar_precio(texto: str) -> float:
    """'$ 45,990.00' -> 45990.0"""
    limpio = re.sub(r"[^\d.]", "", texto.replace(",", ""))
    return float(limpio) if limpio else np.nan


def extraer_motos(url: str, marca: str) -> list[dict]:
    """Extrae modelo, precio y link de una página de listado."""
    soup = descargar_html(url)
    if soup is None:
        return []
    motos = []
    for tarjeta in soup.select(SELECTORES["tarjeta"]):
        modelo = tarjeta.select_one(SELECTORES["modelo"])
        precio = tarjeta.select_one(SELECTORES["precio"])
        link = tarjeta.select_one(SELECTORES["link"])
        if not (modelo and precio):
            continue
        motos.append({
            "marca": marca,
            "modelo": modelo.get_text(strip=True),
            "precio": limpiar_precio(precio.get_text()),
            "url": link["href"] if link and link.has_attr("href") else None,
        })
    return motos


def extraer_varias_paginas(urls_por_marca: dict[str, list[str]]) -> pd.DataFrame:
    """urls_por_marca = {'Italika': [url1, url2], 'Honda': [url3]}"""
    filas = []
    for marca, urls in urls_por_marca.items():
        for url in urls:
            filas.extend(extraer_motos(url, marca))
    df = pd.DataFrame(filas).drop_duplicates()
    return df.dropna(subset=["precio"]).reset_index(drop=True)


# ---------------------------------------------------------------
# 2. ACCIDENTES (CSV de INEGI cargado con pandas)
# ---------------------------------------------------------------
def cargar_accidentes(ruta_csv: str) -> pd.DataFrame:
    """Carga el CSV de accidentes y deja solo los que involucran motocicleta.
    Revisen el diccionario de datos del INEGI para los nombres reales de
    columnas (por ejemplo, la que indica los vehículos involucrados)."""
    # El archivo está en UTF-8 (Excel lo mostraba mal por abrirlo como ANSI)
    df = pd.read_csv(ruta_csv, encoding="utf-8", low_memory=False)
    df.columns = df.columns.str.strip().str.lower()
    # Excel mostraba el nombre cortado ("MOTOCICLET"), así que se busca por prefijo
    col_moto = next(c for c in df.columns if c.startswith("motociclet"))
    df = df[df[col_moto] > 0].reset_index(drop=True)
    print(f"Accidentes con motocicleta: {len(df)}")
    return df


if __name__ == "__main__":
    # Ejemplo de uso: reemplacen las URLs por las que elijan
    urls = {"EjemploMarca": ["https://ejemplo.com/motos?page=1"]}
    motos = extraer_varias_paginas(urls)
    print(motos.head(), f"\nTotal: {len(motos)} registros")
    motos.to_csv("motos_crudo.csv", index=False)
