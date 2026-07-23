"""
test_session2.py — Pruebas rápidas (sin internet) de los módulos de la Sesión 2:
ema_loader, drug_matcher, deduplicator y spl_parser.

Ejecutar:  pytest tests/test_session2.py -v
"""

from src.ingestion import ema_loader
from src.processing import drug_matcher, deduplicator, spl_parser


# ==================================================================
# ema_loader — carga del CSV de la EMA
# ==================================================================

def test_ema_loader_carga_el_csv_de_muestra():
    meds = ema_loader.load_ema_medicines("data/ema_medicines_sample.csv")
    assert len(meds) == 5                      # el CSV tiene 5 filas
    nombres = [m["generic_name"] for m in meds]
    assert "pembrolizumab" in nombres


def test_ema_loader_normaliza_nombres_y_fechas():
    meds = ema_loader.load_ema_medicines("data/ema_medicines_sample.csv")
    keytruda = next(m for m in meds if m["generic_name"] == "pembrolizumab")
    assert keytruda["generic_name"] == "pembrolizumab"   # en minúsculas
    assert keytruda["first_approval_date"] == "2015-07-17"  # fecha ISO
    assert keytruda["source"] == "ema"


# ==================================================================
# drug_matcher — cruce FDA <-> EMA
# ==================================================================

def test_matcher_fusiona_farmaco_en_ambas_fuentes():
    fda = [{"generic_name": "pembrolizumab", "active_substance": "pembrolizumab",
            "fda_application_number": "BLA125514"}]
    ema = [{"generic_name": "pembrolizumab", "active_substance": "pembrolizumab",
            "ema_product_number": "EMEA/H/C/003820"}]
    resultado = drug_matcher.match_drugs(fda, ema)

    assert len(resultado) == 1                 # se fusionaron en uno
    assert resultado[0]["source"] == "both"
    assert resultado[0]["fda_application_number"] == "BLA125514"
    assert resultado[0]["ema_product_number"] == "EMEA/H/C/003820"


def test_matcher_conserva_los_que_estan_en_una_sola_fuente():
    fda = [{"generic_name": "cemiplimab", "active_substance": "cemiplimab"}]
    ema = [{"generic_name": "durvalumab", "active_substance": "durvalumab"}]
    resultado = drug_matcher.match_drugs(fda, ema)

    assert len(resultado) == 2                 # no hay pareja, se quedan los 2
    fuentes = {d["generic_name"]: d["source"] for d in resultado}
    assert fuentes["cemiplimab"] == "fda"
    assert fuentes["durvalumab"] == "ema"


def test_matcher_fecha_aprobacion_es_la_mas_antigua():
    fda = [{"active_substance": "pembrolizumab", "first_approval_date": "2014-09-04"}]
    ema = [{"active_substance": "pembrolizumab", "first_approval_date": "2015-07-17"}]
    resultado = drug_matcher.match_drugs(fda, ema)
    assert resultado[0]["first_approval_date"] == "2014-09-04"   # la anterior


# ==================================================================
# deduplicator — eliminar eventos repetidos
# ==================================================================

def test_dedup_detecta_misma_noticia_con_titulo_distinto():
    eventos = [
        {"event_type": "recall", "event_date": "2026-06-18",
         "title": "Catheter Recall Expansion: Medline Industries Removes Catheters"},
        {"event_type": "recall", "event_date": "2026-06-18",
         "title": "Catheter Recall Expansion: Medline Industries (enforcement report)"},
    ]
    assert len(deduplicator.deduplicate(eventos)) == 1   # se reconocen iguales


def test_dedup_no_fusiona_noticias_diferentes():
    eventos = [
        {"event_type": "recall", "event_date": "2026-06-18",
         "title": "Catheter Recall Expansion: Medline Industries"},
        {"event_type": "safety_alert", "event_date": "2026-06-16",
         "title": "Early Alert: Convenience Kit Issue from Windstone Medical"},
    ]
    assert len(deduplicator.deduplicate(eventos)) == 2   # son distintas


# ==================================================================
# spl_parser — extracción de secciones de un XML de prueba
# ==================================================================

# Un XML mínimo en formato SPL (con su namespace y una sección de indicaciones).
SPL_DE_PRUEBA = b"""<?xml version="1.0" encoding="UTF-8"?>
<document xmlns="urn:hl7-org:v3">
  <component><structuredBody><component>
    <section>
      <code code="34067-9" codeSystem="2.16.840.1.113883.6.1"/>
      <title>INDICATIONS AND USAGE</title>
      <text>El farmaco de prueba esta indicado para el melanoma.</text>
    </section>
  </component></structuredBody></component>
</document>"""


def test_spl_parser_extrae_seccion_por_codigo_loinc():
    secciones = spl_parser.parse_spl_sections(SPL_DE_PRUEBA)
    assert "indications" in secciones                  # reconoció el código 34067-9
    assert "melanoma" in secciones["indications"]      # extrajo el texto


def test_spl_parser_xml_vacio_devuelve_diccionario_vacio():
    assert spl_parser.parse_spl_sections(b"") == {}
    assert spl_parser.parse_spl_sections(None) == {}
