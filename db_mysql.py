"""
db_mysql.py — Capa de base de datos (MySQL) del proyecto de accidentes de motocicleta.

- Crea la base de datos normalizada (3FN) `moto_tijuana`.
- Clase GestorBD: guarda noticias, causas, lugares, anuncios de motos, estadística INEGI y grupos.
- exportar_sql(): genera `moto_tijuana.sql` con CREATE TABLE + INSERTs (funciona aunque no tengas MySQL).

Librería: mysql-connector-python  ->  pip install mysql-connector-python
"""

from __future__ import annotations

import os
from datetime import datetime, date

import pandas as pd

NOMBRE_BD = "moto_tijuana"

# ----------------------------------------------------------------------------
# Esquema normalizado (3FN)
# ----------------------------------------------------------------------------
TABLAS = [
    """CREATE TABLE IF NOT EXISTS fuente (
        id_fuente INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(150) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS gravedad (
        id_gravedad INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(30) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS causa (
        id_causa INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(60) NOT NULL UNIQUE,
        consejo VARCHAR(255)
    )""",
    """CREATE TABLE IF NOT EXISTS noticia (
        id_noticia INT AUTO_INCREMENT PRIMARY KEY,
        titulo VARCHAR(400) NOT NULL,
        fecha DATETIME,
        link VARCHAR(700) NOT NULL,
        id_fuente INT,
        id_gravedad INT,
        UNIQUE KEY uq_noticia_titulo (titulo(255)),
        FOREIGN KEY (id_fuente) REFERENCES fuente(id_fuente),
        FOREIGN KEY (id_gravedad) REFERENCES gravedad(id_gravedad)
    )""",
    """CREATE TABLE IF NOT EXISTS noticia_causa (
        id_noticia INT NOT NULL,
        id_causa INT NOT NULL,
        PRIMARY KEY (id_noticia, id_causa),
        FOREIGN KEY (id_noticia) REFERENCES noticia(id_noticia) ON DELETE CASCADE,
        FOREIGN KEY (id_causa) REFERENCES causa(id_causa)
    )""",
    """CREATE TABLE IF NOT EXISTS categoria_lugar (
        id_categoria INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(60) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS lugar (
        id_lugar INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(200) NOT NULL,
        direccion VARCHAR(255),
        telefono VARCHAR(60),
        web VARCHAR(300),
        horario VARCHAR(150),
        latitud DECIMAL(9,6) NOT NULL,
        longitud DECIMAL(9,6) NOT NULL,
        url_osm VARCHAR(200),
        id_categoria INT,
        UNIQUE KEY uq_lugar (nombre(150), latitud, longitud),
        FOREIGN KEY (id_categoria) REFERENCES categoria_lugar(id_categoria)
    )""",
    """CREATE TABLE IF NOT EXISTS marca (
        id_marca INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(60) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS anuncio_moto (
        id_anuncio INT AUTO_INCREMENT PRIMARY KEY,
        titulo VARCHAR(300) NOT NULL,
        precio DECIMAL(12,2) NOT NULL,
        moneda CHAR(3) DEFAULT 'MXN',
        anio_modelo SMALLINT,
        kilometraje VARCHAR(40),
        ubicacion VARCHAR(150),
        link VARCHAR(700) NOT NULL,
        fecha_extraccion DATE,
        id_marca INT,
        UNIQUE KEY uq_anuncio_link (link(255)),
        FOREIGN KEY (id_marca) REFERENCES marca(id_marca)
    )""",
    """CREATE TABLE IF NOT EXISTS accidente_anual (
        anio SMALLINT PRIMARY KEY,
        accidentes INT NOT NULL,
        muertos INT DEFAULT 0,
        heridos INT DEFAULT 0
    )""",
    # ===================== SEGUNDA ADICIÓN (trabajo del equipo) =====================
    # Tablas para el CSV limpio de INEGI ATUS 2025 (limpieza_atus.py) y para las
    # fichas oficiales de Italika (extraccion_italika.py).
    """CREATE TABLE IF NOT EXISTS estado (
        cve_ent TINYINT PRIMARY KEY,
        nombre VARCHAR(60) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS tipo_accidente (
        id_tipo INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(80) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS causa_inegi (
        id_causa_inegi INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(60) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS accidente_inegi (
        id_accidente INT PRIMARY KEY,
        fecha DATE NOT NULL,
        dia_semana VARCHAR(12),
        hora TINYINT,
        minuto TINYINT,
        cve_ent TINYINT NOT NULL,
        cve_mun SMALLINT NOT NULL,
        zona VARCHAR(12),
        ubicacion VARCHAR(80),
        id_tipo INT,
        id_causa_inegi INT,
        superficie VARCHAR(20),
        clase_accidente VARCHAR(15),
        sexo VARCHAR(10),
        edad TINYINT,
        aliento VARCHAR(10),
        motocicletas TINYINT,
        total_muertos TINYINT DEFAULT 0,
        total_heridos TINYINT DEFAULT 0,
        FOREIGN KEY (cve_ent) REFERENCES estado(cve_ent),
        FOREIGN KEY (id_tipo) REFERENCES tipo_accidente(id_tipo),
        FOREIGN KEY (id_causa_inegi) REFERENCES causa_inegi(id_causa_inegi)
    )""",
    """CREATE TABLE IF NOT EXISTS modelo_oficial (
        id_modelo INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(200),
        codigo VARCHAR(60),
        categoria VARCHAR(100),
        precio DECIMAL(12,2),
        moneda CHAR(3),
        disponibilidad VARCHAR(100),
        url VARCHAR(500) NOT NULL,
        id_marca INT,
        FOREIGN KEY (id_marca) REFERENCES marca(id_marca)
    )""",
    # =================== FIN SEGUNDA ADICIÓN ===================
    """CREATE TABLE IF NOT EXISTS red_social (
        id_red INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(30) NOT NULL UNIQUE
    )""",
    """CREATE TABLE IF NOT EXISTS grupo (
        id_grupo INT AUTO_INCREMENT PRIMARY KEY,
        nombre VARCHAR(200) NOT NULL,
        tipo VARCHAR(30),
        miembros INT DEFAULT 0,
        publico BOOLEAN DEFAULT TRUE,
        tema VARCHAR(150),
        link VARCHAR(500),
        notas VARCHAR(300),
        id_red INT,
        FOREIGN KEY (id_red) REFERENCES red_social(id_red)
    )""",
]


