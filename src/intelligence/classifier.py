"""
classifier.py — Clasifica una alerta regulatoria: relevancia + área terapéutica.

Tercera pieza de la Sesión 4. A diferencia del summarizer (texto para leer),
aquí la salida debe ser ESTRUCTURADA y predecible, porque alimenta la base de
datos y los filtros ("dame solo lo de relevancia alta en oncología").

Conceptos clave:
  - Salida estructurada (JSON): pedimos al modelo un diccionario, no prosa.
  - Modo JSON de Ollama (fmt="json"): obliga a que la respuesta sea JSON válido.
  - Enum: 'relevancia' solo puede ser high/medium/low. Lo imponemos y validamos.
  - Validación defensiva: si el modelo se sale del guion, usamos un valor seguro.
"""

import json

from src.intelligence.llm_client import LLMClient, LLMUnavailableError

SYSTEM_PROMPT = (
    "You are a pharmaceutical regulatory affairs analyst. "
    "You classify regulatory alerts with judgement and return ONLY JSON."
)

# Valores permitidos (enums). Todo lo que no esté aquí se considera inválido.
NIVELES_RELEVANCIA = ("high", "medium", "low")

# 20 áreas terapéuticas + "other". Cada una con una pista breve que ayuda a la
# IA a clasificar mejor (le aclaramos qué incluye cada "caja").
AREAS_DESC = {
    "oncology": "cancer, tumors, chemotherapy, checkpoint inhibitors",
    "cardiology": "heart, cardiovascular, hypertension, anticoagulants",
    "immunology": "immune system, autoimmunity, immunosuppressants, biologics",
    "neurology": "nervous system, epilepsy, Parkinson's, multiple sclerosis, migraine",
    "infectious_disease": "infections, antibiotics, antivirals, antifungals",
    "gastroenterology": "digestive, stomach, intestine, liver, antacids",
    "endocrinology": "hormones, diabetes, thyroid, metabolism",
    "respiratory": "lung, asthma, COPD, airways",
    "dermatology": "skin, dermatitis, psoriasis, acne",
    "psychiatry": "mental health, depression, anxiety, antipsychotics",
    "rheumatology": "joints, rheumatoid arthritis, lupus",
    "nephrology": "kidney, renal function, dialysis",
    "hematology": "blood, anemia, coagulation, leukemia",
    "ophthalmology": "eyes, vision, retina, glaucoma",
    "gynecology": "women's health, gynecology, contraception, pregnancy",
    "urology": "urinary tract, prostate, bladder",
    "musculoskeletal": "bones, muscles, osteoporosis",
    "pain": "pain, analgesia, anesthesia, opioids",
    "vaccines": "vaccines, immunization",
    "rare_disease": "rare diseases, orphan therapies",
    "other": "none of the above fits",
}
# La tupla de valores válidos se deriva del diccionario (una sola fuente de verdad).
AREAS = tuple(AREAS_DESC.keys())

# Valores por defecto si el modelo falla o devuelve algo inválido.
DEFAULT = {"relevancia": "medium", "area": "other", "motivo": ""}


def _build_prompt(texto):
    """Prompt que pide la clasificación en JSON con valores cerrados."""
    # Listado de áreas con su pista, una por línea (ayuda al modelo a elegir).
    areas_listadas = "\n".join(
        f'    · "{clave}": {pista}' for clave, pista in AREAS_DESC.items()
    )
    return (
        "Classify the following pharmaceutical regulatory alert.\n"
        "Return a JSON object with EXACTLY these three keys:\n"
        f'- "relevancia": one of {list(NIVELES_RELEVANCIA)} '
        "(high = urgent action / serious safety; medium = relevant; low = informational).\n"
        '- "area": the therapeutic area of the MEDICINE (the disease it treats or '
        "its main indication), NOT the organ affected by the adverse effect.\n"
        "    Example: an ONCOLOGY drug that causes myocarditis is \"oncology\", "
        "not \"cardiology\". An anticoagulant with a renal contraindication is "
        "\"cardiology\", not \"nephrology\". If it is a vaccine, use \"vaccines\".\n"
        "    Choose the exact English key from this list (\"other\" if none fits):\n"
        f"{areas_listadas}\n"
        '- "motivo": a brief sentence in English justifying the relevance.\n'
        "Do not add any other key or text outside the JSON.\n\n"
        "ALERT:\n"
        f"{texto}"
    )


