"""
populate_db.py — Llena la base de datos con datos REALES de openFDA.

Este script es un "director de orquesta": no inventa lógica nueva, solo llama
en orden a las piezas que ya construimos en sesiones anteriores:

  - src.ingestion.openfda_client  (Sesión 1) -> descarga de la FDA por internet
  - src.analysis.signal_detector  (Sesión 3) -> calcula PRR/ROR
  - src.processing.database       (Sesión 1) -> guarda en SQLite

IMPORTANTE: este script se conecta a api.fda.gov, así que hay que ejecutarlo
en una terminal con acceso a internet:

    python populate_db.py

Es idempotente en la práctica: los eventos usan "INSERT OR IGNORE" (no se
duplican), pero los fármacos y señales SÍ se reinsertarían si lo corres dos
veces. Para empezar de cero, borra data/regulatory_radar.db y vuelve a correrlo.
"""

import time

import requests

from src.ingestion.openfda_client import OpenFDAClient
from src.analysis.signal_detector import (
    build_contingency_from_openfda,
    evaluate_signal,
)
from src.processing import database as db


# ------------------------------------------------------------------
# DATOS DE PARTIDA (curados): qué fármacos y qué pares fármaco-evento
# ------------------------------------------------------------------
# El catálogo de fármacos es una lista de medicamentos REALES. Los datos
# *sobre* ellos (eventos y señales) se descargan en vivo de openFDA.

CATALOGO_FARMACOS = [
    # Inhibidores de checkpoint (oncología/inmunología) — coinciden con el CSV de EMA
    {"generic_name": "pembrolizumab", "brand_names": ["Keytruda"],
     "active_substance": "pembrolizumab", "atc_code": "L01FF02",
     "therapeutic_area": "oncology", "company": "Merck", "source": "both"},
    {"generic_name": "nivolumab", "brand_names": ["Opdivo"],
     "active_substance": "nivolumab", "atc_code": "L01FF01",
     "therapeutic_area": "oncology", "company": "Bristol-Myers Squibb", "source": "both"},
    {"generic_name": "atezolizumab", "brand_names": ["Tecentriq"],
     "active_substance": "atezolizumab", "atc_code": "L01FF05",
     "therapeutic_area": "oncology", "company": "Roche", "source": "both"},
    {"generic_name": "durvalumab", "brand_names": ["Imfinzi"],
     "active_substance": "durvalumab", "atc_code": "L01FF03",
     "therapeutic_area": "oncology", "company": "AstraZeneca", "source": "both"},
    {"generic_name": "ipilimumab", "brand_names": ["Yervoy"],
     "active_substance": "ipilimumab", "atc_code": "L01FX04",
     "therapeutic_area": "oncology", "company": "Bristol-Myers Squibb", "source": "both"},
    # Fármacos con señales de seguridad clásicas (otras áreas)
    {"generic_name": "simvastatin", "brand_names": ["Zocor"],
     "active_substance": "simvastatin", "atc_code": "C10AA01",
     "therapeutic_area": "cardiology", "company": "Merck", "source": "fda"},
    {"generic_name": "warfarin", "brand_names": ["Coumadin"],
     "active_substance": "warfarin", "atc_code": "B01AA03",
     "therapeutic_area": "cardiology", "company": "Bristol-Myers Squibb", "source": "fda"},
]

# Pares (fármaco, evento adverso) clínicamente conocidos para calcular señales.
# El evento va en MAYÚSCULAS porque así lo usa FAERS (términos MedDRA).
PARES_SENALES = [
    ("simvastatin", "RHABDOMYOLYSIS"),
    ("pembrolizumab", "MYOCARDITIS"),
    ("nivolumab", "PNEUMONITIS"),
    ("atezolizumab", "COLITIS"),
    ("ipilimumab", "COLITIS"),
    ("warfarin", "HAEMORRHAGE"),
]


# ------------------------------------------------------------------
# Utilidades pequeñas
# ------------------------------------------------------------------

def _fmt_date(yyyymmdd):
    """Convierte '20260601' (formato openFDA) a '2026-06-01' (formato SQL DATE).
    Si la fecha no tiene 8 dígitos, la devuelve tal cual (defensivo)."""
    if yyyymmdd and len(str(yyyymmdd)) == 8 and str(yyyymmdd).isdigit():
        s = str(yyyymmdd)
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return yyyymmdd


# ------------------------------------------------------------------
# FASE 1: catálogo de fármacos
# ------------------------------------------------------------------

def cargar_farmacos(conn):
    """Inserta el catálogo de fármacos y devuelve un dict {generic_name: id}."""
    print("\n[1/3] Cargando catálogo de fármacos...")
    nombre_a_id = {}
    for farmaco in CATALOGO_FARMACOS:
        drug_id = db.insert_drug(conn, farmaco)
        nombre_a_id[farmaco["generic_name"]] = drug_id
        print(f"      ✓ {farmaco['generic_name']:<15} (id={drug_id})")
    print(f"      → {len(nombre_a_id)} fármacos en la tabla 'drugs'.")
    return nombre_a_id


