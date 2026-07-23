"""
label_comparator.py — Explica en lenguaje natural los cambios de una ficha técnica.

Cuarta pieza de la Sesión 4. Conecta con la Sesión 3: toma los cambios que
detecta src/analysis/label_differ.py (qué frases se añadieron/eliminaron por
sección) y pide al modelo que los EXPLIQUE clínicamente.

División de trabajo (concepto clave):
  - label_differ.py (difflib): la parte EXACTA -> qué cambió, frase a frase.
  - label_comparator.py (LLM): la parte HUMANA -> qué significa y por qué importa.
  No pedimos a la IA que encuentre cambios (eso ya está hecho con precisión);
  solo que interprete los cambios que le damos. Así apenas puede inventar.
"""

from src.intelligence.llm_client import LLMClient, LLMUnavailableError

SYSTEM_PROMPT = (
    "Eres un analista de asuntos regulatorios y farmacovigilancia. "
    "Explicas cambios de fichas técnicas a profesionales sanitarios, "
    "de forma precisa y sin inventar nada."
)


def _format_changes(cambios):
    """
    Convierte el diccionario de cambios de label_differ en un texto legible
    que sirve de entrada para el modelo. Una sección por bloque.
    """
    bloques = []
    for seccion, info in cambios.items():
        lineas = [f"Sección '{seccion}' ({info.get('status', 'modificada')}):"]
        for frase in info.get("added", []):
            lineas.append(f"  AÑADIDO: {frase}")
        for frase in info.get("removed", []):
            lineas.append(f"  ELIMINADO: {frase}")
        bloques.append("\n".join(lineas))
    return "\n\n".join(bloques)


def _build_prompt(texto_cambios):
    """Prompt que pide la explicación clínica de los cambios."""
    return (
        "A continuación tienes los cambios detectados entre la versión anterior "
        "y la nueva de una ficha técnica. Explícalos para un profesional sanitario.\n"
        "Reglas:\n"
        "- Explica SOLO los cambios listados. No inventes información que no esté.\n"
        "- Por cada sección modificada, indica qué cambió y su posible relevancia clínica.\n"
        "- Destaca especialmente nuevas advertencias de seguridad o nuevas indicaciones.\n"
        "- Sé claro y conciso, en español.\n\n"
        "CAMBIOS DETECTADOS:\n"
        f"{texto_cambios}"
    )


def explain_changes(cambios, llm=None):
    """
    Recibe el diccionario de cambios de label_differ.diff_label_sections()
    y devuelve una explicación en lenguaje natural (str).

    Si no hay cambios -> aviso. Si Ollama falla -> aviso (fallback graceful).
    """
    if not cambios:
        return "Sin cambios relevantes en la ficha técnica."

    llm = llm or LLMClient()
    prompt = _build_prompt(_format_changes(cambios))

    try:
        return llm.generate(prompt, system=SYSTEM_PROMPT)
    except LLMUnavailableError as e:
        return f"(No se pudo explicar el cambio: IA local no disponible. {e})"


# ------------------------------------------------------------------
# Prueba real: "python -m src.intelligence.label_comparator"
# Reutiliza el diferenciador de la Sesión 3 con fichas de ejemplo.
# ------------------------------------------------------------------
if __name__ == "__main__":
    from src.analysis.label_differ import diff_label_sections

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
    print("Cambios detectados (por label_differ):")
    print(_format_changes(cambios))
    print("\nEXPLICACIÓN EN LENGUAJE NATURAL (por el LLM):\n")
    print(explain_changes(cambios))
