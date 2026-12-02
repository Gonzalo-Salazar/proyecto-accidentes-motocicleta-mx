"""
MotoTJ Intel — Web scraping + Dashboard (Streamlit) sobre motociclismo en Tijuana
================================================================================

Fuentes (todas públicas, sin login y sin Selenium):
  1. Google News RSS       -> noticias de choques/accidentes de motos en Tijuana
  2. OpenStreetMap/Overpass -> mecánicos, refaccionarias, agencias y renta de motos
  3. MercadoLibre           -> precios de motos publicadas en Tijuana/Baja California
  4. INEGI ATUS (CSV)       -> estadística oficial de accidentes por año (se sube el CSV)
  5. Grupos/páginas FB/IG   -> registro manual (no se scrapean redes con login)

Instalación:
    pip install streamlit requests beautifulsoup4 pandas plotly lxml

Ejecutar (localhost):
    python moto_tijuana_app.py
    # o bien:
    streamlit run moto_tijuana_app.py --server.address localhost --server.port 8501
    -> abre http://localhost:8501
"""

from __future__ import annotations

import os
import re
import sys
import time
import json
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
import importlib.util

# ----------------------------------------------------------------------------
# Auto-instalador: instala lo que falte en el mismo Python/venv que ejecuta esto
# ----------------------------------------------------------------------------
_REQUERIDOS = {  # módulo -> paquete pip
    "streamlit": "streamlit",
    "requests": "requests",
    "bs4": "beautifulsoup4",
    "pandas": "pandas",
    "plotly": "plotly",
    "lxml": "lxml",
    "mysql.connector": "mysql-connector-python",
}
def _falta(mod):
    try:
        return importlib.util.find_spec(mod) is None
    except ModuleNotFoundError:
        return True


_faltan = [pkg for mod, pkg in _REQUERIDOS.items() if _falta(mod)]
if _faltan:
    print(f"Instalando paquetes que faltan: {', '.join(_faltan)} (solo la primera vez)...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *_faltan])
    importlib.invalidate_caches()

import pandas as pd
import requests
from bs4 import BeautifulSoup

# ----------------------------------------------------------------------------
# Auto-lanzador: si se ejecuta con "python archivo.py", arranca Streamlit solo
# ----------------------------------------------------------------------------
if __name__ == "__main__":
    try:
        from streamlit.runtime import exists as _st_running
        running = _st_running()
    except Exception:
        running = False
    if not running:
        import threading
        import webbrowser
        # headless=true evita la pregunta del email de Streamlit; abrimos el navegador nosotros
        threading.Timer(4, lambda: webbrowser.open("http://localhost:8501")).start()
        subprocess.run([
            sys.executable, "-m", "streamlit", "run", os.path.abspath(__file__),
            "--server.address", "localhost", "--server.port", "8501",
            "--server.headless", "true", "--browser.gatherUsageStats", "false",
        ])
        sys.exit(0)

import streamlit as st
import plotly.express as px

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db_mysql import GestorBD, normalizar, exportar_sql, total_registros
# TERCERA ADICIÓN: ETL hacia el esquema del equipo (esquema.sql -> base seguridad_motos)
import etl_seguridad_motos as etl_sm

# ----------------------------------------------------------------------------
# Configuración general
# ----------------------------------------------------------------------------
st.set_page_config(page_title="MotoTJ Intel", page_icon="🏍️", layout="wide")

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept-Language": "es-MX,es;q=0.9",
}
TIMEOUT = 25
PAUSA = 1.0  # segundos entre peticiones (ser amable con los servidores)

# Caja geográfica aproximada de Tijuana (sur, oeste, norte, este)
TIJUANA_BBOX = (32.39, -117.13, 32.56, -116.82)
TIJUANA_CENTRO = (32.5149, -117.0382)

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_mototj")
os.makedirs(DATA_DIR, exist_ok=True)
GRUPOS_CSV = os.path.join(DATA_DIR, "grupos_redes.csv")

# Palabras clave para clasificar causas ("aprender de los errores de los demás")
CAUSAS = {
    "Exceso de velocidad": ["velocidad", "exceso de velocidad", "a alta velocidad", "derrapó", "derrapa"],
    "Alcohol / drogas": ["ebrio", "alcohol", "estado de ebriedad", "alcoholizado", "aliento alcohólico", "drogas"],
    "Sin casco": ["sin casco", "no portaba casco", "no llevaba casco"],
    "Rebase / zigzag": ["rebasar", "rebase", "zigzag", "entre carriles", "invadió carril", "invadir carril"],
    "No respetar semáforo / alto": ["semáforo", "pasó el alto", "luz roja", "no respetó", "alto total"],
    "Vuelta / cruce de auto": ["dio vuelta", "vuelta prohibida", "le cerró", "cerró el paso", "incorporarse", "cruce"],
    "Choque por alcance": ["por alcance", "alcance", "lo impactó por detrás", "parte trasera"],
    "Condiciones del camino": ["bache", "lluvia", "piso mojado", "aceite", "grava", "neblina", "mal estado"],
    "Nocturno / poca visibilidad": ["madrugada", "noche", "oscuridad", "poca visibilidad", "sin luces"],
    "Peatón involucrado": ["atropelló", "peatón", "atropellado"],
}
CONSEJOS = {
    "Exceso de velocidad": "Respeta límites, sobre todo en bulevares como Agua Caliente, Díaz Ordaz y la 2000.",
    "Alcohol / drogas": "Cero alcohol si vas a manejar: en moto los reflejos lo son todo.",
    "Sin casco": "Usa casco certificado (DOT/ECE) siempre bien abrochado, aunque sea un trayecto corto.",
    "Rebase / zigzag": "Evita circular entre carriles; los autos no esperan verte ahí.",
    "No respetar semáforo / alto": "Frena en amarillo; muchos choques ocurren en cruceros.",
    "Vuelta / cruce de auto": "Asume que el auto no te vio: baja velocidad en cruces e incorporaciones.",
    "Choque por alcance": "Guarda distancia (regla de 3 segundos) y usa luces de freno visibles.",
    "Condiciones del camino": "Con lluvia o baches baja la velocidad y aumenta la distancia de frenado.",
    "Nocturno / poca visibilidad": "Usa ropa reflejante y luces encendidas; de noche eres casi invisible.",
    "Peatón involucrado": "Precaución extra en zonas escolares, mercados y cerca de la garita.",
}

CONSULTAS_NOTICIAS = [
    "accidente motociclista Tijuana",
    "choque motocicleta Tijuana",
    "muere motociclista Tijuana",
    "motociclista lesionado Tijuana",
    "accidente moto Tijuana bulevar",
]