# ------------------------------------------------------------------
# FASE 2: eventos regulatorios reales (aprobaciones + recalls)
# ------------------------------------------------------------------

def cargar_eventos(conn, client):
    """Descarga aprobaciones y recalls recientes y los guarda como eventos."""
    print("\n[2/3] Descargando eventos regulatorios reales de openFDA...")
    guardados = 0

    # --- Aprobaciones recientes ---
    print("      · Aprobaciones (drugsfda, últimos 90 días)...")
    aprobaciones = client.get_recent_approvals(days=90, limit=50)
    for r in aprobaciones:
        openfda = r.get("openfda", {})
        marca = (openfda.get("brand_name") or ["(sin marca)"])[0]
        # La fecha sale de la última 'submission' que tenga fecha
        fechas = [s.get("submission_status_date")
                  for s in r.get("submissions", []) if s.get("submission_status_date")]
        fecha = _fmt_date(max(fechas)) if fechas else None
        evento = {
            "drug_id": None,                       # no lo enlazamos al catálogo
            "event_type": "approval",
            "event_date": fecha,
            "title": f"Aprobación FDA: {marca} ({r.get('sponsor_name', 'patrocinador desconocido')})",
            "summary": None,                       # lo rellenará el LLM más adelante
            "source_url": None,
            "source": "openfda",
            "raw_data": r,                         # guardamos el dato crudo entero
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if db.insert_event(conn, evento) is not None:
            guardados += 1
    print(f"        {len(aprobaciones)} recibidas.")

    # --- Recalls (retiradas) recientes ---
    print("      · Recalls (enforcement, últimos 90 días)...")
    recalls = client.get_recent_recalls(days=90, limit=50)
    for r in recalls:
        descripcion = (r.get("product_description") or "")[:80]
        evento = {
            "drug_id": None,
            "event_type": "recall",
            "event_date": _fmt_date(r.get("report_date")),
            "title": f"Recall: {descripcion}",
            "summary": (r.get("reason_for_recall") or "")[:300] or None,
            "source_url": None,
            "source": "openfda",
            "raw_data": r,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        if db.insert_event(conn, evento) is not None:
            guardados += 1
    print(f"        {len(recalls)} recibidos.")

    print(f"      → {guardados} eventos nuevos guardados en 'regulatory_events'.")
    return guardados


# ------------------------------------------------------------------
# FASE 3: señales de seguridad reales (PRR/ROR sobre FAERS)
# ------------------------------------------------------------------

def cargar_senales(conn, client, nombre_a_id):
    """Calcula PRR/ROR en vivo para cada par y guarda los resultados."""
    print("\n[3/3] Calculando señales de seguridad reales (FAERS)...")
    guardadas = 0
    for farmaco, evento in PARES_SENALES:
        # 4 consultas de conteo a openFDA -> tabla 2x2 -> métricas
        a, b, c, d = build_contingency_from_openfda(client, farmaco, evento)
        res = evaluate_signal(a, b, c, d)

        senal = {
            "drug_id": nombre_a_id.get(farmaco),
            "adverse_event": evento,
            "report_count": a,                 # notificaciones del fármaco con el evento
            "serious_count": None,             # no lo consultamos aquí
            "prr": res["prr"],
            "ror": res["ror"],
            "chi2": res["chi2"],               # criterio de Evans completo
            "period_start": None,              # la consulta no acota fechas
            "period_end": None,
        }
        db.insert_signal(conn, senal)
        guardadas += 1

        marca_senal = "🚨 SEÑAL" if res["is_signal"] else "—"
        print(f"      ✓ {farmaco:<14} ↔ {evento:<14} "
              f"a={a:<6} PRR={res['prr']} ROR={res['ror']}  {marca_senal}")

    print(f"      → {guardadas} señales guardadas en 'safety_signals'.")
    return guardadas


# ------------------------------------------------------------------
# Orquestación principal
# ------------------------------------------------------------------

def main():
    print("=" * 60)
    print(" SignalScope — Población de la base de datos (openFDA)")
    print("=" * 60)

    db.init_db()                       # asegura que las tablas existen
    conn = db.get_connection()
    client = OpenFDAClient()
    modo = "con API key" if client.api_key else "sin API key (1.000 peticiones/día)"
    print(f"Conectado a openFDA {modo}.")

    try:
        nombre_a_id = cargar_farmacos(conn)
        cargar_eventos(conn, client)
        cargar_senales(conn, client, nombre_a_id)
    except requests.exceptions.RequestException as e:
        print("\n⚠️  Problema de red con openFDA (¿límite de peticiones o "
              f"conexión?). Lo ya guardado se conserva.\n   Detalle: {e}")

    # Resumen final del estado de la BD
    print("\n" + "=" * 60)
    print(" Estado final de la base de datos:")
    for tabla in ("drugs", "regulatory_events", "safety_signals", "label_changes"):
        print(f"   - {tabla:<20}: {db.count_rows(conn, tabla)} filas")
    print("=" * 60)
    print("✅ Listo. Ya puedes construir el dashboard sobre estos datos.")

    conn.close()


if __name__ == "__main__":
    main()
