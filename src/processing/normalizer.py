"""
normalizer.py — Limpieza y estandarización de datos.

Los datos que llegan de openFDA, DailyMed o EMA vienen en formatos distintos
e inconsistentes. Antes de guardarlos en la base de datos hay que dejarlos
todos en UN formato único. Eso evita duplicados falsos y permite comparar,
ordenar y filtrar correctamente.

Regla de oro: limpiar ANTES de guardar.
"""

from datetime import datetime


# ------------------------------------------------------------------
# Nombres de fármacos
# ------------------------------------------------------------------

def normalize_drug_name(name):
    """
    Estandariza el nombre de un fármaco.
      "  PEMBROLIZUMAB " -> "pembrolizumab"

    Pasos: quitar espacios sobrantes y pasar todo a minúsculas, para que
    distintas variantes del mismo nombre se consideren iguales.
    Devuelve None si la entrada está vacía.
    """
    if not name:
        return None
    return name.strip().lower()


# ------------------------------------------------------------------
# Fechas
# ------------------------------------------------------------------

def normalize_date(raw_date):
    """
    Convierte una fecha de cualquier formato conocido al estándar ISO
    'YYYY-MM-DD' (ej. '2026-06-15'), que es el que ordena y filtra bien.

      "20260615"   -> "2026-06-15"   (formato típico de openFDA)
      "06/15/2026" -> "2026-06-15"   (formato US)
      "2026-06-15" -> "2026-06-15"   (ya estaba bien)

    Devuelve None si no reconoce el formato (así nunca guardamos basura).
    """
    if not raw_date:
        return None

    raw_date = str(raw_date).strip()

    # Lista de formatos que sabemos interpretar. datetime.strptime intenta
    # encajar la fecha en cada patrón hasta que uno funciona.
    formatos_conocidos = [
        "%Y%m%d",      # 20260615  (openFDA)
        "%Y-%m-%d",    # 2026-06-15 (ISO, ya correcto)
        "%m/%d/%Y",    # 06/15/2026 (US)
        "%d/%m/%Y",    # 15/06/2026 (EU)
        "%B %d, %Y",   # June 15, 2026
    ]

    for fmt in formatos_conocidos:
        try:
            fecha = datetime.strptime(raw_date, fmt)
            return fecha.strftime("%Y-%m-%d")   # siempre devolvemos ISO
        except ValueError:
            continue   # no encajó con este formato, probamos el siguiente

    # Ningún formato funcionó
    return None


# ------------------------------------------------------------------
# Textos y categorías
# ------------------------------------------------------------------

def normalize_text(text):
    """
    Limpia un texto genérico: quita espacios sobrantes y colapsa los
    espacios múltiples en uno solo. No cambia mayúsculas/minúsculas
    (un título sí queremos leerlo tal cual).
      "Nueva   aprobación  " -> "Nueva aprobación"
    """
    if not text:
        return None
    return " ".join(text.split())


def normalize_company(name):
    """
    Estandariza el nombre de una empresa para poder agrupar por titular.
      " ASTRAZENECA AB " -> "astrazeneca ab"
    """
    if not name:
        return None
    return " ".join(name.split()).lower()


# Categorías de evento que usamos en la base de datos (las "oficiales")
EVENT_TYPES_VALIDOS = {
    "approval", "safety_alert", "recall", "label_change", "guidance"
}


def normalize_event_type(event_type):
    """
    Estandariza el tipo de evento a una de nuestras categorías oficiales.
      "RECALL" -> "recall"
    Si no es una categoría conocida, devuelve 'other' (en vez de fallar).
    """
    if not event_type:
        return "other"
    limpio = event_type.strip().lower().replace(" ", "_")
    return limpio if limpio in EVENT_TYPES_VALIDOS else "other"


# ------------------------------------------------------------------
# Prueba rápida: "python -m src.processing.normalizer"
# ------------------------------------------------------------------
if __name__ == "__main__":
    print("Pruebas del normalizador:")
    print(" nombre:", normalize_drug_name("  PEMBROLIZUMAB "))
    print(" fecha (openFDA):", normalize_date("20260615"))
    print(" fecha (US):", normalize_date("06/15/2026"))
    print(" fecha inválida:", normalize_date("no es fecha"))
    print(" texto:", normalize_text("Nueva   aprobación  "))
    print(" tipo evento:", normalize_event_type("RECALL"))
    print(" tipo desconocido:", normalize_event_type("loquesea"))