# ----------------------------------------------------------------------------
# Utilidades HTTP
# ----------------------------------------------------------------------------
def http_get(url: str, **kw) -> requests.Response | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kw)
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        st.session_state.setdefault("errores", []).append(f"GET {url[:80]}… → {e}")
        return None


def http_post(url: str, data: dict) -> requests.Response | None:
    try:
        r = requests.post(url, data=data, headers=HEADERS, timeout=30)
        r.raise_for_status()
        return r
    except requests.RequestException as e:
        st.session_state.setdefault("errores", []).append(f"POST {url[:80]}… → {e}")
        return None


# ----------------------------------------------------------------------------
# 1) Noticias de accidentes (Google News RSS)
# ----------------------------------------------------------------------------
def clasificar_causas(texto: str) -> list[str]:
    t = texto.lower()
    return [causa for causa, kws in CAUSAS.items() if any(k in t for k in kws)] or ["Sin causa identificada"]


def detectar_gravedad(texto: str) -> str:
    t = texto.lower()
    if any(k in t for k in ["muere", "murió", "fallece", "falleció", "sin vida", "pierde la vida", "mortal", "muerto"]):
        return "Fatal"
    if any(k in t for k in ["grave", "hospital", "lesionad", "herid", "fractura", "trasladad"]):
        return "Lesionado"
    return "No especificado"


@st.cache_data(ttl=3600, show_spinner=False)
def scrape_noticias(consultas: tuple[str, ...]) -> pd.DataFrame:
    filas = []
    for q in consultas:
        url = ("https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
               + "&hl=es-419&gl=MX&ceid=MX:es-419")
        r = http_get(url)
        if not r:
            continue
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            continue
        for item in root.iter("item"):
            titulo = (item.findtext("title") or "").strip()
            link = item.findtext("link") or ""
            fuente = item.findtext("source") or ""
            desc_html = item.findtext("description") or ""
            desc = BeautifulSoup(desc_html, "lxml").get_text(" ", strip=True)
            try:
                fecha = parsedate_to_datetime(item.findtext("pubDate"))
                fecha = fecha.replace(tzinfo=None)
            except Exception:
                fecha = None
            texto = f"{titulo} {desc}"
            # Filtrar: debe hablar de moto y de Tijuana
            tl = texto.lower()
            if not re.search(r"moto", tl) or "tijuana" not in tl:
                continue
            filas.append({
                "fecha": fecha,
                "titulo": titulo,
                "fuente": fuente,
                "link": link,
                "gravedad": detectar_gravedad(texto),
                "causas": ", ".join(clasificar_causas(texto)),
                "consulta": q,
            })
        time.sleep(PAUSA)

    df = pd.DataFrame(filas)
    if df.empty:
        return df
    # Quitar duplicados (mismo título sin la fuente al final)
    df["titulo_norm"] = df["titulo"].str.replace(r"\s+-\s+[^-]+$", "", regex=True).str.lower().str.strip()
    df = df.drop_duplicates("titulo_norm").drop(columns="titulo_norm")
    df["fecha"] = pd.to_datetime(df["fecha"])
    df["año"] = df["fecha"].dt.year
    df["mes"] = df["fecha"].dt.to_period("M").astype(str)
    return df.sort_values("fecha", ascending=False).reset_index(drop=True)


