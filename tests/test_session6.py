"""
test_session6.py — Pruebas de la generación de informes (src/output/reporting.py)
y blindaje de los bugs de la auditoría relacionados con los PDF.

Como en la Sesión 4/5: sin red y sin Ollama real. Usamos una base de datos
temporal con datos de muestra y un LLM falso inyectado.

Ejecutar:  pytest tests/test_session6.py -v
"""

import os
import tempfile
from io import BytesIO

import pytest

from src.processing import database as db
from src.output import dashboard_data as data
from src.output import reporting


# ==================================================================
# Dobles de prueba y BD temporal con datos de muestra
# ==================================================================

class FakeLLM:
    """LLM falso disponible que devuelve un resumen fijo."""
    def is_available(self):
        return True

    def generate(self, prompt, system=None, fmt=None):
        return "Resumen ejecutivo de prueba."


class OllamaApagado:
    """LLM falso que simula Ollama apagado (fuerza el fallback por reglas)."""
    def is_available(self):
        return False

    def generate(self, prompt, system=None, fmt=None):
        raise RuntimeError("no debería llamarse")


@pytest.fixture
def conn():
    ruta = os.path.join(tempfile.mkdtemp(), "test.db")
    db.init_db(ruta)
    c = data.abrir_conexion(ruta)
    did = db.insert_drug(c, {"generic_name": "pembrolizumab", "source": "fda"})
    db.insert_signal(c, {"drug_id": did, "adverse_event": "MYOCARDITIS",
                         "report_count": 100, "prr": 34.97, "ror": 35.0, "chi2": 200.0})
    db.insert_event(c, {"event_type": "recall", "title": "Recall X",
                        "event_date": "2026-06-10",
                        "raw_data": {"recalling_firm": "ACME Pharma",
                                     "product_description": "Tablet 10mg",
                                     "reason_for_recall": "Contamination"}})
    db.insert_event(c, {"event_type": "approval", "title": "Approval Y",
                        "event_date": "2026-06-05",
                        "raw_data": {"openfda": {"brand_name": ["KEYTRUDA"]},
                                     "sponsor_name": "Merck"}})
    yield c
    c.close()


# ==================================================================
# B7 — _pdf_safe deja el texto seguro para fuentes PDF estándar
# ==================================================================

def test_pdf_safe_normaliza_simbolos():
    assert reporting._pdf_safe("PRR ≥ 2 y ≤ 5") == "PRR >= 2 y <= 5"
    assert reporting._pdf_safe("guion — y comillas “x”") == 'guion - y comillas "x"'


def test_pdf_safe_sustituye_no_representables_por_interrogante():
    # Caracteres fuera de CP1252 (griego, chino) -> '?' (no rompe el PDF)
    salida = reporting._pdf_safe("β药")
    assert salida == "??"
    # Y el resultado siempre es codificable en CP1252
    salida.encode("cp1252")   # no debe lanzar


# ==================================================================
# B10 (regresión) — _espaciado usa espacios duros (nbsp), no normales
# ==================================================================

def test_espaciado_usa_nbsp():
    salida = reporting._espaciado("AB CD")
    assert "\xa0" in salida          # hay espacios duros
    assert "A\xa0B" in salida        # nbsp entre letras de la misma palabra


# ==================================================================
# Contenido del informe + generación Word/PDF
# ==================================================================

def test_recopilar_contenido_estructura(conn):
    contenido = reporting.recopilar_contenido(conn, llm=FakeLLM())
    assert contenido["resumen_ejecutivo"] == "Resumen ejecutivo de prueba."
    assert len(contenido["senales"]) == 1
    assert len(contenido["recalls"]) == 1
    assert contenido["recalls"][0]["empresa"] == "ACME Pharma"
    assert len(contenido["aprobaciones"]) == 1
    assert contenido["aprobaciones"][0]["producto"] == "KEYTRUDA"


def test_resumen_ejecutivo_fallback_si_ollama_apagado(conn):
    contenido = reporting.recopilar_contenido(conn, llm=OllamaApagado())
    # Cae al resumen por reglas, que menciona el número de señales
    assert "safety signals" in contenido["resumen_ejecutivo"]


def test_genera_word_y_pdfs_en_memoria(conn):
    contenido = reporting.recopilar_contenido(conn, llm=FakeLLM())
    for pintor in (reporting.a_word, reporting.a_pdf, reporting.a_pdf_excelia):
        buf = BytesIO()
        pintor(contenido, buf)
        assert len(buf.getvalue()) > 0


def test_pdf_no_rompe_con_caracteres_raros(conn):
    """Un nombre de producto con caracteres no-CP1252 no debe romper el PDF."""
    contenido = reporting.recopilar_contenido(conn, llm=FakeLLM())
    contenido["recalls"][0]["producto"] = "Tableta β 药品 — lote"
    buf = BytesIO()
    reporting.a_pdf_excelia(contenido, buf)
    assert len(buf.getvalue()) > 0


def test_prioridad_alta_si_prr_muy_alto(conn):
    contenido = reporting.recopilar_contenido(conn, llm=FakeLLM())
    # PRR 34.97 >= 10 -> prioridad Alta (ahora "High" en inglés)
    assert contenido["senales"][0]["prioridad"] == "High"
