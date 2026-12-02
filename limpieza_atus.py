"""
Limpieza del CSV de accidentes de tránsito (INEGI ATUS 2025).
Deja solo los accidentes con motocicleta y las columnas útiles para el análisis.

Uso:
    python limpieza_atus.py [entrada.csv] [salida.csv]
Ejemplo:
    python limpieza_atus.py atus_anual_2025.csv accidentes_motos_2025.csv

Genera:
    - accidentes_motos_2025.csv  (datos limpios, UTF-8 con BOM para que Excel
      muestre bien los acentos; léanlo en pandas con encoding="utf-8-sig")
    - catalogo_estados.csv       (clave y nombre de cada estado)
"""
import sys

import numpy as np
import pandas as pd

ENTRADA = sys.argv[1] if len(sys.argv) > 1 else "atus_anual_2025.csv"
SALIDA = sys.argv[2] if len(sys.argv) > 2 else "accidentes_motos_2025.csv"
SIN_ACCIDENTE = "Sin accidente en esta zona"

# Claves de entidad federativa del INEGI (verificar contra el catálogo oficial)
ESTADOS = {
    1: "Aguascalientes", 2: "Baja California", 3: "Baja California Sur",
    4: "Campeche", 5: "Coahuila de Zaragoza", 6: "Colima", 7: "Chiapas",
    8: "Chihuahua", 9: "Ciudad de México", 10: "Durango", 11: "Guanajuato",
    12: "Guerrero", 13: "Hidalgo", 14: "Jalisco", 15: "México",
    16: "Michoacán de Ocampo", 17: "Morelos", 18: "Nayarit", 19: "Nuevo León",
    20: "Oaxaca", 21: "Puebla", 22: "Querétaro", 23: "Quintana Roo",
    24: "San Luis Potosí", 25: "Sinaloa", 26: "Sonora", 27: "Tabasco",
    28: "Tamaulipas", 29: "Tlaxcala", 30: "Veracruz de Ignacio de la Llave",
    31: "Yucatán", 32: "Zacatecas",
}

VEHICULOS = ["automovil", "campasaj", "microbus", "pascamion", "omnibus",
             "tranvia", "camioneta", "camion", "tractor", "ferrocarri",
             "motociclet", "bicicleta", "otrovehic"]
MUERTOS = ["condmuerto", "pasamuerto", "peatmuerto", "ciclmuerto",
           "otromuerto", "nemuerto"]
HERIDOS = ["condherido", "pasaherido", "peatherido", "ciclherido",
           "otroherido", "neherido"]


def limpiar(ruta_entrada: str) -> pd.DataFrame:
    df = pd.read_csv(ruta_entrada, encoding="utf-8", low_memory=False)
    df.columns = df.columns.str.strip().str.lower()
    print(f"Filas en el archivo original: {len(df):,}")

    # 1. Solo accidentes en los que participó al menos una motocicleta
    df = df[df["motociclet"] > 0].copy()
    print(f"Filas con motocicleta: {len(df):,}")

    # 2. Quitar espacios sobrantes en las columnas de texto
    for col in df.columns:
        if pd.api.types.is_string_dtype(df[col]):
            df[col] = df[col].str.strip()

    # 3. Fecha completa (se valida que todas existan en el calendario)
    fecha = pd.to_datetime(dict(year=df["anio"], month=df["mes"],
                                day=df["id_dia"]))

    # 4. Zona y ubicación: se fusionan URBANA y SUBURBANA en dos columnas
    es_urbana = df["urbana"] != SIN_ACCIDENTE

    # 5. Edad: 0 y 99 significan "no especificada" en este archivo
    edad = df["id_edad"].where(~df["id_edad"].isin([0, 99])).astype("Int64")

    out = pd.DataFrame({
        "fecha": fecha.dt.strftime("%Y-%m-%d"),
        "mes": df["mes"],
        "dia_semana": df["diasemana"],
        "hora": df["id_hora"],
        "minuto": df["id_minuto"],
        "cve_ent": df["cve_ent"],
        "cve_mun": df["cve_mun"],
        "zona": np.where(es_urbana, "Urbana", "Suburbana"),
        "ubicacion": np.where(es_urbana, df["urbana"], df["suburbana"]),
        "tipo_accidente": df["tipaccid"],
        "causa": df["causaacci"],
        "superficie": df["caparod"],
        "clase_accidente": df["clasacc"],
        "sexo": df["sexo"],
        "edad": edad,
        "aliento": df["aliento"],
    })

    # 6. Vehículos involucrados (se amplían los nombres que venían cortados)
    for col in VEHICULOS:
        nombre = {"ferrocarri": "ferrocarril", "motociclet": "motocicleta",
                  "otrovehic": "otro_vehiculo"}.get(col, col)
        out[nombre] = df[col]

    # 7. Víctimas por tipo y totales
    for col in MUERTOS + HERIDOS:
        out[col] = df[col]
    out["total_muertos"] = df[MUERTOS].sum(axis=1)
    out["total_heridos"] = df[HERIDOS].sum(axis=1)

    # 8. Orden estable e identificador propio del accidente
    out = out.sort_values(["fecha", "hora", "minuto", "cve_ent", "cve_mun"])
    out = out.reset_index(drop=True)
    out.insert(0, "id_accidente", range(1, len(out) + 1))
    return out


if __name__ == "__main__":
    datos = limpiar(ENTRADA)
    datos.to_csv(SALIDA, index=False, encoding="utf-8-sig")

    catalogo = pd.DataFrame({"cve_ent": list(ESTADOS),
                             "estado": list(ESTADOS.values())})
    catalogo.to_csv("catalogo_estados.csv", index=False, encoding="utf-8-sig")

    print(f"\nArchivo limpio guardado: {SALIDA}")
    print(f"Filas: {len(datos):,} | Columnas: {datos.shape[1]}")
    print(f"Edades sin especificar: {datos['edad'].isna().sum():,}")
    print(f"Muertos: {datos['total_muertos'].sum():,} | "
          f"Heridos: {datos['total_heridos'].sum():,}")
