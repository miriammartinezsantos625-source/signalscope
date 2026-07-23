"""
fda_rss_poller.py — Lector de los canales RSS de la FDA.

Un RSS es una "lista de titulares" que una web publica para que las máquinas
la lean. La FDA tiene varios canales; aquí leemos:
  - MedWatch: alertas de seguridad y eventos adversos.
  - Drugs: novedades sobre fármacos (aprobaciones, comunicados...).

"Poll" = consultar repetidamente. Este módulo pregunta "¿hay novedades?" y
devuelve cada entrada ya convertida al formato de evento de nuestra base de
datos (listo para insertar con database.insert_event).
"""

import time
import feedparser

from src.processing import normalizer


# Canales RSS de la FDA. A cada uno le asignamos el tipo de evento que
# representa, para clasificarlo al guardarlo.
FDA_FEEDS = [
    {
        "url": "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/medwatch/rss.xml",
        "source": "rss_medwatch",
        "event_type": "safety_alert",
    },
    {
        "url": "https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/drugs/rss.xml",
        "source": "rss_drugs",
        "event_type": "guidance",
    },
]


def _entry_to_event(entry, feed_info):
    """
    Convierte UNA entrada de un RSS en un diccionario con el formato de
    nuestra tabla regulatory_events. Limpia título y fecha con el normalizador.
    """
    # feedparser nos da la fecha ya troceada en 'published_parsed' (si existe).
    # La convertimos a texto 'YYYY-MM-DD'.
    event_date = None
    if getattr(entry, "published_parsed", None):
        event_date = time.strftime("%Y-%m-%d", entry.published_parsed)

    return {
        "drug_id": None,                       # se enlazará a un fármaco más adelante
        "event_type": feed_info["event_type"],
        "event_date": event_date,
        "title": normalizer.normalize_text(entry.get("title")),
        "summary": normalizer.normalize_text(entry.get("summary")),
        "source_url": entry.get("link"),
        "source": feed_info["source"],
        "raw_data": None,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def poll_feed(feed_info):
    """
    Lee UN canal RSS y devuelve sus entradas como lista de eventos.
    Si el canal falla (sin internet, URL caída), devuelve lista vacía
    en vez de romper toda la ingesta.
    """
    parsed = feedparser.parse(feed_info["url"])

    # 'bozo' lo pone feedparser a 1 si hubo algún problema leyendo el feed.
    if parsed.bozo and not parsed.entries:
        print(f"  ⚠️  No se pudo leer el feed: {feed_info['source']}")
        return []

    return [_entry_to_event(entry, feed_info) for entry in parsed.entries]


def poll_all_feeds():
    """Lee TODOS los canales configurados y junta todos los eventos."""
    eventos = []
    for feed_info in FDA_FEEDS:
        eventos.extend(poll_feed(feed_info))
    return eventos


# ------------------------------------------------------------------
# Prueba real: "python -m src.ingestion.fda_rss_poller"
# ------------------------------------------------------------------
if __name__ == "__main__":
    print("Leyendo canales RSS de la FDA...\n")
    eventos = poll_all_feeds()
    print(f"Total de entradas encontradas: {len(eventos)}\n")
    for ev in eventos[:5]:   # mostramos solo las 5 primeras
        print(f"  [{ev['event_date']}] ({ev['source']})")
        print(f"     {ev['title']}\n")
