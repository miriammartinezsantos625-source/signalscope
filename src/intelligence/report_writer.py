"""
report_writer.py — Redacta el informe semanal de inteligencia regulatoria.

Quinta y última pieza de la Sesión 4. No inventa una tarea de IA nueva:
ORQUESTA las anteriores. Para cada alerta de la semana llama al classifier
(relevancia + área) y al summarizer (puntos clave), ordena por prioridad,
pide al modelo un resumen ejecutivo del conjunto y monta el documento final.

Conceptos clave:
  - Orquestación: encadenar piezas pequeñas para un resultado mayor.
  - Reutilizar UN LLMClient: una conexión, el modelo ya "caliente" -> más rápido.
  - Separar contenido y formato: aquí generamos texto/Markdown; el Word/PDF
    bonito llegará en sesiones posteriores.
  - Fallback graceful: si Ollama falla, las sub-piezas ya degradan con aviso,
    así que el informe se genera igual (con lo que se pueda).
"""

from src.intelligence.llm_client import LLMClient, LLMUnavailableError
from src.intelligence.classifier import classify
from src.intelligence.summarizer import summarize_to_list

# Orden de prioridad para ordenar las alertas en el informe.
PRIORIDAD = {"high": 0, "medium": 1, "low": 2}
ETIQUETA = {"high": "🔴 ALTA", "medium": "🟡 MEDIA", "low": "🟢 BAJA"}


def _analizar_alertas(alertas, llm):
    """
    Para cada alerta {titulo, texto}, ejecuta classify + summarize y devuelve
    una lista enriquecida, ya ordenada por relevancia (high primero).
    """
    enriquecidas = []
    for alerta in alertas:
        texto = alerta.get("texto", "")
        clasificacion = classify(texto, llm=llm)
        puntos = summarize_to_list(texto, llm=llm)
        enriquecidas.append({
            "titulo": alerta.get("titulo", "(sin título)"),
            "relevancia": clasificacion["relevancia"],
            "area": clasificacion["area"],
            "motivo": clasificacion["motivo"],
            "puntos": puntos,
        })
    # Ordenar: primero high, luego medium, luego low.
    enriquecidas.sort(key=lambda a: PRIORIDAD.get(a["relevancia"], 99))
    return enriquecidas


def _resumen_ejecutivo(enriquecidas, llm):
    """
    Pide al modelo 2-3 frases de resumen ejecutivo del conjunto de alertas,
    basándose en las de prioridad alta. Si falla, devuelve un resumen simple.
    """
    altas = [a for a in enriquecidas if a["relevancia"] == "high"]
    n_altas = len(altas)
    titulares = "\n".join(f"- {a['titulo']}: {a['motivo']}" for a in altas) or "(ninguna)"

    prompt = (
        f"Esta semana hay {len(enriquecidas)} alertas regulatorias, "
        f"de las cuales {n_altas} son de prioridad alta.\n"
        "Alertas de prioridad alta:\n"
        f"{titulares}\n\n"
        "Escribe un resumen ejecutivo de 2 a 3 frases en español para un "
        "directivo de Asuntos Regulatorios. No inventes datos no listados."
    )
    try:
        return llm.generate(prompt, system="Eres director de Asuntos Regulatorios.")
    except LLMUnavailableError:
        return (f"Esta semana se han registrado {len(enriquecidas)} alertas "
                f"({n_altas} de prioridad alta).")


def generate_report(alertas, semana="", llm=None):
    """
    Genera el informe semanal en Markdown (str) a partir de una lista de alertas.

    Cada alerta es un dict: {"titulo": "...", "texto": "..."}.
    'semana' es una etiqueta opcional para el encabezado (ej. "2026-W25").
    """
    if not alertas:
        return "# Informe semanal de inteligencia regulatoria\n\n_Sin alertas en el periodo._"

    llm = llm or LLMClient()
    enriquecidas = _analizar_alertas(alertas, llm)
    resumen = _resumen_ejecutivo(enriquecidas, llm)

    # --- Montar el documento en Markdown ---
    lineas = ["# Informe semanal de inteligencia regulatoria"]
    if semana:
        lineas.append(f"**Periodo:** {semana}")
    lineas.append("")

    # Conteo por relevancia para el encabezado.
    conteo = {n: sum(1 for a in enriquecidas if a["relevancia"] == n)
              for n in ("high", "medium", "low")}
    lineas.append(f"**Total de alertas:** {len(enriquecidas)}  "
                  f"(🔴 {conteo['high']} · 🟡 {conteo['medium']} · 🟢 {conteo['low']})")
    lineas.append("")
    lineas.append("## Resumen ejecutivo")
    lineas.append(resumen)
    lineas.append("")
    lineas.append("## Detalle de alertas")

    for a in enriquecidas:
        lineas.append("")
        lineas.append(f"### {ETIQUETA.get(a['relevancia'], a['relevancia'])} — {a['titulo']}")
        lineas.append(f"*Área:* {a['area']} · *Motivo:* {a['motivo']}")
        for punto in a["puntos"]:
            lineas.append(f"- {punto}")

    return "\n".join(lineas)


# ------------------------------------------------------------------
# Prueba real: "python -m src.intelligence.report_writer"
# ------------------------------------------------------------------
if __name__ == "__main__":
    alertas_demo = [
        {
            "titulo": "Boxed warning: miocarditis por inhibidor de checkpoint",
            "texto": "FDA issues a boxed warning for a checkpoint inhibitor used in "
                     "melanoma due to fatal immune-mediated myocarditis reported in "
                     "clinical use. Healthcare professionals should monitor cardiac "
                     "function and discontinue treatment if myocarditis is suspected.",
        },
        {
            "titulo": "Retirada de lote de antiácido OTC",
            "texto": "A minor recall of one batch of an over-the-counter antacid was "
                     "issued due to a labeling typo. No safety risk to patients was "
                     "identified and no changes to indications were made.",
        },
        {
            "titulo": "Nueva indicación oncológica aprobada",
            "texto": "FDA approves a new indication for an existing oncology drug, "
                     "extending its use to non-small cell lung cancer based on a "
                     "phase 3 trial showing improved overall survival.",
        },
    ]

    print(generate_report(alertas_demo, semana="2026-W25"))
