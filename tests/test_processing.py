"""
test_processing.py — Pruebas del normalizador y la base de datos.

Estas pruebas NO necesitan internet: son rápidas y se pueden ejecutar
siempre. Comprueban que, dada una entrada conocida, sale el resultado
esperado.

Ejecutar todos los tests:   pytest
Ejecutar solo este archivo: pytest tests/test_processing.py -v
"""

from src.processing import normalizer
from src.processing import database


# ==================================================================
# Tests del NORMALIZADOR
# ==================================================================
# La instrucción clave es 'assert': significa "afirmo que esto es verdad".
# Si lo que viene después de assert es falso, el test FALLA.

def test_normalize_drug_name_quita_espacios_y_minusculas():
    assert normalizer.normalize_drug_name("  PEMBROLIZUMAB ") == "pembrolizumab"


def test_normalize_drug_name_vacio_devuelve_none():
    assert normalizer.normalize_drug_name("") is None
    assert normalizer.normalize_drug_name(None) is None


def test_normalize_date_formato_openfda():
    # El formato típico de openFDA (año-mes-día pegado) -> ISO
    assert normalizer.normalize_date("20260615") == "2026-06-15"


def test_normalize_date_formato_us():
    assert normalizer.normalize_date("06/15/2026") == "2026-06-15"


def test_normalize_date_ya_correcta():
    assert normalizer.normalize_date("2026-06-15") == "2026-06-15"


def test_normalize_date_invalida_devuelve_none():
    # Algo que no es una fecha no debe romper nada, solo devolver None
    assert normalizer.normalize_date("no es una fecha") is None


def test_normalize_event_type_unifica_mayusculas():
    assert normalizer.normalize_event_type("RECALL") == "recall"


def test_normalize_event_type_desconocido_es_other():
    assert normalizer.normalize_event_type("loquesea") == "other"


# ==================================================================
# Tests de la BASE DE DATOS
# ==================================================================
# Aquí usamos un "fixture" de pytest: una pieza reutilizable que prepara
# algo para el test. En este caso, una base de datos temporal EN MEMORIA
# (":memory:"), que se crea limpia para cada test y desaparece al acabar.
# Así nunca tocamos tu base de datos real.

import pytest


@pytest.fixture
def conn():
    """Crea una base de datos temporal en memoria, limpia, para un test."""
    connection = database.get_connection(":memory:")
    connection.executescript(database.SCHEMA)   # crea las tablas
    yield connection                            # se la entrega al test
    connection.close()                          # limpieza al terminar


def test_insertar_y_leer_un_farmaco(conn):
    farmaco = {
        "generic_name": "pembrolizumab",
        "brand_names": ["Keytruda"],   # una lista: se guardará como JSON
        "active_substance": "pembrolizumab",
        "therapeutic_area": "oncology",
        "source": "fda",
    }
    nuevo_id = database.insert_drug(conn, farmaco)

    assert nuevo_id is not None              # nos devolvió un id
    farmacos = database.get_all_drugs(conn)
    assert len(farmacos) == 1               # hay exactamente 1 fármaco
    assert farmacos[0]["generic_name"] == "pembrolizumab"


def test_no_duplica_eventos_identicos(conn):
    evento = {
        "event_type": "approval",
        "event_date": "2026-06-15",
        "title": "Aprobación de prueba",
        "source": "openfda",
    }
    # Lo insertamos dos veces; la regla UNIQUE debe impedir el duplicado
    primero = database.insert_event(conn, evento)
    segundo = database.insert_event(conn, evento)

    assert primero is not None    # el primero se guardó
    assert segundo is None        # el segundo fue ignorado (duplicado)
    assert database.count_rows(conn, "regulatory_events") == 1
