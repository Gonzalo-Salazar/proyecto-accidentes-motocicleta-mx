"""
etl_seguridad_motos.py — TERCERA ADICIÓN
=========================================
ETL hacia el esquema que diseñó el equipo en `esquema.sql` (base de datos `seguridad_motos`).

Qué hace:
  1. revisar_esquema()  -> lee esquema.sql y lista tablas, columnas, llaves foráneas, vistas y catálogos.
  2. transformar()      -> convierte accidentes_motos_2025.csv (limpieza_atus.py) y las fichas de Italika
                           (extraccion_italika.py) a las tablas del esquema: municipio, accidente,
                           vehiculo_accidente, victima, marca, categoria_moto, modelo_moto, precio_moto.
  3. exportar_sql()     -> genera seguridad_motos.sql = esquema.sql + todos los INSERT (no necesita MySQL).
  4. CargadorSeguridadMotos -> ejecuta esquema.sql en MySQL, carga los datos y consulta las vistas
                           v_accidentes y v_motos_actual.

Librerías: pandas, re, mysql-connector-python.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd

NOMBRE_BD = "seguridad_motos"

# ----------------------------------------------------------------------------
# Catálogos fijos: MISMO ORDEN que los INSERT de esquema.sql, así el id
# AUTO_INCREMENT de cada valor es su posición (1, 2, 3...).
# ----------------------------------------------------------------------------
CAT_UBICACION = ["Accidente en intersección", "Accidente en no intersección", "Accidente en carretera estatal",
                 "Accidentes en otro camino", "Accidente en camino rural"]
CAT_TIPO = ["Colisión con motocicleta", "Volcadura", "Colisión con objeto fijo",
            "Colisión con peatón (atropellamiento)", "Colisión con vehículo automotor", "Salida del camino",
            "Caída de pasajero", "Colisión con ciclista", "Colisión con animal", "Incendio",
            "Colisión con ferrocarril", "Otro"]
CAT_CAUSA = ["Conductor", "Mala condición del camino", "Otra", "Peatón o pasajero", "Falla del vehículo"]
CAT_SUPERFICIE = ["Pavimentada", "No Pavimentada"]
CAT_CLASE = ["Sólo daños", "No fatal", "Fatal"]
CAT_SEXO = ["Hombre", "Mujer", "Se fugó"]
CAT_ALIENTO = ["Sí", "No", "Se ignora"]
CAT_VEHICULO = ["automovil", "campasaj", "microbus", "pascamion", "omnibus", "tranvia", "camioneta",
                "camion", "tractor", "ferrocarril", "motocicleta", "bicicleta", "otro_vehiculo"]
CAT_PERSONA = ["cond", "pasa", "peat", "cicl", "otro", "ne"]
CAT_CONDICION = {"muerto": 1, "herido": 2}  # 'Muerto', 'Herido'

MUNICIPIOS_CONOCIDOS = {(2, 1): "Ensenada", (2, 2): "Mexicali", (2, 3): "Tecate", (2, 4): "Tijuana",
                        (2, 5): "Playas de Rosarito"}


def _ids(catalogo: list[str]) -> dict[str, int]:
    return {v: i for i, v in enumerate(catalogo, start=1)}


# ----------------------------------------------------------------------------
# 1) Revisar un .sql
# ----------------------------------------------------------------------------
def revisar_esquema(texto: str) -> dict:
    """Analiza el texto de un .sql y regresa tablas, columnas, FKs, vistas y conteo de INSERTs."""
    sin_coment = re.sub(r"--[^\n]*", "", texto)
    tablas = []
    for m in re.finditer(r"CREATE TABLE\s+(?:IF NOT EXISTS\s+)?`?(\w+)`?\s*\((.*?)\)\s*(?:ENGINE[^;]*)?;",
                         sin_coment, re.S | re.I):
        nombre, cuerpo = m.group(1), m.group(2)
        cols, pk, fks = [], "", []
        for linea in [l.strip().rstrip(",") for l in cuerpo.splitlines() if l.strip()]:
            up = linea.upper()
            if up.startswith("PRIMARY KEY"):
                pk = re.search(r"\((.*?)\)", linea).group(1)
            elif "FOREIGN KEY" in up:
                fk = re.search(r"FOREIGN KEY\s*\((.*?)\)", linea, re.I).group(1)
                fks.append(fk)
            elif up.startswith(("REFERENCES", "KEY", "UNIQUE", "CONSTRAINT", "INDEX")):
                continue
            else:
                partes = linea.split()
                if len(partes) >= 2:
                    cols.append(f"{partes[0]} {partes[1]}")
        fk_refs = re.findall(r"FOREIGN KEY\s*\((.*?)\)\s*REFERENCES\s+(\w+)", cuerpo, re.I | re.S)
        tablas.append({
            "tabla": nombre, "columnas": len(cols), "llave_primaria": pk,
            "llaves_foraneas": "; ".join(f"{a} → {b}" for a, b in fk_refs),
            "detalle_columnas": ", ".join(cols),
        })
    inserts = {}
    for m in re.finditer(r"INSERT\s+(?:IGNORE\s+)?INTO\s+`?(\w+)`?\s*\(.*?\)\s*VALUES\s*(.*?);", sin_coment, re.S | re.I):
        inserts[m.group(1)] = inserts.get(m.group(1), 0) + len(re.findall(r"\)\s*(?:,|$)", m.group(2).strip()))
    vistas = re.findall(r"CREATE\s+(?:OR REPLACE\s+)?VIEW\s+`?(\w+)`?", sin_coment, re.I)
    bd = re.search(r"CREATE DATABASE\s+(?:IF NOT EXISTS\s+)?`?(\w+)`?", sin_coment, re.I)
    df = pd.DataFrame(tablas)
    if not df.empty:
        df["filas_insertadas"] = df["tabla"].map(inserts).fillna(0).astype(int)
    return {"base_datos": bd.group(1) if bd else None, "tablas": df, "vistas": vistas}


# ----------------------------------------------------------------------------
# 2) Transformar los datos del equipo al esquema seguridad_motos
# ----------------------------------------------------------------------------
def _num(x):
    try:
        return float(re.sub(r"[^\d.]", "", str(x))) if x is not None and str(x).strip() else None
    except ValueError:
        return None


def _buscar(fila: dict, *palabras):
    """Busca en los campos dato_* de la ficha de Italika uno cuyo nombre contenga las palabras."""
    for k, v in fila.items():
        kl = str(k).lower()
        if kl.startswith("dato_") and all(p in kl for p in palabras):
            return v
    return None


def transformar(df_acc: pd.DataFrame, df_italika: pd.DataFrame | None = None) -> dict[str, pd.DataFrame]:
    t: dict[str, pd.DataFrame] = {}

    if df_acc is not None and not df_acc.empty:
        a = df_acc.copy()
        a["fecha"] = pd.to_datetime(a["fecha"], errors="coerce").dt.date

        # municipio (estado + municipio)
        mun = a[["cve_ent", "cve_mun"]].drop_duplicates().sort_values(["cve_ent", "cve_mun"])
        mun = mun.rename(columns={"cve_ent": "id_estado", "cve_mun": "id_municipio"})
        mun["nombre"] = [MUNICIPIOS_CONOCIDOS.get((e, m)) for e, m in zip(mun["id_estado"], mun["id_municipio"])]
        t["municipio"] = mun.reset_index(drop=True)

        # accidente: los textos se cambian por la clave de su catálogo
        mapas = {"ubicacion": _ids(CAT_UBICACION), "tipo_accidente": _ids(CAT_TIPO), "causa": _ids(CAT_CAUSA),
                 "superficie": _ids(CAT_SUPERFICIE), "clase_accidente": _ids(CAT_CLASE),
                 "sexo": _ids(CAT_SEXO), "aliento": _ids(CAT_ALIENTO)}
        acc = pd.DataFrame({
            "id_accidente": a["id_accidente"],
            "fecha": a["fecha"],
            "hora": a["hora"],
            "minuto": a["minuto"],
            "id_estado": a["cve_ent"],
            "id_municipio": a["cve_mun"],
            "id_ubicacion": a["ubicacion"].map(mapas["ubicacion"]),
            "id_tipo_accidente": a["tipo_accidente"].map(mapas["tipo_accidente"]),
            "id_causa": a["causa"].map(mapas["causa"]),
            "id_superficie": a["superficie"].map(mapas["superficie"]),
            "id_clase": a["clase_accidente"].map(mapas["clase_accidente"]),
            "id_sexo": a["sexo"].map(mapas["sexo"]),
            "edad": pd.to_numeric(a["edad"], errors="coerce").astype("Int64"),
            "id_aliento": a["aliento"].map(mapas["aliento"]),
        })
        faltan = acc.drop(columns="edad").isna().any(axis=1).sum()
        acc = acc.dropna(subset=[c for c in acc.columns if c != "edad"])
        for c in acc.columns:
            if c.startswith("id_") or c in ("hora", "minuto"):
                acc[c] = acc[c].astype(int)
        t["accidente"] = acc.reset_index(drop=True)
        t["_descartados"] = pd.DataFrame({"filas_sin_catalogo": [int(faltan)]})

        # vehiculo_accidente: una fila por (accidente, tipo de vehículo) con cantidad > 0
        veh_ids = _ids(CAT_VEHICULO)
        veh = a[["id_accidente"] + [c for c in CAT_VEHICULO if c in a]].melt(
            id_vars="id_accidente", var_name="clave", value_name="cantidad")
        veh = veh[pd.to_numeric(veh["cantidad"], errors="coerce").fillna(0) > 0]
        veh["id_tipo_vehiculo"] = veh["clave"].map(veh_ids)
        t["vehiculo_accidente"] = (veh[veh["id_accidente"].isin(acc["id_accidente"])]
                                   [["id_accidente", "id_tipo_vehiculo", "cantidad"]]
                                   .astype(int).sort_values(["id_accidente", "id_tipo_vehiculo"])
                                   .reset_index(drop=True))

        # victima: condmuerto, pasaherido... -> (tipo_persona, condición, cantidad)
        per_ids = _ids(CAT_PERSONA)
        cols_v = [f"{p}{c}" for p in CAT_PERSONA for c in CAT_CONDICION if f"{p}{c}" in a]
        vic = a[["id_accidente"] + cols_v].melt(id_vars="id_accidente", var_name="col", value_name="cantidad")
        vic = vic[pd.to_numeric(vic["cantidad"], errors="coerce").fillna(0) > 0]
        vic["id_tipo_persona"] = vic["col"].str.extract(r"^(cond|pasa|peat|cicl|otro|ne)")[0].map(per_ids)
        vic["id_condicion"] = vic["col"].str.extract(r"(muerto|herido)$")[0].map(CAT_CONDICION)
        t["victima"] = (vic[vic["id_accidente"].isin(acc["id_accidente"])]
                        [["id_accidente", "id_tipo_persona", "id_condicion", "cantidad"]]
                        .astype(int).sort_values(["id_accidente", "id_tipo_persona", "id_condicion"])
                        .reset_index(drop=True))

    # Italika -> marca, categoria_moto, modelo_moto, precio_moto
    if df_italika is not None and not df_italika.empty:
        it = df_italika.copy()
        it["marca"] = it.get("marca", pd.Series(dtype=str)).fillna("ITALIKA").astype(str).str.strip().str.upper()
        it["categoria"] = it.get("categoria", pd.Series(dtype=str)).fillna("Sin categoría").astype(str).str.strip()
        it["codigo"] = it.get("codigo", pd.Series(dtype=str))
        it["codigo"] = [str(c) if pd.notna(c) and str(c).strip() else f"SIN-{i+1}" for i, c in enumerate(it["codigo"])]
        it = it.drop_duplicates("codigo")
        marcas = sorted(it["marca"].unique())
        cats = sorted(it["categoria"].unique())
        t["marca"] = pd.DataFrame({"id_marca": range(1, len(marcas) + 1), "nombre": marcas})
        t["categoria_moto"] = pd.DataFrame({"id_categoria_moto": range(1, len(cats) + 1), "nombre": cats})
        id_m, id_c = _ids(marcas), _ids(cats)
        filas, precios = [], []
        for _, r in it.iterrows():
            r = r.to_dict()
            filas.append({
                "id_modelo": r["codigo"][:20],
                "nombre": str(r.get("nombre") or r["codigo"])[:80],
                "id_marca": id_m[r["marca"]],
                "id_categoria_moto": id_c[r["categoria"]],
                "cilindrada_cc": _num(_buscar(r, "cilindr")),
                "velocidad_max_kmh": _num(_buscar(r, "veloc")),
                "rendimiento_km_l": _num(_buscar(r, "rendim")),
                "tanque_l": _num(_buscar(r, "tanque")),
                "peso_kg": _num(_buscar(r, "peso")),
                "url_ficha": r.get("url"),
            })
            precio = _num(r.get("precio"))
            if precio:
                precios.append({"id_modelo": r["codigo"][:20], "fecha_captura": date.today(), "precio": precio})
        t["modelo_moto"] = pd.DataFrame(filas)
        if precios:
            t["precio_moto"] = pd.DataFrame(precios)
    return t


ORDEN = ["municipio", "accidente", "vehiculo_accidente", "victima",
         "marca", "categoria_moto", "modelo_moto", "precio_moto"]


# ----------------------------------------------------------------------------
# 3) Exportar esquema + datos a un solo .sql
# ----------------------------------------------------------------------------
def _v(v) -> str:
    if v is None:
        return "NULL"
    try:
        if pd.isna(v):
            return "NULL"
    except (TypeError, ValueError):
        pass
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else str(v)
    if isinstance(v, (date, datetime)):
        return f"'{v:%Y-%m-%d}'"
    return "'" + str(v).replace("\\", "\\\\").replace("'", "''") + "'"


def exportar_sql(texto_esquema: str, tablas: dict[str, pd.DataFrame], ruta: str = "seguridad_motos.sql") -> str:
    lineas = [texto_esquema.rstrip(), "",
              "-- =====================================================================",
              f"-- DATOS (generado por etl_seguridad_motos.py, {datetime.now():%Y-%m-%d %H:%M})",
              "-- =====================================================================",
              f"USE {NOMBRE_BD};", "SET FOREIGN_KEY_CHECKS = 0;", ""]
    for nombre in ORDEN:
        df = tablas.get(nombre)
        if df is None or df.empty:
            continue
        cols = ", ".join(df.columns)
        lineas.append(f"-- {nombre}: {len(df)} registros")
        filas = ["(" + ", ".join(_v(v) for v in fila) + ")" for fila in df.itertuples(index=False)]
        for i in range(0, len(filas), 500):
            lineas.append(f"INSERT IGNORE INTO {nombre} ({cols}) VALUES\n" + ",\n".join(filas[i:i + 500]) + ";")
        lineas.append("")
    lineas.append("SET FOREIGN_KEY_CHECKS = 1;")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    return ruta


def total(tablas: dict[str, pd.DataFrame]) -> int:
    return int(sum(len(df) for k, df in tablas.items() if not k.startswith("_")))


# ----------------------------------------------------------------------------
# 4) Cargar en MySQL
# ----------------------------------------------------------------------------
class CargadorSeguridadMotos:
    def __init__(self, host="localhost", usuario="root", password="", puerto=3306):
        import mysql.connector
        self._mysql = mysql.connector
        self.config = dict(host=host, user=usuario, password=password, port=int(puerto))
        self.con = None

    def conectar(self):
        self.con = self._mysql.connect(**self.config)
        return self

    def ejecutar_esquema(self, texto: str):
        """Ejecuta esquema.sql sentencia por sentencia (crea la BD, tablas, catálogos y vistas)."""
        sin_coment = re.sub(r"--[^\n]*", "", texto)
        cur = self.con.cursor()
        for sentencia in [s.strip() for s in sin_coment.split(";") if s.strip()]:
            cur.execute(sentencia)
        self.con.commit()
        cur.close()
        self.con.database = NOMBRE_BD

    def cargar(self, tablas: dict[str, pd.DataFrame]) -> dict[str, int]:
        cur = self.con.cursor()
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        res = {}
        for nombre in ORDEN:
            df = tablas.get(nombre)
            if df is None or df.empty:
                continue
            cols = list(df.columns)
            sql = f"INSERT IGNORE INTO {nombre} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
            filas = [tuple(None if pd.isna(v) else (v.item() if hasattr(v, "item") else v) for v in fila)
                     for fila in df.itertuples(index=False)]
            n = 0
            for i in range(0, len(filas), 2000):
                cur.executemany(sql, filas[i:i + 2000])
                n += cur.rowcount
            res[nombre] = n
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        self.con.commit()
        cur.close()
        return res

    def consultar(self, sql: str) -> pd.DataFrame:
        cur = self.con.cursor()
        cur.execute(sql)
        df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
        cur.close()
        return df

    def cerrar(self):
        if self.con:
            self.con.close()
