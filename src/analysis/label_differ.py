"""
label_differ.py — Detecta cambios entre dos versiones de una ficha técnica.

Cuando descargamos una versión nueva de una ficha (vía dailymed_client +
spl_parser), queremos saber QUÉ cambió respecto a la anterior: frases añadidas
o eliminadas en cada sección (indicaciones, warnings, etc.).

Usamos difflib (incluido en Python), el mismo motor que usa Git o el control
de cambios de Word. Comparamos a nivel de FRASE para que el resultado sea
legible por una persona.
"""

import re
import difflib


def _split_sentences(texto):
    """
    Parte un texto en frases. Es una división sencilla por '.', '!', '?'
    seguidos de espacio. Suficiente para fichas técnicas.
    """
    if not texto:
        return []
    # Cortamos tras un signo de puntuación final + espacio
    frases = re.split(r"(?<=[.!?])\s+", texto.strip())
    return [f.strip() for f in frases if f.strip()]


def diff_text(old_text, new_text):
    """
    Compara dos textos y devuelve qué frases se añadieron y cuáles se
    eliminaron.
      {"added": [...], "removed": [...], "changed": True/False}
    """
    old_frases = _split_sentences(old_text)
    new_frases = _split_sentences(new_text)

    # SequenceMatcher compara las dos listas de frases y nos dice qué
    # bloques son iguales, cuáles se reemplazaron, añadieron o borraron.
    matcher = difflib.SequenceMatcher(a=old_frases, b=new_frases)

    added, removed = [], []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "delete"):
            removed.extend(old_frases[i1:i2])
        if tag in ("replace", "insert"):
            added.extend(new_frases[j1:j2])

    return {
        "added": added,
        "removed": removed,
        "changed": bool(added or removed),
    }


def diff_label_sections(old_sections, new_sections):
    """
    Compara dos fichas completas (diccionarios {sección: texto}, como los
    que produce spl_parser) y devuelve los cambios por sección.

    Detecta también secciones nuevas (no estaban antes) y secciones eliminadas.
    """
    cambios = {}
    todas = set(old_sections) | set(new_sections)   # unión de ambas

    for seccion in sorted(todas):
        old = old_sections.get(seccion, "")
        new = new_sections.get(seccion, "")
        resultado = diff_text(old, new)
        if resultado["changed"]:
            # Marcamos si la sección es totalmente nueva o totalmente eliminada
            resultado["status"] = (
                "nueva" if not old else "eliminada" if not new else "modificada"
            )
            cambios[seccion] = resultado

    return cambios


def summarize_changes(cambios):
    """
    Resumen en texto plano de los cambios (versión sencilla; en la Sesión 4
    el LLM hará un resumen en lenguaje natural más rico).
    """
    if not cambios:
        return "Sin cambios detectados."

    lineas = []
    for seccion, info in cambios.items():
        lineas.append(f"[{seccion}] ({info['status']}): "
                      f"+{len(info['added'])} frases, -{len(info['removed'])} frases")
    return "\n".join(lineas)


# ------------------------------------------------------------------
# Prueba: "python -m src.analysis.label_differ"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Simulamos la ficha de un fármaco ANTES y DESPUÉS de una actualización
    ficha_antigua = {
        "indications": "El fármaco está indicado para el melanoma avanzado.",
        "warnings": "Riesgo de reacciones inmunomediadas. Vigilar la función tiroidea.",
    }
    ficha_nueva = {
        "indications": "El fármaco está indicado para el melanoma avanzado. "
                       "También está indicado para el cáncer de pulmón no microcítico.",
        "warnings": "Riesgo de reacciones inmunomediadas. Vigilar la función tiroidea. "
                    "Se ha añadido advertencia de miocarditis grave.",
    }

    cambios = diff_label_sections(ficha_antigua, ficha_nueva)
    print("Resumen de cambios:\n" + summarize_changes(cambios) + "\n")

    for seccion, info in cambios.items():
        print(f"--- {seccion.upper()} ({info['status']}) ---")
        for frase in info["added"]:
            print(f"  ➕ AÑADIDO: {frase}")
        for frase in info["removed"]:
            print(f"  ➖ ELIMINADO: {frase}")
        print()