# ----------------------------------------------------------------------------
# 2) Lugares: mecánicos, refacciones, agencias, renta (OpenStreetMap / Overpass)
# ----------------------------------------------------------------------------
OVERPASS_URLS = [
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def scrape_lugares() -> pd.DataFrame:
    s, w, n, e = TIJUANA_BBOX
    bbox = f"({s},{w},{n},{e})"
    query = f"""
    [out:json][timeout:25];
    (
      nwr["shop"~"^motorcycle(_repair|_parts|_rental)?$"]{bbox};
      nwr["craft"="motorcycle_repair"]{bbox};
      nwr["amenity"="motorcycle_rental"]{bbox};
      nwr["shop"]["name"~"moto",i]{bbox};
    );
    out center tags;
    """
    data = None
    for url in OVERPASS_URLS:
        r = http_post(url, {"data": query})
        if r:
            try:
                data = r.json()
                break
            except json.JSONDecodeError:
                continue
    if not data:
        return pd.DataFrame()

    filas = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None:
            continue
        filas.append({
            "nombre": tags.get("name", "(sin nombre)"),
            "categoria": categorizar_lugar(tags),
            "direccion": " ".join(filter(None, [tags.get("addr:street"), tags.get("addr:housenumber"),
                                                 tags.get("addr:suburb") or tags.get("addr:neighbourhood")])),
            "telefono": tags.get("phone") or tags.get("contact:phone", ""),
            "web": tags.get("website") or tags.get("contact:website", ""),
            "facebook": tags.get("contact:facebook", ""),
            "horario": tags.get("opening_hours", ""),
            "lat": float(lat),
            "lon": float(lon),
            "osm": f"https://www.openstreetmap.org/{el['type']}/{el['id']}",
        })
    df = pd.DataFrame(filas)
    return df.drop_duplicates(["nombre", "lat", "lon"]).reset_index(drop=True) if not df.empty else df


def categorizar_lugar(tags: dict) -> str:
    shop, amenity, craft = tags.get("shop", ""), tags.get("amenity", ""), tags.get("craft", "")
    nombre = tags.get("name", "").lower()
    if "rental" in amenity or "rental" in shop or "renta" in nombre:
        return "Renta de motos"
    if shop == "motorcycle_repair" or craft == "motorcycle_repair" or "taller" in nombre or "mecan" in nombre:
        return "Mecánico / taller"
    if shop == "motorcycle_parts" or "refacc" in nombre or "parts" in nombre:
        return "Refacciones"
    if shop == "motorcycle":
        return "Agencia / venta (y refacciones)"
    return "Otro relacionado"


# ----------------------------------------------------------------------------
# 3) Precios de motos (MercadoLibre: API pública -> respaldo HTML)
# ----------------------------------------------------------------------------
PRECIO_RE = re.compile(r"\$\s?([\d.,]+)")

# Marca -> palabras con las que aparece en los títulos de los anuncios
MARCAS = {
    # Mexicanas / populares en Tijuana
    "Italika": ["italika"], "Vento": ["vento"], "Carabela": ["carabela"], "Dinamo": ["dinamo"],
    "Veloci": ["veloci"], "Islo": ["islo"], "Kurazai": ["kurazai"],
    # Japonesas
    "Honda": ["honda"], "Yamaha": ["yamaha"], "Suzuki": ["suzuki"], "Kawasaki": ["kawasaki"],
    # Europeas
    "BMW": ["bmw"], "KTM": ["ktm"], "Ducati": ["ducati"], "Triumph": ["triumph"],
    "Aprilia": ["aprilia"], "Vespa": ["vespa"], "Piaggio": ["piaggio"], "Moto Guzzi": ["guzzi"],
    "MV Agusta": ["mv agusta", "agusta"], "Husqvarna": ["husqvarna"], "GasGas": ["gasgas", "gas gas"],
    "Beta": [" beta "], "Benelli": ["benelli"], "Royal Enfield": ["royal enfield", "enfield"],
    # Americanas
    "Harley-Davidson": ["harley", "davidson"], "Indian": ["indian"], "Can-Am": ["can-am", "can am", "canam"],
    "Polaris": ["polaris"], "Zero": ["zero motorcycles", "zero sr", "zero fx"],
    # India
    "Bajaj": ["bajaj", "pulsar", "dominar"], "TVS": ["tvs", "apache rtr"], "Hero": ["hero "],
    # China / Taiwán
    "CFMoto": ["cfmoto", "cf moto"], "Kymco": ["kymco"], "SYM": ["sym "], "Keeway": ["keeway"],
    "Zontes": ["zontes"], "Voge": ["voge"], "QJ Motor": ["qj motor", "qjmotor"], "Lifan": ["lifan"],
    "Haojue": ["haojue"], "Loncin": ["loncin"], "Kove": ["kove"], "Segway": ["segway"],
}


def detectar_marca(texto) -> str:
    t = f" {str(texto).lower()} "
    for marca, claves in MARCAS.items():
        if any(k in t for k in claves):
            return marca
    return "Otra"


def _a_numero(txt: str) -> float | None:
    txt = re.sub(r"[^\d]", "", txt or "")
    return float(txt) if txt else None


@st.cache_data(ttl=3 * 3600, show_spinner=False)
def scrape_precios(termino: str, paginas: int = 3) -> pd.DataFrame:
    filas = []

    # --- Intento A: API pública de búsqueda
    for p in range(paginas):
        url = ("https://api.mercadolibre.com/sites/MLM/search?q="
               + urllib.parse.quote(f"{termino} tijuana") + f"&category=MLM1763&offset={p*50}&limit=50")
        r = http_get(url)
        if not r:
            break
        try:
            res = r.json().get("results", [])
        except json.JSONDecodeError:
            break
        for it in res:
            attrs = {a.get("id"): a.get("value_name") for a in it.get("attributes", [])}
            filas.append({
                "titulo": it.get("title"),
                "precio": it.get("price"),
                "moneda": it.get("currency_id"),
                "marca": attrs.get("BRAND"),
                "modelo": attrs.get("MODEL"),
                "año": attrs.get("VEHICLE_YEAR"),
                "km": attrs.get("KILOMETERS"),
                "ubicacion": (it.get("address") or {}).get("city_name"),
                "link": it.get("permalink"),
                "fuente": "MercadoLibre API",
            })
        time.sleep(PAUSA)
        if not res:
            break

    # --- Intento B: HTML del listado (si la API pide token o no regresa nada)
    if not filas:
        slug = urllib.parse.quote(termino.replace(" ", "-"))
        for p in range(paginas):
            desde = "" if p == 0 else f"_Desde_{p*48+1}"
            url = f"https://motos.mercadolibre.com.mx/baja-california/tijuana/{slug}{desde}_NoIndex_True"
            r = http_get(url)
            if not r:
                url = f"https://listado.mercadolibre.com.mx/{slug}-tijuana{desde}"
                r = http_get(url)
            if not r:
                break
            soup = BeautifulSoup(r.text, "lxml")
            tarjetas = soup.select("li.ui-search-layout__item, div.poly-card, div.ui-search-result__wrapper")
            for c in tarjetas:
                a = c.select_one("a.poly-component__title, h2 a, a.ui-search-link, a[href*='mercadolibre']")
                frac = c.select_one("span.andes-money-amount__fraction")
                if not a or not frac:
                    continue
                attrs = [x.get_text(" ", strip=True) for x in
                         c.select("li.poly-attributes_list__item, li.ui-search-card-attributes__attribute")]
                anio = next((x for x in attrs if re.fullmatch(r"(19|20)\d{2}", x)), None)
                km = next((x for x in attrs if "km" in x.lower()), None)
                loc = c.select_one("span.poly-component__location, span.ui-search-item__location")
                filas.append({
                    "titulo": a.get_text(" ", strip=True),
                    "precio": _a_numero(frac.get_text()),
                    "moneda": "MXN",
                    "marca": None, "modelo": None,
                    "año": anio, "km": km,
                    "ubicacion": loc.get_text(" ", strip=True) if loc else "Tijuana",
                    "link": a.get("href", "").split("#")[0],
                    "fuente": "MercadoLibre HTML",
                })
            time.sleep(PAUSA)
            if not tarjetas:
                break

    df = pd.DataFrame(filas)
    if df.empty:
        return df
    df = df.drop_duplicates("link")
    df["precio"] = pd.to_numeric(df["precio"], errors="coerce")
    df = df[df["precio"].between(5_000, 1_500_000)]  # limpiar outliers/anuncios basura
    # Normalizar marca: usar la de la API si se reconoce, si no, detectarla del título
    df["marca"] = [
        detectar_marca(m) if pd.notna(m) and detectar_marca(m) != "Otra" else detectar_marca(t)
        for m, t in zip(df["marca"], df["titulo"])
    ]
    return df.reset_index(drop=True)


def scrape_precios_marcas(marcas: tuple[str, ...], paginas: int) -> pd.DataFrame:
    """Hace una búsqueda por cada marca para que aparezcan muchas más marcas."""
    partes = []
    barra = st.progress(0.0, text="Buscando precios por marca…")
    for i, marca in enumerate(marcas, 1):
        df = scrape_precios(f"moto {marca}", paginas)
        if not df.empty:
            partes.append(df[df["marca"] == marca])  # quedarnos solo con anuncios de esa marca
        barra.progress(i / len(marcas), text=f"Precios: {marca} ({i}/{len(marcas)})")
    barra.empty()
    if not partes:
        return pd.DataFrame()
    return pd.concat(partes).drop_duplicates("link").reset_index(drop=True)


# ----------------------------------------------------------------------------
# 4) INEGI ATUS: accidentes oficiales por año (CSV subido por el usuario)
# ----------------------------------------------------------------------------
def procesar_atus(archivos) -> pd.DataFrame:
    """Lee 1+ CSV de datos abiertos ATUS de INEGI y cuenta accidentes con motocicleta
    en Tijuana (ID_ENTIDAD=2, ID_MUNICIPIO=4) por año."""
    partes = []
    for f in archivos:
        try:
            df = pd.read_csv(f, encoding="latin-1", low_memory=False)
        except Exception:
            f.seek(0)
            df = pd.read_csv(f, encoding="utf-8", low_memory=False)
        df.columns = [c.upper().strip() for c in df.columns]
        req = {"ID_ENTIDAD", "ID_MUNICIPIO", "ANIO", "MOTOCICLETA"}
        if not req.issubset(df.columns):
            st.warning(f"{getattr(f, 'name', 'archivo')}: no tiene columnas {req - set(df.columns)}")
            continue
        df = df[(pd.to_numeric(df["ID_ENTIDAD"], errors="coerce") == 2) &
                (pd.to_numeric(df["ID_MUNICIPIO"], errors="coerce") == 4)]
        df = df[pd.to_numeric(df["MOTOCICLETA"], errors="coerce").fillna(0) > 0]
        muertos = [c for c in df.columns if c.endswith("MUERTO")]
        heridos = [c for c in df.columns if c.endswith("HERIDO")]
        df["MUERTOS"] = df[muertos].apply(pd.to_numeric, errors="coerce").sum(axis=1) if muertos else 0
        df["HERIDOS"] = df[heridos].apply(pd.to_numeric, errors="coerce").sum(axis=1) if heridos else 0
        partes.append(df[["ANIO", "MUERTOS", "HERIDOS"]])
    if not partes:
        return pd.DataFrame()
    todo = pd.concat(partes)
    return (todo.groupby("ANIO")
            .agg(accidentes=("ANIO", "size"), muertos=("MUERTOS", "sum"), heridos=("HERIDOS", "sum"))
            .reset_index().rename(columns={"ANIO": "año"}))


# ----------------------------------------------------------------------------
# 5) Grupos y páginas de Facebook / Instagram (registro manual)
# ----------------------------------------------------------------------------
COLS_GRUPOS = ["nombre", "red", "tipo", "miembros_o_seguidores", "publico", "tema", "link", "notas"]


def cargar_grupos() -> pd.DataFrame:
    if os.path.exists(GRUPOS_CSV):
        return pd.read_csv(GRUPOS_CSV)
    return pd.DataFrame([
        {"nombre": "(ejemplo) Motociclistas de Tijuana", "red": "Facebook", "tipo": "Grupo",
         "miembros_o_seguidores": 0, "publico": True, "tema": "Rodadas / ayuda",
         "link": "https://www.facebook.com/search/groups/?q=motociclistas%20tijuana", "notas": "Edita o borra"},
    ], columns=COLS_GRUPOS)


def links_busqueda(tema: str) -> dict[str, str]:
    q = urllib.parse.quote(tema)
    return {
        "Grupos de Facebook": f"https://www.facebook.com/search/groups/?q={q}",
        "Páginas de Facebook": f"https://www.facebook.com/search/pages/?q={q}",
        "Instagram (hashtag)": f"https://www.instagram.com/explore/tags/{q.replace('%20', '')}/",
        "Google (FB/IG públicos)": f"https://www.google.com/search?q={q}+site%3Afacebook.com+OR+site%3Ainstagram.com",
    }


# ============================================================================
# SEGUNDA ADICIÓN — trabajo del equipo integrado a la app
#   * accidentes_motos_2025.csv  -> generado por limpieza_atus.py (INEGI ATUS 2025,
#     88 mil accidentes con motocicleta de todo México, ya limpios)
#   * catalogo_estados.csv       -> clave y nombre de cada estado
#   * extraccion_italika.py      -> extrae precio y datos de las fichas oficiales de Italika
# ============================================================================
CARPETA = os.path.dirname(os.path.abspath(__file__))
ACC_CSV = os.path.join(CARPETA, "accidentes_motos_2025.csv")
EST_CSV = os.path.join(CARPETA, "catalogo_estados.csv")
ORDEN_DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
MESES = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

try:  # función de extracción del equipo, se usa tal cual
    from extraccion_italika import extraer_moto as extraer_ficha_italika
except Exception:
    extraer_ficha_italika = None


@st.cache_data(show_spinner=False)
def cargar_accidentes_equipo(archivo=None) -> pd.DataFrame:
    """Lee el CSV limpio del equipo (desde la carpeta del proyecto o subido)."""
    fuente = archivo if archivo is not None else (ACC_CSV if os.path.exists(ACC_CSV) else None)
    if fuente is None:
        return pd.DataFrame()
    df = pd.read_csv(fuente, encoding="utf-8-sig", low_memory=False)
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    if os.path.exists(EST_CSV):
        est = pd.read_csv(EST_CSV, encoding="utf-8-sig")
        df = df.merge(est, on="cve_ent", how="left")
    else:
        df["estado"] = df["cve_ent"].astype(str)
    return df


def cargar_estados() -> pd.DataFrame:
    return pd.read_csv(EST_CSV, encoding="utf-8-sig") if os.path.exists(EST_CSV) else pd.DataFrame()


@st.cache_data(ttl=6 * 3600, show_spinner=False)
def scrape_italika(urls: tuple[str, ...]) -> pd.DataFrame:
    """Usa extraer_moto() de extraccion_italika.py con cada liga de ficha."""
    if extraer_ficha_italika is None:
        return pd.DataFrame()
    filas = [extraer_ficha_italika(u) for u in urls]
    df = pd.DataFrame([f for f in filas if f])
    if df.empty:
        return df
    df["precio"] = pd.to_numeric(df.get("precio"), errors="coerce")
    return df
# =================== FIN SEGUNDA ADICIÓN ===================


# ----------------------------------------------------------------------------
# Interfaz
# ----------------------------------------------------------------------------
def descargar(df: pd.DataFrame, nombre: str):
    st.download_button("⬇️ Descargar CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=nombre, mime="text/csv", key=f"dl_{nombre}")


def main():
    st.title("🏍️ MotoTJ Intel")
    st.caption("Accidentes, mecánicos, refacciones, renta y precios de motos en Tijuana — datos públicos de la web")

    with st.sidebar:
        st.header("⚙️ Extracción")
        consultas = st.text_area("Búsquedas de noticias (una por línea)",
                                 "\n".join(CONSULTAS_NOTICIAS), height=140)
        termino_precio = st.text_input("Buscar precios de", "moto")
        paginas = st.slider("Páginas de precios", 1, 5, 2)
        marcas_sel = st.multiselect(
            "Marcas a buscar (una búsqueda por marca)", list(MARCAS.keys()),
            default=["Italika", "Honda", "Yamaha", "Suzuki", "Kawasaki", "Vento", "Bajaj", "KTM",
                     "BMW", "Harley-Davidson", "Ducati", "Triumph", "Royal Enfield", "CFMoto",
                     "Benelli", "Vespa", "Kymco", "Carabela", "TVS", "Husqvarna"])
        paginas_marca = st.slider("Páginas por marca", 1, 3, 1)
        if st.button("🔄 Volver a extraer todo", use_container_width=True):
            st.cache_data.clear()
            st.session_state["errores"] = []
        st.divider()
        st.subheader("📊 Estadística oficial (INEGI)")
        st.caption("Descarga los CSV de **Accidentes de Tránsito Terrestre (ATUS)** desde datos abiertos "
                   "de INEGI y súbelos aquí para ver choques de moto por año en Tijuana.")
        atus_files = st.file_uploader("CSV ATUS", type="csv", accept_multiple_files=True)
        # ---- SEGUNDA ADICIÓN: datos del equipo
        st.divider()
        st.subheader("🇲🇽 Datos del equipo")
        if os.path.exists(ACC_CSV):
            st.caption("✅ Se encontró accidentes_motos_2025.csv en la carpeta del proyecto.")
            acc_subido = None
        else:
            acc_subido = st.file_uploader("Sube accidentes_motos_2025.csv (de limpieza_atus.py)", type="csv")
        urls_italika = st.text_area("Ligas de fichas Italika (una por línea)",
                                    "https://www.italika.mx/motos/trabajo/ft-125-ts", height=90)
        # ---- FIN SEGUNDA ADICIÓN

    st.session_state.setdefault("errores", [])
    lista_consultas = tuple(c.strip() for c in consultas.splitlines() if c.strip())

    with st.spinner("Extrayendo noticias…"):
        df_news = scrape_noticias(lista_consultas)
    with st.spinner("Consultando OpenStreetMap…"):
        df_lug = scrape_lugares()
    with st.spinner("Extrayendo precios…"):
        df_prec = scrape_precios(termino_precio, paginas)
    if marcas_sel:
        df_marcas = scrape_precios_marcas(tuple(marcas_sel), paginas_marca)
        df_prec = (pd.concat([df_prec, df_marcas]).drop_duplicates("link").reset_index(drop=True)
                   if not df_prec.empty else df_marcas)
    df_atus = procesar_atus(atus_files) if atus_files else pd.DataFrame()
    # ---- SEGUNDA ADICIÓN: cargar datos del equipo
    with st.spinner("Cargando accidentes INEGI 2025 del equipo…"):
        df_acc = cargar_accidentes_equipo(acc_subido)
    with st.spinner("Extrayendo fichas de Italika…"):
        df_italika = scrape_italika(tuple(u.strip() for u in urls_italika.splitlines() if u.strip()))
    # ---- FIN SEGUNDA ADICIÓN

    # ---------- KPIs
    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Noticias de choques", len(df_news))
    k2.metric("Fatales (noticias)", int((df_news["gravedad"] == "Fatal").sum()) if not df_news.empty else 0)
    k3.metric("Talleres / refacciones", int(df_lug["categoria"].isin(
        ["Mecánico / taller", "Refacciones", "Agencia / venta (y refacciones)"]).sum()) if not df_lug.empty else 0)
    k4.metric("Renta de motos", int((df_lug["categoria"] == "Renta de motos").sum()) if not df_lug.empty else 0)
    k5.metric("Precio mediano", f"${df_prec['precio'].median():,.0f}" if not df_prec.empty else "—")

    tabs = st.tabs(["🇲🇽 Accidentes México (INEGI 2025)",  # SEGUNDA ADICIÓN
                    "💥 Accidentes Tijuana (noticias)", "🧠 Aprende de errores", "🔧 Mecánicos y refacciones",
                    "🛵 Renta de motos", "💲 Precios",
                    "🏷️ Italika (precios oficiales)",  # SEGUNDA ADICIÓN
                    "👥 Grupos FB / IG", "🗄️ Base de datos", "⚠️ Registro"])

    # ===================== SEGUNDA ADICIÓN: Dashboard nacional INEGI 2025 =====================
    with tabs[0]:
        st.subheader("Accidentes con motocicleta en México — INEGI ATUS 2025")
        if df_acc.empty:
            st.warning("No se encontró accidentes_motos_2025.csv. Ponlo en la misma carpeta que app.py "
                       "o súbelo en la barra lateral.")
        else:
            estados = sorted(df_acc["estado"].dropna().unique())
            c1, c2 = st.columns([3, 1])
            sel_est = c1.multiselect("Estados (vacío = todo México)", estados)
            solo_tj = c2.checkbox("Solo Tijuana", help="Baja California (02), municipio 004")
            d = df_acc
            if solo_tj:
                d = d[(d["cve_ent"] == 2) & (d["cve_mun"] == 4)]
            elif sel_est:
                d = d[d["estado"].isin(sel_est)]

            k1, k2, k3, k4, k5 = st.columns(5)
            k1.metric("Accidentes", f"{len(d):,}")
            k2.metric("Muertos", f"{int(d['total_muertos'].sum()):,}")
            k3.metric("Heridos", f"{int(d['total_heridos'].sum()):,}")
            k4.metric("Accidentes fatales", f"{(d['clase_accidente'] == 'Fatal').mean():.1%}")
            k5.metric("Con aliento alcohólico", f"{(d['aliento'] == 'Sí').mean():.1%}")

            # ¿Dónde?
            if not solo_tj:
                por_est = (d.groupby("estado").agg(accidentes=("id_accidente", "size"),
                                                   muertos=("total_muertos", "sum"))
                           .reset_index().sort_values("accidentes"))
                st.plotly_chart(px.bar(por_est, x="accidentes", y="estado", orientation="h", text_auto=True,
                                       hover_data=["muertos"], height=max(400, 22 * len(por_est)),
                                       title="¿Dónde? Accidentes con motocicleta por estado"),
                                use_container_width=True)
            # ¿Cuándo?
            c1, c2 = st.columns(2)
            por_mes = d.groupby("mes").size().reindex(range(1, 13), fill_value=0).reset_index(name="accidentes")
            por_mes["mes"] = [MESES[m - 1] for m in por_mes["mes"]]
            c1.plotly_chart(px.line(por_mes, x="mes", y="accidentes", markers=True,
                                    title="¿Cuándo? Accidentes por mes"), use_container_width=True)
            calor = (d.groupby(["dia_semana", "hora"]).size().unstack(fill_value=0)
                     .reindex(ORDEN_DIAS).fillna(0))
            c2.plotly_chart(px.imshow(calor, aspect="auto", color_continuous_scale="Reds",
                                      labels=dict(x="Hora", y="Día", color="Accidentes"),
                                      title="Día de la semana × hora"), use_container_width=True)
            # ¿Por qué y con qué consecuencias?
            c1, c2 = st.columns(2)
            tipo = d["tipo_accidente"].value_counts().rename_axis("tipo").reset_index(name="accidentes")
            c1.plotly_chart(px.bar(tipo.sort_values("accidentes"), x="accidentes", y="tipo", orientation="h",
                                   text_auto=True, title="Tipo de accidente"), use_container_width=True)
            clase = d["clase_accidente"].value_counts().rename_axis("clase").reset_index(name="accidentes")
            c2.plotly_chart(px.pie(clase, names="clase", values="accidentes", hole=0.45,
                                   title="Consecuencia (clase de accidente)"), use_container_width=True)
            c1, c2 = st.columns(2)
            causa = d["causa"].value_counts().rename_axis("causa").reset_index(name="accidentes")
            c1.plotly_chart(px.bar(causa, x="causa", y="accidentes", text_auto=True,
                                   title="Causa según INEGI"), use_container_width=True)
            c2.plotly_chart(px.histogram(d.dropna(subset=["edad"]), x="edad", color="sexo", nbins=40,
                                         title="Edad y sexo del conductor"), use_container_width=True)
            descargar(d.drop(columns=["fecha"]), "accidentes_motos_filtrados.csv")
    # =================== FIN SEGUNDA ADICIÓN ===================

    # ---------- Accidentes
    with tabs[1]:
        st.subheader("Choques de motociclistas por año")
        if not df_atus.empty:
            st.markdown("**Fuente oficial: INEGI ATUS (Tijuana)**")
            c1, c2 = st.columns(2)
            c1.plotly_chart(px.bar(df_atus, x="año", y="accidentes", text_auto=True,
                                   title="Accidentes con motocicleta por año"), use_container_width=True)
            c2.plotly_chart(px.line(df_atus, x="año", y=["muertos", "heridos"], markers=True,
                                    title="Víctimas por año"), use_container_width=True)
            descargar(df_atus, "inegi_motos_tijuana.csv")
        else:
            st.info("Sube los CSV de INEGI en la barra lateral para ver la cifra oficial por año. "
                    "Abajo se muestran las noticias encontradas (es una muestra, no el total real).")

        if df_news.empty:
            st.warning("No se encontraron noticias. Revisa la pestaña Registro.")
        else:
            c1, c2 = st.columns(2)
            por_anio = df_news.groupby(["año", "gravedad"]).size().reset_index(name="noticias")
            c1.plotly_chart(px.bar(por_anio, x="año", y="noticias", color="gravedad", text_auto=True,
                                   title="Noticias de choques por año (muestra)"), use_container_width=True)
            por_mes = df_news.groupby("mes").size().reset_index(name="noticias")
            c2.plotly_chart(px.line(por_mes, x="mes", y="noticias", markers=True,
                                    title="Noticias por mes"), use_container_width=True)
            st.dataframe(df_news[["fecha", "titulo", "fuente", "gravedad", "causas", "link"]],
                         use_container_width=True, hide_index=True,
                         column_config={"link": st.column_config.LinkColumn("Nota")})
            descargar(df_news, "noticias_accidentes_moto_tj.csv")

    # ---------- Aprende de errores
    with tabs[2]:
        st.subheader("¿Por qué chocan los motociclistas en Tijuana?")
        if df_news.empty:
            st.info("Sin noticias para analizar todavía.")
        else:
            causas = (df_news["causas"].str.split(", ").explode().value_counts()
                      .rename_axis("causa").reset_index(name="casos"))
            causas_id = causas[causas["causa"] != "Sin causa identificada"]
            st.plotly_chart(px.bar(causas_id, x="casos", y="causa", orientation="h", text_auto=True,
                                   title="Causas mencionadas en las noticias"), use_container_width=True)
            st.markdown("### Lecciones")
            for _, row in causas_id.iterrows():
                with st.expander(f"{row['causa']} — {row['casos']} caso(s)"):
                    st.write("💡 " + CONSEJOS.get(row["causa"], ""))
                    ej = df_news[df_news["causas"].str.contains(re.escape(row["causa"]))].head(5)
                    for _, n in ej.iterrows():
                        st.markdown(f"- [{n['titulo']}]({n['link']})")

    # ---------- Mecánicos y refacciones
    with tabs[3]:
        st.subheader("Mecánicos, refaccionarias y agencias")
        if df_lug.empty:
            st.warning("Overpass no respondió. Intenta de nuevo en unos minutos.")
        else:
            cats = ["Mecánico / taller", "Refacciones", "Agencia / venta (y refacciones)", "Otro relacionado"]
            sel = st.multiselect("Categorías", cats, default=cats)
            sub = df_lug[df_lug["categoria"].isin(sel)]
            fig = px.scatter_mapbox(sub, lat="lat", lon="lon", color="categoria", hover_name="nombre",
                                    hover_data=["direccion", "telefono"], zoom=11, height=500,
                                    center={"lat": TIJUANA_CENTRO[0], "lon": TIJUANA_CENTRO[1]})
            fig.update_layout(mapbox_style="open-street-map", margin=dict(l=0, r=0, t=0, b=0))
            st.plotly_chart(fig, use_container_width=True)
            st.dataframe(sub.drop(columns=["lat", "lon"]), use_container_width=True, hide_index=True,
                         column_config={"osm": st.column_config.LinkColumn("Mapa"),
                                        "web": st.column_config.LinkColumn("Web")})
            descargar(sub, "talleres_refacciones_tj.csv")
            st.caption("Datos de OpenStreetMap: si conoces un taller que no aparece, puedes agregarlo en openstreetmap.org.")

    # ---------- Renta
    with tabs[4]:
        st.subheader("Lugares donde rentan motos")
        renta = df_lug[df_lug["categoria"] == "Renta de motos"] if not df_lug.empty else pd.DataFrame()
        if renta.empty:
            st.info("OpenStreetMap no tiene rentas registradas en Tijuana. Búscalas aquí:")
        else:
            st.map(renta, latitude="lat", longitude="lon")
            st.dataframe(renta.drop(columns=["lat", "lon"]), use_container_width=True, hide_index=True)
        for k, v in links_busqueda("renta de motos tijuana").items():
            st.markdown(f"- [{k}]({v})")
        st.markdown("- [Google Maps: renta de motos en Tijuana](https://www.google.com/maps/search/renta+de+motos+tijuana)")

    # ---------- Precios
    with tabs[5]:
        st.subheader(f"¿Cuánto cuesta una moto en Tijuana? ({termino_precio})")
        if df_prec.empty:
            st.warning("No se pudieron extraer precios (MercadoLibre puede haber cambiado su HTML o pedir token).")
        else:
            marcas_hay = sorted(df_prec["marca"].unique())
            filtro = st.multiselect("Filtrar marcas", marcas_hay, default=marcas_hay)
            df_prec = df_prec[df_prec["marca"].isin(filtro)]
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Marcas", df_prec["marca"].nunique())
            c2.metric("Mínimo", f"${df_prec['precio'].min():,.0f}")
            c3.metric("Mediana", f"${df_prec['precio'].median():,.0f}")
            c4.metric("Máximo", f"${df_prec['precio'].max():,.0f}")

            resumen = (df_prec.groupby("marca")["precio"]
                       .agg(anuncios="size", minimo="min", mediana="median", maximo="max")
                       .reset_index().sort_values("mediana"))
            st.plotly_chart(px.bar(resumen, x="mediana", y="marca", orientation="h", text_auto=",.0f",
                                   hover_data=["anuncios", "minimo", "maximo"],
                                   height=max(400, 28 * len(resumen)),
                                   title="Precio mediano por marca (MXN)"), use_container_width=True)
            c1, c2 = st.columns(2)
            c1.plotly_chart(px.histogram(df_prec, x="precio", nbins=30, title="Distribución de precios (MXN)"),
                            use_container_width=True)
            c2.plotly_chart(px.box(df_prec, x="marca", y="precio", title="Rango de precio por marca"),
                            use_container_width=True)
            st.dataframe(resumen, use_container_width=True, hide_index=True,
                         column_config={c: st.column_config.NumberColumn(format="$%d")
                                        for c in ["minimo", "mediana", "maximo"]})
            st.dataframe(df_prec, use_container_width=True, hide_index=True,
                         column_config={"link": st.column_config.LinkColumn("Anuncio"),
                                        "precio": st.column_config.NumberColumn(format="$%d")})
            descargar(df_prec, "precios_motos_tj.csv")

    # ===================== SEGUNDA ADICIÓN: precios oficiales Italika =====================
    with tabs[6]:
        st.subheader("Precios oficiales de Italika (extraccion_italika.py)")
        if extraer_ficha_italika is None:
            st.warning("No se encontró extraccion_italika.py en la carpeta del proyecto.")
        elif df_italika.empty:
            st.info("No se obtuvieron fichas. Revisa las ligas en la barra lateral o la pestaña Registro.")
        else:
            c1, c2, c3 = st.columns(3)
            c1.metric("Modelos", len(df_italika))
            c2.metric("Más barato", f"${df_italika['precio'].min():,.0f}")
            c3.metric("Más caro", f"${df_italika['precio'].max():,.0f}")
            if df_italika["precio"].notna().any():
                st.plotly_chart(px.bar(df_italika.sort_values("precio"), x="precio", y="nombre", orientation="h",
                                       color="categoria" if "categoria" in df_italika else None,
                                       text_auto=",.0f", title="Precio de lista por modelo (MXN)"),
                                use_container_width=True)
            cols = [c for c in ["nombre", "codigo", "categoria", "precio", "moneda", "disponibilidad", "url"]
                    if c in df_italika]
            st.dataframe(df_italika[cols], use_container_width=True, hide_index=True,
                         column_config={"url": st.column_config.LinkColumn("Ficha")})
            descargar(df_italika, "italika_precios.csv")
    # =================== FIN SEGUNDA ADICIÓN ===================

    # ---------- Grupos FB / IG
    with tabs[7]:
        st.subheader("Grupos y perfiles de motociclistas (Facebook / Instagram)")
        st.info("Facebook e Instagram exigen inicio de sesión y prohíben el scraping automático, así que aquí "
                "registras los datos generales de los grupos públicos que encuentres (nombre, miembros, tema). "
                "La app los guarda y los grafica.")
        tema = st.text_input("Buscar grupos sobre", "motociclistas tijuana")
        cols = st.columns(4)
        for col, (k, v) in zip(cols, links_busqueda(tema).items()):
            col.link_button(k, v, use_container_width=True)

        df_g = st.data_editor(cargar_grupos(), num_rows="dynamic", use_container_width=True, hide_index=True,
                              column_config={
                                  "red": st.column_config.SelectboxColumn(options=["Facebook", "Instagram", "TikTok", "Otro"]),
                                  "tipo": st.column_config.SelectboxColumn(options=["Grupo", "Página", "Perfil", "Hashtag"]),
                                  "publico": st.column_config.CheckboxColumn(),
                                  "link": st.column_config.LinkColumn(),
                                  "miembros_o_seguidores": st.column_config.NumberColumn(min_value=0, step=1),
                              })
        if st.button("💾 Guardar grupos"):
            df_g.to_csv(GRUPOS_CSV, index=False)
            st.success(f"Guardado en {GRUPOS_CSV}")
        if not df_g.empty and df_g["miembros_o_seguidores"].fillna(0).sum() > 0:
            st.plotly_chart(px.bar(df_g.sort_values("miembros_o_seguidores"), x="miembros_o_seguidores",
                                   y="nombre", color="red", orientation="h", title="Tamaño de comunidades"),
                            use_container_width=True)

    # ---------- Base de datos (MySQL)
    with tabs[8]:
        st.subheader("Base de datos normalizada (MySQL)")
        tablas = normalizar(df_news, df_lug, df_prec, df_atus, cargar_grupos(), CONSEJOS,
                            df_acc=(df_acc.drop(columns=["estado"], errors="ignore")
                                    .assign(fecha=lambda x: x["fecha"].dt.date)
                                    if not df_acc.empty else None),       # SEGUNDA ADICIÓN
                            df_estados=cargar_estados(),                   # SEGUNDA ADICIÓN
                            df_italika=df_italika)                         # SEGUNDA ADICIÓN
        total = total_registros(tablas)
        c1, c2 = st.columns(2)
        c1.metric("Registros totales", total)
        c2.metric("Meta del proyecto", "300", delta=total - 300)
        conteo = pd.DataFrame({"tabla": list(tablas), "registros": [len(d) for d in tablas.values()]})
        st.plotly_chart(px.bar(conteo, x="registros", y="tabla", orientation="h", text_auto=True,
                               title="Registros por tabla"), use_container_width=True)
        ver = st.selectbox("Ver tabla", list(tablas))
        if ver:
            st.dataframe(tablas[ver], use_container_width=True, hide_index=True)

        st.markdown("#### 1) Exportar archivo .sql (CREATE TABLE + INSERTs)")
        ruta_sql = os.path.join(os.path.dirname(os.path.abspath(__file__)), "moto_tijuana.sql")
        if st.button("📄 Generar moto_tijuana.sql"):
            exportar_sql(tablas, ruta_sql)
            st.success(f"Generado: {ruta_sql}")
        if os.path.exists(ruta_sql):
            with open(ruta_sql, "rb") as f:
                st.download_button("⬇️ Descargar moto_tijuana.sql", f, file_name="moto_tijuana.sql")

        st.markdown("#### 2) Guardar en MySQL")
        c1, c2, c3, c4 = st.columns(4)
        host = c1.text_input("Host", "localhost")
        puerto = c2.number_input("Puerto", value=3306, step=1)
        usuario = c3.text_input("Usuario", "root")
        password = c4.text_input("Contraseña", type="password")
        if st.button("🗄️ Guardar todo en MySQL"):
            try:
                gestor = GestorBD(host, usuario, password, puerto).conectar()
                res = gestor.guardar_todo(tablas)
                st.success("Guardado en la base de datos moto_tijuana ✅")
                st.dataframe(pd.DataFrame({"tabla": list(res), "insertados": list(res.values())}),
                             hide_index=True)
                st.markdown("**Prueba de consulta (JOIN):** noticias por gravedad")
                st.dataframe(gestor.consultar(
                    "SELECT g.nombre AS gravedad, COUNT(*) AS noticias FROM noticia n "
                    "JOIN gravedad g ON n.id_gravedad = g.id_gravedad GROUP BY g.nombre"), hide_index=True)
                gestor.cerrar()
            except Exception as e:
                st.error(f"No se pudo conectar/guardar en MySQL: {e}")

        # ===================== TERCERA ADICIÓN: esquema del equipo (esquema.sql) =====================
        st.divider()
        st.markdown("#### 3) Esquema del equipo: `esquema.sql` → base `seguridad_motos`")
        ruta_esq = os.path.join(CARPETA, "esquema.sql")
        esq_subido = None if os.path.exists(ruta_esq) else st.file_uploader("Sube esquema.sql", type="sql")
        texto_esq = (open(ruta_esq, encoding="utf-8").read() if os.path.exists(ruta_esq)
                     else (esq_subido.getvalue().decode("utf-8") if esq_subido else ""))
        if not texto_esq:
            st.info("Pon esquema.sql en la carpeta del proyecto o súbelo aquí.")
        else:
            # a) Revisar el .sql
            rev = etl_sm.revisar_esquema(texto_esq)
            c1, c2, c3 = st.columns(3)
            c1.metric("Base de datos", rev["base_datos"] or "—")
            c2.metric("Tablas", len(rev["tablas"]))
            c3.metric("Vistas", len(rev["vistas"]))
            with st.expander("🔍 Revisión del esquema (tablas, llaves y catálogos)", expanded=False):
                st.dataframe(rev["tablas"], use_container_width=True, hide_index=True)
                st.caption("Vistas: " + ", ".join(rev["vistas"]))

            # b) Transformar los datos al esquema
            tablas_sm = etl_sm.transformar(df_acc.drop(columns=["estado"], errors="ignore")
                                           if not df_acc.empty else None, df_italika)
            conteo_sm = pd.DataFrame({"tabla": [k for k in tablas_sm if not k.startswith("_")],
                                      "registros": [len(v) for k, v in tablas_sm.items() if not k.startswith("_")]})
            c1, c2 = st.columns([1, 2])
            c1.metric("Registros a cargar", f"{etl_sm.total(tablas_sm):,}")
            if "_descartados" in tablas_sm and int(tablas_sm["_descartados"].iloc[0, 0]) > 0:
                c1.warning(f"{int(tablas_sm['_descartados'].iloc[0, 0])} accidentes con valores fuera de catálogo "
                           "se omitieron.")
            c2.dataframe(conteo_sm, use_container_width=True, hide_index=True)

            # c) Exportar seguridad_motos.sql (esquema + INSERTs)
            ruta_sm = os.path.join(CARPETA, "seguridad_motos.sql")
            if st.button("📄 Generar seguridad_motos.sql (esquema + datos)"):
                etl_sm.exportar_sql(texto_esq, tablas_sm, ruta_sm)
                st.success(f"Generado: {ruta_sm}")
            if os.path.exists(ruta_sm):
                with open(ruta_sm, "rb") as f:
                    st.download_button("⬇️ Descargar seguridad_motos.sql", f, file_name="seguridad_motos.sql",
                                       key="dl_sm")

            # d) Cargar en MySQL y revisar con las vistas del esquema
            if st.button("🗄️ Crear seguridad_motos en MySQL y cargar datos"):
                try:
                    car = etl_sm.CargadorSeguridadMotos(host, usuario, password, puerto).conectar()
                    with st.spinner("Ejecutando esquema.sql y cargando datos…"):
                        car.ejecutar_esquema(texto_esq)
                        res = car.cargar(tablas_sm)
                    st.success("Base seguridad_motos creada y cargada ✅")
                    st.dataframe(pd.DataFrame({"tabla": list(res), "insertados": list(res.values())}),
                                 hide_index=True)
                    st.markdown("**Revisión con la vista `v_accidentes`:** accidentes y víctimas por estado")
                    st.dataframe(car.consultar(
                        "SELECT estado, COUNT(*) AS accidentes, SUM(total_muertos) AS muertos, "
                        "SUM(total_heridos) AS heridos FROM v_accidentes GROUP BY estado "
                        "ORDER BY accidentes DESC LIMIT 10"), hide_index=True)
                    st.markdown("**Revisión con la vista `v_motos_actual`:**")
                    st.dataframe(car.consultar("SELECT * FROM v_motos_actual"), hide_index=True)
                    car.cerrar()
                except Exception as e:
                    st.error(f"No se pudo crear/cargar seguridad_motos: {e}")
        # =================== FIN TERCERA ADICIÓN ===================

    # ---------- Registro
    with tabs[9]:
        st.subheader("Errores de extracción")
        errs = st.session_state.get("errores", [])
        st.write("Sin errores 🎉" if not errs else "")
        for e in errs:
            st.code(e)
        st.caption(f"Última carga: {datetime.now():%Y-%m-%d %H:%M}")


main()
