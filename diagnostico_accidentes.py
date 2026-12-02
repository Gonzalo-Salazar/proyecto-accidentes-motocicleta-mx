"""
Diagnóstico del CSV de accidentes (INEGI ATUS).
Uso: cambien RUTA_CSV por el nombre de su archivo y ejecuten:
    python diagnostico_accidentes.py
Luego copien lo que aparece en pantalla y mándenlo.
"""
import pandas as pd

RUTA_CSV = "atus_anual_2025.csv"   # <-- CAMBIAR por el nombre real del archivo

df = pd.read_csv(RUTA_CSV, encoding="utf-8", low_memory=False)
df.columns = df.columns.str.strip().str.lower()

col_moto = next(c for c in df.columns if c.startswith("motociclet"))
motos = df[df[col_moto] > 0]

print("Filas totales:", len(df))
print("Filas con motocicleta:", len(motos))
print("Columna de motocicletas:", col_moto)

for col in ["tipaccid", "causaacci", "clasacc", "urbana", "suburbana",
            "caparod", "aliento", "cinturon", "diasemana", "estatus"]:
    if col in motos.columns:
        print(f"\n--- {col} ---")
        print(motos[col].value_counts(dropna=False).head(15))