def classify(texto, llm=None):
    """
    Clasifica una alerta y devuelve un diccionario:
        {"relevancia": "high|medium|low", "area": "...", "motivo": "..."}

    Siempre devuelve un dict válido: si Ollama falla o el modelo desvaría,
    caemos a valores por defecto seguros (fallback graceful).
    """
    if not texto or not texto.strip():
        return {**DEFAULT, "motivo": "(No content to classify.)"}

    llm = llm or LLMClient()
    prompt = _build_prompt(texto.strip())

    try:
        respuesta = llm.generate(prompt, system=SYSTEM_PROMPT, fmt="json")
    except LLMUnavailableError as e:
        return {**DEFAULT, "motivo": f"(Local AI unavailable: {e})"}

    # Parseo defensivo: el modo JSON ayuda, pero validamos igualmente.
    try:
        datos = json.loads(respuesta)
    except (json.JSONDecodeError, TypeError):
        return {**DEFAULT, "motivo": "(Model response was not valid JSON.)"}

    # El JSON podría ser válido pero no un objeto (p.ej. una lista o null):
    # en ese caso .get() fallaría, así que caemos al valor por defecto.
    if not isinstance(datos, dict):
        return {**DEFAULT, "motivo": "(The model did not return a JSON object.)"}

    # Normalizamos y validamos contra los enums; si algo no encaja -> defecto.
    relevancia = str(datos.get("relevancia", "")).lower().strip()
    if relevancia not in NIVELES_RELEVANCIA:
        relevancia = DEFAULT["relevancia"]

    area = str(datos.get("area", "")).lower().strip()
    if area not in AREAS:
        area = DEFAULT["area"]

    motivo = str(datos.get("motivo", "")).strip()

    return {"relevancia": relevancia, "area": area, "motivo": motivo}


# ------------------------------------------------------------------
# Prueba real: "python -m src.intelligence.classifier"
# ------------------------------------------------------------------
if __name__ == "__main__":
    # Ejemplos variados para comprobar el acierto en distintas áreas (caza-bugs).
    # Comentamos a la derecha el área que ESPERARÍAMOS, para comparar.
    ejemplos = [
        "FDA issues a boxed warning for a checkpoint inhibitor used in melanoma "
        "due to fatal immune-mediated myocarditis.",                       # oncology
        "Recall of insulin glargine pens due to potential under-dosing in "
        "diabetic patients.",                                              # endocrinology
        "New safety signal: increased suicidal ideation reported with an "
        "antidepressant in adolescents.",                                  # psychiatry
        "Antibiotic levofloxacin label updated with warning on tendon "
        "rupture and peripheral neuropathy.",                              # infectious_disease
        "Recall of an intravitreal injection for wet age-related macular "
        "degeneration due to endophthalmitis risk.",                       # ophthalmology
        "Updated guidance on mRNA COVID-19 vaccine booster intervals.",    # vaccines
        "Direct anticoagulant apixaban: new contraindication in severe "
        "renal impairment.",                                               # cardiology o nephrology (ambiguo)
        "Minor formatting update to the packaging insert of an OTC antacid; "
        "no changes to indications or safety.",                            # gastroenterology / low
    ]
    for i, texto in enumerate(ejemplos, 1):
        resultado = classify(texto)
        print(f"--- Alerta {i} ---")
        print(f"  texto:      {texto[:70]}...")
        print(f"  relevancia: {resultado['relevancia']}")
        print(f"  area:       {resultado['area']}")
        print(f"  motivo:     {resultado['motivo']}\n")
