"""
test_session5.py — Pruebas del flujo de datos y del buscador en vivo
(capa de lectura dashboard_data + signal_detector.analyze_drug), y blindaje
de los bugs cazados en la auditoría de QA.

IDEA CLAVE: no tocamos ni la red (openFDA) ni Streamlit. Usamos:
  - una base de datos SQLite TEMPORAL (de usar y tirar) para cada prueba, y
  - un "cliente openFDA falso" (FakeOpenFDA) que devuelve conteos fijos.

Así probamos NUESTRA lógica (anti-duplicados, criterio de Evans, sanitizado,
guardado) de forma rápida y reproducible.

Ejecutar:  pytest tests/test_session5.py -v
"""

import os
import tempfile

import pytest

from src.processing import database as db
from src.output import dashboard_data as data
from src.analysis import signal_detector as sd


# ==================================================================
# Utilidades: BD temporal y cliente openFDA falso
# ==================================================================

@pytest.fixture
def conn():
    """Una base de datos nueva y vacía para cada prueba (se borra al acabar)."""
    ruta = os.path.join(tempfile.mkdtemp(), "test.db")
    db.init_db(ruta)
    c = data.abrir_conexion(ruta)
    yield c
    c.close()


class FakeOpenFDA:
    """
    Cliente openFDA falso: devuelve conteos fijos según el tipo de búsqueda,
    sin tocar internet. Permite probar analyze_drug de forma determinista.
    """
    def __init__(self):
        self.llamadas = 0

    def _get(self, endpoint, params):
        self.llamadas += 1
        # Consulta 'count' -> top reacciones
        if "count" in params:
            return {"results": [
                {"term": "NAUSEA", "count": 500},
                {"term": "HEADACHE", "count": 300},
            ]}
        search = params.get("search", "")
        if " AND " in search:                    # fármaco + reacción (a)
            total = 80
        elif "reactionmeddrapt:*" in search:     # total global (n)
            total = 1_000_000
        elif "medicinalproduct" in search:       # total del fármaco (a_b)
            total = 1000
        elif "reactionmeddrapt:" in search:      # reacción en cualquiera (a_c)
            total = 2000
        else:
            total = 0
        return {"meta": {"results": {"total": total}}}


# ==================================================================
# B4 — Sanitizado del nombre del fármaco (sin red)
# ==================================================================

def test_sanitizar_nombre_quita_comillas_y_barras():
    assert sd._sanitizar_nombre('KEY"TRUDA') == "KEYTRUDA"
    assert sd._sanitizar_nombre("olaparib\\") == "olaparib"
    assert sd._sanitizar_nombre('  keytruda  ') == "keytruda"
    # La query resultante siempre tiene solo las 2 comillas envolventes
    nombre = sd._sanitizar_nombre('a"b"c')
    assert '"' not in nombre


# ==================================================================
# analyze_drug — con cliente falso (sin red)
# ==================================================================

def test_analyze_drug_devuelve_senales_ordenadas_por_prr():
    resultados = sd.analyze_drug(FakeOpenFDA(), "TESTDRUG", top_n=2)
    assert len(resultados) == 2
    reacciones = {r["reaction"] for r in resultados}
    assert reacciones == {"NAUSEA", "HEADACHE"}
    # Todas traen las claves que el dashboard espera
    for r in resultados:
        for clave in ("reaction", "prr", "ror", "chi2", "a", "is_signal"):
            assert clave in r
    # Ordenadas de mayor a menor PRR (None al final)
    prrs = [r["prr"] for r in resultados if r["prr"] is not None]
    assert prrs == sorted(prrs, reverse=True)


def test_analyze_drug_sin_reacciones_devuelve_lista_vacia():
    class Vacio:
        def _get(self, endpoint, params):
            return {"results": []} if "count" in params else {"meta": {}}
    assert sd.analyze_drug(Vacio(), "X") == []


# ==================================================================
# Filtros de subgrupo (sexo / edad / fecha) — sin red
# ==================================================================

class RecordingOpenFDA:
    """Fake que GUARDA todas las búsquedas para poder inspeccionarlas."""
    def __init__(self):
        self.searches = []

    def _get(self, endpoint, params):
        self.searches.append(params.get("search", ""))
        if "count" in params:
            return {"results": [{"term": "NAUSEA", "count": 500}]}
        return {"meta": {"results": {"total": 10}}}


def test_build_filters_construye_las_clausulas_correctas():
    # Sin argumentos = sin filtro (comportamiento de siempre)
    assert sd.build_filters() == []
    # Sexo
    assert sd.build_filters(sex="female") == ["patient.patientsex:2"]
    assert sd.build_filters(sex="male") == ["patient.patientsex:1"]
    # Edad: añade la unidad 801 (años) + el rango
    edad = sd.build_filters(age_min=18, age_max=65)
    assert "patient.patientonsetageunit:801" in edad
    assert "patient.patientonsetage:[18 TO 65]" in edad
    # Fecha
    assert sd.build_filters(date_from="20200101", date_to="20231231") == [
        "receivedate:[20200101 TO 20231231]"
    ]


