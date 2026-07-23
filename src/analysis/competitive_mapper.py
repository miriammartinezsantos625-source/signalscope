"""
competitive_mapper.py — Mapa competitivo por indicación / clase terapéutica.

El corazón de la "competitive intelligence": en vez de fármacos sueltos,
muestra el panorama de una clase terapéutica:
  - quién llegó PRIMERO al mercado (ventaja first-mover),
  - quién está en AMBOS mercados (FDA + EMA) y quién tiene un gap,
  - el timeline de aprobaciones ordenado.

Entrada: la lista de fármacos ya cruzados FDA↔EMA (la que da drug_matcher).
Agrupamos por clase ATC (las 5 primeras posiciones identifican la subclase
farmacológica, p.ej. 'L01FF' = inhibidores de PD-1/PD-L1).
"""

from collections import defaultdict


def group_by_atc_class(drugs, niveles=5):
    """
    Agrupa fármacos por su clase ATC (primeros 'niveles' caracteres del código).
      'L01FF02' -> clase 'L01FF'
    Devuelve un diccionario {clase_atc: [fármacos]}.
    """
    grupos = defaultdict(list)
    for d in drugs:
        atc = d.get("atc_code")
        clave = atc[:niveles] if atc else "SIN_ATC"
        grupos[clave].append(d)
    return dict(grupos)


def build_landscape(drugs):
    """
    Construye el panorama competitivo: por cada clase ATC, los fármacos
    ordenados por fecha de aprobación, con su presencia de mercado.

    Devuelve un diccionario {clase_atc: {...resumen...}}.
    """
    landscape = {}

    for clase, miembros in group_by_atc_class(drugs).items():
        # Ordenamos por fecha de aprobación (los que no tienen fecha, al final)
        ordenados = sorted(
            miembros,
            key=lambda d: d.get("first_approval_date") or "9999-99-99"
        )

        # El primero con fecha válida es el "first to market"
        con_fecha = [d for d in ordenados if d.get("first_approval_date")]
        primero = con_fecha[0]["generic_name"] if con_fecha else None

        # Contamos presencia de mercado
        en_ambos = [d for d in miembros if d.get("source") == "both"]

        landscape[clase] = {
            "n_farmacos": len(miembros),
            "first_to_market": primero,
            "n_en_ambos_mercados": len(en_ambos),
            "timeline": [
                {
                    "generic_name": d.get("generic_name"),
                    "date": d.get("first_approval_date"),
                    "market": d.get("source"),
                    "company": d.get("company"),
                }
                for d in ordenados
            ],
        }

    return landscape


# ------------------------------------------------------------------
# Prueba: "python -m src.analysis.competitive_mapper"
# ------------------------------------------------------------------
if __name__ == "__main__":
    from src.ingestion.ema_loader import load_ema_medicines
    from src.processing.drug_matcher import match_drugs

    # Reutilizamos el flujo de la Sesión 2: cruzamos FDA + EMA
    fda_drugs = [
        {"generic_name": "pembrolizumab", "active_substance": "pembrolizumab",
         "atc_code": "L01FF02", "fda_application_number": "BLA125514",
         "first_approval_date": "2014-09-04", "company": "merck"},
        {"generic_name": "nivolumab", "active_substance": "nivolumab",
         "atc_code": "L01FF01", "fda_application_number": "BLA125554",
         "first_approval_date": "2014-12-22", "company": "bristol myers squibb"},
        {"generic_name": "cemiplimab", "active_substance": "cemiplimab",
         "atc_code": "L01FF06", "fda_application_number": "BLA761097",
         "first_approval_date": "2018-09-28", "company": "regeneron"},
    ]
    ema_drugs = load_ema_medicines()
    fusionados = match_drugs(fda_drugs, ema_drugs)

    landscape = build_landscape(fusionados)
    for clase, info in sorted(landscape.items()):
        print(f"=== Clase ATC {clase} "
              f"({info['n_farmacos']} fármacos, "
              f"{info['n_en_ambos_mercados']} en ambos mercados) ===")
        print(f"  🥇 Primero en el mercado: {info['first_to_market']}")
        print("  Timeline:")
        for item in info["timeline"]:
            mercado = {"both": "🌍", "fda": "🇺🇸", "ema": "🇪🇺"}.get(item["market"], "?")
            print(f"     {item['date'] or '    ?    '}  {mercado}  "
                  f"{item['generic_name']} ({item['company']})")
        print()
