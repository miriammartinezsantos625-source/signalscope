"""
summarizer.py — Resume documentos regulatorios en 3-5 puntos clave.

Segunda pieza de la Sesión 4. NO habla con Ollama directamente: usa el
LLMClient (la pieza 1). En el fondo, un resumidor = un buen prompt.

Conceptos clave:
  - Prompt engineering: la calidad del resumen depende de CÓMO pedimos.
    Usamos rol (system), formato explícito y regla anti-invención.
  - Truncado: el modelo tiene un límite de tokens; si el documento es
    enorme, cortamos para no pasarnos (mejor resumir un trozo que fallar).
  - Fallback graceful: si Ollama está apagado, capturamos LLMUnavailableError
    y devolvemos un aviso, en vez de romper el programa.
"""

from src.intelligence.llm_client import LLMClient, LLMUnavailableError

# Rol que le damos al modelo (se manda como 'system').
SYSTEM_PROMPT = (
    "You are a pharmaceutical regulatory affairs analyst. "
    "You summarise documents accurately and objectively."
)

# Tope de caracteres del documento que mandamos al modelo.
# ~4 caracteres por token => 8000 caracteres ≈ 2000 tokens, holgado para llama3.1.
MAX_CHARS = 8000


def _build_prompt(document, max_points=5):
    """Construye el prompt de resumen alrededor del texto del documento."""
    return (
        f"Summarise the following regulatory document in 3 to {max_points} key points.\n"
        "Rules:\n"
        "- Use ONLY information present in the text. Do not invent anything.\n"
        '- One point per line, starting with "- ".\n'
        "- Be concise and technical.\n"
        "- Write the summary in English.\n"
        "- Do NOT write any introduction or text before or after the points. "
        "Respond only with the bullet points.\n\n"
        "DOCUMENT:\n"
        f"{document}"
    )


def summarize(document, llm=None, max_points=5):
    """
    Resume un documento en 3-5 puntos clave (devuelve un str con las viñetas).

    - document: el texto a resumir.
    - llm: un LLMClient ya creado; si no se pasa, creamos uno por defecto.
    - max_points: número máximo de puntos.

    Si el documento está vacío -> aviso. Si Ollama no responde -> aviso (fallback).
    """
    if not document or not document.strip():
        return "(No content to summarise.)"

    llm = llm or LLMClient()

    # Truncado: si es larguísimo, nos quedamos con el principio.
    texto = document.strip()
    if len(texto) > MAX_CHARS:
        texto = texto[:MAX_CHARS] + "\n[...documento truncado...]"

    prompt = _build_prompt(texto, max_points=max_points)

    try:
        return llm.generate(prompt, system=SYSTEM_PROMPT)
    except LLMUnavailableError as e:
        return f"(Could not summarise: local AI unavailable. {e})"


def summarize_to_list(document, llm=None, max_points=5):
    """
    Igual que summarize() pero devuelve una LISTA de puntos (sin el '- ' delante),
    cómodo para meter en el informe o en la base de datos.
    """
    texto = summarize(document, llm=llm, max_points=max_points)
    marcas = ("- ", "* ", "• ")
    puntos = []
    for linea in texto.splitlines():
        linea = linea.strip()
        # Parseo defensivo: solo aceptamos líneas que SON viñetas.
        # Así descartamos cualquier intro o cierre que el modelo añada de más.
        for marca in marcas:
            if linea.startswith(marca):
                puntos.append(linea[len(marca):])
                break
    return puntos


# ------------------------------------------------------------------
# Prueba real: "python -m src.intelligence.summarizer"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Texto regulatorio de ejemplo (estilo nota de seguridad FDA).
    documento = (
        "The U.S. Food and Drug Administration is warning that the use of "
        "high-dose simvastatin (80 mg) is associated with an increased risk of "
        "myopathy, including rhabdomyolysis, particularly during the first year "
        "of treatment. The risk is higher in patients taking simvastatin with "
        "certain medicines, including amiodarone, verapamil, and diltiazem. "
        "Healthcare professionals should limit the use of the 80 mg dose to "
        "patients who have been taking it for 12 months or more without evidence "
        "of muscle toxicity. The 80 mg dose should not be started in new patients, "
        "including those already taking lower doses of the drug."
    )

    print("DOCUMENTO ORIGINAL:")
    print(documento)
    print("\nRESUMEN EN PUNTOS:")
    for punto in summarize_to_list(documento):
        print(f"  • {punto}")
