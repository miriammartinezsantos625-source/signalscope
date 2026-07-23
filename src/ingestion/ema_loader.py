"""
ema_loader.py — Carga de medicamentos autorizados en la UE (EMA).

La EMA no tiene API en tiempo real: publica un archivo descargable (CSV/Excel)
con todos los medicamentos autorizados. Aquí lo leemos con pandas y lo
convertimos a nuestro formato de la tabla 'drugs'.

Truco de robustez: en vez de exigir nombres de columna EXACTOS, buscamos
columnas que CONTENGAN ciertas palabras clave. Así el cargador funciona aunque
la EMA cambie un poco los encabezados (cosa que hace de vez en cuando).
"""

import os

import pandas as pd

from src.processing import normalizer


# Para cada campo nuestro, palabras clave que debe contener su columna en el CSV.
# Se compara en minúsculas. La primera columna que coincida, gana.
COLUMNAS = {
    "brand_names":      ["medicine name"],
    "active_substance": ["active substance"],
    "generic_name":     ["inn", "common name"],
    "atc_code":         ["atc"],
    "ema_product_number": ["product number"],
    "company":          ["holder", "company"],
    "therapeutic_area": ["therapeutic area"],
    "first_approval_date": ["decision date", "date of issue", "marketing authorisation date"],
    "status":           ["authorisation status", "status"],
}


def _encontrar_columna(df, palabras_clave):
    """Devuelve el nombre real de la primera columna que contenga alguna
    de las palabras clave (ignorando mayúsculas). None si no hay ninguna."""
    for col in df.columns:
        col_lower = str(col).lower()
        if any(palabra in col_lower for palabra in palabras_clave):
            return col
    return None


def load_ema_medicines(csv_path="data/ema_medicines_sample.csv",
                       only_authorised=True):
    """
    Lee el archivo de medicamentos de la EMA y devuelve una lista de
    diccionarios con el formato de nuestra tabla 'drugs'.

    - csv_path: ruta al CSV (o Excel) de la EMA.
    - only_authorised: si True, descarta los que no estén 'Authorised'.
    """
    # Comprobamos que el archivo existe ANTES, para dar un mensaje claro
    # (en vez del FileNotFoundError críptico de pandas).
    if not os.path.exists(csv_path):
        raise FileNotFoundError(
            f"No encuentro el archivo de la EMA en '{csv_path}'. "
            "Descárgalo o ajusta la ruta 'csv_path'."
        )

    # pandas detecta solo si es CSV o Excel por la extensión
    if str(csv_path).endswith((".xlsx", ".xls")):
        df = pd.read_excel(csv_path)
    else:
        df = pd.read_csv(csv_path)

    # Averiguamos qué columna del archivo corresponde a cada campo nuestro
    mapa = {campo: _encontrar_columna(df, claves)
            for campo, claves in COLUMNAS.items()}

    medicamentos = []
    for _, fila in df.iterrows():
        def valor(campo):
            """Saca el valor de la fila para uno de nuestros campos (o None)."""
            col = mapa.get(campo)
            if col is None or pd.isna(fila[col]):
                return None
            return str(fila[col]).strip()

        # Filtramos por estado de autorización si se pide
        estado = valor("status")
        if only_authorised and estado and estado.lower() != "authorised":
            continue

        medicamentos.append({
            "generic_name": normalizer.normalize_drug_name(
                valor("generic_name") or valor("active_substance")),
            "brand_names": valor("brand_names"),
            "active_substance": normalizer.normalize_drug_name(valor("active_substance")),
            "atc_code": valor("atc_code"),
            "ema_product_number": valor("ema_product_number"),
            "therapeutic_area": valor("therapeutic_area"),
            "first_approval_date": normalizer.normalize_date(valor("first_approval_date")),
            "company": normalizer.normalize_company(valor("company")),
            "source": "ema",
        })

    return medicamentos


# ------------------------------------------------------------------
# Prueba: "python -m src.ingestion.ema_loader"
# ------------------------------------------------------------------
if __name__ == "__main__":
    print("Cargando medicamentos de la EMA (CSV de muestra)...\n")
    meds = load_ema_medicines()
    print(f"Cargados {len(meds)} medicamentos autorizados:\n")
    for m in meds:
        print(f"  - {m['brand_names']} ({m['generic_name']}) "
              f"· ATC {m['atc_code']} · {m['company']} · {m['first_approval_date']}")
