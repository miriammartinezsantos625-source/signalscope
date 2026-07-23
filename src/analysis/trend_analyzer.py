"""
trend_analyzer.py — Tendencias en el conjunto de eventos regulatorios.

Pasa del dato suelto al panorama: agrupa y cuenta los eventos guardados para
responder preguntas como:
  - ¿Qué tipos de evento son más frecuentes?
  - ¿Qué áreas terapéuticas tienen más actividad?
  - ¿Qué está AUMENTANDO respecto al periodo anterior? (eso es una tendencia)

Usamos collections.Counter, que cuenta apariciones automáticamente.
"""

from collections import Counter


def count_by_field(eventos, campo):
    """
    Cuenta cuántos eventos hay por cada valor de un campo.
      count_by_field(eventos, "event_type")
      -> [("safety_alert", 12), ("approval", 5), ...]   (de mayor a menor)
    Los eventos sin ese campo se ignoran.
    """
    valores = [ev.get(campo) for ev in eventos if ev.get(campo)]
    return Counter(valores).most_common()


def count_by_month(eventos):
    """
    Cuenta eventos por mes (a partir de event_date 'YYYY-MM-DD').
      -> [("2026-05", 8), ("2026-06", 14), ...]   (ordenado por fecha)
    """
    meses = []
    for ev in eventos:
        fecha = ev.get("event_date")
        if fecha and len(fecha) >= 7:
            meses.append(fecha[:7])     # nos quedamos con 'YYYY-MM'
    # sorted() para orden cronológico (no por frecuencia)
    return sorted(Counter(meses).items())


def rising_categories(eventos_antes, eventos_despues, campo="event_type"):
    """
    Compara dos periodos y devuelve, por categoría, cuánto cambió.
    Un número positivo = está aumentando (tendencia al alza).
      -> [("safety_alert", +7), ("recall", +2), ("approval", -1), ...]
    """
    antes = dict(count_by_field(eventos_antes, campo))
    despues = dict(count_by_field(eventos_despues, campo))

    categorias = set(antes) | set(despues)
    cambios = [(cat, despues.get(cat, 0) - antes.get(cat, 0)) for cat in categorias]

    # Ordenamos de mayor subida a mayor bajada
    return sorted(cambios, key=lambda x: x[1], reverse=True)


def summarize_trends(eventos):
    """Resumen rápido del conjunto de eventos, listo para un informe."""
    return {
        "total_eventos": len(eventos),
        "por_tipo": count_by_field(eventos, "event_type"),
        "por_area": count_by_field(eventos, "therapeutic_area"),
        "por_fuente": count_by_field(eventos, "source"),
        "por_mes": count_by_month(eventos),
    }


# ------------------------------------------------------------------
# Prueba: "python -m src.analysis.trend_analyzer"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Conjunto de eventos de ejemplo (como los que tendríamos guardados)
    eventos = [
        {"event_type": "safety_alert", "therapeutic_area": "oncology", "event_date": "2026-06-18", "source": "rss_medwatch"},
        {"event_type": "safety_alert", "therapeutic_area": "oncology", "event_date": "2026-06-16", "source": "rss_medwatch"},
        {"event_type": "approval", "therapeutic_area": "cardiology", "event_date": "2026-06-10", "source": "openfda"},
        {"event_type": "recall", "therapeutic_area": "oncology", "event_date": "2026-05-28", "source": "openfda"},
        {"event_type": "approval", "therapeutic_area": "oncology", "event_date": "2026-05-15", "source": "openfda"},
    ]

    print("=== Resumen de tendencias ===")
    resumen = summarize_trends(eventos)
    for clave, valor in resumen.items():
        print(f"  {clave}: {valor}")

    # Tendencia: comparamos mayo (antes) con junio (después)
    print("\n=== ¿Qué sube de mayo a junio? ===")
    mayo = [e for e in eventos if e["event_date"].startswith("2026-05")]
    junio = [e for e in eventos if e["event_date"].startswith("2026-06")]
    for categoria, cambio in rising_categories(mayo, junio):
        flecha = "📈" if cambio > 0 else "📉" if cambio < 0 else "➡️"
        print(f"  {flecha} {categoria}: {cambio:+d}")