# ----------------------------------------------------------------------------
# Utilidades
# ----------------------------------------------------------------------------
def _limpio(v):
    """Convierte NaN/NaT a None y tipos de pandas a tipos de Python."""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.to_pydatetime()
    if hasattr(v, "item"):
        return v.item()
    return v


def _entero(v):
    v = _limpio(v)
    try:
        return int(float(str(v).replace(",", ""))) if v is not None else None
    except ValueError:
        return None


def _sql_valor(v) -> str:
    v = _limpio(v)
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, (datetime, date)):
        return f"'{v:%Y-%m-%d %H:%M:%S}'" if isinstance(v, datetime) else f"'{v:%Y-%m-%d}'"
    s = str(v).replace("\\", "\\\\").replace("'", "''").replace("\n", " ")
    return f"'{s}'"


# ----------------------------------------------------------------------------
# Transformación: DataFrames crudos -> tablas normalizadas
# ----------------------------------------------------------------------------
def normalizar(df_news: pd.DataFrame, df_lug: pd.DataFrame, df_prec: pd.DataFrame,
               df_atus: pd.DataFrame | None = None, df_grupos: pd.DataFrame | None = None,
               consejos: dict | None = None,
               df_acc: pd.DataFrame | None = None, df_estados: pd.DataFrame | None = None,
               df_italika: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    """Devuelve un DataFrame por tabla, con llaves primarias y foráneas ya asignadas."""
    consejos = consejos or {}
    t: dict[str, pd.DataFrame] = {}

    def catalogo(valores, col="nombre", id_col="id"):
        vals = sorted({str(v).strip() for v in valores if pd.notna(v) and str(v).strip()})
        return pd.DataFrame({id_col: range(1, len(vals) + 1), col: vals})

    # --- Noticias
    news = df_news.copy() if df_news is not None else pd.DataFrame()
    if not news.empty:
        news["fuente"] = news["fuente"].fillna("Desconocida").replace("", "Desconocida")
        t["fuente"] = catalogo(news["fuente"], id_col="id_fuente")
        t["gravedad"] = catalogo(news["gravedad"], id_col="id_gravedad")
        causas = news["causas"].str.split(", ").explode()
        t["causa"] = catalogo(causas, id_col="id_causa")
        t["causa"]["consejo"] = t["causa"]["nombre"].map(consejos)

        news = news.reset_index(drop=True)
        news["id_noticia"] = range(1, len(news) + 1)
        news = news.merge(t["fuente"].rename(columns={"nombre": "fuente"}), on="fuente", how="left")
        news = news.merge(t["gravedad"].rename(columns={"nombre": "gravedad"}), on="gravedad", how="left")
        t["noticia"] = news[["id_noticia", "titulo", "fecha", "link", "id_fuente", "id_gravedad"]]

        nc = news[["id_noticia", "causas"]].assign(causa=news["causas"].str.split(", ")).explode("causa")
        nc = nc.merge(t["causa"].rename(columns={"nombre": "causa"}), on="causa")
        t["noticia_causa"] = nc[["id_noticia", "id_causa"]].drop_duplicates()

    # --- Lugares
    if df_lug is not None and not df_lug.empty:
        t["categoria_lugar"] = catalogo(df_lug["categoria"], id_col="id_categoria")
        lug = df_lug.reset_index(drop=True).merge(
            t["categoria_lugar"].rename(columns={"nombre": "categoria"}), on="categoria", how="left")
        lug["id_lugar"] = range(1, len(lug) + 1)
        t["lugar"] = lug.rename(columns={"lat": "latitud", "lon": "longitud", "osm": "url_osm"})[
            ["id_lugar", "nombre", "direccion", "telefono", "web", "horario", "latitud", "longitud",
             "url_osm", "id_categoria"]]

    # --- Anuncios de motos
    marcas_todas = list(df_prec["marca"]) if df_prec is not None and not df_prec.empty else []
    # SEGUNDA ADICIÓN: también las marcas de las fichas oficiales (Italika)
    if df_italika is not None and not df_italika.empty:
        marcas_todas += list(df_italika["marca"].fillna("Italika"))
    if marcas_todas:
        t["marca"] = catalogo(marcas_todas, id_col="id_marca")
    if df_prec is not None and not df_prec.empty:
        pre = df_prec.drop_duplicates("link").reset_index(drop=True).merge(
            t["marca"].rename(columns={"nombre": "marca"}), on="marca", how="left")
        pre["id_anuncio"] = range(1, len(pre) + 1)
        pre["anio_modelo"] = pre["año"].apply(_entero)
        pre["fecha_extraccion"] = date.today()
        t["anuncio_moto"] = pre.rename(columns={"km": "kilometraje"})[
            ["id_anuncio", "titulo", "precio", "moneda", "anio_modelo", "kilometraje", "ubicacion", "link",
             "fecha_extraccion", "id_marca"]]

    # ===================== SEGUNDA ADICIÓN (trabajo del equipo) =====================
    # --- Accidentes INEGI 2025 ya limpios (accidentes_motos_2025.csv de limpieza_atus.py)
    if df_acc is not None and not df_acc.empty:
        if df_estados is not None and not df_estados.empty:
            t["estado"] = df_estados.rename(columns={"estado": "nombre"})[["cve_ent", "nombre"]]
        t["tipo_accidente"] = catalogo(df_acc["tipo_accidente"], id_col="id_tipo")
        t["causa_inegi"] = catalogo(df_acc["causa"], id_col="id_causa_inegi")
        a = df_acc.merge(t["tipo_accidente"].rename(columns={"nombre": "tipo_accidente"}),
                         on="tipo_accidente", how="left")
        a = a.merge(t["causa_inegi"].rename(columns={"nombre": "causa"}), on="causa", how="left")
        a["edad"] = pd.to_numeric(a["edad"], errors="coerce").astype("Int64")
        t["accidente_inegi"] = a.rename(columns={"motocicleta": "motocicletas"})[
            ["id_accidente", "fecha", "dia_semana", "hora", "minuto", "cve_ent", "cve_mun", "zona",
             "ubicacion", "id_tipo", "id_causa_inegi", "superficie", "clase_accidente", "sexo", "edad",
             "aliento", "motocicletas", "total_muertos", "total_heridos"]]

    # --- Fichas oficiales de Italika (extraccion_italika.py)
    if df_italika is not None and not df_italika.empty and "marca" in t:
        it = df_italika.copy()
        it["marca"] = it["marca"].fillna("Italika")
        for c in ["nombre", "codigo", "categoria", "precio", "moneda", "disponibilidad"]:
            if c not in it:
                it[c] = None
        it = it.merge(t["marca"].rename(columns={"nombre": "marca"}), on="marca", how="left")
        it["id_modelo"] = range(1, len(it) + 1)
        t["modelo_oficial"] = it[["id_modelo", "nombre", "codigo", "categoria", "precio", "moneda",
                                  "disponibilidad", "url", "id_marca"]]
    # =================== FIN SEGUNDA ADICIÓN ===================

    # --- INEGI
    if df_atus is not None and not df_atus.empty:
        t["accidente_anual"] = df_atus.rename(columns={"año": "anio"})[["anio", "accidentes", "muertos", "heridos"]]

    # --- Grupos de redes
    if df_grupos is not None and not df_grupos.empty:
        g = df_grupos.dropna(subset=["nombre"]).reset_index(drop=True)
        t["red_social"] = catalogo(g["red"].fillna("Otro"), id_col="id_red")
        g = g.assign(red=g["red"].fillna("Otro")).merge(
            t["red_social"].rename(columns={"nombre": "red"}), on="red", how="left")
        g["id_grupo"] = range(1, len(g) + 1)
        t["grupo"] = g.rename(columns={"miembros_o_seguidores": "miembros"})[
            ["id_grupo", "nombre", "tipo", "miembros", "publico", "tema", "link", "notas", "id_red"]]

    return t


ORDEN_TABLAS = ["fuente", "gravedad", "causa", "noticia", "noticia_causa", "categoria_lugar", "lugar",
                "marca", "anuncio_moto", "accidente_anual",
                # SEGUNDA ADICIÓN
                "estado", "tipo_accidente", "causa_inegi", "accidente_inegi", "modelo_oficial",
                "red_social", "grupo"]


def exportar_sql(tablas: dict[str, pd.DataFrame], ruta: str = "moto_tijuana.sql") -> str:
    """Genera un .sql con la BD, las tablas y TODOS los INSERTs (no necesita MySQL instalado)."""
    lineas = [
        f"-- Base de datos {NOMBRE_BD} — generado {datetime.now():%Y-%m-%d %H:%M}",
        f"DROP DATABASE IF EXISTS {NOMBRE_BD};",
        f"CREATE DATABASE {NOMBRE_BD} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;",
        f"USE {NOMBRE_BD};", "",
    ]
    lineas += [ddl.strip() + ";\n" for ddl in TABLAS]
    for nombre in ORDEN_TABLAS:
        df = tablas.get(nombre)
        if df is None or df.empty:
            continue
        cols = ", ".join(df.columns)
        lineas.append(f"-- {nombre}: {len(df)} registros")
        # SEGUNDA ADICIÓN: INSERTs en bloques de 500 filas (la tabla de INEGI tiene ~88 mil)
        filas = ["(" + ", ".join(_sql_valor(v) for v in fila) + ")" for fila in df.itertuples(index=False)]
        for i in range(0, len(filas), 500):
            lineas.append(f"INSERT INTO {nombre} ({cols}) VALUES\n" + ",\n".join(filas[i:i + 500]) + ";")
        lineas.append("")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    return ruta


def total_registros(tablas: dict[str, pd.DataFrame]) -> int:
    return int(sum(len(df) for df in tablas.values()))


# ----------------------------------------------------------------------------
# Clase para guardar en MySQL
# ----------------------------------------------------------------------------
class GestorBD:
    """Conecta a MySQL, crea el esquema y guarda las tablas normalizadas."""

    def __init__(self, host="localhost", usuario="root", password="", puerto=3306, bd=NOMBRE_BD):
        import mysql.connector  # mysql-connector-python
        self._mysql = mysql.connector
        self.config = dict(host=host, user=usuario, password=password, port=int(puerto))
        self.bd = bd
        self.conexion = None

    def conectar(self):
        con = self._mysql.connect(**self.config)
        cur = con.cursor()
        cur.execute(f"CREATE DATABASE IF NOT EXISTS {self.bd} "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
        cur.close()
        con.database = self.bd
        self.conexion = con
        return self

    def crear_tablas(self):
        cur = self.conexion.cursor()
        for ddl in TABLAS:
            cur.execute(ddl)
        self.conexion.commit()
        cur.close()

    def vaciar(self):
        cur = self.conexion.cursor()
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for nombre in reversed(ORDEN_TABLAS):
            cur.execute(f"TRUNCATE TABLE {nombre}")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        self.conexion.commit()
        cur.close()

    def insertar(self, nombre: str, df: pd.DataFrame) -> int:
        if df is None or df.empty:
            return 0
        cols = list(df.columns)
        sql = (f"INSERT IGNORE INTO {nombre} ({', '.join(cols)}) "
               f"VALUES ({', '.join(['%s'] * len(cols))})")
        filas = [tuple(_limpio(v) for v in fila) for fila in df.itertuples(index=False)]
        cur = self.conexion.cursor()
        n = 0
        for i in range(0, len(filas), 2000):  # SEGUNDA ADICIÓN: por bloques (88 mil filas de INEGI)
            cur.executemany(sql, filas[i:i + 2000])
            n += cur.rowcount
        self.conexion.commit()
        cur.close()
        return n

    def guardar_todo(self, tablas: dict[str, pd.DataFrame], reemplazar: bool = True) -> dict[str, int]:
        self.crear_tablas()
        if reemplazar:
            self.vaciar()
        return {n: self.insertar(n, tablas.get(n)) for n in ORDEN_TABLAS if n in tablas}

    def consultar(self, sql: str) -> pd.DataFrame:
        cur = self.conexion.cursor()
        cur.execute(sql)
        df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
        cur.close()
        return df

    def cerrar(self):
        if self.conexion:
            self.conexion.close()