def test_analyze_drug_aplica_el_filtro_a_todas_las_consultas():
    """El subgrupo debe aplicarse a las CUATRO celdas: todas las búsquedas de
    conteo tienen que llevar las cláusulas de sexo y edad."""
    client = RecordingOpenFDA()
    filtros = sd.build_filters(sex="female", age_min=18, age_max=65)
    sd.analyze_drug(client, "TESTDRUG", top_n=1, filter_clauses=filtros)

    consultas = [s for s in client.searches if s]
    assert consultas, "debería haberse hecho al menos una consulta"
    for s in consultas:
        assert "patient.patientsex:2" in s
        assert "patient.patientonsetage:[18 TO 65]" in s


def test_analyze_drug_sin_filtros_no_anade_clausulas():
    """Sin filtros, las búsquedas no llevan campos de sexo/edad/fecha."""
    client = RecordingOpenFDA()
    sd.analyze_drug(client, "TESTDRUG", top_n=1)
    for s in client.searches:
        assert "patientsex" not in s
        assert "patientonsetage" not in s
        assert "receivedate" not in s


# ==================================================================
# B1 — Anti-duplicados (fármacos y señales)
# ==================================================================

def test_insert_drug_no_duplica(conn):
    farmaco = {"generic_name": "pembrolizumab", "source": "fda"}
    id1 = db.insert_drug(conn, farmaco)
    id2 = db.insert_drug(conn, farmaco)
    assert id1 == id2
    assert db.count_rows(conn, "drugs") == 1


def test_insert_signal_actualiza_en_vez_de_duplicar(conn):
    did = db.insert_drug(conn, {"generic_name": "x", "source": "fda"})
    db.insert_signal(conn, {"drug_id": did, "adverse_event": "NAUSEA",
                            "report_count": 10, "prr": 3.0, "ror": 3.1, "chi2": 9.0})
    db.insert_signal(conn, {"drug_id": did, "adverse_event": "NAUSEA",
                            "report_count": 10, "prr": 5.5, "ror": 5.6, "chi2": 20.0})
    assert db.count_rows(conn, "safety_signals") == 1
    prr = conn.execute(
        "SELECT prr FROM safety_signals WHERE drug_id=? AND adverse_event='NAUSEA'",
        (did,),
    ).fetchone()[0]
    assert prr == 5.5   # se quedó el valor recalculado


def test_guardar_senales_farmaco_dos_veces_no_duplica(conn):
    resultados = sd.analyze_drug(FakeOpenFDA(), "TESTDRUG", top_n=2)
    n1 = data.guardar_senales_farmaco(conn, "TESTDRUG", resultados)
    data.guardar_senales_farmaco(conn, "TESTDRUG", resultados)   # otra vez
    assert n1 == 2
    assert db.count_rows(conn, "drugs") == 1          # no duplica el fármaco
    assert db.count_rows(conn, "safety_signals") == 2  # ni las señales


# ==================================================================
# B6 — Criterio de Evans COMPLETO (PRR + Chi² + casos) en la capa de lectura
# ==================================================================

def test_es_senal_exige_chi2(conn):
    did = db.insert_drug(conn, {"generic_name": "x", "source": "fda"})
    # PRR y casos OK, pero Chi² bajo -> NO es señal
    db.insert_signal(conn, {"drug_id": did, "adverse_event": "MILD",
                            "report_count": 10, "prr": 2.5, "ror": 2.6, "chi2": 1.0})
    # Todo OK -> SÍ es señal
    db.insert_signal(conn, {"drug_id": did, "adverse_event": "SEVERE",
                            "report_count": 50, "prr": 30.0, "ror": 31.0, "chi2": 50.0})
    df = data.get_signals_df(conn).set_index("evento_adverso")
    assert bool(df.loc["MILD", "es_senal"]) is False
    assert bool(df.loc["SEVERE", "es_senal"]) is True


def test_chi2_nulo_se_tolera(conn):
    """Señales guardadas sin chi2 (NULL) se siguen mostrando como señal."""
    did = db.insert_drug(conn, {"generic_name": "x", "source": "fda"})
    db.insert_signal(conn, {"drug_id": did, "adverse_event": "LEGACY",
                            "report_count": 50, "prr": 10.0, "ror": 11.0})  # sin chi2
    df = data.get_signals_df(conn).set_index("evento_adverso")
    assert bool(df.loc["LEGACY", "es_senal"]) is True
    assert data.get_kpis(conn)["n_senales_alerta"] == 1


# ==================================================================
# Capa de lectura — KPIs y eventos
# ==================================================================

def test_get_kpis_cuenta_bien(conn):
    db.insert_drug(conn, {"generic_name": "a", "source": "fda"})
    db.insert_event(conn, {"event_type": "approval", "title": "T1",
                           "event_date": "2026-06-01"})
    db.insert_event(conn, {"event_type": "recall", "title": "T2",
                           "event_date": "2026-06-10"})
    kpis = data.get_kpis(conn)
    assert kpis["n_farmacos"] == 1
    assert kpis["n_eventos"] == 2
    assert kpis["ultimo_evento"] == "2026-06-10"
