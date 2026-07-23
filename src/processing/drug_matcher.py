"""
drug_matcher.py — Empareja el mismo fármaco entre FDA y EMA.

Un fármaco aprobado en EE.UU. y en Europa llega como DOS registros separados
(uno de openFDA, otro del CSV de la EMA). Aquí los fusionamos en uno solo
usando la SUSTANCIA ACTIVA como puente (p.ej. 'pembrolizumab'), porque es lo
único que es igual en ambas agencias.

Resultado: cada fármaco con su doble identidad regulatoria y source='both'
cuando está en las dos fuentes.
"""

from src.processing import normalizer


def _clave(drug):
    """
    Clave de emparejamiento: la sustancia activa normalizada. Si falta,
    usamos el nombre genérico. Dos registros con la misma clave = mismo fármaco.
    """
    base = drug.get("active_substance") or drug.get("generic_name")
    return normalizer.normalize_drug_name(base)


def _fusionar(fda, ema):
    """Combina un registro FDA y uno EMA del mismo fármaco en uno solo."""
    def primero(*valores):
        """Devuelve el primer valor que no esté vacío."""
        for v in valores:
            if v:
                return v
        return None

    # Para la fecha de primera aprobación, nos quedamos con la MÁS ANTIGUA
    fechas = [d.get("first_approval_date") for d in (fda, ema)
              if d.get("first_approval_date")]
    primera_aprobacion = min(fechas) if fechas else None

    return {
        "generic_name": primero(fda.get("generic_name"), ema.get("generic_name")),
        "brand_names": primero(fda.get("brand_names"), ema.get("brand_names")),
        "active_substance": primero(fda.get("active_substance"), ema.get("active_substance")),
        "atc_code": primero(ema.get("atc_code"), fda.get("atc_code")),   # el ATC suele venir de la EMA
        "fda_application_number": fda.get("fda_application_number"),
        "ema_product_number": ema.get("ema_product_number"),
        "therapeutic_area": primero(fda.get("therapeutic_area"), ema.get("therapeutic_area")),
        "first_approval_date": primera_aprobacion,
        "company": primero(fda.get("company"), ema.get("company")),
        "source": "both",
    }


def match_drugs(fda_drugs, ema_drugs):
    """
    Cruza dos listas de fármacos (FDA y EMA) y devuelve una lista única donde:
      - los que están en ambas fuentes aparecen fusionados (source='both')
      - los que están solo en una conservan su source original ('fda' o 'ema')
    """
    # Indexamos los de la EMA por su clave para buscarlos rápido
    ema_por_clave = {_clave(d): d for d in ema_drugs}
    ema_usados = set()

    resultado = []

    # 1. Recorremos los de la FDA; si hay pareja en la EMA, fusionamos
    for fda in fda_drugs:
        clave = _clave(fda)
        if clave in ema_por_clave:
            resultado.append(_fusionar(fda, ema_por_clave[clave]))
            ema_usados.add(clave)
        else:
            resultado.append({**fda, "source": "fda"})

    # 2. Añadimos los de la EMA que no tuvieron pareja
    for ema in ema_drugs:
        if _clave(ema) not in ema_usados:
            resultado.append({**ema, "source": "ema"})

    return resultado


# ------------------------------------------------------------------
# Prueba: "python -m src.processing.drug_matcher"
# ------------------------------------------------------------------
if __name__ == "__main__":
    from src.ingestion.ema_loader import load_ema_medicines

    # Lado FDA: datos reales de aprobaciones (lo que daría openfda_client procesado)
    fda_drugs = [
        {"generic_name": "pembrolizumab", "active_substance": "pembrolizumab",
         "brand_names": "KEYTRUDA", "fda_application_number": "BLA125514",
         "therapeutic_area": "oncology", "first_approval_date": "2014-09-04",
         "company": "merck"},
        {"generic_name": "nivolumab", "active_substance": "nivolumab",
         "brand_names": "OPDIVO", "fda_application_number": "BLA125554",
         "therapeutic_area": "oncology", "first_approval_date": "2014-12-22",
         "company": "bristol myers squibb"},
        {"generic_name": "cemiplimab", "active_substance": "cemiplimab",
         "brand_names": "LIBTAYO", "fda_application_number": "BLA761097",
         "therapeutic_area": "oncology", "first_approval_date": "2018-09-28",
         "company": "regeneron"},   # este NO está en el CSV EMA -> solo FDA
    ]

    ema_drugs = load_ema_medicines()
    fusionados = match_drugs(fda_drugs, ema_drugs)

    print(f"FDA: {len(fda_drugs)} · EMA: {len(ema_drugs)} "
          f"-> {len(fusionados)} fármacos únicos tras el cruce\n")
    for d in fusionados:
        marca = {"both": "🌍 AMBAS", "fda": "🇺🇸 solo FDA", "ema": "🇪🇺 solo EMA"}[d["source"]]
        print(f"  {marca:14} {d['generic_name']:15} "
              f"FDA={d.get('fda_application_number') or '—':10} "
              f"EMA={d.get('ema_product_number') or '—'}")
