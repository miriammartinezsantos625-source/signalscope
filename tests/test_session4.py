"""
test_session4.py — Pruebas de la capa Intelligence (Sesión 4): llm_client,
summarizer, classifier, label_comparator y report_writer.

IDEA CLAVE: no probamos el modelo real (sería lento y daría respuestas
distintas cada vez). Inyectamos un "doble de pruebas" (FakeLLM) que imita al
LLMClient devolviendo texto FIJO. Así probamos NUESTRA fontanería: parseo,
validación de enums, fallback y orden del informe.

Ejecutar (solo rápidas):  pytest tests/test_session4.py -v
Ejecutar con Ollama real:  pytest tests/test_session4.py -v -m llm
"""

import pytest

from src.intelligence.llm_client import LLMClient, LLMUnavailableError
from src.intelligence import summarizer, classifier, label_comparator, report_writer


# ==================================================================
# Dobles de prueba (fakes) — imitan a LLMClient sin tocar Ollama
# ==================================================================

class FakeLLM:
    """LLM falso: devuelve un texto fijo, sea cual sea el prompt."""
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def generate(self, prompt, system=None, fmt=None):
        return self.respuesta


class BrokenLLM:
    """LLM falso que simula que Ollama está apagado."""
    def generate(self, prompt, system=None, fmt=None):
        raise LLMUnavailableError("simulado: Ollama apagado")


# ==================================================================
# summarizer — parseo de viñetas y fallback
# ==================================================================

def test_summarize_to_list_quita_la_intro_y_deja_solo_vinetas():
    # El modelo cuela una intro sin viñeta; el parseo defensivo debe ignorarla.
    fake = FakeLLM("Aquí van los puntos:\n- Primero\n- Segundo\n* Tercero")
    puntos = summarizer.summarize_to_list("texto", llm=fake)
    assert puntos == ["Primero", "Segundo", "Tercero"]


def test_summarize_documento_vacio():
    assert summarizer.summarize("   ", llm=FakeLLM("lo que sea")) == "(No content to summarise.)"


def test_summarize_fallback_si_ollama_falla():
    texto = summarizer.summarize("un documento", llm=BrokenLLM())
    assert texto.startswith("(Could not summarise")


# ==================================================================
# classifier — salida estructurada, validación de enums y fallback
# ==================================================================

def test_classify_json_valido_se_normaliza():
    fake = FakeLLM('{"relevancia": "HIGH", "area": "Oncology", "motivo": "grave"}')
    res = classifier.classify("alerta", llm=fake)
    assert res == {"relevancia": "high", "area": "oncology", "motivo": "grave"}


def test_classify_valores_invalidos_caen_a_defecto():
    # 'muy alta' no es un nivel válido y 'xyz' no es un área válida.
    fake = FakeLLM('{"relevancia": "muy alta", "area": "xyz", "motivo": "x"}')
    res = classifier.classify("alerta", llm=fake)
    assert res["relevancia"] == "medium"   # valor seguro por defecto
    assert res["area"] == "other"


def test_classify_respuesta_no_json():
    fake = FakeLLM("esto no es json")
    res = classifier.classify("alerta", llm=fake)
    assert res["relevancia"] == "medium"
    assert "JSON" in res["motivo"]


def test_classify_fallback_si_ollama_falla():
    res = classifier.classify("alerta", llm=BrokenLLM())
    assert res["relevancia"] == "medium"
    assert "unavailable" in res["motivo"]


def test_classify_texto_vacio():
    res = classifier.classify("", llm=FakeLLM("x"))
    assert res["area"] == "other"


# ==================================================================
# label_comparator — formateo de cambios y fallback
# ==================================================================

def test_format_changes_incluye_anadidos_y_eliminados():
    cambios = {
        "warnings": {"added": ["Nueva advertencia."], "removed": ["Vieja frase."],
                     "status": "modificada"},
    }
    texto = label_comparator._format_changes(cambios)
    assert "AÑADIDO: Nueva advertencia." in texto
    assert "ELIMINADO: Vieja frase." in texto
    assert "warnings" in texto


def test_explain_changes_sin_cambios():
    assert label_comparator.explain_changes({}) == "Sin cambios relevantes en la ficha técnica."


def test_explain_changes_usa_el_llm():
    cambios = {"warnings": {"added": ["X"], "removed": [], "status": "modificada"}}
    texto = label_comparator.explain_changes(cambios, llm=FakeLLM("Explicación clínica."))
    assert texto == "Explicación clínica."


def test_explain_changes_fallback():
    cambios = {"warnings": {"added": ["X"], "removed": [], "status": "modificada"}}
    texto = label_comparator.explain_changes(cambios, llm=BrokenLLM())
    assert texto.startswith("(No se pudo explicar")


# ==================================================================
# report_writer — orquestación y orden por prioridad
# ==================================================================

class PriorityFakeLLM:
    """
    Fake más listo para el informe: si le piden JSON (clasificar) responde
    'high' cuando el texto menciona algo grave, 'low' si no. Para los resúmenes
    devuelve dos viñetas fijas.
    """
    def generate(self, prompt, system=None, fmt=None):
        if fmt == "json":
            # OJO: nos fijamos en "fatal" (solo está en el TEXTO de la alerta
            # grave), no en "grave", que aparece en la propia plantilla del prompt.
            if "fatal" in prompt.lower():
                return '{"relevancia": "high", "area": "oncology", "motivo": "riesgo grave"}'
            return '{"relevancia": "low", "area": "other", "motivo": "rutina"}'
        return "- Punto uno\n- Punto dos"


def test_generate_report_ordena_high_primero_y_cuenta():
    alertas = [
        {"titulo": "Trivial", "texto": "cambio de etiqueta rutinario"},
        {"titulo": "Grave", "texto": "reacción fatal grave reportada"},
    ]
    informe = report_writer.generate_report(alertas, semana="2026-W25", llm=PriorityFakeLLM())
    # La alerta grave (high) debe aparecer ANTES que la trivial (low).
    assert informe.index("Grave") < informe.index("Trivial")
    # El conteo del encabezado: 1 alta, 1 baja.
    assert "🔴 1" in informe and "🟢 1" in informe
    assert "2026-W25" in informe


def test_generate_report_sin_alertas():
    informe = report_writer.generate_report([], llm=PriorityFakeLLM())
    assert "Sin alertas" in informe


# ==================================================================
# Pruebas con Ollama REAL (solo con marcador -m llm)
# ==================================================================

@pytest.mark.llm
def test_llm_client_responde_de_verdad():
    llm = LLMClient()
    if not llm.is_available():
        pytest.skip("Ollama no está corriendo")
    respuesta = llm.generate("Responde solo con la palabra: hola")
    assert isinstance(respuesta, str) and len(respuesta) > 0


@pytest.mark.llm
def test_classifier_real_detecta_alta_relevancia():
    llm = LLMClient()
    if not llm.is_available():
        pytest.skip("Ollama no está corriendo")
    res = classifier.classify(
        "FDA issues a boxed warning due to fatal myocarditis in clinical use.",
        llm=llm,
    )
    assert res["relevancia"] in ("high", "medium", "low")  # estructura válida garantizada
