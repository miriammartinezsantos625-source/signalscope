"""
test_ingestion.py — Pruebas de RED de la Sesión 2 (RSS de la FDA y DailyMed).

Hacen llamadas reales por internet, así que van marcadas como 'network'.
  Ejecutar solo estas:  pytest -m network
"""

import pytest

from src.ingestion import fda_rss_poller
from src.ingestion.dailymed_client import DailyMedClient
from src.processing import spl_parser

network = pytest.mark.network


@network
def test_rss_devuelve_eventos_con_formato_correcto():
    """El RSS de la FDA debe devolver eventos con los campos que esperamos."""
    eventos = fda_rss_poller.poll_all_feeds()
    assert len(eventos) > 0
    primero = eventos[0]
    # Comprobamos que tiene la "forma" de un evento de nuestra base de datos
    for campo in ("event_type", "title", "source", "source_url"):
        assert campo in primero


@network
def test_dailymed_encuentra_fichas_de_pembrolizumab():
    client = DailyMedClient()
    fichas = client.find_spls_by_drug("pembrolizumab", limit=3)
    assert len(fichas) > 0
    assert "setid" in fichas[0]


@network
def test_dailymed_descarga_y_parsea_una_ficha():
    """Flujo completo: descargar la ficha y extraer al menos una sección."""
    client = DailyMedClient()
    setid, xml = client.get_first_spl_xml("pembrolizumab")
    assert xml is not None
    secciones = spl_parser.parse_spl_sections(xml)
    # Una ficha de pembrolizumab debe tener, como mínimo, indicaciones
    assert "indications" in secciones
