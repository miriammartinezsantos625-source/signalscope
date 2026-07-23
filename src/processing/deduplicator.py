"""
deduplicator.py — Elimina eventos duplicados entre fuentes.

La misma noticia (p.ej. una retirada de mercado) puede llegar por varios
canales a la vez: por el RSS de MedWatch y por el endpoint enforcement de
openFDA. Son el mismo evento pero con texto ligeramente distinto.

Para detectarlos creamos una "huella" (fingerprint): una firma que es igual
para eventos que consideramos el mismo. Si dos comparten huella -> duplicados.
"""

import re

from src.processing import normalizer


# Cuántas palabras del título usamos para la huella.
# Trade-off: MENOS palabras detecta más duplicados (pero puede fusionar por
# error noticias que empiezan igual); MÁS palabras es más estricto.
# 5 funciona bien porque las fuentes suelen divergir a partir de ahí.
PALABRAS_TITULO = 5


def _solo_palabras(texto):
    """Deja solo letras/números y espacios (quita ':', '(', etc.) en minúsculas.
    Así 'Expansion:' y 'expansion' cuentan como la misma palabra."""
    return re.sub(r"[^a-z0-9 ]", " ", texto.lower())


def fingerprint(evento):
    """
    Construye la huella de un evento a partir de:
      tipo de evento + fecha + las primeras palabras del título (sin puntuación).
    Dos eventos con la misma huella se consideran el mismo.
    """
    tipo = (evento.get("event_type") or "").lower()
    fecha = evento.get("event_date") or ""

    titulo = normalizer.normalize_text(evento.get("title")) or ""
    # Quitamos puntuación y nos quedamos con las primeras palabras
    primeras = " ".join(_solo_palabras(titulo).split()[:PALABRAS_TITULO])

    return f"{tipo}|{fecha}|{primeras}"


def deduplicate(eventos):
    """
    Recibe una lista de eventos (de varias fuentes mezcladas) y devuelve
    otra lista sin duplicados, conservando el PRIMERO de cada huella.
    """
    vistos = set()
    unicos = []

    for ev in eventos:
        huella = fingerprint(ev)
        if huella in vistos:
            continue          # ya teníamos uno igual -> lo saltamos
        vistos.add(huella)
        unicos.append(ev)

    return unicos


# ------------------------------------------------------------------
# Prueba: "python -m src.processing.deduplicator"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Simulamos la MISMA retirada llegando por dos fuentes con títulos distintos
    eventos = [
        {"event_type": "recall", "event_date": "2026-06-18",
         "title": "Catheter Recall Expansion: Medline Industries Removes Catheters",
         "source": "rss_medwatch"},
        {"event_type": "recall", "event_date": "2026-06-18",
         "title": "Catheter Recall Expansion: Medline Industries (enforcement report)",
         "source": "openfda"},   # MISMA noticia, otra fuente
        {"event_type": "safety_alert", "event_date": "2026-06-16",
         "title": "Early Alert: Convenience Kit Issue from Windstone Medical",
         "source": "rss_medwatch"},   # noticia DIFERENTE
    ]

    print(f"Eventos de entrada: {len(eventos)}")
    unicos = deduplicate(eventos)
    print(f"Eventos tras deduplicar: {len(unicos)}\n")
    for ev in unicos:
        print(f"  - [{ev['event_date']}] {ev['title'][:55]}... ({ev['source']})")
