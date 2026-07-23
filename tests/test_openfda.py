"""
test_openfda.py — Pruebas del cliente de openFDA.

ATENCIÓN: estas pruebas hacen llamadas REALES por internet a la FDA.
Necesitan conexión. Por eso las marcamos como "network": así puedes
ejecutarlas aparte o saltártelas si estás sin internet.

  Ejecutar TODO menos las de red:   pytest -m "not network"
  Ejecutar SOLO las de red:         pytest -m network
"""

import pytest
from src.ingestion.openfda_client import OpenFDAClient


# 'pytest.mark.network' es una etiqueta que ponemos a las pruebas que
# usan internet, para poder filtrarlas. Se declara en pytest.ini.
network = pytest.mark.network


@network
def test_recalls_recientes_devuelve_lista():
    """La FDA debe devolvernos una lista de recalls (puede estar vacía)."""
    client = OpenFDAClient()
    recalls = client.get_recent_recalls(days=60, limit=3)
    assert isinstance(recalls, list)   # nos devolvió una lista


@network
def test_busqueda_sin_resultados_no_rompe():
    """
    Una búsqueda imposible debe devolver lista vacía, NO un error.
    (Comprobamos que el manejo del 404 funciona.)
    """
    client = OpenFDAClient()
    resultados = client.search_enforcement(
        search='recalling_firm:"EMPRESA_QUE_NO_EXISTE_XYZ123"', limit=1
    )
    assert resultados == []


@network
def test_eventos_adversos_de_un_farmaco():
    """Pedir eventos adversos de un fármaco real debe devolver resultados."""
    client = OpenFDAClient()
    eventos = client.get_events_for_drug("aspirin", limit=2)
    assert isinstance(eventos, list)
    assert len(eventos) > 0   # aspirina tiene eventos de sobra en FAERS
